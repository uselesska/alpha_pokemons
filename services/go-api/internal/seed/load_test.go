package seed

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"
)

// TestLoadPostgres — сквозная загрузка в живой Postgres. Запуск:
//
//	TEST_DATABASE_URL=postgres://radar:change-me@localhost:5432/radar?sslmode=disable go test ./internal/seed/
//
// Тест работает в отдельной временной схеме и не трогает таблицы в public.
func TestLoadPostgres(t *testing.T) {
	url := os.Getenv("TEST_DATABASE_URL")
	if url == "" {
		t.Skip("TEST_DATABASE_URL не задан")
	}
	ctx := context.Background()
	schema := fmt.Sprintf("seed_test_%d", time.Now().UnixNano())

	admin, err := pgx.Connect(ctx, url)
	if err != nil {
		t.Fatal(err)
	}
	defer admin.Close(ctx)
	if _, err := admin.Exec(ctx, "CREATE SCHEMA "+schema); err != nil {
		t.Fatal(err)
	}
	defer func() {
		if _, err := admin.Exec(ctx, "DROP SCHEMA "+schema+" CASCADE"); err != nil {
			t.Error(err)
		}
	}()

	cfg, err := pgx.ParseConfig(url)
	if err != nil {
		t.Fatal(err)
	}
	cfg.RuntimeParams["search_path"] = schema
	conn, err := pgx.ConnectConfig(ctx, cfg)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close(ctx)
	migration, err := os.ReadFile(filepath.Join("..", "..", "migrations", "0002_company_data.up.sql"))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := conn.Exec(ctx, string(migration)); err != nil {
		t.Fatal(err)
	}

	dir := t.TempDir()
	ds := Dataset{Name: "synthetic", Dir: dir}
	writeFile(t, dir, CompaniesFile, companiesHeader,
		company("U_1"), company("U_2", "FTS_COUNTRY_NAME", "", "FTS_FLAG", "0.0", "REVENUE_COMPANY", "nan"),
		company("U_3", "CITY", "г. Омск"), company("U_3", "CITY", "г. Томск"))
	writeFile(t, dir, LinksFile, "SYNTHETIC_F;CITY_NAME;RC_NAME;SYNTHETIC_U",
		"F_1;Москва;МОСКОВСКИЙ;U_1", "F_1;Москва;МОСКОВСКИЙ;U_99", "F_2;;ИНН не определён;U_1")
	writeFile(t, dir, PaymentsFile, "BENEFICIARY;PAYER;PAY_AMT;PAY_CNT",
		"U_1;U_2;1000.0;2", "U_1;U_2;500.0;1", "U_1;U_1;100.0;1", "U_2;U_77;10.0;", "U_2;U_77;abc;1")

	res, err := Load(ctx, conn, ds, Options{})
	if err != nil {
		t.Fatal(err)
	}
	if res.Skipped || res.RunID == 0 {
		t.Fatalf("первая загрузка: %+v", res)
	}
	for _, f := range res.Files {
		accounted(t, f)
	}

	var companies, links, payments, rejects int
	if err := conn.QueryRow(ctx, `SELECT (SELECT count(*) FROM companies), (SELECT count(*) FROM company_person_links),
		(SELECT count(*) FROM payments), (SELECT count(*) FROM data_load_rejects)`).Scan(&companies, &links, &payments, &rejects); err != nil {
		t.Fatal(err)
	}
	if companies != 2 || links != 3 || payments != 2 || rejects != 3 {
		t.Errorf("companies=%d links=%d payments=%d rejects=%d; want 2, 3, 2, 3", companies, links, payments, rejects)
	}

	var amount float64
	var count, sourceRows int
	if err := conn.QueryRow(ctx, `SELECT pay_amt, pay_cnt, source_rows FROM payments WHERE payer = 'U_2' AND beneficiary = 'U_1'`).
		Scan(&amount, &count, &sourceRows); err != nil {
		t.Fatal(err)
	}
	if amount != 1500 || count != 3 || sourceRows != 2 {
		t.Errorf("повтор пары не просуммирован: amt=%v cnt=%d rows=%d", amount, count, sourceRows)
	}
	var revenue *float64
	var countries []string
	if err := conn.QueryRow(ctx, `SELECT revenue_company, fts_countries FROM companies WHERE synthetic_u = 'U_2'`).
		Scan(&revenue, &countries); err != nil {
		t.Fatal(err)
	}
	if revenue != nil || countries == nil || len(countries) != 0 {
		t.Errorf("U_2: revenue=%v countries=%#v; want NULL и пустой массив", revenue, countries)
	}

	again, err := Load(ctx, conn, ds, Options{})
	if err != nil || !again.Skipped || again.RunID != res.RunID {
		t.Fatalf("повторный запуск с теми же файлами должен пропускаться: %+v, %v", again, err)
	}
	forced, err := Load(ctx, conn, ds, Options{Force: true})
	if err != nil || forced.Skipped || forced.RunID == res.RunID {
		t.Fatalf("-force должен перезагружать: %+v, %v", forced, err)
	}
	if err := conn.QueryRow(ctx, "SELECT count(*) FROM companies").Scan(&companies); err != nil || companies != 2 {
		t.Errorf("после перезагрузки companies=%d, %v; want 2 (TRUNCATE + COPY, без дублей)", companies, err)
	}

	// Сломанный файл: транзакция откатывается, прежние данные и журнал на месте.
	writeFile(t, dir, PaymentsFile, "NOT;A;PAYMENTS;FILE")
	if _, err := Load(ctx, conn, ds, Options{}); err == nil {
		t.Fatal("файл без обязательных колонок должен ронять загрузку")
	}
	var status string
	if err := conn.QueryRow(ctx, "SELECT status FROM data_load_runs ORDER BY id DESC LIMIT 1").Scan(&status); err != nil || status != "failed" {
		t.Errorf("последний запуск: %q, %v; want failed", status, err)
	}
	if err := conn.QueryRow(ctx, "SELECT count(*) FROM payments").Scan(&payments); err != nil || payments != 2 {
		t.Errorf("после неудачной загрузки payments=%d, %v; want 2 — откат", payments, err)
	}
}
