package synth

import (
	"bytes"
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/seed"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/storage"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/testdb"
)

var (
	dataDir     = filepath.Join("..", "..", "..", "..", "data")
	fixturesDir = filepath.Join("..", "..", "..", "..", "contracts", "fixtures", "companies")
)

// Закоммиченный data/synthetic — ровно то, что даёт генератор: поправили генератор — перегенерируйте.
func TestCommittedDatasetIsUpToDate(t *testing.T) {
	files, _, err := Build()
	if err != nil {
		t.Fatal(err)
	}
	again, _, err := Build()
	if err != nil {
		t.Fatal(err)
	}
	for name, want := range files {
		if !bytes.Equal(want, again[name]) {
			t.Fatalf("%s: генератор недетерминирован", name)
		}
		got, err := os.ReadFile(filepath.Join(dataDir, "synthetic", name))
		if err != nil {
			t.Fatalf("%v — запустите go run ./cmd/synth из services/go-api", err)
		}
		if !bytes.Equal(got, want) {
			t.Fatalf("data/synthetic/%s отстаёт от генератора — запустите go run ./cmd/synth из services/go-api", name)
		}
	}
}

// Синтетика загружается без отбраковки: кривые значения — для тестов загрузчика, а не для демо.
func TestSyntheticPassesSeedCheck(t *testing.T) {
	ds, err := seed.Find(dataDir, "synthetic")
	if err != nil {
		t.Fatal(err)
	}
	res, err := seed.Check(ds)
	if err != nil {
		t.Fatal(err)
	}
	for _, f := range res.Files {
		if f.RowsRead == 0 || f.RowsLoaded != f.RowsRead {
			t.Errorf("%s: прочитано %d, загружено %d, отбраковано %v, исключено %v", f.File, f.RowsRead, f.RowsLoaded, f.Rejected, f.Excluded)
		}
		if f.Encoding != "utf-8" || f.Delimiter != ";" || len(f.ExtraColumns)+len(f.MissingColumns) > 0 {
			t.Errorf("%s: формат не как у организаторов: %+v", f.File, f)
		}
	}
	data, err := os.ReadFile(filepath.Join(dataDir, "synthetic", LinksFile))
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(data), `"Мск ""`) {
		t.Error("нет экранированных кавычек, как в данных организаторов (Мск \"Юг\")")
	}
}

// Профили демо-компаний из синтетики в Postgres совпадают с contracts/fixtures/companies: при API_MOCKS=false
// пользователь видит тот же профиль, на который опираются карточки.
func TestDemoProfilesMatchFixtures(t *testing.T) {
	db := testdb.New(t, "0002_company_data.up.sql")
	ctx := context.Background()
	ds, err := seed.Find(dataDir, "synthetic")
	if err != nil {
		t.Fatal(err)
	}
	conn, err := db.Acquire(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := seed.Load(ctx, conn.Conn(), ds, seed.Options{}); err != nil {
		t.Fatal(err)
	}
	conn.Release()

	store := storage.Companies{DB: db}
	for _, id := range []string{"U_9000001", "U_9000002", "U_9000003"} {
		got, err := store.Profile(ctx, id)
		if err != nil {
			t.Fatalf("%s: %v", id, err)
		}
		raw, err := os.ReadFile(filepath.Join(fixturesDir, id+".json"))
		if err != nil {
			t.Fatal(err)
		}
		var want companies.Profile
		if err := json.Unmarshal(raw, &want); err != nil {
			t.Fatal(err)
		}
		if got.DataSource != "dataset" || got.DataUpdatedAt == nil {
			t.Fatalf("%s: источник %s", id, got.DataSource)
		}
		got.DataSource, got.DataUpdatedAt = want.DataSource, want.DataUpdatedAt
		if !reflect.DeepEqual(got, want) {
			g, _ := json.MarshalIndent(got, "", " ")
			t.Fatalf("%s: профиль из синтетики разошёлся с фикстурой:\n%s", id, g)
		}
	}
	page, err := store.Search(ctx, companies.SearchQuery{LargeOnly: true, Limit: 100})
	if err != nil || page.Total != 43 {
		t.Fatalf("крупных компаний %d: %v", page.Total, err)
	}
}
