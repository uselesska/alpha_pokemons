package newsparser

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
	"unicode/utf8"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/news"
)

type articleFunc func(context.Context, string) (news.Article, error)

func (f articleFunc) Fetch(ctx context.Context, link string) (news.Article, error) {
	return f(ctx, link)
}

func TestArticleRetriesAreBoundedAndOnlyForTransientErrors(t *testing.T) {
	for _, tc := range []struct {
		name string
		err  error
		want int
	}{
		{"timeout", context.DeadlineExceeded, 2},
		{"unavailable", news.ErrFetch, 1},
		{"cancelled", context.Canceled, 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			calls := 0
			r := Runner{
				Options: Options{Retries: 1},
				gates:   map[string]*hostGate{},
				Articles: articleFunc(func(context.Context, string) (news.Article, error) {
					calls++
					return news.Article{}, tc.err
				}),
			}
			_, err := r.article(context.Background(), "https://example.com/news")
			if !errors.Is(err, tc.err) || calls != tc.want {
				t.Fatalf("calls=%d, want %d; error=%v", calls, tc.want, err)
			}
		})
	}
}

func TestRollingPeriods(t *testing.T) {
	for input, want := range map[string]time.Duration{"day": 24 * time.Hour, "week": 168 * time.Hour, "7d": 168 * time.Hour, "48h": 48 * time.Hour, "0.5d": 12 * time.Hour} {
		got, err := Period(input)
		if err != nil || got != want {
			t.Fatalf("%s: %s %v", input, got, err)
		}
	}
	for _, input := range []string{"", "0", "0d", "-1d", "month", "999999999999d"} {
		if _, err := Period(input); err == nil {
			t.Fatalf("accepted %q", input)
		}
	}
	now := time.Date(2026, 10, 23, 17, 31, 0, 0, time.FixedZone("MSK", 10800))
	at, err := ParseUntil("", now)
	if err != nil || !at.Equal(now) || at.Location() != time.UTC {
		t.Fatalf("anchor: %s %v", at, err)
	}
	if at.Add(-24*time.Hour).Format(time.RFC3339) != "2026-10-22T14:31:00Z" {
		t.Fatal("lookback used calendar midnight")
	}
}

func TestCSVCollectionFullTextPeriodPaginationAndRestart(t *testing.T) {
	end := time.Date(2026, 10, 23, 12, 0, 0, 0, time.UTC)
	fresh := end.Add(-time.Hour).Format(time.RFC3339)
	edge := end.Add(-24 * time.Hour).Format(time.RFC3339)
	old := end.Add(-10 * 24 * time.Hour).Format(time.RFC3339)
	future := end.Add(3 * time.Hour).Format(time.RFC3339)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/rss+xml")
		if r.URL.Query().Get("page") == "2" {
			_, _ = fmt.Fprintf(w, `<rss version="2.0"><channel><item><title>Boundary</title><link>https://example.com/edge</link><pubDate>%s</pubDate></item></channel></rss>`, edge)
			return
		}
		_, _ = fmt.Fprintf(w, `<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel><link>https://example.com/</link><atom:link rel="next" href="?page=2"/>
<item><title>Fresh news</title><link>https://example.com/fresh?utm_source=rss</link><pubDate>%s</pubDate><category>Экономика</category></item>
<item><title>Same URL</title><link>https://example.com/fresh</link><pubDate>%s</pubDate></item>
<item><title>Old</title><link>https://example.com/old</link><pubDate>%s</pubDate></item>
<item><title>Future</title><link>https://example.com/future</link><pubDate>%s</pubDate></item>
<item><title>Metadata date</title><link>https://example.com/metadata</link></item>
<item><title>Paywall</title><link>https://example.com/paywall</link><pubDate>%s</pubDate><description><![CDATA[%s]]></description></item>
<item><title>No date</title><link>https://example.com/undated</link></item></channel></rss>`, fresh, fresh, old, future, fresh, strings.Repeat("Анонс ", 300))
	}))
	defer server.Close()
	longBody := strings.Repeat("Полный текст, с запятыми и цитатой «ставка».\n", 4000)
	var mu sync.Mutex
	calls := map[string]int{}
	articles := articleFunc(func(_ context.Context, link string) (news.Article, error) {
		mu.Lock()
		calls[link]++
		mu.Unlock()
		if strings.Contains(link, "old") || strings.Contains(link, "future") {
			t.Error("out-of-window article fetched")
		}
		if strings.Contains(link, "paywall") || strings.Contains(link, "undated") {
			return news.Article{}, errors.New("http 403")
		}
		a := news.Article{Link: link, Title: "Article", Text: longBody, Author: "Автор"}
		if strings.Contains(link, "metadata") {
			at := end.Add(-2 * time.Hour)
			a.PublishedAt = &at
		}
		return a, nil
	})
	src := sources.Source{ID: "test", Name: "Test", Publisher: "Test publisher", URL: server.URL + "/rss", Enabled: true, Timeout: time.Second}
	path := filepath.Join(t.TempDir(), "news.csv")
	opts := Options{Since: end.Add(-24 * time.Hour), Until: end, Workers: 2}
	for pass := 0; pass < 2; pass++ {
		store, err := Open(path)
		if err != nil {
			t.Fatal(err)
		}
		runner := Runner{Store: store, Feeds: sources.NewFetcher(), Articles: articles, Options: opts}
		report, err := runner.Run(context.Background(), []sources.Source{src})
		if err != nil {
			t.Fatal(err)
		}
		if report.CSVRows != 4 || report.Sources[0].Pages != 2 || !report.Sources[0].HistoryBoundaryReached {
			t.Fatalf("report: %+v", report)
		}
		if pass == 0 && (report.Sources[0].Added != 4 || report.Sources[0].OutOfWindow != 2 || report.Sources[0].Undated != 1) {
			t.Fatalf("first run: %+v", report.Sources[0])
		}
		if pass == 1 && report.Sources[0].Added != 0 {
			t.Fatal("restart created duplicates")
		}
		for _, row := range store.Records() {
			if row.TextOrigin == "article" && row.Body != longBody {
				t.Fatal("full text truncated or newlines damaged")
			}
			if row.URL == "https://example.com/paywall" && (row.TextOrigin != "feed_summary" || row.FetchError == "") {
				t.Fatal("fallback falsely claimed full article")
			}
		}
		mlPath := filepath.Join(filepath.Dir(path), "input.jsonl")
		written, skipped, err := ExportML(mlPath, store.Records(), opts)
		if err != nil || written != 4 || skipped != 0 {
			t.Fatalf("export: %d %d %v", written, skipped, err)
		}
		f, err := os.Open(mlPath)
		if err != nil {
			t.Fatal(err)
		}
		dec := json.NewDecoder(f)
		for {
			var row map[string]any
			err := dec.Decode(&row)
			if err == io.EOF {
				break
			}
			if err != nil {
				t.Fatal(err)
			}
			if utf8.RuneCountInString(row["lead"].(string)) > 500 {
				t.Fatal("ML excerpt exceeds 500 Unicode characters")
			}
			if _, ok := row["body"]; ok {
				t.Fatal("extra field sent to strict ML contract")
			}
		}
		_ = f.Close()
		if err := store.Close(); err != nil {
			t.Fatal(err)
		}
	}
	if calls["https://example.com/fresh"] != 1 || calls["https://example.com/paywall"] != 2 {
		t.Fatalf("known articles were fetched again or failed fetch not retried: %v", calls)
	}
}

func TestFallbackUpgradeAndPartialFailures(t *testing.T) {
	end := time.Date(2026, 10, 23, 12, 0, 0, 0, time.UTC)
	validRSS := fmt.Sprintf(`<rss><channel><item><title>News</title><link>https://example.com/news</link><pubDate>%s</pubDate><description>Available lead</description></item></channel></rss>`, end.Format(time.RFC3339))
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/broken" {
			w.WriteHeader(503)
			return
		}
		_, _ = io.WriteString(w, validRSS)
	}))
	defer server.Close()
	store, err := Open(filepath.Join(t.TempDir(), "news.csv"))
	if err != nil {
		t.Fatal(err)
	}
	defer store.Close()
	full := false
	runner := Runner{Store: store, Feeds: sources.NewFetcher(), Options: Options{Since: end.Add(-time.Hour), Until: end},
		Articles: articleFunc(func(context.Context, string) (news.Article, error) {
			if !full {
				return news.Article{}, errors.New("temporary")
			}
			return news.Article{Link: "https://example.com/news", Text: strings.Repeat("Полная статья. ", 200)}, nil
		})}
	srcs := []sources.Source{{ID: "good", Name: "Good", Publisher: "Good", URL: server.URL + "/rss", Enabled: true}, {ID: "broken", Name: "Broken", Publisher: "Broken", URL: server.URL + "/broken", Enabled: true}}
	first, err := runner.Run(context.Background(), srcs)
	if err == nil || first.CSVRows != 1 || store.Records()[0].TextOrigin != "feed_summary" {
		t.Fatalf("partial run: %+v %v", first, err)
	}
	oldID := store.Records()[0].ID
	full = true
	second, err := runner.Run(context.Background(), srcs[:1])
	if err != nil || second.Sources[0].Updated != 1 || len(store.Records()) != 1 || store.Records()[0].ID != oldID || store.Records()[0].TextOrigin != "article" {
		t.Fatalf("upgrade: %+v %v", second, err)
	}
}

type testFeed struct{ items []sources.Item }

func (f testFeed) Fetch(context.Context, sources.Source, sources.Validators) (sources.Response, error) {
	return sources.Response{Feed: sources.Feed{Items: f.items}}, nil
}

func TestRunnerSkipsInvalidAndProcessesCorrection(t *testing.T) {
	now := time.Now().UTC()
	src := sources.Source{ID: "test", URL: "https://example.org/feed", Enabled: true}
	at := now.Add(-time.Hour).Format(time.RFC3339)
	feed := testFeed{items: []sources.Item{
		{Title: "Rate", Link: "https://example.org/rate", Published: at},
		{Title: "Broken", Link: "https://example.org/broken", Published: at},
		{Title: "Other", Link: "https://example.org/other", Published: at},
	}}
	s, err := Open(filepath.Join(t.TempDir(), "news.csv"))
	if err != nil {
		t.Fatal(err)
	}
	defer s.Close()
	rate := "15%"
	calls := 0
	runner := Runner{Store: s, Feeds: feed, Articles: articleFunc(func(_ context.Context, link string) (news.Article, error) {
		calls++
		text := "Other news"
		if link == feed.items[0].Link {
			text = rate
		}
		if link == feed.items[1].Link {
			text = "Broken\x00article"
		}
		return news.Article{Text: text, Link: link}, nil
	}), Options: Options{Since: now.Add(-24 * time.Hour), Until: now}}
	run := func() SourceReport {
		t.Helper()
		report, err := runner.Run(t.Context(), []sources.Source{src})
		if err != nil || report.Rows != 2 || report.Sources[0].Invalid != 1 {
			t.Fatalf("report=%+v err=%v", report, err)
		}
		return report.Sources[0]
	}
	if run().Added != 2 || calls != 3 {
		t.Fatal("valid neighbours did not survive")
	}
	if run().Known != 2 || calls != 4 {
		t.Fatal("unchanged feed fetched again")
	}
	rate = "14%"
	feed.items[0].Title = "Rate corrected"
	if run().Updated != 1 || calls != 6 {
		t.Fatal("correction not fetched exactly once")
	}
	got, ok := s.Lookup(src.ID, feed.items[0].Link, "")
	if !ok || got.Body != rate {
		t.Fatalf("unexpected corrected article: %+v", got)
	}
}
