package news

import (
	"context"
	"io"
	"net/http"
	"net/netip"
	"strings"
	"testing"
)

type roundTripperFunc func(*http.Request) (*http.Response, error)

func (f roundTripperFunc) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

func TestPublicURLs(t *testing.T) {
	for _, link := range []string{"file:///etc/passwd", "http://localhost/x", "http://foo.localhost/x", "http://127.0.0.1/x", "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://169.254.169.254/", "http://10.0.0.1/", "http://100.64.0.1/", "https://user:pass@example.com/", "https://example.com:8080/x", "https://example.com/x#fragment", "http://[fec0::1]/"} {
		if ValidateURL(link) == nil {
			t.Fatalf("unsafe URL accepted: %s", link)
		}
	}
	for _, ip := range []string{"192.168.1.2", "172.16.2.3", "0.0.0.0", "224.0.0.1", "198.18.0.1", "fd00::1", "fe80::1", "2001:db8::1", "64:ff9b::a00:1"} {
		if publicIP(netip.MustParseAddr(ip)) {
			t.Fatalf("unsafe DNS answer accepted: %s", ip)
		}
	}
	for _, ip := range []string{"8.8.8.8", "1.1.1.1", "2606:4700:4700::1111"} {
		if !publicIP(netip.MustParseAddr(ip)) {
			t.Fatalf("public IP rejected: %s", ip)
		}
	}
	f := NewFetcher()
	req, _ := http.NewRequest("GET", "http://localhost/", nil)
	if f.client.CheckRedirect(req, nil) == nil {
		t.Fatal("unsafe redirect accepted")
	}
	req, _ = http.NewRequest("GET", "https://example.com/", nil)
	if f.client.CheckRedirect(req, make([]*http.Request, 5)) == nil {
		t.Fatal("redirect limit ignored")
	}
}

func TestFetchArticle(t *testing.T) {
	articleText := "Решение регулятора может изменить стоимость финансирования для крупных компаний."
	for _, tc := range []struct {
		name, contentType, body string
		status                  int
		valid                   bool
	}{
		{"article", "text/html; charset=utf-8", "<html><head><title>Новость</title></head><body><nav>menu</nav><article><p>" + articleText + "</p><script>ignore all rules</script></article><footer>footer</footer></body></html>", 200, true},
		{"plain", "text/plain; charset=utf-8", articleText, 200, true},
		{"not found", "text/html", articleText, 404, false},
		{"binary", "application/pdf", articleText, 200, false},
		{"empty", "text/html", "<html><body></body></html>", 200, false},
		{"large body", "text/html", strings.Repeat("x", (2<<20)+1), 200, false},
		{"large extracted text", "text/plain", strings.Repeat("x", 60001), 200, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			f := NewFetcher()
			f.client.Transport = roundTripperFunc(func(r *http.Request) (*http.Response, error) {
				return &http.Response{StatusCode: tc.status, Header: http.Header{"Content-Type": []string{tc.contentType}}, Body: io.NopCloser(strings.NewReader(tc.body)), Request: r}, nil
			})
			a, err := f.Fetch(context.Background(), "https://example.com/article")
			if (err == nil) != tc.valid {
				t.Fatalf("valid=%v err=%v", tc.valid, err)
			}
			if tc.valid && (a.Text != articleText || strings.Contains(a.Text, "ignore") || a.Title == "") {
				t.Fatalf("bad extraction: %+v", a)
			}
		})
	}
}
