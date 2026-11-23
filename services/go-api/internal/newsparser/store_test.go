package newsparser

import (
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
)

func TestStoreRoundTripLockAndAtomicity(t *testing.T) {
	path := filepath.Join(t.TempDir(), "news.csv")
	s, err := Open(path)
	if err != nil {
		t.Fatal(err)
	}
	if other, err := Open(path); err == nil {
		_ = other.Close()
		t.Fatal("concurrent writer accepted")
	}
	body := strings.Repeat("Статья, \"цитата\"\nСледующий абзац\n", 4000)
	r := Record{ID: ingest.NewsID("test", "https://example.com/news"), SourceID: "test", URL: "https://example.com/news", Title: "Title", Body: body, ContentHash: hashBody(body), PublishedAt: time.Now().UTC(), FetchedAt: time.Now().UTC(), TextOrigin: "article", Categories: []string{"товары, цены", "ставка"}}
	if s.Put(r) != "added" || s.Put(r) != "known" {
		t.Fatal("not idempotent")
	}
	if err := s.Save(); err != nil {
		t.Fatal(err)
	}
	if err := s.Close(); err != nil {
		t.Fatal(err)
	}
	s, err = Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer s.Close()
	if len(s.Records()) != 1 || s.Records()[0].Body != body || s.Records()[0].Categories[0] != "товары, цены" {
		t.Fatal("CSV roundtrip corrupted long text/quotes/newlines")
	}
	before, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	err = atomicWrite(path, func(w io.Writer) error { _, _ = io.WriteString(w, "partial"); return errors.New("disk error") })
	if err == nil {
		t.Fatal("write failure hidden")
	}
	after, _ := os.ReadFile(path)
	if string(before) != string(after) {
		t.Fatal("interrupted write destroyed old CSV")
	}
}

func TestStoreRejectsUnrelatedOrCorruptCSV(t *testing.T) {
	path := filepath.Join(t.TempDir(), "news.csv")
	original := []byte("company_id,revenue\nU_1,1000\n")
	if err := os.WriteFile(path, original, 0o600); err != nil {
		t.Fatal(err)
	}
	if s, err := Open(path); err == nil {
		_ = s.Close()
		t.Fatal("unrelated CSV accepted")
	}
	after, _ := os.ReadFile(path)
	if string(after) != string(original) {
		t.Fatal("unrelated data modified")
	}
	if _, err := os.Stat(path + ".lock"); !errors.Is(err, os.ErrNotExist) {
		t.Fatal("failed open leaked lock")
	}
}

func TestReadImportSkipsBadMiddleRecord(t *testing.T) {
	path := filepath.Join(t.TempDir(), "news.csv")
	s, err := Open(path)
	if err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"one", "two", "three"} {
		link := "https://example.com/" + name
		r := Record{ID: ingest.NewsID("test", link), SourceID: "test", URL: link, Title: name, Body: name, TextOrigin: "article", ContentHash: hashBody(name), PublishedAt: time.Now(), FetchedAt: time.Now()}
		if name == "two" {
			r.ContentHash = "bad checksum"
		}
		s.Put(r)
	}
	if err := s.Save(); err != nil {
		t.Fatal(err)
	}
	if err := s.Close(); err != nil {
		t.Fatal(err)
	}
	var rejected []int
	records, err := ReadImport(path, func(row int, _ error) { rejected = append(rejected, row) })
	if err != nil || len(rejected) != 1 || rejected[0] != 3 || len(records) != 2 || records[0].Title != "one" || records[1].Title != "three" {
		t.Fatalf("records=%v rejected=%v err=%v", records, rejected, err)
	}
}

func TestCorrectionPreservesIdentityAndGoodBody(t *testing.T) {
	old := Record{ID: "test_123456789abc", SourceID: "test", URL: "https://test.ru/one", Title: "Ставка", Body: "15%", TextOrigin: "article"}
	s := NewBuffer([]Record{old})
	r := old
	r.Body = "14%"
	if s.Put(r) != "updated" || s.Put(r) != "known" {
		t.Fatal("revision not idempotent")
	}
	r.TextOrigin = "title_only"
	r.Body = ""
	if s.Put(r) != "known" || s.Records()[0].Body != "14%" {
		t.Fatal("failed refetch replaced the correction")
	}
}
