package storage

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/news"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/newsparser"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/testdb"
)

type parserArticle func(context.Context, string) (news.Article, error)

func (f parserArticle) Fetch(ctx context.Context, link string) (news.Article, error) {
	return f(ctx, link)
}

func TestFullTextParserPostgresUpgradeAndRestart(t *testing.T) {
	db := testdb.New(t, "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0008_recommendations.up.sql", "0009_parser_metadata.up.sql")
	ctx := context.Background()
	now := time.Now().UTC().Truncate(time.Second)
	cutoff := now.Add(-168 * time.Hour)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = fmt.Fprintf(w, `<rss><channel><item><title>News</title><link>https://example.com/news</link><pubDate>%s</pubDate><description>RSS summary</description></item></channel></rss>`, now.Add(-time.Hour).Format(time.RFC3339))
	}))
	defer server.Close()
	src := sources.Source{ID: "test", Name: "Test", Publisher: "Test publisher", Kind: sources.KindMedia, URL: server.URL, Enabled: true}
	if _, err := (News{DB: db}).SyncSources(ctx, []sources.Source{src}); err != nil {
		t.Fatal(err)
	}
	body := strings.Repeat("Полный текст, цитата «процент».\n", 5000)
	for phase := range 3 {
		store, err := OpenParser(ctx, db, cutoff)
		if err != nil {
			t.Fatal(err)
		}
		if other, err := OpenParser(ctx, db, cutoff); err == nil {
			_ = other.Close()
			t.Fatal("parallel parser acquired lock")
		}
		calls := 0
		articles := parserArticle(func(_ context.Context, link string) (news.Article, error) {
			calls++
			if phase == 0 {
				return news.Article{}, errors.New("unavailable")
			}
			return news.Article{Link: link, Title: "News", Text: body}, nil
		})
		runner := newsparser.Runner{Store: store, Feeds: sources.NewFetcher(), Articles: articles, Options: newsparser.Options{Since: now.Add(-24 * time.Hour), Until: now, RetentionSince: cutoff, Storage: "postgres"}}
		report, err := runner.Run(ctx, []sources.Source{src})
		if err != nil {
			t.Fatal(err)
		}
		if !report.Saved || report.CSVSaved || report.Rows != 1 {
			t.Fatalf("bad persistence report: %+v", report)
		}
		if phase == 0 && report.Sources[0].Added != 1 {
			t.Fatal("first news not inserted")
		}
		if phase == 1 && report.Sources[0].Updated != 1 {
			t.Fatal("fallback not upgraded")
		}
		if phase == 2 && (calls != 0 || report.Sources[0].Known != 1) {
			t.Fatal("known full article re-fetched")
		}
		if err := store.Close(); err != nil {
			t.Fatal(err)
		}
	}
	var rows, clusters, jobs, versions int
	var storedBody, origin string
	if err := db.QueryRow(ctx, `SELECT (SELECT count(*) FROM news),(SELECT count(*) FROM event_clusters),(SELECT count(*) FROM enrichment_jobs),(SELECT count(*) FROM news_input_versions)`).Scan(&rows, &clusters, &jobs, &versions); err != nil || rows != 1 || clusters != 1 || jobs != 1 || versions != 2 {
		t.Fatal("duplicates or missing versions", rows, clusters, jobs, versions, err)
	}
	if err := db.QueryRow(ctx, `SELECT body,text_origin FROM news`).Scan(&storedBody, &origin); err != nil || storedBody != body || origin != "article" {
		t.Fatal("full body missing", origin, err)
	}
	// Removing the mutable source publication must not destroy versioned ML evidence.
	if _, err := db.Exec(ctx, `DELETE FROM news`); err != nil {
		t.Fatal(err)
	}
	var retained, unlinked int
	if err := db.QueryRow(ctx, `SELECT count(*),count(*) FILTER (WHERE news_id IS NULL) FROM news_input_versions`).Scan(&retained, &unlinked); err != nil || retained != 2 || unlinked != 2 {
		t.Fatal("evidence cascaded away", err)
	}
}

func TestParserPostgresBatchIsAtomic(t *testing.T) {
	db := testdb.New(t, "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0008_recommendations.up.sql", "0009_parser_metadata.up.sql")
	ctx := context.Background()
	now := time.Now().UTC()
	src := sources.Source{ID: "test", Name: "Test", Publisher: "Test", Kind: sources.KindMedia, URL: "https://example.com/rss", Enabled: true}
	if _, err := (News{DB: db}).SyncSources(ctx, []sources.Source{src}); err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(ctx, `ALTER TABLE news_input_versions ADD CONSTRAINT test_failure CHECK (payload->>'body' <> 'reject')`); err != nil {
		t.Fatal(err)
	}
	store, err := OpenParser(ctx, db, now.Add(-168*time.Hour))
	if err != nil {
		t.Fatal(err)
	}
	defer store.Close()
	for _, name := range []string{"good", "reject"} {
		link := "https://example.com/" + name
		store.Put(newsparser.Record{ID: ingest.NewsID("test", link), SourceID: "test", URL: link, Title: name, Body: name, PublishedAt: now, FetchedAt: now, TextOrigin: "article", ContentHash: strings.Repeat("a", 64)})
	}
	if err := store.Save(); err == nil {
		t.Fatal("snapshot failure hidden")
	}
	for _, table := range []string{"news", "event_clusters", "enrichment_jobs", "news_input_versions"} {
		var count int
		if err := db.QueryRow(ctx, `SELECT count(*) FROM `+table).Scan(&count); err != nil || count != 0 {
			t.Fatal("partial commit", table, count, err)
		}
	}
	// A retry can commit the same buffered records after the transient DB failure is fixed.
	if _, err := db.Exec(ctx, `ALTER TABLE news_input_versions DROP CONSTRAINT test_failure`); err != nil {
		t.Fatal(err)
	}
	if err := store.Save(); err != nil {
		t.Fatal(err)
	}
}
