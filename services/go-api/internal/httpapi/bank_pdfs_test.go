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
			res := httptest.NewRecorder()
			router.ServeHTTP(res, httptest.NewRequest(http.MethodGet, "/research/documents/"+tc.docID+"/pdf", nil))
			if res.Code != tc.status {
				t.Fatalf("status = %d, want %d: %s", res.Code, tc.status, res.Body.String())
			}
			if tc.status == http.StatusOK &&
				(res.Header().Get("Content-Type") != "application/pdf" ||
					res.Header().Get("Cache-Control") != "no-store" || res.Body.String() != pdf) {
				t.Fatalf("unexpected PDF response: %v, %q", res.Header(), res.Body.String())
			}
		})
	}
}
