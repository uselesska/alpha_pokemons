package newsparser

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"testing"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/news"
)

func TestRetentionPreservesWeekAndRebuildsIdentityIndexes(t *testing.T) {
	now := time.Date(2026, 10, 24, 12, 0, 0, 0, time.UTC)
	cutoff := now.Add(-168 * time.Hour)
	path := filepath.Join(t.TempDir(), "news.csv")
	store, err := Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = store.Close() }()
	for _, item := range []struct {
		name string
		at   time.Time
	}{
		{"expired", cutoff.Add(-time.Nanosecond)}, {"boundary", cutoff}, {"retained", now.Add(-72 * time.Hour)}, {"fresh", now.Add(-time.Hour)},
	} {
		link := "https://example.com/" + item.name
		store.Put(Record{ID: ingest.NewsID("test", link), SourceID: "test", URL: link, ResolvedURL: link + "/resolved", GUID: item.name, Title: item.name, Body: "body", ContentHash: hashBody("body"), PublishedAt: item.at, FetchedAt: time.Now().UTC(), TextOrigin: "article"})
	}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = fmt.Fprintf(w, `<rss><channel><item><title>Expired</title><link>https://example.com/expired</link><pubDate>%s</pubDate></item><item><title>fresh</title><link>https://example.com/fresh</link><pubDate>%s</pubDate></item></channel></rss>`, cutoff.Add(-time.Hour).Format(time.RFC3339), now.Add(-time.Hour).Format(time.RFC3339))
	}))
	defer server.Close()
	runner := Runner{Store: store, Feeds: sources.NewFetcher(), Articles: articleFunc(func(context.Context, string) (news.Article, error) {
		t.Error("expired or known article downloaded")
		return news.Article{}, nil
	}), Options: Options{Since: now.Add(-14 * 24 * time.Hour), Until: now, RetentionSince: cutoff}}
	report, err := runner.Run(context.Background(), []sources.Source{{ID: "test", URL: server.URL, Enabled: true}})
	if err != nil {
		t.Fatal(err)
	}
	if report.ExpiredRemoved != 1 || report.CSVRows != 3 || report.Sources[0].Known != 1 || report.Sources[0].OutOfWindow != 1 {
		t.Fatalf("unexpected report: %+v", report)
	}
	for _, link := range []string{"https://example.com/expired", "https://example.com/expired/resolved"} {
		if _, ok := store.Lookup("test", link, "expired"); ok {
			t.Fatal("removed identity still indexed")
		}
	}
	// A shorter parsing window must retain the previous six days too.
	runner.Options.Since = now.Add(-24 * time.Hour)
	report, err = runner.Run(context.Background(), nil)
	if err != nil || report.ExpiredRemoved != 0 || report.CSVRows != 3 {
		t.Fatalf("day run removed retained rows: %+v %v", report, err)
	}
	if err := store.Close(); err != nil {
		t.Fatal(err)
	}
	store, err = Open(path)
	if err != nil {
		t.Fatal(err)
	}
	if len(store.Records()) != 3 {
		t.Fatal("retention not persisted")
	}
	for _, name := range []string{"boundary", "retained", "fresh"} {
		row, ok := store.Lookup("test", "https://example.com/"+name, "name")
		if !ok || store.Put(row) != "known" {
			t.Fatal("remaining identity lost or duplicated")
		}
	}
	// Removal does not leave a permanent tombstone in ID, URL or GUID indexes.
	link := "https://example.com/expired"
	if got := store.Put(Record{ID: ingest.NewsID("test", link), SourceID: "test", URL: link, GUID: "expired", PublishedAt: now}); got != "added" {
		t.Fatalf("absent record treated as %s", got)
	}
}

func TestRetentionSavedWhenSourceFails(t *testing.T) {
	store, err := Open(filepath.Join(t.TempDir(), "news.csv"))
	if err != nil {
		t.Fatal(err)
	}
	defer store.Close()
	now := time.Now().UTC()
	link := "https://example.com/old"
	store.Put(Record{ID: ingest.NewsID("test", link), SourceID: "test", URL: link, Title: "Old", Body: "body", ContentHash: hashBody("body"), PublishedAt: now.Add(-200 * time.Hour), FetchedAt: now})
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusForbidden)
		_, _ = io.WriteString(w, "denied")
	}))
	defer server.Close()
	runner := Runner{Store: store, Feeds: sources.NewFetcher(), Options: Options{Since: now.Add(-24 * time.Hour), Until: now, RetentionSince: now.Add(-168 * time.Hour)}}
	report, err := runner.Run(context.Background(), []sources.Source{{ID: "test", URL: server.URL, Enabled: true}})
	if err == nil || !report.CSVSaved || report.ExpiredRemoved != 1 || report.CSVRows != 0 {
		t.Fatalf("cleanup lost on source failure: %+v %v", report, err)
	}
}
