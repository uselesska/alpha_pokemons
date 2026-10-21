package sources

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func serveFeed(t *testing.T, h http.HandlerFunc) Source {
	t.Helper()
	srv := httptest.NewServer(h)
	t.Cleanup(srv.Close)
	return Source{ID: "test", URL: srv.URL + "/rss", Timeout: 5 * time.Second}
}

func TestFetchConditionalGet(t *testing.T) {
	feed, err := os.ReadFile(filepath.Join("testdata", "rss2_cp1251.xml"))
	if err != nil {
		t.Fatal(err)
	}
	src := serveFeed(t, func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("User-Agent") != UserAgent {
			t.Errorf("User-Agent %q", r.Header.Get("User-Agent"))
		}
		if r.Header.Get("If-None-Match") == `"v1"` {
			w.WriteHeader(http.StatusNotModified) // заголовки в 304 сервер может не повторить
			return
		}
		w.Header().Set("ETag", `"v1"`)
		w.Header().Set("Last-Modified", "Fri, 11 Sep 2026 10:42:00 GMT")
		_, _ = w.Write(feed)
	})
	f := NewFetcher()

	first, err := f.Fetch(context.Background(), src, Validators{})
	if err != nil {
		t.Fatal(err)
	}
	if first.NotModified || len(first.Feed.Items) != 4 || first.Validators.ETag != `"v1"` || first.Status != 200 {
		t.Fatalf("first: %+v", first)
	}
	second, err := f.Fetch(context.Background(), src, first.Validators)
	if err != nil {
		t.Fatal(err)
	}
	if !second.NotModified || len(second.Feed.Items) != 0 || second.Validators != first.Validators {
		t.Fatalf("304: %+v", second)
	}
}

func TestFetchErrors(t *testing.T) {
	html, err := os.ReadFile(filepath.Join("testdata", "not_a_feed.html"))
	if err != nil {
		t.Fatal(err)
	}
	truncated, err := os.ReadFile(filepath.Join("testdata", "truncated.xml"))
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name      string
		handler   http.HandlerFunc
		retryable bool
		status    int
		after     time.Duration
	}{
		{"503 с Retry-After", func(w http.ResponseWriter, r *http.Request) {
			w.Header().Set("Retry-After", "7")
			w.WriteHeader(http.StatusServiceUnavailable)
		}, true, 503, 7 * time.Second},
		{"429", func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(http.StatusTooManyRequests) }, true, 429, 0},
		{"404", func(w http.ResponseWriter, r *http.Request) { http.NotFound(w, r) }, false, 404, 0},
		{"403", func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(http.StatusForbidden) }, false, 403, 0},
		{"HTML вместо ленты", func(w http.ResponseWriter, r *http.Request) { _, _ = w.Write(html) }, false, 0, 0},
		{"обрезанная лента", func(w http.ResponseWriter, r *http.Request) { _, _ = w.Write(truncated) }, true, 0, 0},
		{"больше лимита", func(w http.ResponseWriter, r *http.Request) {
			_, _ = w.Write([]byte("<rss><channel>" + strings.Repeat("<item><title>x</title></item>", 100) + "</channel></rss>"))
		}, false, 0, 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			f := NewFetcher()
			f.MaxBytes = 1 << 10
			_, err := f.Fetch(context.Background(), serveFeed(t, tc.handler), Validators{})
			if err == nil {
				t.Fatal("ошибки нет")
			}
			if Retryable(err) != tc.retryable || StatusOf(err) != tc.status || RetryAfterOf(err) != tc.after {
				t.Fatalf("%v: retryable=%v status=%d after=%s", err, Retryable(err), StatusOf(err), RetryAfterOf(err))
			}
		})
	}
}

func TestFetchTimeoutIsRetryable(t *testing.T) {
	release := make(chan struct{})
	src := serveFeed(t, func(w http.ResponseWriter, r *http.Request) {
		select {
		case <-release:
		case <-r.Context().Done():
		}
	})
	defer close(release)
	src.Timeout = 50 * time.Millisecond
	_, err := NewFetcher().Fetch(context.Background(), src, Validators{})
	if !errors.Is(err, context.DeadlineExceeded) || !Retryable(err) {
		t.Fatalf("таймаут источника: %v", err)
	}

	// Остановка сервиса — не повод повторять запрос.
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err := NewFetcher().Fetch(ctx, src, Validators{}); Retryable(err) {
		t.Fatalf("отмена: %v", err)
	}
}
