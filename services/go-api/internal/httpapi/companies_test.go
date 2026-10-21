package httpapi

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"github.com/santhosh-tekuri/jsonschema/v6"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
)

type profileStoreFunc func(context.Context, string) (companies.Profile, error)

func (f profileStoreFunc) Profile(ctx context.Context, id string) (companies.Profile, error) {
	return f(ctx, id)
}

func TestCompanyProfileFixtures(t *testing.T) {
	a := newAPI(t)
	for _, companyID := range a.mocks.Companies() {
		r := a.get("/company/profile?company_id=U_999", "Authorization", token(companyID, "cfo"))
		a.expect(r, 200, "CompanyProfile")
		if r.header.Get("Cache-Control") != "no-store" {
			t.Fatal("company profile is cacheable")
		}
		var p companies.Profile
		if err := json.Unmarshal(r.body, &p); err != nil {
			t.Fatal(err)
		}
		if p.CompanyID != companyID || p.DataSource != "demo_fixture" {
			t.Fatalf("wrong profile: %+v", p)
		}
		raw, err := os.ReadFile(filepath.Join(contractsDir, "fixtures", "companies", companyID+".json"))
		if err != nil {
			t.Fatal(err)
		}
		var fixture companies.Profile
		if err := json.Unmarshal(raw, &fixture); err != nil {
			t.Fatal(err)
		}
		if !reflect.DeepEqual(p, fixture) {
			t.Fatalf("fixture and API differ for %s", companyID)
		}
		var instance any
		if err := json.Unmarshal(raw, &instance); err != nil {
			t.Fatal(err)
		}
		if err := a.schemas["CompanyProfile"].Validate(instance); err != nil {
			t.Fatal(err)
		}
		// Проверяем строгость схемы: потеря точности денег и пропажа nullable-полей недопустимы.
		obj := instance.(map[string]any)
		obj["scale"].(map[string]any)["annual_revenue_rub"] = 25_000_000_000
		if err := a.schemas["CompanyProfile"].Validate(obj); err == nil {
			t.Fatal("numeric money accepted")
		}
	}
	a.expect(a.get("/company/profile", "X-Mock-Scenario", "empty"), 404, "Problem")
	a.expect(a.get("/company/profile", "X-Mock-Scenario", "error"), 500, "Problem")
}

func TestCompanyProfileAccess(t *testing.T) {
	viewer := auth.Viewer{UserID: "usr_1", CompanyID: "U_1", Role: "cfo", AccessRole: auth.CompanyUser}
	for _, tc := range []struct {
		name     string
		identity fixedAuth
		storeErr error
		status   int
		calls    int
	}{
		{"no session", fixedAuth{err: auth.ErrUnauthorized}, nil, 401, 0},
		{"admin", fixedAuth{viewer: auth.Viewer{UserID: "admin", AccessRole: auth.Admin}}, nil, 403, 0},
		{"missing profile", fixedAuth{viewer: viewer}, companies.ErrNotFound, 404, 1},
		{"database failure", fixedAuth{viewer: viewer}, errors.New("private sql error"), 500, 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			calls := 0
			store := profileStoreFunc(func(_ context.Context, id string) (companies.Profile, error) {
				calls++
				if id != "U_1" {
					t.Fatalf("query parameter changed company to %s", id)
				}
				return companies.Profile{}, tc.storeErr
			})
			h := NewRouter(Deps{Auth: tc.identity, Companies: store})
			r := httptest.NewRecorder()
			h.ServeHTTP(r, httptest.NewRequest(http.MethodGet, "/company/profile?company_id=U_2", nil))
			if r.Code != tc.status || calls != tc.calls {
				t.Fatalf("status=%d calls=%d body=%s", r.Code, calls, r.Body)
			}
			if strings.Contains(r.Body.String(), "private sql error") {
				t.Fatal("internal error leaked")
			}
			instance, err := jsonschema.UnmarshalJSON(strings.NewReader(r.Body.String()))
			if err != nil {
				t.Fatal(err)
			}
			if err := compileSchemas(t)["Problem"].Validate(instance); err != nil {
				t.Fatal(err)
			}
		})
	}
}
