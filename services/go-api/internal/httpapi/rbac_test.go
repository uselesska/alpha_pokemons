package httpapi

import (
	"context"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"gopkg.in/yaml.v3"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/analyses"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/chat"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/feedback"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mockdata"
)

// RBAC по контракту: каждая операция из contracts/openapi/public-api.yaml проверяется для каждого класса
// пользователя. Новая операция в контракте без строки в accessByOperation — тест падает: права на неё
// нужно решить явно, а не унаследовать случайно.

type access string

const (
	public      access = "public"       // security: [] в контракте
	anyUser     access = "any_user"     // любой вошедший: пользователь компании или администратор
	companyOnly access = "company_only" // данные своей компании; у администратора компании нет
	adminOnly   access = "admin_only"   // настоящая сессия администратора; демо-токены не годятся
)

var accessByOperation = map[string]access{
	"GET /health":                               public,
	"POST /auth/login":                          public,
	"POST /auth/logout":                         anyUser,
	"GET /me":                                   anyUser,
	"GET /feed":                                 companyOnly,
	"GET /insights/{insight_id}":                companyOnly,
	"GET /insights/{insight_id}/sources":        companyOnly,
	"GET /insights/{insight_id}/trace":          companyOnly,
	"POST /insights/{insight_id}/ask":           companyOnly,
	"GET /insights/{insight_id}/feedback":       companyOnly,
	"PUT /insights/{insight_id}/feedback":       companyOnly,
	"DELETE /insights/{insight_id}/feedback":    companyOnly,
	"GET /company/profile":                      companyOnly,
	"POST /admin/analyses":                      adminOnly,
	"GET /admin/companies":                      adminOnly,
	"GET /admin/companies/{company_id}/profile": adminOnly,
	"GET /research/documents/{document_id}/pdf": anyUser,
	"GET /admin/analyses/{analysis_id}":         adminOnly,
}

// examplePath — путь с подставленными параметрами: карточка своей компании, несуществующая проверка.
var examplePath = strings.NewReplacer("{insight_id}", "ins_u9000001_key_rate", "{analysis_id}", "an_missing", "{company_id}", "U_9000001", "{document_id}", "key_rate")

type identity struct {
	name   string
	viewer *auth.Viewer // nil — без сессии
}

var identities = []identity{
	{"anonymous", nil},
	{"company_user", &auth.Viewer{UserID: "usr_cfo", CompanyID: "U_9000001", Role: "cfo", AccessRole: auth.CompanyUser}},
	{"demo_company_user", &auth.Viewer{UserID: "demo:U_9000001:cfo", CompanyID: "U_9000001", Role: "cfo", AccessRole: auth.CompanyUser, Demo: true}},
	{"admin", &auth.Viewer{UserID: "usr_admin", AccessRole: auth.Admin}},
	{"demo_admin", &auth.Viewer{UserID: "demo:admin", AccessRole: auth.Admin, Demo: true}},
	// Должность владельца не даёт админских прав: права определяет access_role, а не бизнес-роль.
	{"owner_not_admin", &auth.Viewer{UserID: "usr_owner", CompanyID: "U_9000001", Role: "owner", AccessRole: auth.CompanyUser}},
}

// allowed — пропускает ли RBAC этого пользователя к операции (дальше может быть 400/404 — это уже не права).
func allowed(a access, id identity) bool {
	v := id.viewer
	switch a {
	case public:
		return true
	case anyUser:
		return v != nil
	case companyOnly:
		return v != nil && v.CompanyID != ""
	case adminOnly:
		return v != nil && v.AccessRole == auth.Admin && !v.Demo
	}
	return false
}

func TestRBACCoversEveryContractOperation(t *testing.T) {
	ops := contractOperations(t)
	var missing, stale []string
	for op := range ops {
		if _, ok := accessByOperation[op]; !ok {
			missing = append(missing, op)
		}
	}
	for op, a := range accessByOperation {
		isPublic, ok := ops[op]
		if !ok {
			stale = append(stale, op)
		} else if isPublic != (a == public) {
			t.Errorf("%s: в контракте security public=%v, в матрице %s", op, isPublic, a)
		}
	}
	slices.Sort(missing)
	slices.Sort(stale)
	if len(missing) > 0 || len(stale) > 0 {
		t.Fatalf("матрица прав разошлась с контрактом: нет прав для %v; лишние %v", missing, stale)
	}
}

func TestRBACMatrix(t *testing.T) {
	mocks, err := mockdata.Load(filepath.Join(contractsDir, "fixtures"))
	if err != nil {
		t.Fatal(err)
	}
	pdfs := rbacBankPDFs(t)
	for op, a := range accessByOperation {
		if op == "GET /health" { // ходит в БД; без входа доступен по контракту, проверяется docker healthcheck
			continue
		}
		method, path, _ := strings.Cut(op, " ")
		path = examplePath.Replace(path)
		for _, id := range identities {
			t.Run(op+"/"+id.name, func(t *testing.T) {
				var authn auth.Authenticator = fixedAuth{err: auth.ErrUnauthorized}
				if id.viewer != nil {
					authn = fixedAuth{viewer: *id.viewer}
				}
				sessions := auth.NewService(acceptingSessions{}, time.Hour)
				h := NewRouter(Deps{
					Auth: authn, Sessions: sessions, Insights: mocks, Companies: mocks, Directory: mocks, Mock: true, Traces: mocks,
					BankPDFs: pdfs,
					Chat:     &chat.Service{Insights: mocks, Companies: mocks, AI: mockdata.DemoAsker{}},
					Feedback: &feedback.Memory{},
					Analyses: &analyses.Service{Repo: missingAnalyses{}, Timeout: time.Minute,
						Companies: profileStoreFunc(func(context.Context, string) (companies.Profile, error) {
							return companies.Profile{}, companies.ErrNotFound
						})},
				})
				req := httptest.NewRequest(method, path, strings.NewReader("{}"))
				// Токен правильного формата — нужен только logout, чтобы отозвать «свою» сессию.
				req.Header.Set("Authorization", "Bearer "+strings.Repeat("A", 43))
				rec := httptest.NewRecorder()
				h.ServeHTTP(rec, req)

				denied := rec.Code == http.StatusUnauthorized || rec.Code == http.StatusForbidden
				if allowed(a, id) {
					if denied || rec.Code == http.StatusNotFound && !strings.Contains(rec.Body.String(), "_not_found") || rec.Code >= 500 {
						t.Fatalf("доступ должен быть: %d %s", rec.Code, rec.Body)
					}
					return
				}
				want := http.StatusForbidden
				if id.viewer == nil {
					want = http.StatusUnauthorized
				}
				if rec.Code != want {
					t.Fatalf("доступа быть не должно: %d (ждали %d) %s", rec.Code, want, rec.Body)
				}
				if want == http.StatusUnauthorized && rec.Header().Get("WWW-Authenticate") != "Bearer" {
					t.Fatal("401 без WWW-Authenticate: Bearer")
				}
			})
		}
	}
}

// rbacBankPDFs — каталог с одним оригиналом, чтобы разрешённый запрос получал 200, а не 404 без маршрута.
func rbacBankPDFs(t *testing.T) *BankPDFs {
	t.Helper()
	dir := t.TempDir()
	for name, data := range map[string]string{
		"catalog.json": `{"items":[{"id":"key_rate","file":"report.pdf"}]}`,
		"report.pdf":   "%PDF-1.7\n",
	} {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
	}
	pdfs, err := OpenBankPDFs(dir)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { pdfs.Close() })
	return pdfs
}

// contractOperations — "METHOD /path" → операция публичная (security: []).
func contractOperations(t *testing.T) map[string]bool {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join(contractsDir, "openapi", "public-api.yaml"))
	if err != nil {
		t.Fatal(err)
	}
	var spec struct {
		Security []map[string][]string           `yaml:"security"`
		Paths    map[string]map[string]yaml.Node `yaml:"paths"`
	}
	if err := yaml.Unmarshal(raw, &spec); err != nil {
		t.Fatal(err)
	}
	if len(spec.Security) == 0 {
		t.Fatal("в контракте нет глобального security: по умолчанию всё должно требовать вход")
	}
	out := map[string]bool{}
	for path, methods := range spec.Paths {
		for method, node := range methods {
			switch method {
			case "get", "post", "put", "patch", "delete":
			default:
				continue // parameters, summary и т. п.
			}
			var op struct {
				Security *[]map[string][]string `yaml:"security"`
			}
			if err := node.Decode(&op); err != nil {
				t.Fatal(err)
			}
			out[strings.ToUpper(method)+" "+path] = op.Security != nil && len(*op.Security) == 0
		}
	}
	return out
}

// acceptingSessions — logout любой сессии проходит; вход и поиск сессии в этих тестах не нужны.
type acceptingSessions struct{ unreachableAuthRepository }

func (acceptingSessions) DeleteSession(context.Context, string) error { return nil }

// missingAnalyses — в хранилище проверок пусто.
type missingAnalyses struct{ analyses.Repository }

func (missingAnalyses) Get(context.Context, string) (analyses.Job, error) {
	return analyses.Job{}, analyses.ErrNotFound
}
