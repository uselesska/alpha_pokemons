package httpapi

import (
	"encoding/json"
	"net/http"
	"net/url"
	"path/filepath"
	"slices"
	"testing"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mockdata"
)

func adminAPI(t *testing.T, dir companies.Directory, store companies.Store) *api {
	t.Helper()
	h := NewRouter(Deps{Directory: dir, Companies: store,
		Auth: fixedAuth{viewer: auth.Viewer{UserID: "usr_admin", AccessRole: auth.Admin}}})
	return &api{t: t, handler: h, schemas: compileSchemas(t)}
}

func decodeCompanies(t *testing.T, r response) companies.SearchPage {
	t.Helper()
	var page companies.SearchPage
	if err := json.Unmarshal(r.body, &page); err != nil {
		t.Fatal(err)
	}
	return page
}

func companyIDs(p companies.SearchPage) []string {
	var out []string
	for _, c := range p.Items {
		out = append(out, c.CompanyID)
	}
	return out
}

// Моки: демо-компании из фикстур, те же правила поиска и тот же контракт, что в Postgres.
func TestAdminCompaniesFixtures(t *testing.T) {
	mocks, err := mockdata.Load(filepath.Join(contractsDir, "fixtures"))
	if err != nil {
		t.Fatal(err)
	}
	a := adminAPI(t, mocks, mocks)
	search := func(query string) companies.SearchPage {
		t.Helper()
		r := a.get("/admin/companies?" + query)
		a.expect(r, http.StatusOK, "AdminCompanyPage")
		return decodeCompanies(t, r)
	}
	all := search("")
	// По убыванию выручки: ритейл 30 млрд, металлургия 25 млрд, агроэкспортёр 20 млрд.
	if all.Total != 3 || !slices.Equal(companyIDs(all), []string{"U_9000003", "U_9000001", "U_9000002"}) ||
		all.Items[0].DataSource != "demo_fixture" || all.Items[0].LargeBusiness == nil || !*all.Items[0].LargeBusiness {
		t.Fatalf("все: %+v", all)
	}
	for query, want := range map[string][]string{
		"query=u_9000002": {"U_9000002"},
		"query=U_900":     {"U_9000003", "U_9000001", "U_9000002"},
		"large=true&query=" + url.QueryEscape("торговля"): {"U_9000003"},
		"query=24":                          {"U_9000001"},
		"query=10.4":                        {"U_9000002"},
		"query=" + url.QueryEscape("чугун"): {"U_9000001"},
		"query=" + url.QueryEscape("КРАСНОДАР"):                 {"U_9000002"},
		"query=" + url.QueryEscape("  свердловская   область "): {"U_9000001"},
		"query=nothing": nil,
	} {
		if got := companyIDs(search(query)); !slices.Equal(got, want) {
			t.Errorf("%s: %v, ждали %v", query, got, want)
		}
	}
	// Постранично — те же компании в том же порядке.
	var paged []string
	cursor := ""
	for range 5 {
		p := search("limit=1" + cursor)
		paged = append(paged, companyIDs(p)...)
		if p.NextCursor == nil {
			break
		}
		cursor = "&cursor=" + *p.NextCursor
	}
	if !slices.Equal(paged, companyIDs(all)) {
		t.Fatalf("постранично %v", paged)
	}

	r := a.get("/admin/companies/U_9000002/profile")
	a.expect(r, http.StatusOK, "CompanyProfile")
	for path, code := range map[string]int{
		"/admin/companies/U_1/profile":                                         http.StatusNotFound,
		"/admin/companies/9000002/profile":                                     http.StatusBadRequest,
		"/admin/companies?limit=0":                                             http.StatusBadRequest,
		"/admin/companies?limit=101":                                           http.StatusBadRequest,
		"/admin/companies?large=maybe":                                         http.StatusBadRequest,
		"/admin/companies?cursor=garbage!!":                                    http.StatusBadRequest,
		"/admin/companies?query=" + url.QueryEscape(string(make([]rune, 101))): http.StatusBadRequest,
	} {
		a.expect(a.get(path), code, "Problem")
	}
}
