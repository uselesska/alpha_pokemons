// Package newsparser collects full publications into a local CSV dataset with stable publication identities.
// It does not connect to PostgreSQL or call an LLM.
package newsparser

import (
	"crypto/sha256"
	"encoding/csv"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode/utf8"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/normalize"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mlinput"
)

type Record struct {
	ID, SourceID, SourceName, Publisher, URL, ResolvedURL, GUID string
	Title, Body, Author, Lang                                   string
	Categories                                                  []string
	PublishedAt, FetchedAt                                      time.Time
	DateGuessed                                                 bool
	TextOrigin, FetchError, ContentHash                         string
}

func (r Record) FullTextInput() mlinput.News {
	return mlinput.News{SchemaVersion: "news-fulltext/1", ID: r.ID, SourceID: r.SourceID, URL: r.URL, Title: r.Title, Body: r.Body, PublishedAt: r.PublishedAt,
		DateGuessed: r.DateGuessed, Lang: r.Lang, Author: r.Author, Categories: r.Categories, TextOrigin: r.TextOrigin, FetchError: r.FetchError}
}

var csvHeader = []string{"id", "source_id", "source_name", "publisher", "url", "resolved_url", "guid", "title", "body", "published_at", "date_guessed", "lang", "author", "categories", "fetched_at", "text_origin", "fetch_error", "content_hash"}

type Store struct {
	mu                  sync.Mutex
	path                string
	rows                []Record
	byURL, byID, byGUID map[string]int
	closed              bool
}

// NewBuffer provides the same identity/upgrade rules for a non-file backend.
// Persistence is supplied by the backend; calling Save on the buffer is an error.
func NewBuffer(records []Record) *Store {
	s := &Store{byURL: map[string]int{}, byID: map[string]int{}, byGUID: map[string]int{}}
	s.rows = slices.Clone(records)
	for i := range s.rows {
		s.index(i)
	}
	return s
}

// Open holds an exclusive lock until Close, preventing concurrent read/modify/write data loss.
func Open(path string) (*Store, error) {
	abs, err := filepath.Abs(path)
	if err != nil {
		return nil, err
	}
	if err := os.MkdirAll(filepath.Dir(abs), 0o755); err != nil {
		return nil, err
	}
	lock, err := os.OpenFile(abs+".lock", os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
	if err != nil {
		return nil, fmt.Errorf("CSV lock %s.lock (another parser may be running): %w", abs, err)
	}
	_, writeErr := fmt.Fprintf(lock, "pid=%d started=%s\n", os.Getpid(), time.Now().UTC().Format(time.RFC3339))
	closeErr := lock.Close()
	if err := errors.Join(writeErr, closeErr); err != nil {
		_ = os.Remove(abs + ".lock")
		return nil, err
	}
	s := &Store{path: abs, byURL: map[string]int{}, byID: map[string]int{}, byGUID: map[string]int{}}
	if err := s.load(nil); err != nil {
		_ = s.Close()
		return nil, err
	}
	return s, nil
}

func (s *Store) Close() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.closed {
		return nil
	}
	s.closed = true
	if s.path == "" {
		return nil
	}
	return os.Remove(s.path + ".lock")
}

func (s *Store) index(i int) {
	r := s.rows[i]
	s.byID[r.ID], s.byURL[r.URL] = i, i
	if r.ResolvedURL != "" {
		s.byURL[r.ResolvedURL] = i
	}
	if r.GUID != "" {
		s.byGUID[r.SourceID+"\x00"+r.GUID] = i
	}
}

func (s *Store) find(sourceID, link, guid string) (int, bool) {
	if i, ok := s.byURL[link]; ok {
		return i, true
	}
	if guid != "" {
		i, ok := s.byGUID[sourceID+"\x00"+guid]
		return i, ok
	}
	return 0, false
}

func (s *Store) Lookup(sourceID, link, guid string) (Record, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	i, ok := s.find(sourceID, link, guid)
	if !ok {
		return Record{}, false
	}
	return s.rows[i], true
}

// Put never duplicates identity. A previously incomplete record may be upgraded in place.
func (s *Store) Put(r Record) string {
	s.mu.Lock()
	defer s.mu.Unlock()
	i, ok := s.find(r.SourceID, r.URL, r.GUID)
	if !ok && r.ResolvedURL != "" {
		i, ok = s.byURL[r.ResolvedURL]
	}
	if !ok {
		i, ok = s.byID[r.ID]
	}
	if ok {
		old := s.rows[i]
		if r.SourceID != old.SourceID || (old.TextOrigin == "article" && r.TextOrigin != "article") ||
			(r.TextOrigin != old.TextOrigin && r.TextOrigin != "article" && len(r.Body) <= len(old.Body)) {
			return "known"
		}
		if r.DateGuessed {
			r.PublishedAt, r.DateGuessed = old.PublishedAt, old.DateGuessed
		}
		if r.TextOrigin == old.TextOrigin && r.Body == old.Body && r.Title == old.Title && r.PublishedAt.Equal(old.PublishedAt) &&
			r.DateGuessed == old.DateGuessed && r.Author == old.Author && r.Lang == old.Lang &&
			slices.Equal(r.Categories, old.Categories) && r.FetchError == old.FetchError && r.ResolvedURL == old.ResolvedURL {
			// Refresh the successful revalidation time without creating an ML version.
			if r.FetchedAt.After(old.FetchedAt) && r.TextOrigin == "article" {
				s.rows[i].FetchedAt = r.FetchedAt
				return "refreshed"
			}
			return "known"
		}
		// Keep the publication identity when the source changes a redirect or its GUID.
		r.ID, r.SourceID, r.SourceName, r.Publisher, r.URL, r.GUID = old.ID, old.SourceID, old.SourceName, old.Publisher, old.URL, old.GUID
		if old.ResolvedURL != "" && old.ResolvedURL != old.URL && old.ResolvedURL != r.ResolvedURL && s.byURL[old.ResolvedURL] == i {
			delete(s.byURL, old.ResolvedURL)
		}
		s.rows[i] = r
		s.index(i)
		return "updated"
	}
	s.rows = append(s.rows, r)
	s.index(len(s.rows) - 1)
	return "added"
}

// PruneBefore removes only publications strictly older than cutoff and rebuilds
// every identity index from the remaining rows. The cutoff itself is retained.
func (s *Store) PruneBefore(cutoff time.Time) int {
	s.mu.Lock()
	defer s.mu.Unlock()
	before := len(s.rows)
	s.rows = slices.DeleteFunc(s.rows, func(r Record) bool { return r.PublishedAt.Before(cutoff) })
	s.byURL, s.byID, s.byGUID = map[string]int{}, map[string]int{}, map[string]int{}
	for i := range s.rows {
		s.index(i)
	}
	return before - len(s.rows)
}

func (s *Store) Records() []Record {
	s.mu.Lock()
	defer s.mu.Unlock()
	rows := slices.Clone(s.rows)
	for i := range rows {
		rows[i].Categories = slices.Clone(rows[i].Categories)
	}
	return rows
}

func (s *Store) Save() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.closed {
		return errors.New("CSV store is closed")
	}
	if s.path == "" {
		return errors.New("buffer has no file persistence")
	}
	return atomicWrite(s.path, func(out io.Writer) error {
		w := csv.NewWriter(out)
		if err := w.Write(csvHeader); err != nil {
			return err
		}
		for _, r := range s.rows {
			categories, err := json.Marshal(r.Categories)
			if err != nil {
				return err
			}
			if err := w.Write([]string{r.ID, r.SourceID, r.SourceName, r.Publisher, r.URL, r.ResolvedURL, r.GUID, r.Title, r.Body,
				r.PublishedAt.UTC().Format(time.RFC3339Nano), strconv.FormatBool(r.DateGuessed), r.Lang, r.Author, string(categories),
				r.FetchedAt.UTC().Format(time.RFC3339Nano), r.TextOrigin, r.FetchError, r.ContentHash}); err != nil {
				return err
			}
		}
		w.Flush()
		return w.Error()
	})
}

// ReadImport reads a snapshot without rewriting it. Only recoverable record errors
// are skipped; damaged quoting can obscure record boundaries and stops the import.
func ReadImport(path string, reject func(int, error)) ([]Record, error) {
	s := NewBuffer(nil)
	s.path = path
	err := s.load(reject)
	return s.Records(), err
}

func (s *Store) load(reject func(int, error)) error {
	f, err := os.Open(s.path)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil {
		return err
	}
	defer f.Close()
	r := csv.NewReader(f)
	header, err := r.Read()
	if err == io.EOF {
		return nil
	}
	if err != nil {
		return err
	}
	header[0] = strings.TrimPrefix(header[0], "\ufeff")
	if !slices.Equal(header, csvHeader) {
		return fmt.Errorf("%s: incompatible CSV header; refusing to overwrite an unrelated dataset", s.path)
	}
	for row := 2; ; row++ {
		fields, err := r.Read()
		if err == io.EOF {
			return nil
		}
		if err != nil {
			if reject != nil && errors.Is(err, csv.ErrFieldCount) {
				reject(row, err)
				continue
			}
			return fmt.Errorf("CSV row %d: %w", row, err)
		}
		rec, err := s.decode(fields)
		if err == nil && reject != nil {
			err = rec.FullTextInput().Validate()
		}
		if err != nil {
			if reject == nil {
				return fmt.Errorf("CSV row %d: %w", row, err)
			}
			reject(row, err)
			continue
		}
		s.rows = append(s.rows, rec)
		s.index(len(s.rows) - 1)
	}
}

func (s *Store) decode(fields []string) (Record, error) {
	for _, value := range fields {
		if !utf8.ValidString(value) {
			return Record{}, fmt.Errorf("invalid UTF-8")
		}
	}
	p, pe := time.Parse(time.RFC3339Nano, fields[9])
	guessed, ge := strconv.ParseBool(fields[10])
	fetched, fe := time.Parse(time.RFC3339Nano, fields[14])
	var categories []string
	ce := json.Unmarshal([]byte(fields[13]), &categories)
	u, ue := normalize.CanonicalURL(nil, fields[4])
	if errors.Join(pe, ge, fe, ce, ue) != nil || fields[0] != ingest.NewsID(fields[1], u) || fields[7] == "" || u != fields[4] {
		return Record{}, fmt.Errorf("invalid identity, timestamp or categories")
	}
	rec := Record{ID: fields[0], SourceID: fields[1], SourceName: fields[2], Publisher: fields[3], URL: u, ResolvedURL: fields[5], GUID: fields[6], Title: fields[7], Body: fields[8],
		PublishedAt: p.UTC(), DateGuessed: guessed, Lang: fields[11], Author: fields[12], Categories: categories, FetchedAt: fetched.UTC(), TextOrigin: fields[15], FetchError: fields[16], ContentHash: fields[17]}
	if rec.ContentHash != hashBody(rec.Body) {
		return Record{}, fmt.Errorf("body checksum mismatch")
	}
	if _, exists := s.byID[rec.ID]; exists {
		return Record{}, fmt.Errorf("duplicate id")
	}
	if _, exists := s.byURL[rec.URL]; exists {
		return Record{}, fmt.Errorf("duplicate URL")
	}
	return rec, nil
}

func hashBody(body string) string {
	sum := sha256.Sum256([]byte(body))
	return hex.EncodeToString(sum[:])
}

func atomicWrite(path string, write func(io.Writer) error) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	f, err := os.CreateTemp(filepath.Dir(path), ".parser-*")
	if err != nil {
		return err
	}
	defer func() { _ = f.Close(); _ = os.Remove(f.Name()) }()
	if err := f.Chmod(0o600); err != nil {
		return err
	}
	if err := write(f); err != nil {
		return err
	}
	if err := f.Sync(); err != nil {
		return err
	}
	if err := f.Close(); err != nil {
		return err
	}
	return os.Rename(f.Name(), path)
}
