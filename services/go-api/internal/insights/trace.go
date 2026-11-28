package insights

import (
	"context"
	"encoding/json"
	"fmt"
	"time"
)

// TraceStore — трасса агента, собравшего карточку: панель «Как получен вывод» (критерий 12).
// Postgres — storage.Insights (agent_traces, agent_trace_steps), моки — internal/mockdata.
type TraceStore interface {
	// Trace — трасса карточки компании companyID в интерпретации для роли role. Нет карточки — ErrNotFound.
	Trace(ctx context.Context, companyID, role, insightID string) (Trace, error)
}

// Trace — ответ GET /insights/{insight_id}/trace (InsightTrace в contracts/openapi/public-api.yaml).
type Trace struct {
	InsightID        string            `json:"insight_id"`
	TraceID          string            `json:"trace_id"`
	DataSource       string            `json:"data_source"` // agent | demo_fixture | restored_batch
	Status           string            `json:"status"`      // running | completed | failed
	Outcome          *string           `json:"outcome"`
	StartedAt        time.Time         `json:"started_at,omitzero"`
	FinishedAt       *time.Time        `json:"finished_at"`
	Plan             []string          `json:"plan"`
	Steps            []TraceStep       `json:"steps"`
	CriticIterations int               `json:"critic_iterations"`
	Usage            Usage             `json:"usage"`
	Sources          []json.RawMessage `json:"sources"`  // источники карточки как есть
	Features         []json.RawMessage `json:"features"` // relevance.matched_features карточки как есть
}

// Источник данных трассы.
const (
	TraceFromAgent   = "agent"
	TraceFromBatch   = "restored_batch"
	TraceFromFixture = "demo_fixture"
)

// TraceStep — шаг агента без сырых аргументов и ответов инструментов.
type TraceStep struct {
	Seq         int       `json:"seq"`
	Stage       string    `json:"stage"`
	Name        string    `json:"name"`
	Status      string    `json:"status"`
	Summary     *string   `json:"summary"`
	SourceIDs   []string  `json:"source_ids"`
	FeatureRefs []string  `json:"feature_refs"`
	Model       *string   `json:"model"`
	DurationMS  *int      `json:"duration_ms"`
	StartedAt   time.Time `json:"started_at,omitzero"`
}

// Usage — расход LLM за прогон (Usage в contracts/schemas/agent-event.schema.json).
type Usage struct {
	PromptTokens     int64    `json:"prompt_tokens"`
	CompletionTokens int64    `json:"completion_tokens"`
	CostRUB          *float64 `json:"cost_rub"`
}

// Card — поля полной карточки, нужные трассе и чату: источники, признаки и утверждения.
type Card struct {
	ID            string
	TraceID       string
	Headline      string
	CreatedAt     time.Time
	Sources       []CardSource
	Features      []CardFeature
	WhyItMatters  []Claim
	Risks         []Claim
	Opportunities []Claim
	Actions       []Claim
	BankView      []Claim
	Facts         []Claim
}

type CardSource struct {
	ID    string
	Type  string // news | alfa | profile | graph
	Title string
	Raw   json.RawMessage
}

type CardFeature struct {
	Ref   string
	Label string
	Raw   json.RawMessage
}

// Claim — утверждение в форме Claim из insight.schema.json: у действий лишние поля отбрасываются,
// поэтому из него можно собрать ответ чата.
type Claim struct {
	Kind        string   `json:"kind"`
	Text        string   `json:"text"`
	SourceIDs   []string `json:"source_ids"`
	FeatureRefs []string `json:"feature_refs"`
}

// ParseCard разбирает полную карточку.
func ParseCard(raw json.RawMessage) (Card, error) {
	var c struct {
		ID        string    `json:"id"`
		TraceID   string    `json:"trace_id"`
		Headline  string    `json:"headline"`
		CreatedAt time.Time `json:"created_at"`
		Event     struct {
			Facts []Claim `json:"facts"`
		} `json:"event"`
		Relevance struct {
			MatchedFeatures []json.RawMessage `json:"matched_features"`
		} `json:"relevance"`
		WhyItMatters  []Claim           `json:"why_it_matters"`
		Risks         []Claim           `json:"risks"`
		Opportunities []Claim           `json:"opportunities"`
		Actions       []Claim           `json:"actions"`
		BankView      []Claim           `json:"bank_view"`
		Sources       []json.RawMessage `json:"sources"`
	}
	if err := json.Unmarshal(raw, &c); err != nil {
		return Card{}, fmt.Errorf("карточка не по контракту: %w", err)
	}
	out := Card{
		ID: c.ID, TraceID: c.TraceID, Headline: c.Headline, CreatedAt: c.CreatedAt, Facts: c.Event.Facts,
		WhyItMatters: c.WhyItMatters, Risks: c.Risks, Opportunities: c.Opportunities, Actions: c.Actions, BankView: c.BankView,
	}
	for _, s := range c.Sources {
		var src struct{ ID, Type, Title string }
		if err := json.Unmarshal(s, &src); err != nil {
			return Card{}, fmt.Errorf("источник карточки: %w", err)
		}
		out.Sources = append(out.Sources, CardSource{ID: src.ID, Type: src.Type, Title: src.Title, Raw: s})
	}
	for _, f := range c.Relevance.MatchedFeatures {
		var feat struct{ Ref, Label string }
		if err := json.Unmarshal(f, &feat); err != nil {
			return Card{}, fmt.Errorf("признак карточки: %w", err)
		}
		out.Features = append(out.Features, CardFeature{Ref: feat.Ref, Label: feat.Label, Raw: f})
	}
	return out, nil
}

// SourceIDs — id источников карточки.
func (c Card) SourceIDs() map[string]bool {
	ids := map[string]bool{}
	for _, s := range c.Sources {
		ids[s.ID] = true
	}
	return ids
}

// FeatureRefs — признаки компании из relevance.matched_features.
func (c Card) FeatureRefs() map[string]bool {
	refs := map[string]bool{}
	for _, f := range c.Features {
		refs[f.Ref] = true
	}
	return refs
}

// Evidence — источники и признаки карточки для ответа трассы.
func (c Card) Evidence() (sources, features []json.RawMessage) {
	sources, features = []json.RawMessage{}, []json.RawMessage{}
	for _, s := range c.Sources {
		sources = append(sources, s.Raw)
	}
	for _, f := range c.Features {
		features = append(features, f.Raw)
	}
	return sources, features
}
