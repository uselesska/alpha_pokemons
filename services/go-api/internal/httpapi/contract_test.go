package httpapi

import (
	"bytes"
	"cmp"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"testing"

	"github.com/santhosh-tekuri/jsonschema/v6"
	"gopkg.in/yaml.v3"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mockdata"
)

// Контракт-тест mock-режима: каждый ответ /feed и /insights проверяется по схемам из
// contracts/openapi/public-api.yaml (с $ref на contracts/schemas/insight.schema.json).
// Падает — значит разошлись фикстуры, моки и контракт.

var contractsDir = filepath.Join("..", "..", "..", "..", "contracts")

type api struct {
	t       *testing.T
	handler http.Handler
	schemas map[string]*jsonschema.Schema
	mocks   *mockdata.Factory
}

func newAPI(t *testing.T) *api {
	t.Helper()
	mocks, err := mockdata.Load(filepath.Join(contractsDir, "fixtures"))
	if err != nil {
		t.Fatal(err)
	}
	h := NewRouter(Deps{
		Insights:    mocks,
		Companies:   mocks,
		Auth:        auth.DemoTokens{Default: mocks.DefaultViewer(), Known: mocks.HasCompany},
		Mock:        true,
		CORSOrigins: []string{"http://localhost:5173"},
	})
	return &api{t: t, handler: h, schemas: compileSchemas(t), mocks: mocks}
}

// compileSchemas собирает схемы компонентов OpenAPI; $ref в соседние файлы разрешаются загрузчиком.
func compileSchemas(t *testing.T) map[string]*jsonschema.Schema {
	t.Helper()
	spec, err := filepath.Abs(filepath.Join(contractsDir, "openapi", "public-api.yaml"))
	if err != nil {
		t.Fatal(err)
	}
	c := jsonschema.NewCompiler()
	c.UseLoader(specLoader{})
	c.AssertFormat()
	out := map[string]*jsonschema.Schema{}
	for _, name := range []string{"FeedPage", "Insight", "SourceList", "Problem", "Session", "Viewer", "CompanyProfile", "Analysis", "InsightTrace", "AdminCompanyPage", "Feedback"} {
		s, err := c.Compile(fileURL(spec) + "#/components/schemas/" + name)
		if err != nil {
			t.Fatalf("схема %s: %v", name, err)
		}
		out[name] = s
	}
	event, err := filepath.Abs(filepath.Join(contractsDir, "schemas", "agent-event.schema.json"))
	if err != nil {
		t.Fatal(err)
	}
	if out["AgentEvent"], err = c.Compile(fileURL(event)); err != nil {
		t.Fatalf("схема AgentEvent: %v", err)
	}
	return out
}

// specLoader читает file:// — и JSON, и YAML (OpenAPI).
type specLoader struct{}

func (specLoader) Load(u string) (any, error) {
	parsed, err := url.Parse(u)
	if err != nil || parsed.Scheme != "file" {
		return nil, fmt.Errorf("загружаем только file://, а не %s", u)
	}
	path := parsed.Path
	if runtime.GOOS == "windows" {
		path = strings.TrimPrefix(path, "/")
	}
	data, err := os.ReadFile(filepath.FromSlash(path))
	if err != nil {
		return nil, err
	}
	if strings.HasSuffix(path, ".yaml") {
		var doc any
		if err := yaml.Unmarshal(data, &doc); err != nil {
			return nil, err
		}
		if data, err = json.Marshal(doc); err != nil {
			return nil, err
		}
	}
	return jsonschema.UnmarshalJSON(bytes.NewReader(data))
}

func fileURL(abs string) string {
	p := filepath.ToSlash(abs)
	if !strings.HasPrefix(p, "/") {
		p = "/" + p
	}
	return (&url.URL{Scheme: "file", Path: p}).String()
}

type response struct {
	code   int
	header http.Header
	body   []byte
}

func (a *api) get(path string, headers ...string) response {
	a.t.Helper()
	req := httptest.NewRequest(http.MethodGet, path, nil)
	for i := 0; i+1 < len(headers); i += 2 {
		req.Header.Set(headers[i], headers[i+1])
	}
	rec := httptest.NewRecorder()
	a.handler.ServeHTTP(rec, req)
	return response{code: rec.Code, header: rec.Header(), body: rec.Body.Bytes()}
}

// expect проверяет код ответа и тело по схеме; возвращает тело как any для дальнейших проверок.
func (a *api) expect(r response, code int, schema string) {
	a.t.Helper()
	if r.code != code {
		a.t.Fatalf("код %d, ждали %d: %s", r.code, code, r.body)
	}
	wantType := "application/json"
	if schema == "Problem" {
		wantType = "application/problem+json"
	}
	if ct := r.header.Get("Content-Type"); ct != wantType {
		a.t.Errorf("Content-Type %q, ждали %q", ct, wantType)
	}
	inst, err := jsonschema.UnmarshalJSON(bytes.NewReader(r.body))
	if err != nil {
		a.t.Fatalf("ответ не JSON: %v\n%s", err, r.body)
	}
	if err := a.schemas[schema].Validate(inst); err != nil {
		a.t.Fatalf("ответ не по схеме %s: %v\n%s", schema, err, r.body)
	}
}

func token(company, role string) string { return "Bearer demo:" + company + ":" + role }

func decodeFeed(t *testing.T, r response) insights.FeedPage {
	t.Helper()
	var page insights.FeedPage
	if err := json.Unmarshal(r.body, &page); err != nil {
		t.Fatal(err)
	}
	return page
}

func TestFixturesMatchInsightSchema(t *testing.T) {
	a := newAPI(t)
	paths, _ := filepath.Glob(filepath.Join(contractsDir, "fixtures", "insights", "*.json"))
	if len(paths) == 0 {
		t.Fatal("нет фикстур")
	}
	for _, p := range paths {
		data, err := os.ReadFile(p)
		if err != nil {
			t.Fatal(err)
		}
		inst, err := jsonschema.UnmarshalJSON(bytes.NewReader(data))
		if err != nil {
			t.Fatalf("%s: %v", filepath.Base(p), err)
		}
		if err := a.schemas["Insight"].Validate(inst); err != nil {
			t.Errorf("%s: %v", filepath.Base(p), err)
		}
	}

	// Контроль: схема действительно ловит нарушения, а не пропускает всё подряд.
	data, _ := os.ReadFile(paths[0])
	for name, mutate := range map[string]func(m map[string]any){
		"нет trace_id":        func(m map[string]any) { delete(m, "trace_id") },
		"лишнее поле":         func(m map[string]any) { m["color"] = "red" },
		"факт без источников": func(m map[string]any) { first(m, "event", "facts")["source_ids"] = []any{} },
		"позиция банка без материала банка": func(m map[string]any) {
			c := first(m, "why_it_matters")
			c["kind"], c["source_ids"] = "alfa_view", []any{"news:x"}
		},
		"кривой source_id": func(m map[string]any) { first(m, "why_it_matters")["source_ids"] = []any{"web:1"} },
	} {
		var m map[string]any
		_ = json.Unmarshal(data, &m)
		mutate(m)
		raw, _ := json.Marshal(m)
		inst, _ := jsonschema.UnmarshalJSON(bytes.NewReader(raw))
		if err := a.schemas["Insight"].Validate(inst); err == nil {
			t.Errorf("%s: схема пропустила сломанную карточку", name)
		}
	}
}

// first — первый элемент массива по пути ключей (event → facts → [0]).
func first(m map[string]any, path ...string) map[string]any {
	var cur any = m
	for _, k := range path {
		cur = cur.(map[string]any)[k]
	}
	return cur.([]any)[0].(map[string]any)
}

func TestFeedAndInsightsFollowContract(t *testing.T) {
	a := newAPI(t)
	for _, company := range a.mocks.Companies() {
		for _, role := range auth.Roles {
			t.Run(company+"/"+role, func(t *testing.T) {
				a.t = t
				r := a.get("/feed", "Authorization", token(company, role))
				a.expect(r, http.StatusOK, "FeedPage")
				page := decodeFeed(t, r)
				if page.CompanyID != company || page.Role != role || len(page.Items) == 0 || page.Total != len(page.Items) {
					t.Fatalf("лента: company=%s role=%s items=%d total=%d", page.CompanyID, page.Role, len(page.Items), page.Total)
				}
				if !slices.IsSortedFunc(page.Items, func(x, y insights.Summary) int {
					return cmp.Compare(y.Impact.Score, x.Impact.Score)
				}) {
					t.Errorf("лента не отсортирована по impact.score")
				}
				for _, item := range page.Items {
					if item.CompanyID != company || item.Role != role {
						t.Errorf("%s: чужая компания или роль в ленте", item.ID)
					}
					ir := a.get("/insights/"+item.ID, "Authorization", token(company, role))
					a.expect(ir, http.StatusOK, "Insight")
					var full struct {
						Role   string          `json:"role"`
						Impact insights.Impact `json:"impact"`
					}
					_ = json.Unmarshal(ir.body, &full)
					if full.Role != role || full.Impact != item.Impact {
						t.Errorf("%s: карточка (%s, %+v) расходится с лентой (%s, %+v)", item.ID, full.Role, full.Impact, role, item.Impact)
					}
					a.expect(a.get("/insights/"+item.ID+"/sources", "Authorization", token(company, role)), http.StatusOK, "SourceList")
				}
			})
		}
	}
}

func TestFeedFiltersAndPagination(t *testing.T) {
	a := newAPI(t)
	company := a.mocks.Companies()[0]
	auth := token(company, "cfo")

	all := decodeFeed(t, a.get("/feed", "Authorization", auth))
	var collected []string
	cursor := ""
	for range 10 {
		r := a.get("/feed?limit=2&cursor="+url.QueryEscape(cursor), "Authorization", auth)
		a.expect(r, http.StatusOK, "FeedPage")
		page := decodeFeed(t, r)
		if len(page.Items) > 2 || page.Total != all.Total {
			t.Fatalf("страница: items=%d total=%d", len(page.Items), page.Total)
		}
		for _, it := range page.Items {
			collected = append(collected, it.ID)
		}
		if page.NextCursor == nil {
			break
		}
		cursor = *page.NextCursor
	}
	var want []string
	for _, it := range all.Items {
		want = append(want, it.ID)
	}
	if !slices.Equal(collected, want) {
		t.Errorf("пагинация потеряла или повторила карточки: %v vs %v", collected, want)
	}

	for _, filter := range []string{"risk", "opportunity"} {
		r := a.get("/feed?impact="+filter, "Authorization", auth)
		a.expect(r, http.StatusOK, "FeedPage")
		for _, it := range decodeFeed(t, r).Items {
			if it.Impact.Direction != filter && it.Impact.Direction != "mixed" {
				t.Errorf("фильтр %s пропустил %s (%s)", filter, it.ID, it.Impact.Direction)
			}
		}
	}

	r := a.get("/feed?bank_view=true", "Authorization", auth)
	a.expect(r, http.StatusOK, "FeedPage")
	bank := decodeFeed(t, r)
	wantBank := []string{"ins_u9000001_key_rate", "ins_u9000001_labour"}
	if bank.Total != len(wantBank) || !slices.Equal(ids(bank.Items), wantBank) || bank.NextCursor != nil {
		t.Errorf("фильтр позиции банка: %+v", bank)
	}
	a.expect(a.get("/feed?bank_view=invalid", "Authorization", auth), http.StatusBadRequest, "Problem")

	top := decodeFeed(t, a.get("/feed?limit=3", "Authorization", auth))
	if len(top.Items) != min(3, all.Total) {
		t.Errorf("виджет: %d карточек", len(top.Items))
	}
}

func TestRoleChangesFeed(t *testing.T) {
	a := newAPI(t)
	ids := func(page insights.FeedPage) []string {
		var out []string
		for _, it := range page.Items {
			out = append(out, it.ID)
		}
		return out
	}
	company := a.mocks.Companies()[0]
	owner := decodeFeed(t, a.get("/feed?role=owner", "Authorization", token(company, "cfo")))
	treasurer := decodeFeed(t, a.get("/feed?role=treasurer", "Authorization", token(company, "cfo")))
	if owner.Role != "owner" || treasurer.Role != "treasurer" {
		t.Fatalf("?role= не применился: %s, %s", owner.Role, treasurer.Role)
	}
	if slices.Equal(ids(owner), ids(treasurer)) {
		t.Errorf("лента собственника и казначея совпадает: %v — смена роли должна перестраивать ленту", ids(owner))
	}
}

func TestDefaultViewerWithoutToken(t *testing.T) {
	a := newAPI(t)
	r := a.get("/feed")
	a.expect(r, http.StatusOK, "FeedPage")
	if page := decodeFeed(t, r); page.CompanyID != a.mocks.DefaultViewer().CompanyID || page.Role != "cfo" {
		t.Errorf("без токена: %s / %s", page.CompanyID, page.Role)
	}
}

func TestErrorsAreProblems(t *testing.T) {
	a := newAPI(t)
	companies := a.mocks.Companies()
	own := decodeFeed(t, a.get("/feed", "Authorization", token(companies[0], "cfo"))).Items[0].ID

	cases := []struct {
		name    string
		path    string
		headers []string
		code    int
	}{
		{"чужая карточка", "/insights/" + own, []string{"Authorization", token(companies[1], "cfo")}, http.StatusNotFound},
		{"нет карточки", "/insights/ins_nope", nil, http.StatusNotFound},
		{"кривой id", "/insights/42", nil, http.StatusBadRequest},
		{"кривая роль", "/feed?role=boss", nil, http.StatusBadRequest},
		{"кривой фильтр", "/feed?impact=good", nil, http.StatusBadRequest},
		{"кривой limit", "/feed?limit=500", nil, http.StatusBadRequest},
		{"кривой курсор", "/feed?cursor=%21%21", nil, http.StatusBadRequest},
		{"не тот токен", "/feed", []string{"Authorization", "Bearer eyJhbGciOi"}, http.StatusUnauthorized},
		{"нет компании", "/feed", []string{"Authorization", token("U_1", "cfo")}, http.StatusUnauthorized},
		{"нет роли", "/feed", []string{"Authorization", token(companies[0], "intern")}, http.StatusUnauthorized},
		{"сценарий error", "/feed", []string{"X-Mock-Scenario", "error"}, http.StatusInternalServerError},
		{"кривой сценарий", "/feed?mock_scenario=boom", nil, http.StatusBadRequest},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			a.t = t
			a.expect(a.get(c.path, c.headers...), c.code, "Problem")
		})
	}
}

func TestEmptyScenario(t *testing.T) {
	a := newAPI(t)
	r := a.get("/feed?mock_scenario=empty")
	a.expect(r, http.StatusOK, "FeedPage")
	if page := decodeFeed(t, r); len(page.Items) != 0 || page.Total != 0 || page.NextCursor != nil {
		t.Errorf("empty: %+v", page)
	}
}

func TestCORSPreflight(t *testing.T) {
	a := newAPI(t)
	req := httptest.NewRequest(http.MethodOptions, "/feed", nil)
	req.Header.Set("Origin", "http://localhost:5173")
	req.Header.Set("Access-Control-Request-Method", "GET")
	req.Header.Set("Access-Control-Request-Headers", "authorization")
	rec := httptest.NewRecorder()
	a.handler.ServeHTTP(rec, req)
	if rec.Code != http.StatusNoContent || rec.Header().Get("Access-Control-Allow-Origin") != "http://localhost:5173" ||
		!strings.Contains(rec.Header().Get("Access-Control-Allow-Headers"), "Authorization") {
		t.Errorf("preflight: %d %v", rec.Code, rec.Header())
	}

	r := a.get("/feed", "Origin", "http://evil.example")
	if r.header.Get("Access-Control-Allow-Origin") != "" {
		t.Errorf("чужой origin получил CORS-заголовок")
	}
}
