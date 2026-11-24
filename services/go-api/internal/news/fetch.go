package news

import (
	"context"
	"errors"
	"fmt"
	"io"
	"mime"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"strings"
	"time"

	readability "codeberg.org/readeck/go-readability/v2"
	"golang.org/x/net/html"
	"golang.org/x/net/html/charset"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/normalize"
)

type Article struct {
	Link        string     `json:"link,omitempty"`
	Title       string     `json:"title"`
	Text        string     `json:"text"`
	PublishedAt *time.Time `json:"published_at,omitempty"`
	Author      string     `json:"author,omitempty"`
}

var ErrFetch = errors.New("news unavailable")

type fetchError struct {
	cause  error
	status int
}

func (fetchError) Error() string        { return ErrFetch.Error() }
func (e fetchError) Unwrap() error      { return e.cause }
func (fetchError) Is(target error) bool { return target == ErrFetch }
func (fetchError) PublicFailure() (string, string) {
	return "news_unavailable", "не удалось загрузить текст статьи; передайте заголовок и текст вместо ссылки"
}

// Retryable identifies temporary failures of fetching an article during a collector run.
func Retryable(err error) bool {
	var failure fetchError
	if errors.As(err, &failure) {
		if failure.status != 0 {
			return failure.status == http.StatusRequestTimeout || failure.status >= 500
		}
		err = failure.cause
	}
	var network net.Error
	return errors.Is(err, context.DeadlineExceeded) ||
		errors.Is(err, io.ErrUnexpectedEOF) ||
		(!errors.Is(err, context.Canceled) && !errors.Is(err, ErrFetch) && errors.As(err, &network))
}

func ValidateURL(raw string) error {
	if len(raw) > 4096 {
		return ErrFetch
	}
	u, err := url.Parse(raw)
	if err != nil || u.Hostname() == "" || u.User != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Fragment != "" {
		return ErrFetch
	}
	if u.Port() != "" && !((u.Scheme == "http" && u.Port() == "80") || (u.Scheme == "https" && u.Port() == "443")) {
		return ErrFetch
	}
	if addr, err := netip.ParseAddr(u.Hostname()); err == nil && !publicIP(addr) {
		return ErrFetch
	}
	if strings.EqualFold(u.Hostname(), "localhost") || strings.HasSuffix(strings.ToLower(u.Hostname()), ".localhost") {
		return ErrFetch
	}
	return nil
}

var blockedPrefixes = []netip.Prefix{
	netip.MustParsePrefix("0.0.0.0/8"), netip.MustParsePrefix("100.64.0.0/10"),
	netip.MustParsePrefix("192.0.0.0/24"), netip.MustParsePrefix("192.0.2.0/24"),
	netip.MustParsePrefix("198.18.0.0/15"), netip.MustParsePrefix("198.51.100.0/24"),
	netip.MustParsePrefix("203.0.113.0/24"), netip.MustParsePrefix("240.0.0.0/4"),
	netip.MustParsePrefix("2001:db8::/32"), netip.MustParsePrefix("64:ff9b::/96"),
	netip.MustParsePrefix("64:ff9b:1::/48"), netip.MustParsePrefix("2002::/16"), netip.MustParsePrefix("2001::/32"),
}

func publicIP(addr netip.Addr) bool {
	addr = addr.Unmap()
	if addr.Zone() != "" || (addr.Is6() && !netip.MustParsePrefix("2000::/3").Contains(addr)) {
		return false
	}
	if !addr.IsGlobalUnicast() || addr.IsPrivate() || addr.IsLoopback() || addr.IsLinkLocalUnicast() {
		return false
	}
	for _, prefix := range blockedPrefixes {
		if prefix.Contains(addr) {
			return false
		}
	}
	return true
}

type Fetcher struct {
	client           *http.Client
	fullText         bool
	maxResponseBytes int64
}

// NewFullTextFetcher keeps the full extracted text, independently of the bounded admin API.
// maxResponseBytes=0 disables the HTTP body limit; a positive limit rejects, never truncates.
func NewFullTextFetcher(maxResponseBytes int64, timeout time.Duration) *Fetcher {
	f := NewFetcher()
	f.fullText, f.maxResponseBytes = true, maxResponseBytes
	if timeout > 0 {
		f.client.Timeout = timeout
	}
	return f
}

func NewFetcher() *Fetcher {
	dialer := &net.Dialer{Timeout: 5 * time.Second}
	transport := &http.Transport{
		// Не использовать системный proxy: соединение идёт только к проверенному IP.
		DialContext: func(ctx context.Context, network, address string) (net.Conn, error) {
			host, port, err := net.SplitHostPort(address)
			if err != nil {
				return nil, err
			}
			ips, err := net.DefaultResolver.LookupNetIP(ctx, "ip", host)
			if err != nil {
				return nil, err
			}
			if len(ips) == 0 {
				return nil, ErrFetch
			}
			for _, ip := range ips {
				if !publicIP(ip) {
					return nil, ErrFetch
				}
			}
			// Не резолвим домен повторно после проверки (защита от DNS rebinding).
			for _, ip := range ips {
				conn, dialErr := dialer.DialContext(ctx, network, net.JoinHostPort(ip.String(), port))
				if dialErr == nil {
					return conn, nil
				}
				err = dialErr
			}
			return nil, err
		},
		TLSHandshakeTimeout: 5 * time.Second, ResponseHeaderTimeout: 10 * time.Second,
		MaxResponseHeaderBytes: 64 << 10, DisableKeepAlives: true,
	}
	return &Fetcher{maxResponseBytes: 2 << 20, client: &http.Client{Transport: transport, Timeout: 20 * time.Second,
		CheckRedirect: func(req *http.Request, via []*http.Request) error {
			if len(via) >= 5 {
				return ErrFetch
			}
			return ValidateURL(req.URL.String())
		}}}
}

func (f *Fetcher) Fetch(ctx context.Context, link string) (Article, error) {
	if err := ValidateURL(link); err != nil {
		return Article{}, fetchError{}
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, link, nil)
	if err != nil {
		return Article{}, fetchError{}
	}
	req.Header.Set("User-Agent", "RadarNews/0.1")
	resp, err := f.client.Do(req)
	if err != nil {
		return Article{}, fetchError{cause: err}
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return Article{}, fetchError{status: resp.StatusCode}
	}
	contentType, _, err := mime.ParseMediaType(resp.Header.Get("Content-Type"))
	if err != nil || (contentType != "text/html" && contentType != "text/plain") {
		return Article{}, fetchError{}
	}
	var responseBody io.Reader = resp.Body
	if f.maxResponseBytes > 0 {
		responseBody = io.LimitReader(resp.Body, f.maxResponseBytes+1)
	}
	raw, err := io.ReadAll(responseBody)
	if err != nil {
		return Article{}, fetchError{cause: err}
	}
	if f.maxResponseBytes > 0 && int64(len(raw)) > f.maxResponseBytes {
		return Article{}, fetchError{}
	}
	reader, err := charset.NewReader(strings.NewReader(string(raw)), resp.Header.Get("Content-Type"))
	if err != nil {
		return Article{}, fetchError{}
	}
	article := Article{Link: resp.Request.URL.String()}
	if contentType == "text/plain" {
		text, err := io.ReadAll(reader)
		if err != nil {
			return Article{}, fetchError{}
		}
		article.Title, article.Text = "Материал по ссылке", strings.TrimSpace(string(text))
	} else if f.fullText {
		parsed, parseErr := readability.FromReader(reader, resp.Request.URL)
		if parseErr != nil {
			return Article{}, fetchError{}
		}
		var content strings.Builder
		if err := parsed.RenderHTML(&content); err != nil {
			return Article{}, fetchError{}
		}
		article.Title, article.Text, article.Author = parsed.Title(), normalize.HTMLToText(content.String()), parsed.Byline()
		if published, err := parsed.PublishedTime(); err == nil {
			at := published.UTC()
			article.PublishedAt = &at
		}
	} else {
		article.Title, article.Text, err = extractHTML(reader)
		if err != nil {
			return Article{}, fetchError{}
		}
	}
	if len(article.Text) < 40 || (!f.fullText && len(article.Text) > 60_000) {
		return Article{}, fetchError{}
	}
	if article.Title == "" {
		article.Title = "Материал по ссылке"
	}
	return article, nil
}

func extractHTML(reader io.Reader) (string, string, error) {
	root, err := html.Parse(reader)
	if err != nil {
		return "", "", err
	}
	var title string
	content := root
	stack := []*html.Node{root}
	for len(stack) > 0 {
		n := stack[len(stack)-1]
		stack = stack[:len(stack)-1]
		if n.Type == html.ElementNode && n.Data == "title" {
			title = textContent(n)
		}
		if n.Type == html.ElementNode && n.Data == "article" && content == root {
			content = n
		}
		for c := n.LastChild; c != nil; c = c.PrevSibling {
			stack = append(stack, c)
		}
	}
	if len(title) > 500 {
		return "", "", fmt.Errorf("title too long")
	}
	return title, textContent(content), nil
}

func textContent(root *html.Node) string {
	var parts []string
	stack := []*html.Node{root}
	for len(stack) > 0 {
		n := stack[len(stack)-1]
		stack = stack[:len(stack)-1]
		if n.Type == html.ElementNode {
			switch n.Data {
			case "script", "style", "nav", "footer", "header", "aside", "form", "head":
				continue
			}
		}
		if n.Type == html.TextNode {
			parts = append(parts, n.Data)
		}
		for c := n.LastChild; c != nil; c = c.PrevSibling {
			stack = append(stack, c)
		}
	}
	return strings.Join(strings.Fields(strings.Join(parts, " ")), " ")
}
