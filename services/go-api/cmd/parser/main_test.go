package main

import (
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
)

func TestCSVCommandRunsWithoutDatabase(t *testing.T) {
	t.Setenv("DATABASE_URL", "")
	t.Setenv("PARSER_STORAGE", "csv")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = io.WriteString(w, `<rss><channel><title>Empty feed</title></channel></rss>`)
	}))
	defer server.Close()
	dir := t.TempDir()
	config := filepath.Join(dir, "sources.yaml")
	data := fmt.Sprintf("sources:\n  - id: test\n    name: Test\n    publisher: Test\n    kind: media\n    url: %s\n", server.URL)
	if err := os.WriteFile(config, []byte(data), 0o600); err != nil {
		t.Fatal(err)
	}
	oldArgs := os.Args
	t.Cleanup(func() { os.Args = oldArgs })
	output := filepath.Join(dir, "news.csv")
	os.Args = []string{"parser", "-sources", config, "-output", output, "-period", "week", "-request-delay", "0"}
	if err := run(); err != nil {
		t.Fatal(err)
	}
	for _, path := range []string{output, filepath.Join(dir, "news.ml.jsonl"), output + ".report.json"} {
		if _, err := os.Stat(path); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := os.Stat(output + ".lock"); !os.IsNotExist(err) {
		t.Fatal("command leaked CSV lock")
	}
	os.Args = []string{"parser", "-sources", config, "-output", output, "-ml-output", output + ".report.json"}
	if err := run(); err == nil {
		t.Fatal("ML/report output collision accepted")
	}
}
