package newsparser

import (
	"encoding/json"
	"io"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/snapshot"
)

// ExportML is an explicit adapter: no full-body extra field is sent to the strict ML v1 contract.
// CSV remains the full-text source of truth; existing annotated snapshots are never overwritten.
func ExportML(path string, records []Record, opts Options) (written, skipped int, err error) {
	err = atomicWrite(path, func(out io.Writer) error {
		encoder := json.NewEncoder(out)
		encoder.SetEscapeHTML(false)
		for _, r := range records {
			if r.PublishedAt.Before(opts.Since) || r.PublishedAt.After(opts.Until) || (r.DateGuessed && !opts.IncludeUndated) {
				continue
			}
			if utf8.RuneCountInString(r.Title) > 2000 || len(r.URL) > 4096 || len(r.Categories) > 100 {
				skipped++
				continue
			}
			valid := true
			for _, category := range r.Categories {
				if utf8.RuneCountInString(category) > 1000 || strings.TrimSpace(category) == "" {
					valid = false
				}
			}
			if !valid {
				skipped++
				continue
			}
			lead := []rune(snapshot.Lead(r.Body))
			// Legacy snapshot.Lead may append an ellipsis after its 500-rune prefix.
			if len(lead) > 500 {
				lead = lead[:500]
			}
			row := snapshot.News{ID: r.ID, SourceID: r.SourceID, URL: r.URL, Title: r.Title, Lead: string(lead), PublishedAt: r.PublishedAt.UTC(), DateGuessed: r.DateGuessed, Categories: r.Categories}
			if r.Lang == "ru" || r.Lang == "en" {
				row.Lang = r.Lang
			}
			if err := encoder.Encode(row); err != nil {
				return err
			}
			written++
		}
		return nil
	})
	return written, skipped, err
}

func WriteReport(path string, report Report) error {
	return atomicWrite(path, func(out io.Writer) error {
		enc := json.NewEncoder(out)
		enc.SetIndent("", "  ")
		return enc.Encode(report)
	})
}

// ParseUntil accepts an explicit reproducible anchor, while the usual CLI anchors at now.
func ParseUntil(value string, now time.Time) (time.Time, error) {
	if value == "" {
		return now.UTC(), nil
	}
	at, err := time.Parse(time.RFC3339, value)
	return at.UTC(), err
}
