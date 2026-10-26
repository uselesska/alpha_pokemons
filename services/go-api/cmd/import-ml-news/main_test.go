package main

import (
	"crypto/sha256"
	"encoding/hex"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/newsparser"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/testdb"
)

func TestImportFullTextPostgres(t *testing.T) {
	db := testdb.New(t, "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0009_recommendations.up.sql")
	u, err := url.Parse(os.Getenv("TEST_DATABASE_URL"))
	if err != nil {
		t.Fatal(err)
	}
	q := u.Query()
	q.Set("search_path", db.Config().ConnConfig.RuntimeParams["search_path"])
	u.RawQuery = q.Encode()
	t.Setenv("DATABASE_URL", u.String())
	path := filepath.Join(t.TempDir(), "news.csv")
	store, err := newsparser.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	body := strings.Repeat("Текст, с цитатой «новость»\n", 10000)
	sum := sha256.Sum256([]byte(body))
	linkSum := sha256.Sum256([]byte("https://example.com/news"))
	store.Put(newsparser.Record{ID: "test_" + hex.EncodeToString(linkSum[:])[:12], SourceID: "test", URL: "https://example.com/news", Title: "News", Body: body, ContentHash: hex.EncodeToString(sum[:]), PublishedAt: time.Now().UTC(), FetchedAt: time.Now().UTC(), TextOrigin: "article"})
	if err := store.Save(); err != nil {
		t.Fatal(err)
	}
	if err := store.Close(); err != nil {
		t.Fatal(err)
	}
	before, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	previous := os.Args
	t.Cleanup(func() { os.Args = previous })
	os.Args = []string{"import-ml-news", "-input", path}
	for range 2 {
		if err := run(); err != nil {
			t.Fatal(err)
		}
	}
	var count int
	var raw []byte
	if err := db.QueryRow(t.Context(), `SELECT count(*) FROM news_input_versions`).Scan(&count); err != nil || count != 1 {
		t.Fatal("duplicate import", count, err)
	}
	if err := db.QueryRow(t.Context(), `SELECT payload FROM news_input_versions`).Scan(&raw); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(raw), "news-fulltext/1") {
		t.Fatal("wrong input format")
	}
	var storedBody string
	if err := db.QueryRow(t.Context(), `SELECT payload->>'body' FROM news_input_versions`).Scan(&storedBody); err != nil || storedBody != body {
		t.Fatal("full text changed", err)
	}
	after, err := os.ReadFile(path)
	if err != nil || string(before) != string(after) {
		t.Fatal("CSV modified", err)
	}
	if _, err := os.Stat(path + ".lock"); !os.IsNotExist(err) {
		t.Fatal("CSV lock leaked")
	}
	var jobs int
	if err := db.QueryRow(t.Context(), `SELECT count(*) FROM recommendation_jobs`).Scan(&jobs); err != nil || jobs != 0 {
		t.Fatal("unexpected calculation started", err)
	}
}

func TestImportSnapshotOnlyIntoEmptyTable(t *testing.T) {
	db := testdb.New(t, "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0009_recommendations.up.sql")
	u, err := url.Parse(os.Getenv("TEST_DATABASE_URL"))
	if err != nil {
		t.Fatal(err)
	}
	q := u.Query()
	q.Set("search_path", db.Config().ConnConfig.RuntimeParams["search_path"])
	u.RawQuery = q.Encode()
	t.Setenv("DATABASE_URL", u.String())
	dir := t.TempDir()
	write := func(name, link string) string {
		path := filepath.Join(dir, name)
		store, err := newsparser.Open(path)
		if err != nil {
			t.Fatal(err)
		}
		body := strings.Repeat("Полный текст статьи. ", 20)
		sum := sha256.Sum256([]byte(body))
		linkSum := sha256.Sum256([]byte(link))
		store.Put(newsparser.Record{ID: "test_" + hex.EncodeToString(linkSum[:])[:12], SourceID: "test", URL: link, Title: "News", Body: body, ContentHash: hex.EncodeToString(sum[:]), PublishedAt: time.Now().UTC(), FetchedAt: time.Now().UTC(), TextOrigin: "article"})
		if err := store.Save(); err != nil {
			t.Fatal(err)
		}
		if err := store.Close(); err != nil {
			t.Fatal(err)
		}
		return path
	}
	previous := os.Args
	t.Cleanup(func() { os.Args = previous })
	count := func() (n int) {
		if err := db.QueryRow(t.Context(), `SELECT count(*) FROM news_input_versions`).Scan(&n); err != nil {
			t.Fatal(err)
		}
		return n
	}

	os.Args = []string{"import-ml-news", "-optional", "-if-empty", "-input", filepath.Join(dir, "missing.csv")}
	if err := run(); err != nil || count() != 0 {
		t.Fatal("missing optional snapshot must be skipped", err)
	}
	os.Args = []string{"import-ml-news", "-input", filepath.Join(dir, "missing.csv")}
	if err := run(); err == nil {
		t.Fatal("missing required CSV must fail")
	}
	os.Args = []string{"import-ml-news", "-if-empty", "-input", write("first.csv", "https://example.com/first")}
	if err := run(); err != nil || count() != 1 {
		t.Fatal("snapshot not imported into empty table", err)
	}
	os.Args = []string{"import-ml-news", "-if-empty", "-input", write("second.csv", "https://example.com/second")}
	if err := run(); err != nil || count() != 1 {
		t.Fatal("snapshot imported over existing inputs", err)
	}
}
