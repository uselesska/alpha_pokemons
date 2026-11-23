package main

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"testing"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/testdb"
)

func TestPostgresCommandDoesNotTouchCSVAndKeepsAllSources(t *testing.T) {
	db := testdb.New(t, "0003_auth.up.sql", "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0009_recommendations.up.sql", "0010_parser_metadata.up.sql", "0012_news_and_chat.up.sql")
	u, err := url.Parse(os.Getenv("TEST_DATABASE_URL"))
	if err != nil {
		t.Fatal(err)
	}
	query := u.Query()
	query.Set("search_path", db.Config().ConnConfig.RuntimeParams["search_path"])
	u.RawQuery = query.Encode()
	t.Setenv("DATABASE_URL", u.String())
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = io.WriteString(w, `<rss><channel><title>Empty</title></channel></rss>`)
	}))
	defer server.Close()
	dir := t.TempDir()
	config := filepath.Join(dir, "sources.yaml")
	report := filepath.Join(dir, "postgres.report.json")
	raw := fmt.Sprintf("sources:\n  - id: test\n    name: Test\n    publisher: Test\n    kind: media\n    url: %s\n  - id: other\n    name: Other\n    publisher: Other\n    kind: media\n    url: https://example.com/rss\n", server.URL)
	if err := os.WriteFile(config, []byte(raw), 0o600); err != nil {
		t.Fatal(err)
	}
	old := os.Args
	t.Cleanup(func() { os.Args = old })
	os.Args = []string{"parser", "-storage", "postgres", "-sources", config, "-source", "test", "-report-output", report}
	if err := run(); err != nil {
		t.Fatal(err)
	}
	var enabled int
	if err := db.QueryRow(t.Context(), `SELECT count(*) FROM ingest_sources WHERE enabled`).Scan(&enabled); err != nil || enabled != 2 {
		t.Fatal("source filter disabled other sources", enabled, err)
	}
	bytes, err := os.ReadFile(report)
	if err != nil {
		t.Fatal(err)
	}
	var result map[string]any
	if err := json.Unmarshal(bytes, &result); err != nil {
		t.Fatal(err)
	}
	if result["storage"] != "postgres" || result["saved"] != true || result["csv_saved"] != false {
		t.Fatal("misleading storage report", result)
	}
	files, err := os.ReadDir(dir)
	if err != nil || len(files) != 2 {
		t.Fatal("CSV or sidecar created in database mode", err)
	}
	os.Args = append(os.Args, "-output", filepath.Join(dir, "news.csv"))
	if err := run(); err == nil {
		t.Fatal("CSV-only flag silently ignored")
	}
}
