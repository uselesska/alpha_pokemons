package mlinput

import (
	"bytes"
	"encoding/json"
	"strings"
	"testing"
	"time"
)

func TestFullTextAndStableRepresentation(t *testing.T) {
	n := News{SchemaVersion: "news-fulltext/1", ID: "test_0123456789ab", SourceID: "test", URL: "https://example.com/news", Title: strings.Repeat("я", 2500), Body: strings.Repeat("Полная статья\n", 20000), PublishedAt: time.Date(2026, 10, 24, 12, 0, 0, 0, time.FixedZone("MSK", 10800)), TextOrigin: "article"}
	raw, err := n.JSON()
	if err != nil {
		t.Fatal(err)
	}
	var actual News
	if err := json.Unmarshal(raw, &actual); err != nil {
		t.Fatal(err)
	}
	if actual.Title != n.Title || actual.Body != n.Body {
		t.Fatal("full text was truncated")
	}
	n.PublishedAt = n.PublishedAt.UTC()
	n.Categories = []string{}
	same, err := n.JSON()
	if err != nil || !bytes.Equal(raw, same) {
		t.Fatal("equivalent inputs have different hashes")
	}
	n.Body += "Changed"
	changed, _ := n.JSON()
	if Hash(raw) == Hash(changed) {
		t.Fatal("text change does not invalidate input")
	}
}

func TestProfileHashPreservesNumbersAndFieldOrder(t *testing.T) {
	a, err := ProfileJSON("U_1", json.RawMessage(`{"company_id":"U_1","raw":{"amount":9007199254740993,"name":"A"}}`))
	if err != nil {
		t.Fatal(err)
	}
	b, err := ProfileJSON("U_1", json.RawMessage(`{"raw":{"name":"A","amount":9007199254740993},"company_id":"U_1"}`))
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(a, b) || !bytes.Contains(a, []byte("9007199254740993")) {
		t.Fatal("profile canonicalization changed data")
	}
	for _, raw := range []string{`null`, `[]`, `{"company_id":"U_2"}`, `{"company_id":"U_1"} null`} {
		if _, err := ProfileJSON("U_1", json.RawMessage(raw)); err == nil {
			t.Fatalf("invalid profile accepted: %s", raw)
		}
	}
}
