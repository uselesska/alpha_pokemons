package aiclient

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// Валидация карточки на стороне Go — последний рубеж перед лентой: те же правила, что в pydantic-моделях py-ai
// (tests/unit/test_insight_schema.py), но через сгенерированную JSON Schema плюс ссылочную проверку.

var contracts = filepath.Join("..", "..", "..", "..", "contracts")

func schemaClient(t *testing.T) *Client {
	t.Helper()
	c, err := New("http://py-ai:8000", filepath.Join(contracts, "schemas", "insight.schema.json"))
	if err != nil {
		t.Fatal(err)
	}
	return c
}

func TestAllFixturesPassGoValidation(t *testing.T) {
	c := schemaClient(t)
	paths, _ := filepath.Glob(filepath.Join(contracts, "fixtures", "insights", "*.json"))
	if len(paths) < 3 {
		t.Fatalf("фикстур %d", len(paths))
	}
	for _, p := range paths {
		raw, err := os.ReadFile(p)
		if err != nil {
			t.Fatal(err)
		}
		if err := c.validateCard(raw); err != nil {
			t.Errorf("%s: %v", filepath.Base(p), err)
		}
	}
}

func TestInsightValidationRejects(t *testing.T) {
	c := schemaClient(t)
	raw, err := os.ReadFile(filepath.Join(contracts, "fixtures", "insights", "U_9000001__key_rate.json"))
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name   string
		mutate func(card map[string]any)
	}{
		// Происхождение утверждений (критерии 3 и 4): факт без источника, позиция банка без материала банка.
		{"fact without source", func(c map[string]any) { at(c, "event", "facts", 0)["source_ids"] = []any{} }},
		{"claim fact without source", func(c map[string]any) { at(c, "why_it_matters", 1)["source_ids"] = []any{} }},
		{"alfa_view without alfa source", func(c map[string]any) { at(c, "why_it_matters", 0)["kind"] = "alfa_view" }},
		{"bank_view relabeled as ai", func(c map[string]any) { at(c, "bank_view", 0)["kind"] = "ai_inference" }},
		{"unknown claim kind", func(c map[string]any) { at(c, "risks", 0)["kind"] = "opinion" }},
		// Ссылочная целостность — то, чего JSON Schema не умеет.
		{"dangling source_id", func(c map[string]any) {
			at(c, "risks", 0)["source_ids"] = []any{"news:not_in_sources"}
		}},
		{"dangling feature_ref", func(c map[string]any) {
			at(c, "actions", 0)["feature_refs"] = []any{"CL_PRODUCT_DEP_MARK"}
		}},
		{"duplicate source", func(c map[string]any) {
			c["sources"] = append(c["sources"].([]any), at(c, "sources", 0))
		}},
		// Форматы и границы.
		{"bad source id", func(c map[string]any) {
			at(c, "why_it_matters", 0)["source_ids"] = []any{"web:812"}
		}},
		{"alfa id without page", func(c map[string]any) {
			at(c, "bank_view", 0)["source_ids"] = []any{"alfa:key_rate_0911"}
		}},
		{"score above 1", func(c map[string]any) { at(c, "impact")["score"] = 1.2 }},
		{"negative relevance", func(c map[string]any) { at(c, "relevance")["score"] = -0.1 }},
		{"unknown role", func(c map[string]any) { c["role"] = "admin" }},
		{"bad company id", func(c map[string]any) { c["company_id"] = "9000001" }},
		{"schema version", func(c map[string]any) { c["schema_version"] = "2.0" }},
		{"headline too long", func(c map[string]any) { c["headline"] = strings.Repeat("а", 201) }},
		{"bad date", func(c map[string]any) { c["created_at"] = "вчера" }},
		{"extra field", func(c map[string]any) { at(c, "impact")["color"] = "red" }},
		{"missing trace", func(c map[string]any) { delete(c, "trace_id") }},
		{"no sources", func(c map[string]any) { c["sources"] = []any{} }},
		{"no facts", func(c map[string]any) { at(c, "event")["facts"] = []any{} }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var card map[string]any
			if err := json.Unmarshal(raw, &card); err != nil {
				t.Fatal(err)
			}
			tc.mutate(card)
			mutated, err := json.Marshal(card)
			if err != nil {
				t.Fatal(err)
			}
			if c.validateCard(mutated) == nil {
				t.Fatal("испорченная карточка принята")
			}
		})
	}
}

// at — вложенный объект карточки по пути из ключей и индексов.
func at(v any, path ...any) map[string]any {
	for _, p := range path {
		switch k := p.(type) {
		case string:
			v = v.(map[string]any)[k]
		case int:
			v = v.([]any)[k]
		}
	}
	return v.(map[string]any)
}
