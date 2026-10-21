package httpapi

import (
	"context"
	"encoding/json"
	"fmt"
	"math"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/storage"
)

func TestCompanyProfilePostgres(t *testing.T) {
	url := os.Getenv("TEST_DATABASE_URL")
	if url == "" {
		t.Skip("TEST_DATABASE_URL не задан")
	}
	ctx := context.Background()
	admin, err := pgxpool.New(ctx, url)
	if err != nil {
		t.Fatal(err)
	}
	defer admin.Close()
	schema := fmt.Sprintf("profile_test_%d", time.Now().UnixNano())
	if _, err := admin.Exec(ctx, "CREATE SCHEMA "+schema); err != nil {
		t.Fatal(err)
	}
	defer func() {
		if _, err := admin.Exec(ctx, "DROP SCHEMA "+schema+" CASCADE"); err != nil {
			t.Error(err)
		}
	}()
	cfg, err := pgxpool.ParseConfig(url)
	if err != nil {
		t.Fatal(err)
	}
	cfg.ConnConfig.RuntimeParams["search_path"] = schema
	db, err := pgxpool.NewWithConfig(ctx, cfg)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	migration, err := os.ReadFile(filepath.Join("..", "..", "migrations", "0002_company_data.up.sql"))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(ctx, string(migration)); err != nil {
		t.Fatal(err)
	}
	_, err = db.Exec(ctx, `
        INSERT INTO companies (synthetic_u, mainokved_code, mainokved_name, okved_class, revenue_company,
            group_id, cl_product_loa_mark, cl_product_dep_mark, fts_flag, fts_countries)
        VALUES ('U_1', '24.10', 'Металлургия', '24', 9007199254740993.01, 'G_1', false, true, true, '{КИТАЙ}'),
               ('U_2', '41.20', 'Строительство', '41', NULL, 'G_1', NULL, NULL, NULL, '{}'),
               ('U_3', '41.10', 'Строительство', '41', NULL, 'G_1', NULL, NULL, NULL, '{}'),
               ('U_4', '10.41', 'Промышленность', '10', NULL, NULL, NULL, NULL, NULL, '{}'),
               ('U_5', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, '{}'),
               ('U_6', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, '{}'),
               ('U_7', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, '{}');
        INSERT INTO payments (payer, beneficiary, pay_amt) VALUES
            ('U_1', 'U_2', 75.01), ('U_1', 'U_3', 24.99), ('U_1', 'U_99', 100),
            ('U_4', 'U_1', 80), ('U_98', 'U_1', 20), ('U_5', 'U_97', 0), ('U_5', 'U_2', 0);
        INSERT INTO companies (synthetic_u, okved_class)
            SELECT 'U_' || (100 + i), (10 + i)::text FROM generate_series(1, 7) i;
        INSERT INTO payments (payer, beneficiary, pay_amt)
            SELECT 'U_7', 'U_' || (100 + i), 10 FROM generate_series(1, 7) i;
        INSERT INTO data_load_runs (dataset, status, loader_version, files, finished_at)
            VALUES ('synthetic', 'success', 1, '{}', '2026-10-21T00:00:00Z'),
                   ('synthetic', 'failed', 1, '{}', '2026-10-21T01:00:00Z');`)
	if err != nil {
		t.Fatal(err)
	}
	a := &api{t: t, schemas: compileSchemas(t)}
	get := func(id string) companies.Profile {
		h := NewRouter(Deps{Auth: fixedAuth{viewer: auth.Viewer{UserID: "test", CompanyID: id, Role: "cfo", AccessRole: auth.CompanyUser}}, Companies: storage.Companies{DB: db}})
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, httptest.NewRequest("GET", "/company/profile?company_id=U_2", nil))
		r := response{code: rec.Code, header: rec.Header(), body: rec.Body.Bytes()}
		if id == "U_999" {
			a.expect(r, 404, "Problem")
			return companies.Profile{}
		}
		a.expect(r, 200, "CompanyProfile")
		var p companies.Profile
		if err := json.Unmarshal(r.body, &p); err != nil {
			t.Fatal(err)
		}
		if p.CompanyID != id || p.DataSource != "dataset" {
			t.Fatal("wrong company/source")
		}
		return p
	}
	p := get("U_1")
	if p.Scale.AnnualRevenueRUB == nil || *p.Scale.AnnualRevenueRUB != "9007199254740993.01" {
		t.Fatal("money precision lost")
	}
	if p.BankProducts.Loans == nil || *p.BankProducts.Loans || p.BankProducts.Leasing != nil || p.BankProducts.Deposits == nil || !*p.BankProducts.Deposits {
		t.Fatal("null and false confused")
	}
	if p.Group.KnownCompaniesCount == nil || *p.Group.KnownCompaniesCount != 3 {
		t.Fatal("wrong group size")
	}
	if p.DataUpdatedAt == nil || p.DataUpdatedAt.Format(time.RFC3339) != "2026-10-21T00:00:00Z" {
		t.Fatal("failed load changed timestamp")
	}
	out := p.Counterparties.Outgoing
	if out.CounterpartiesCount != 3 || out.KnownIndustryCount != 2 || out.TotalAmountRUB != "200.00" || out.KnownIndustryPaymentShare == nil || *out.KnownIndustryPaymentShare != 0.5 {
		t.Fatalf("outgoing: %+v", out)
	}
	if len(out.TopIndustries) != 1 || out.TopIndustries[0].OKVEDClass != "41" || out.TopIndustries[0].AmountRUB != "100.00" || out.TopIndustries[0].PaymentShare != 0.5 {
		t.Fatalf("industries: %+v", out.TopIndustries)
	}
	in := p.Counterparties.Incoming
	if in.CounterpartiesCount != 2 || in.KnownIndustryCount != 1 || in.TotalAmountRUB != "100.00" || in.KnownIndustryPaymentShare == nil || *in.KnownIndustryPaymentShare != 0.8 {
		t.Fatalf("incoming: %+v", in)
	}
	if !slices.Contains(p.DataGaps, "counterparties.outgoing.industries") || !slices.Contains(p.DataGaps, "bank_products.leasing") || slices.Contains(p.DataGaps, "bank_products.loans") {
		t.Fatalf("gaps: %v", p.DataGaps)
	}
	for _, id := range []string{"U_5", "U_6"} {
		p := get(id)
		if p.Counterparties.Outgoing.KnownIndustryPaymentShare != nil || len(p.Counterparties.Outgoing.TopIndustries) != 0 {
			t.Fatalf("zero sum: %+v", p.Counterparties.Outgoing)
		}
		if p.Group.ID != nil || p.Group.KnownCompaniesCount != nil || p.ForeignTrade.Countries == nil {
			t.Fatal("missing values incorrectly serialized")
		}
	}
	p = get("U_7")
	out = p.Counterparties.Outgoing
	if len(out.TopIndustries) != 5 || out.KnownIndustryCount != 7 || out.KnownIndustryPaymentShare == nil || *out.KnownIndustryPaymentShare != 1 {
		t.Fatalf("top-5: %+v", out)
	}
	for i, sector := range out.TopIndustries {
		if sector.OKVEDClass != fmt.Sprint(11+i) || math.Abs(sector.PaymentShare-1.0/7) > 1e-12 {
			t.Fatalf("unstable ordering/denominator: %+v", out.TopIndustries)
		}
	}
	get("U_999")
}
