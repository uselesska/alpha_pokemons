package httpapi

import (
	"context"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/analyses"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
)

func TestAdminAnalysisAccessAndInput(t *testing.T) {
	admin := auth.Viewer{UserID: "admin", AccessRole: auth.Admin}
	for _, tc := range []struct {
		name               string
		viewer             fixedAuth
		body, method, path string
		status             int
	}{
		{"unauthenticated", fixedAuth{err: auth.ErrUnauthorized}, `{}`, "POST", "/admin/analyses", 401},
		{"company user", fixedAuth{viewer: auth.Viewer{UserID: "u", CompanyID: "U_1", Role: "owner", AccessRole: auth.CompanyUser}}, `{}`, "POST", "/admin/analyses", 403},
		{"read company user", fixedAuth{viewer: auth.Viewer{AccessRole: auth.CompanyUser}}, "", "GET", "/admin/analyses/an_test", 403},
		{"demo admin rejected", fixedAuth{viewer: auth.Viewer{AccessRole: auth.Admin, Demo: true}}, `{}`, "POST", "/admin/analyses", 403},
		{"empty", fixedAuth{viewer: admin}, `{}`, "POST", "/admin/analyses", 400},
		{"unknown fields", fixedAuth{viewer: admin}, `{"requested_by":"other"}`, "POST", "/admin/analyses", 400},
		{"two objects", fixedAuth{viewer: admin}, `{} {}`, "POST", "/admin/analyses", 400},
		{"bad role", fixedAuth{viewer: admin}, `{"company_id":"U_1","role":"admin","link":"https://example.com/x"}`, "POST", "/admin/analyses", 400},
		{"private URL", fixedAuth{viewer: admin}, `{"company_id":"U_1","role":"cfo","link":"http://127.0.0.1/x"}`, "POST", "/admin/analyses", 400},
		{"two inputs", fixedAuth{viewer: admin}, `{"company_id":"U_1","role":"cfo","link":"https://example.com/x","text":"news","title":"t"}`, "POST", "/admin/analyses", 400},
		{"title required", fixedAuth{viewer: admin}, `{"company_id":"U_1","role":"cfo","text":"news"}`, "POST", "/admin/analyses", 400},
		{"missing company", fixedAuth{viewer: admin}, `{"company_id":"U_1","role":"cfo","text":"news","title":"title"}`, "POST", "/admin/analyses", 404},
		{"large body", fixedAuth{viewer: admin}, strings.Repeat(" ", (256<<10)+1), "POST", "/admin/analyses", 413},
		{"invalid id", fixedAuth{viewer: admin}, "", "GET", "/admin/analyses/wrong", 400},
	} {
		t.Run(tc.name, func(t *testing.T) {
			svc := &analyses.Service{Companies: profileStoreFunc(func(context.Context, string) (companies.Profile, error) {
				return companies.Profile{}, companies.ErrNotFound
			}), Timeout: time.Minute}
			h := NewRouter(Deps{Auth: tc.viewer, Analyses: svc})
			rec := httptest.NewRecorder()
			h.ServeHTTP(rec, httptest.NewRequest(tc.method, tc.path, strings.NewReader(tc.body)))
			if rec.Code != tc.status {
				t.Fatalf("status=%d body=%s", rec.Code, rec.Body)
			}
		})
	}
}
