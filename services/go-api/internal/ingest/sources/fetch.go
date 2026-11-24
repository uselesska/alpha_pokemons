package sources

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strconv"
	"strings"
	"time"
)

// Validators — заголовки условного GET из прошлого ответа: лента не изменилась — сервер отвечает 304 без тела.
type Validators struct {
	ETag         string
	LastModified string
}

// Response — результат загрузки ленты.
type Response struct {
	Feed        Feed
	NotModified bool // 304: новых записей нет, Feed пустой
	Status      int
	Validators  Validators
}

// HTTPError — лента ответила не 2xx и не 304.
type HTTPError struct {
	Status     int
	RetryAfter time.Duration // из заголовка Retry-After при 429/503; 0 — не задан
}

func (e *HTTPError) Error() string { return fmt.Sprintf("http %d", e.Status) }

// ErrTooLarge — лента больше лимита: скорее всего, по адресу уже не лента.
var ErrTooLarge = errors.New("feed too large")

// DefaultMaxBytes — самые большие ленты (200 записей с полным текстом) весят сотни КБ.
const DefaultMaxBytes = 10 << 20
const defaultTimeout = 20 * time.Second

// UserAgent — представляемся честно: часть изданий режет запросы с пустым или «библиотечным» User-Agent.
const UserAgent = "RadarIngest/1.0 (+https://github.com/uselesska/alpha_pokemons)"

// Fetcher загружает и разбирает ленты. Адреса берутся только из config/sources.yaml, поэтому, в отличие от
// загрузки статьи по ссылке пользователя (internal/news), внутренние адреса здесь не блокируются.
type Fetcher struct {
	Client    *http.Client
	UserAgent string
	MaxBytes  int64
}

func NewFetcher() *Fetcher {
	return &Fetcher{Client: &http.Client{}, UserAgent: UserAgent, MaxBytes: DefaultMaxBytes}
}

// Fetch загружает ленту источника с таймаутом src.Timeout. v — заголовки из прошлого успешного ответа.
func (f *Fetcher) Fetch(ctx context.Context, src Source, v Validators) (Response, error) {
	timeout := src.Timeout
	if timeout <= 0 {
		timeout = defaultTimeout
	}
	ctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, src.URL, nil)
	if err != nil {
		return Response{}, err
	}
	req.Header.Set("User-Agent", f.UserAgent)
	req.Header.Set("Accept", "application/rss+xml, application/atom+xml, application/rdf+xml, application/xml;q=0.9, text/xml;q=0.9, */*;q=0.1")
	if v.ETag != "" {
		req.Header.Set("If-None-Match", v.ETag)
	}
	if v.LastModified != "" {
		req.Header.Set("If-Modified-Since", v.LastModified)
	}
	client := f.Client
	if client == nil {
		client = http.DefaultClient
	}
	resp, err := client.Do(req)
	if err != nil {
		return Response{}, err
	}
	defer resp.Body.Close()

	out := Response{Status: resp.StatusCode, Validators: Validators{
		ETag:         resp.Header.Get("ETag"),
		LastModified: resp.Header.Get("Last-Modified"),
	}}
	switch {
	case resp.StatusCode == http.StatusNotModified:
		// Сервер может не повторить заголовки в 304 — тогда остаются прежние.
		if out.Validators == (Validators{}) {
			out.Validators = v
		}
		out.NotModified = true
		return out, nil
	case resp.StatusCode < 200 || resp.StatusCode > 299:
		_, _ = io.Copy(io.Discard, io.LimitReader(resp.Body, 64<<10))
		return out, &HTTPError{Status: resp.StatusCode, RetryAfter: retryAfter(resp.Header.Get("Retry-After"))}
	}

	limit := f.MaxBytes
	if limit <= 0 {
		limit = DefaultMaxBytes
	}
	body, err := io.ReadAll(io.LimitReader(resp.Body, limit+1))
	if err != nil {
		return out, err
	}
	if int64(len(body)) > limit {
		return out, ErrTooLarge
	}
	if out.Feed, err = Parse(bytes.NewReader(body)); err != nil {
		return out, err
	}
	return out, nil
}

// Retryable — стоит ли повторить загрузку в этом же обходе: обрыв сети, таймаут, 408/425/429/5xx,
// обрезанная лента. Не стоит: 4xx, HTML вместо ленты, слишком большой ответ — повтор через секунды
// даст то же самое, разберёмся в следующем обходе или в конфиге.
func Retryable(err error) bool {
	var httpErr *HTTPError
	switch {
	case err == nil, errors.Is(err, ErrNotFeed), errors.Is(err, ErrTooLarge), errors.Is(err, context.Canceled):
		return false
	case errors.As(err, &httpErr):
		s := httpErr.Status
		return s == http.StatusRequestTimeout || s == http.StatusTooEarly || s == http.StatusTooManyRequests || s >= 500
	}
	return true
}

// RetryAfterOf — пауза, которую попросил сервер (Retry-After), или 0.
func RetryAfterOf(err error) time.Duration {
	var httpErr *HTTPError
	if errors.As(err, &httpErr) {
		return httpErr.RetryAfter
	}
	return 0
}

// StatusOf — HTTP-статус ошибки загрузки, 0 — до ответа не дошло.
func StatusOf(err error) int {
	var httpErr *HTTPError
	if errors.As(err, &httpErr) {
		return httpErr.Status
	}
	return 0
}

// retryAfter — секунды или HTTP-дата.
func retryAfter(h string) time.Duration {
	h = strings.TrimSpace(h)
	if h == "" {
		return 0
	}
	if n, err := strconv.Atoi(h); err == nil && n > 0 {
		return time.Duration(n) * time.Second
	}
	if t, err := http.ParseTime(h); err == nil {
		if d := time.Until(t); d > 0 {
			return d
		}
	}
	return 0
}
