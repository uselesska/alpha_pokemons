package newsparser

import (
	"errors"
	"io"
	"os"
	"path/filepath"
	"slices"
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

func TestPublicationMetadataCorrections(t *testing.T) {
	now := time.Now().UTC()
	old := Record{ID: "test_0123456789ab", SourceID: "test", URL: "https://example.org/news",
		ResolvedURL: "https://example.org/old", GUID: "guid", Title: "News", Body: "Body", Author: "Old author",
		Lang: "ru", Categories: []string{"old"}, TextOrigin: "article", PublishedAt: now, FetchedAt: now}
	for _, field := range []string{"author", "categories", "lang", "fetch_error", "resolved_url"} {
		t.Run(field, func(t *testing.T) {
			s := NewBuffer([]Record{old})
			r := old
			r.FetchedAt = now.Add(time.Hour)
			switch field {
			case "author":
				r.Author = "Corrected author"
			case "categories":
				r.Categories = []string{"new"}
			case "lang":
				r.Lang = "en"
			case "fetch_error":
				r.FetchError = "corrected diagnostic"
			case "resolved_url":
				r.ResolvedURL = "https://example.org/new"
			}
			if got := s.Put(r); got != "updated" {
				t.Fatalf("metadata correction: %s", got)
			}
			got, ok := s.Lookup(old.SourceID, old.URL, old.GUID)
			if !ok || got.Author != r.Author || !slices.Equal(got.Categories, r.Categories) || got.Lang != r.Lang ||
				got.FetchError != r.FetchError || got.ResolvedURL != r.ResolvedURL || got.ID != old.ID || got.URL != old.URL {
				t.Fatalf("correction or identity lost: %+v", got)
			}
			if field == "resolved_url" {
				if _, ok := s.Lookup(old.SourceID, old.ResolvedURL, ""); ok {
					t.Fatal("old redirect still resolves to publication")
				}
				if _, ok := s.Lookup(old.SourceID, r.ResolvedURL, ""); !ok {
					t.Fatal("new redirect missing from index")
				}
			}
			if got := s.Put(r); got != "known" {
				t.Fatalf("identical correction not idempotent: %s", got)
			}
		})
	}
	// Omitted and empty categories produce the same normalized ML JSON.
	s := NewBuffer([]Record{{ID: old.ID, SourceID: old.SourceID, URL: old.URL, TextOrigin: "article"}})
	if got := s.Put(Record{ID: old.ID, SourceID: old.SourceID, URL: old.URL, TextOrigin: "article", Categories: []string{}}); got != "known" {
		t.Fatalf("empty categories created a spurious correction: %s", got)
	}
}
