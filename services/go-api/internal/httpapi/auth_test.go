package httpapi

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mockdata"
)

type fixedAuth struct {
	viewer auth.Viewer
	err    error
}

func (f fixedAuth) Authenticate(*http.Request) (auth.Viewer, error) { return f.viewer, f.err }

// login не должен обращаться к хранилищу при некорректном теле.
type unreachableAuthRepository struct{}

func (unreachableAuthRepository) FindUser(context.Context, string) (auth.User, error) {
	panic("unexpected repository call")
}
func (unreachableAuthRepository) CreateSession(context.Context, string, string, time.Time) error {
	panic("unexpected repository call")
}
func (unreachableAuthRepository) FindSession(context.Context, string, time.Time) (auth.Viewer, error) {
	panic("unexpected repository call")
}
func (unreachableAuthRepository) DeleteSession(context.Context, string) error {
	panic("unexpected repository call")
}

func TestLoginValidation(t *testing.T) {
	svc := auth.NewService(unreachableAuthRepository{}, time.Hour)
	h := NewRouter(Deps{Auth: svc, Sessions: svc})
	for _, body := range []string{"null", "[]", "{}", `{"login":"x","password":""}`, `{"login":"x","password":"p","access_role":"admin"}`, `{"login":"x","password":"p"} {}`, `{"login":"x","password":"` + strings.Repeat("a", 1025) + `"}`} {
		r := httptest.NewRecorder()
		h.ServeHTTP(r, httptest.NewRequest("POST", "/auth/login", strings.NewReader(body)))
		if r.Code != 400 {
			t.Fatalf("body %q: %d %s", body, r.Code, r.Body)
		}
	}
	for _, prefix := range []string{"", `{"login":"x","password":"p"}`} {
		r := httptest.NewRecorder()
		h.ServeHTTP(r, httptest.NewRequest("POST", "/auth/login", strings.NewReader(prefix+strings.Repeat(" ", 8193))))
		if r.Code != 413 {
			t.Fatalf("oversized body: %d %s", r.Code, r.Body)
		}
	}
}

func TestSessionAccessBoundaries(t *testing.T) {
	mocks, err := mockdata.Load(filepath.Join(contractsDir, "fixtures"))
	if err != nil {
		t.Fatal(err)
	}
	viewer := auth.Viewer{UserID: "usr_1", CompanyID: "U_9000001", Role: "cfo", AccessRole: auth.CompanyUser}
	cases := []struct {
		name, path string
		identity   fixedAuth
		status     int
	}{
		{"no session", "/feed", fixedAuth{err: auth.ErrUnauthorized}, 401},
		{"storage failure", "/me", fixedAuth{err: errors.New("db failure")}, 500},
		{"own feed", "/feed", fixedAuth{viewer: viewer}, 200},
		{"same role", "/feed?role=cfo", fixedAuth{viewer: viewer}, 200},
		{"role override", "/feed?role=owner", fixedAuth{viewer: viewer}, 403},
		{"card role override", "/insights/ins_u9000001_key_rate?role=owner", fixedAuth{viewer: viewer}, 403},
		{"other company card", "/insights/ins_u9000002_key_rate", fixedAuth{viewer: viewer}, 404},
		{"other company sources", "/insights/ins_u9000002_key_rate/sources", fixedAuth{viewer: viewer}, 404},
		{"admin feed", "/feed", fixedAuth{viewer: auth.Viewer{UserID: "admin", AccessRole: auth.Admin}}, 403},
		{"admin me", "/me", fixedAuth{viewer: auth.Viewer{UserID: "admin", AccessRole: auth.Admin}}, 200},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			h := NewRouter(Deps{Auth: tc.identity, Insights: mocks, Mock: true})
			r := httptest.NewRecorder()
			h.ServeHTTP(r, httptest.NewRequest("GET", tc.path, nil))
			if r.Code != tc.status {
				t.Fatalf("%d: %s", r.Code, r.Body)
			}
			if strings.Contains(r.Body.String(), "db failure") {
				t.Fatal("storage details leaked")
			}
		})
	}
}
