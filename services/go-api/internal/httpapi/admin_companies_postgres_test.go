package httpapi

import (
	"context"
	"net/http"
	"net/url"
	"slices"
	"testing"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/storage"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/testdb"
)

func TestAdminCompaniesPostgres(t *testing.T) {
	db := testdb.New(t, "0002_company_data.up.sql")
	if _, err := db.Exec(context.Background(), `
		INSERT INTO companies (synthetic_u, mainokved_code, mainokved_name, okved_class, region, city, revenue_company, group_id) VALUES
			('U_1', '24.10', 'Производство чугуна, стали и ферросплавов', '24', 'Свердловская область', 'Екатеринбург', 25000000000, 'G_1'),
			('U_2', '24.20', 'Производство стальных труб', '24', 'Челябинская область', 'Челябинск', 15000000000, 'G_1'),
			('U_3', '47.11', 'Торговля розничная 100% продуктами', '47', 'Москва', 'Москва', 15000000000.01, NULL),
			('U_4', '41.20', 'Строительство жилых и нежилых зданий', '41', 'Москва', 'Москва', 15000000000, NULL),
			('U_5', '01.11', 'Выращивание зерновых', '01', 'Краснодарский край', NULL, NULL, NULL),
			('U_10', NULL, NULL, NULL, NULL, NULL, 1000, NULL)`); err != nil {
		t.Fatal(err)
	}
	a := adminAPI(t, storage.Companies{DB: db}, storage.Companies{DB: db})
	search := func(query string) []string {
		t.Helper()
		r := a.get("/admin/companies?" + query)
		a.expect(r, http.StatusOK, "AdminCompanyPage")
		return companyIDs(decodeCompanies(t, r))
	}
	// По выручке, равная — по id, без выручки — в конце.
	if got := search(""); !slices.Equal(got, []string{"U_1", "U_3", "U_2", "U_4", "U_10", "U_5"}) {
		t.Fatalf("все: %v", got)
	}
	for query, want := range map[string][]string{
		"query=U_1":                        {"U_1", "U_10"}, // начало id, а не шаблон LIKE
		"query=24":                         {"U_1", "U_2"},
		"query=24.2":                       {"U_2"},
		"query=1.11":                       nil, // код ОКВЭД — с начала
		"query=" + url.QueryEscape("СТАЛ"): {"U_1", "U_2"},
		"query=" + url.QueryEscape("москва"): {"U_3", "U_4"},
		"query=" + url.QueryEscape("100%"):   {"U_3"}, // % — символ, а не шаблон
		"query=" + url.QueryEscape("_"):      nil,
		"large=true":                         {"U_1", "U_3"}, // строго больше 15 млрд
		"large=true&query=24":                {"U_1"},
	} {
		if got := search(query); !slices.Equal(got, want) {
			t.Errorf("%s: %v, ждали %v", query, got, want)
		}
	}
	// Курсор через равную выручку и через компании без выручки.
	var paged []string
	cursor := ""
	for range 10 {
		r := a.get("/admin/companies?limit=2" + cursor)
		a.expect(r, http.StatusOK, "AdminCompanyPage")
		p := decodeCompanies(t, r)
		if p.Total != 6 {
			t.Fatalf("total %d", p.Total)
		}
		paged = append(paged, companyIDs(p)...)
		if p.NextCursor == nil {
			break
		}
		cursor = "&cursor=" + *p.NextCursor
	}
	if !slices.Equal(paged, search("")) {
		t.Fatalf("постранично %v", paged)
	}
	page := decodeCompanies(t, a.get("/admin/companies?query=U_3"))
	c := page.Items[0]
	if *c.AnnualRevenueRUB != "15000000000.01" || c.LargeBusiness == nil || !*c.LargeBusiness || c.DataSource != "dataset" || c.GroupID != nil {
		t.Fatalf("строка: %+v", c)
	}
	if c := decodeCompanies(t, a.get("/admin/companies?query=U_5")).Items[0]; c.LargeBusiness != nil || c.Location.City != nil {
		t.Fatalf("неизвестная выручка: %+v", c)
	}
	a.expect(a.get("/admin/companies?cursor=YzE6eyJyIjoiYWJjIn0"), http.StatusBadRequest, "Problem")
}
