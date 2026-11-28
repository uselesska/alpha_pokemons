// Package insights — карточки инсайтов для ленты и экрана карточки. Карточки собирает агент в py-ai
// по contracts/schemas/insight.schema.json; go-api отдаёт их как есть, не разбирая целиком,
// и строит из них компактные карточки ленты (InsightSummary в contracts/openapi/public-api.yaml).
package insights

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"time"
)

var (
	ErrNotFound  = errors.New("insight not found")
	ErrBadCursor = errors.New("bad cursor")
)

// Store — откуда берутся карточки. Сейчас — фикстуры (internal/mockdata), потом — таблицы инсайтов в Postgres.
type Store interface {
	Feed(ctx context.Context, q FeedQuery) (FeedPage, error)
	// Insight — карточка компании companyID в интерпретации для роли role (JSON по insight.schema.json).
	// Карточка другой компании — ErrNotFound.
	Insight(ctx context.Context, companyID, role, id string) (json.RawMessage, error)
}

// FeedQuery — запрос ленты; CompanyID и Role приходят из токена (Role — с учётом переключателя роли).
type FeedQuery struct {
	CompanyID string
	Role      string
	Impact    string // "" | risk | opportunity
	BankView  bool
	Limit     int
	Cursor    string
}

// FeedPage — ответ GET /feed.
type FeedPage struct {
	CompanyID  string    `json:"company_id"`
	Role       string    `json:"role"`
	Items      []Summary `json:"items"`
	Total      int       `json:"total"`
	NextCursor *string   `json:"next_cursor"`
}

// Impact — бейдж влияния и ключ сортировки ленты.
type Impact struct {
	Basis     string  `json:"basis,omitempty"`
	Direction string  `json:"direction"`
	Level     string  `json:"level"`
	Score     float64 `json:"score"`
}

// MatchesFilter — попадает ли карточка в фильтр ленты; смешанное влияние попадает и в риски, и в возможности.
func (i Impact) MatchesFilter(filter string) bool {
	return filter == "" || i.Direction == filter || i.Direction == "mixed"
}

// Summary — карточка ленты.
type Summary struct {
	ID         string            `json:"id"`
	CompanyID  string            `json:"company_id"`
	Role       string            `json:"role"`
	CreatedAt  time.Time         `json:"created_at"`
	Headline   string            `json:"headline"`
	Impact     Impact            `json:"impact"`
	Event      EventBrief        `json:"event"`
	Relevance  json.RawMessage   `json:"relevance"`
	Highlights []json.RawMessage `json:"highlights"`
	Counts     Counts            `json:"counts"`
	Confidence string            `json:"confidence"`
	TraceID    string            `json:"trace_id"`
}

func (s Summary) HasBankView() bool {
	for _, highlight := range s.Highlights {
		var claim struct {
			Kind string `json:"kind"`
		}
		if json.Unmarshal(highlight, &claim) == nil && claim.Kind == "alfa_view" {
			return true
		}
	}
	return false
}

type EventBrief struct {
	Title       string    `json:"title"`
	EventType   string    `json:"event_type"`
	PublishedAt time.Time `json:"published_at"`
}

type Counts struct {
	Risks         int `json:"risks"`
	Opportunities int `json:"opportunities"`
	Actions       int `json:"actions"`
	Sources       int `json:"sources"`
}

// card — поля полной карточки, нужные для ленты.
type card struct {
	ID            string            `json:"id"`
	CompanyID     string            `json:"company_id"`
	Role          string            `json:"role"`
	CreatedAt     time.Time         `json:"created_at"`
	Headline      string            `json:"headline"`
	Impact        Impact            `json:"impact"`
	Event         EventBrief        `json:"event"`
	Relevance     json.RawMessage   `json:"relevance"`
	WhyItMatters  []json.RawMessage `json:"why_it_matters"`
	Risks         []json.RawMessage `json:"risks"`
	Opportunities []json.RawMessage `json:"opportunities"`
	Actions       []json.RawMessage `json:"actions"`
	BankView      []json.RawMessage `json:"bank_view"`
	Sources       []json.RawMessage `json:"sources"`
	Confidence    string            `json:"confidence"`
	TraceID       string            `json:"trace_id"`
}

// Summarize строит карточку ленты из полной карточки: в highlights — первое «почему важно»
// и первая позиция банка, чтобы метки «Вывод AI» и «Позиция Альфа-Банка» были видны уже в ленте.
func Summarize(raw json.RawMessage) (Summary, error) {
	var c card
	if err := json.Unmarshal(raw, &c); err != nil {
		return Summary{}, fmt.Errorf("карточка не по контракту: %w", err)
	}
	highlights := make([]json.RawMessage, 0, 2)
	if len(c.WhyItMatters) > 0 {
		highlights = append(highlights, c.WhyItMatters[0])
	}
	if len(c.BankView) > 0 {
		highlights = append(highlights, c.BankView[0])
	}
	return Summary{
		ID:         c.ID,
		CompanyID:  c.CompanyID,
		Role:       c.Role,
		CreatedAt:  c.CreatedAt,
		Headline:   c.Headline,
		Impact:     c.Impact,
		Event:      c.Event,
		Relevance:  c.Relevance,
		Highlights: highlights,
		Counts: Counts{
			Risks:         len(c.Risks),
			Opportunities: len(c.Opportunities),
			Actions:       len(c.Actions),
			Sources:       len(c.Sources),
		},
		Confidence: c.Confidence,
		TraceID:    c.TraceID,
	}, nil
}

// Sources — массив источников полной карточки.
func Sources(raw json.RawMessage) (json.RawMessage, error) {
	var c struct {
		Sources json.RawMessage `json:"sources"`
	}
	if err := json.Unmarshal(raw, &c); err != nil || len(c.Sources) == 0 {
		return nil, fmt.Errorf("в карточке нет sources: %v", err)
	}
	return c.Sources, nil
}
