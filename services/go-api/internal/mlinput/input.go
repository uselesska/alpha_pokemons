// Package mlinput defines full-text input for the new recommendation pipeline.
// It does not silently alter the legacy ML title+lead contract.
package mlinput

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"net/url"
	"regexp"
	"strings"
	"time"
	"unicode/utf8"
)

var newsID = regexp.MustCompile(`^[a-z][a-z0-9_]*_[0-9a-f]{12}$`)
var sourceID = regexp.MustCompile(`^[a-z][a-z0-9_]{0,63}$`)
var CompanyID = regexp.MustCompile(`^U_[0-9]+$`)

type News struct {
	SchemaVersion string    `json:"schema_version"`
	ID            string    `json:"id"`
	SourceID      string    `json:"source_id"`
	URL           string    `json:"url"`
	Title         string    `json:"title"`
	Body          string    `json:"body"`
	PublishedAt   time.Time `json:"published_at"`
	DateGuessed   bool      `json:"date_guessed"`
	Lang          string    `json:"lang,omitempty"`
	Author        string    `json:"author,omitempty"`
	Categories    []string  `json:"categories"`
	TextOrigin    string    `json:"text_origin"`
	FetchError    string    `json:"fetch_error,omitempty"`
}

func (n News) Validate() error {
	u, err := url.Parse(n.URL)
	if err != nil || (u.Scheme != "https" && u.Scheme != "http") || u.Hostname() == "" || u.User != nil {
		return errors.New("invalid news URL")
	}
	if n.SchemaVersion != "news-fulltext/1" || !newsID.MatchString(n.ID) || !sourceID.MatchString(n.SourceID) || !strings.HasPrefix(n.ID, n.SourceID+"_") || strings.TrimSpace(n.Title) == "" || n.PublishedAt.IsZero() || n.PublishedAt.UTC().Year() < 1 || n.PublishedAt.UTC().Year() > 9999 {
		return errors.New("invalid full-text news input")
	}
	if n.Lang != "" && n.Lang != "ru" && n.Lang != "en" {
		return errors.New("invalid news language")
	}
	switch n.TextOrigin {
	case "unknown", "article", "feed_content", "feed_summary", "title_only":
	default:
		return errors.New("invalid text origin")
	}
	// PostgreSQL text and JSONB require valid UTF-8 without NUL.
	for _, value := range append([]string{n.Title, n.Body, n.URL, n.Author, n.FetchError}, n.Categories...) {
		if !utf8.ValidString(value) || strings.IndexByte(value, 0) >= 0 {
			return errors.New("invalid UTF-8 or NUL in publication text")
		}
	}
	return nil
}

// JSON keeps full title/body, and fixes date/category representation for stable hashes.
func (n News) JSON() ([]byte, error) {
	if err := n.Validate(); err != nil {
		return nil, err
	}
	n.PublishedAt = n.PublishedAt.UTC()
	if n.Categories == nil {
		n.Categories = []string{}
	}
	return json.Marshal(n)
}

// ProfileJSON canonicalizes JSON objects without rounding large financial numbers.
func ProfileJSON(companyID string, raw json.RawMessage) ([]byte, error) {
	if !CompanyID.MatchString(companyID) {
		return nil, errors.New("invalid company ID")
	}
	var profile map[string]json.RawMessage
	if err := json.Unmarshal(raw, &profile); err != nil || profile == nil {
		return nil, errors.New("profile must be a JSON object")
	}
	var actual string
	if err := json.Unmarshal(profile["company_id"], &actual); err != nil || actual != companyID {
		return nil, errors.New("profile company mismatch")
	}
	// Decode using UseNumber: 9007199254740993 must never become a float64.
	var value any
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.UseNumber()
	if err := decoder.Decode(&value); err != nil {
		return nil, err
	}
	return json.Marshal(value)
}

func Hash(raw []byte) string {
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:])
}
