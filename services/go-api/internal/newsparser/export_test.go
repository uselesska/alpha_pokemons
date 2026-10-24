package newsparser

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
	"unicode/utf8"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
)

func TestExportKeepsHistoryAndHonorsMLContract(t *testing.T) {
	dir := t.TempDir()
	s, err := Open(filepath.Join(dir, "news.csv"))
	if err != nil {
		t.Fatal(err)
	}
	defer s.Close()
	end := time.Date(2026, 10, 23, 12, 0, 0, 0, time.UTC)
	for _, item := range []struct {
		name, title string
		at          time.Time
		guessed     bool
	}{
		{"recent", "Новость", end.Add(-time.Hour), false},
		{"old", "Предыдущая неделя", end.Add(-72 * time.Hour), false},
		{"incompatible", strings.Repeat("я", 2001), end, false},
		{"unknown", "Неизвестна дата", end, true},
	} {
		link := "https://example.com/" + item.name
		body := strings.Repeat("я", 200000)
		s.Put(Record{ID: ingest.NewsID("test", link), SourceID: "test", URL: link, Title: item.title, Body: body, ContentHash: hashBody(body), PublishedAt: item.at, FetchedAt: end, DateGuessed: item.guessed, TextOrigin: "article"})
	}
	if err := s.Save(); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(dir, "input.jsonl")
	written, skipped, err := ExportML(path, s.Records(), Options{Since: end.Add(-24 * time.Hour), Until: end})
	if err != nil || written != 1 || skipped != 1 || len(s.Records()) != 4 {
		t.Fatalf("export altered history or hid incompatible row: %d %d %v", written, skipped, err)
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var row map[string]any
	if err := json.Unmarshal(raw, &row); err != nil {
		t.Fatal(err)
	}
	if utf8.RuneCountInString(row["lead"].(string)) != 500 {
		t.Fatal("single long word exceeded ML Unicode limit")
	}
	if len(s.Records()[0].Body) != 400000 {
		t.Fatal("full CSV body was shortened for ML")
	}
}
