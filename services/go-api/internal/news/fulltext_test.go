package news

import (
	"context"
	"errors"
	"io"
	"net/http"
	"strings"
	"testing"
	"time"
)

func TestFullTextFetcherTimesOut(t *testing.T) {
	f := NewFullTextFetcher(1024, 30*time.Millisecond)
	f.client.Transport = roundTripperFunc(func(req *http.Request) (*http.Response, error) {
		<-req.Context().Done()
		return nil, req.Context().Err()
	})
	_, err := f.Fetch(context.Background(), "https://example.com/news")
	if !errors.Is(err, context.DeadlineExceeded) || !Retryable(err) {
		t.Fatalf("expected a retryable timeout, got %v", err)
	}
}

func TestFullTextFetcherDoesNotApplyAdminTextLimits(t *testing.T) {
	body := strings.Repeat("Полная статья о ситуации в экономике.\n", 100000)
	f := NewFullTextFetcher(0, time.Second)
	f.client.Transport = roundTripperFunc(func(req *http.Request) (*http.Response, error) {
		return &http.Response{StatusCode: 200, Header: http.Header{"Content-Type": []string{"text/plain; charset=utf-8"}}, Body: io.NopCloser(strings.NewReader(body)), Request: req}, nil
	})
	article, err := f.Fetch(context.Background(), "https://example.com/news")
	if err != nil || article.Text != strings.TrimSpace(body) {
		t.Fatalf("long article was limited: %v (got %d want %d)", err, len(article.Text), len(body))
	}
	f.maxResponseBytes = 1024
	if _, err := f.Fetch(context.Background(), "https://example.com/news"); err == nil {
		t.Fatal("explicit HTTP ceiling ignored")
	}
}

func TestReadabilityKeepsLongBodyAndMetadata(t *testing.T) {
	text := strings.Repeat("Экономические показатели компании меняются вслед за стоимостью финансирования и спросом на продукцию. ", 1200)
	last := "Последний абзац содержит важные данные, которые нельзя обрезать."
	doc := `<html><head><meta charset="utf-8"><title>Экономика и финансирование</title><meta name="author" content="Редакция"><meta property="article:published_time" content="2026-10-23T12:00:00+03:00"></head><body><nav>Лишняя навигация</nav><article><p>` + text + `</p><p>` + last + `</p></article><footer>Лишний футер</footer></body></html>`
	f := NewFullTextFetcher(32<<20, time.Second)
	f.client.Transport = roundTripperFunc(func(req *http.Request) (*http.Response, error) {
		return &http.Response{StatusCode: 200, Header: http.Header{"Content-Type": []string{"text/html; charset=utf-8"}}, Body: io.NopCloser(strings.NewReader(doc)), Request: req}, nil
	})
	a, err := f.Fetch(context.Background(), "https://example.com/news")
	if err != nil {
		t.Fatal(err)
	}
	if len(a.Text) < 60000 || !strings.Contains(a.Text, last) || !strings.Contains(a.Text, "\n") || strings.Contains(a.Text, "Лишняя навигация") || strings.Contains(a.Text, "Лишний футер") {
		t.Fatalf("bad article extraction, length=%d", len(a.Text))
	}
	if a.PublishedAt == nil || a.PublishedAt.Format(time.RFC3339) != "2026-10-23T09:00:00Z" || a.Author != "Редакция" {
		t.Fatalf("metadata: %+v", a)
	}
}
