package httpapi

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
)

func TestBankPDFRequiresSessionAndCatalogEntry(t *testing.T) {
	dir := t.TempDir()
	catalog := `{"items":[{"id":"key_rate","file":"report.pdf"},{"id":"missing","file":"missing.pdf"}]}`
	pdf := "%PDF-1.7\n"
	for name, data := range map[string]string{
		"catalog.json": catalog,
		"report.pdf":   pdf,
		"other.pdf":    pdf,
	} {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
	}
	sources, err := OpenBankPDFs(dir)
	if err != nil {
		t.Fatal(err)
	}
	defer sources.Close()

	for _, tc := range []struct {
		name   string
		docID  string
		auth   fixedAuth
		status int
	}{
		{"authorized PDF", "key_rate", fixedAuth{}, http.StatusOK},
		{"anonymous PDF", "key_rate", fixedAuth{err: auth.ErrUnauthorized}, http.StatusUnauthorized},
		{"unknown id", "other.pdf", fixedAuth{}, http.StatusNotFound},
		{"missing file", "missing", fixedAuth{}, http.StatusNotFound},
	} {
		t.Run(tc.name, func(t *testing.T) {
			router := NewRouter(Deps{BankPDFs: sources, Auth: tc.auth})
			for _, method := range []string{http.MethodGet, http.MethodHead} {
				res := httptest.NewRecorder()
				router.ServeHTTP(res, httptest.NewRequest(method, "/research/documents/"+tc.docID+"/pdf", nil))
				if res.Code != tc.status {
					t.Fatalf("%s status = %d, want %d: %s", method, res.Code, tc.status, res.Body.String())
				}
				if tc.status == http.StatusOK {
					wantBody := pdf
					if method == http.MethodHead {
						wantBody = ""
					}
					if res.Header().Get("Content-Type") != "application/pdf" ||
						res.Header().Get("Cache-Control") != "no-store" || res.Body.String() != wantBody {
						t.Fatalf("unexpected %s PDF response: %v, %q", method, res.Header(), res.Body.String())
					}
				}
			}
		})
	}
}

func TestBankPDFHeadWhenHostingDisabled(t *testing.T) {
	router := NewRouter(Deps{Auth: fixedAuth{}})
	res := httptest.NewRecorder()
	router.ServeHTTP(res, httptest.NewRequest(http.MethodHead, "/research/documents/key_rate/pdf", nil))
	if res.Code != http.StatusNotFound {
		t.Fatalf("status = %d, want %d", res.Code, http.StatusNotFound)
	}
}
