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

	"golang.org/x/net/html"
	"golang.org/x/net/html/charset"
)

type Article struct {
	Link  string `json:"link,omitempty"`
	Title string `json:"title"`
	Text  string `json:"text"`
}

var ErrFetch = errors.New("news unavailable")

type fetchError struct{}

func (fetchError) Error() string { return ErrFetch.Error() }
func (fetchError) PublicFailure() (string, string) {
	return "news_unavailable", "не удалось загрузить текст статьи; передайте заголовок и текст вместо ссылки"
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

type Fetcher struct{ client *http.Client }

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
			if err != nil || len(ips) == 0 {
				return nil, ErrFetch
			}
			for _, ip := range ips {
				if !publicIP(ip) {
					return nil, ErrFetch
				}
			}
			// Не резолвим домен повторно после проверки (защита от DNS rebinding).
			for _, ip := range ips {
				conn, err := dialer.DialContext(ctx, network, net.JoinHostPort(ip.String(), port))
				if err == nil {
					return conn, nil
				}
			}
			return nil, ErrFetch
		},
		TLSHandshakeTimeout: 5 * time.Second, ResponseHeaderTimeout: 10 * time.Second,
		MaxResponseHeaderBytes: 64 << 10, DisableKeepAlives: true,
	}
	return &Fetcher{client: &http.Client{Transport: transport, Timeout: 20 * time.Second,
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
		return Article{}, fetchError{}
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return Article{}, fetchError{}
	}
	contentType, _, err := mime.ParseMediaType(resp.Header.Get("Content-Type"))
	if err != nil || (contentType != "text/html" && contentType != "text/plain") {
		return Article{}, fetchError{}
	}
	raw, err := io.ReadAll(io.LimitReader(resp.Body, (2<<20)+1))
	if err != nil || len(raw) > 2<<20 {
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
	} else {
		article.Title, article.Text, err = extractHTML(reader)
		if err != nil {
			return Article{}, fetchError{}
		}
	}
	if len(article.Text) < 40 || len(article.Text) > 60_000 {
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
