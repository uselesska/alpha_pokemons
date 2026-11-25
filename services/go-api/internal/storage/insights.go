package storage

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"strings"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
)

// Insights — карточки, предрасчитанные агентом (таблица insights, 0006_agent): режим API_MOCKS=false.
type Insights struct {
	DB *pgxpool.Pool
	FeedOrder string
}

var _ insights.Store = Insights{}

// feedFilter — карточки компании и роли из сессии; смешанное влияние попадает и в риски, и в возможности.
// Позицию банка ищем в тех же утверждениях, которые Summarize отдаёт в highlights.
const feedFilter = `company_id = $1 AND role = $2 AND status = 'published'
	AND ($3::text = '' OR impact_direction = $3::text OR impact_direction = 'mixed')
	AND (NOT $4::boolean OR card #>> '{why_it_matters,0,kind}' = 'alfa_view' OR card #>> '{bank_view,0,kind}' = 'alfa_view')`

func (s Insights) Feed(ctx context.Context, q insights.FeedQuery) (insights.FeedPage, error) {
	page := insights.FeedPage{CompanyID: q.CompanyID, Role: q.Role, Items: []insights.Summary{}}
	scoreColumn := "impact_score"
	switch s.FeedOrder {
	case "rank":
		scoreColumn = "rank_score + feed_freshness(event_published_at, $10::text::date)"
	case "date":
		scoreColumn = "0::double precision"
	}
	after, err := decodeFeedCursor(q.Cursor, s.FeedOrder)
	if err != nil {
		return page, err
	}
	// Один снимок для total и страницы: карточка, которую py-ai пишет прямо сейчас, не разведёт их.
	tx, err := s.DB.BeginTx(ctx, pgx.TxOptions{IsoLevel: pgx.RepeatableRead, AccessMode: pgx.ReadOnly})
	if err != nil {
		return page, err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))
	if err := tx.QueryRow(ctx, `SELECT count(*) FROM current_insights WHERE `+feedFilter, q.CompanyID, q.Role, q.Impact, q.BankView).Scan(&page.Total); err != nil {
		return page, err
	}
	// Keyset по ключу сортировки: страницы не съезжают, когда в ленту добавляются карточки.
	var scoreParam any = after.score()
	rankDay := ""
	if s.FeedOrder == "rank" {
		scoreParam = int32(after.score())
		rankDay = time.Now().UTC().Format(time.DateOnly)
		if after != nil {
			rankDay = after.RankDay
		}
	}
	args := []any{q.CompanyID, q.Role, q.Impact, q.BankView, after != nil, scoreParam, after.published(), after.id(), q.Limit + 1}
	if rankDay != "" {
		args = append(args, rankDay)
	}
	rows, err := tx.Query(ctx, `SELECT card, (`+scoreColumn+`)::double precision, event_published_at, id FROM current_insights
		WHERE `+feedFilter+` AND (NOT $5::boolean OR `+scoreColumn+` < $6
			OR (`+scoreColumn+` = $6 AND (event_published_at < $7 OR (event_published_at = $7 AND id > $8))))
		ORDER BY `+scoreColumn+` DESC, event_published_at DESC, id
		LIMIT $9`, args...)
	if err != nil {
		return page, err
	}
	defer rows.Close()
	var last feedCursor
	for rows.Next() {
		var card []byte
		var c feedCursor
		if err := rows.Scan(&card, &c.Score, &c.PublishedAt, &c.ID); err != nil {
			return page, err
		}
		if len(page.Items) == q.Limit {
			next := encodeFeedCursor(last, s.FeedOrder)
			page.NextCursor = &next
			break
		}
		summary, err := insights.Summarize(card)
		if err != nil {
			return page, err
		}
		page.Items = append(page.Items, summary)
		c.PublishedAt = c.PublishedAt.UTC()
		c.RankDay = rankDay
		last = c
	}
	rows.Close() // до Commit: после break строки ещё не дочитаны
	if err := rows.Err(); err != nil {
		return page, err
	}
	return page, tx.Commit(ctx)
}

func (s Insights) Insight(ctx context.Context, companyID, role, id string) (json.RawMessage, error) {
	var card []byte
	err := s.DB.QueryRow(ctx, `SELECT card_with_bank_sources(card_with_reprints(card)) FROM current_insights WHERE id = $1 AND company_id = $2 AND role = $3 AND status = 'published'`,
		id, companyID, role).Scan(&card)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, insights.ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return card, nil
}

// feedCursor — последняя карточка страницы. Для фронта курсор непрозрачный.
type feedCursor struct {
	Score       float64   `json:"s"`
	PublishedAt time.Time `json:"p"`
	ID          string    `json:"i"`
	RankDay     string    `json:"d,omitempty"`
}

func feedCursorPrefix(order string) string {
	switch order {
	case "":
		return "k1:"
	case "rank":
		return "k3:rank:"
	default:
		return "k2:" + order + ":"
	}
}

func encodeFeedCursor(c feedCursor, order string) string {
	raw, _ := json.Marshal(c) // поля — число, время и строка: ошибки не бывает
	return base64.RawURLEncoding.EncodeToString(append([]byte(feedCursorPrefix(order)), raw...))
}

func decodeFeedCursor(s, order string) (*feedCursor, error) {
	if s == "" {
		return nil, nil
	}
	raw, err := base64.RawURLEncoding.DecodeString(s)
	if err != nil {
		return nil, insights.ErrBadCursor
	}
	body, ok := strings.CutPrefix(string(raw), feedCursorPrefix(order))
	var c feedCursor
	if !ok || json.Unmarshal([]byte(body), &c) != nil || c.ID == "" || c.PublishedAt.IsZero() {
		return nil, insights.ErrBadCursor
	}
	switch order {
	case "rank":
		day, err := time.Parse(time.DateOnly, c.RankDay)
		if err != nil || day.Year() < 1 || c.Score < 0 || c.Score > 81 || c.Score != float64(int32(c.Score)) {
			return nil, insights.ErrBadCursor
		}
	case "date":
		if c.Score != 0 {
			return nil, insights.ErrBadCursor
		}
	default:
		if c.Score < 0 || c.Score > 1 {
			return nil, insights.ErrBadCursor
		}
	}
	return &c, nil
}

// Значения для SQL, когда курсора нет: условие сравнения с курсором отключено.
func (c *feedCursor) score() float64 {
	if c == nil {
		return 0
	}
	return c.Score
}

func (c *feedCursor) published() time.Time {
	if c == nil {
		return time.Time{}
	}
	return c.PublishedAt
}

func (c *feedCursor) id() string {
	if c == nil {
		return ""
	}
	return c.ID
}

var _ insights.TraceStore = Insights{}

// Trace — трасса карточки из agent_traces и agent_trace_steps; источники и признаки — из самой карточки.
// Карточки нет у компании и роли — ErrNotFound; трасса есть всегда (insights.trace_id — FK).
func (s Insights) Trace(ctx context.Context, companyID, role, insightID string) (insights.Trace, error) {
	tx, err := s.DB.BeginTx(ctx, pgx.TxOptions{IsoLevel: pgx.RepeatableRead, AccessMode: pgx.ReadOnly})
	if err != nil {
		return insights.Trace{}, err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))
	var raw, plan []byte
	t := insights.Trace{InsightID: insightID, DataSource: insights.TraceFromAgent, Plan: []string{}, Steps: []insights.TraceStep{}}
	var cost *float64
	err = tx.QueryRow(ctx, `SELECT card_with_bank_sources(card_with_reprints(i.card)), t.id, t.status, t.outcome, t.started_at, t.finished_at, t.plan,
			t.critic_iterations, t.prompt_tokens, t.completion_tokens,
			CASE WHEN EXISTS (SELECT 1 FROM agent_trace_steps s WHERE s.trace_id=t.id
				AND jsonb_typeof(s.output->'new_calls')='number' AND s.output->'new_calls' > '0'::jsonb)
				THEN NULL ELSE t.cost_rub::float8 END
		FROM current_insights i JOIN agent_traces t ON t.id = i.trace_id
		WHERE i.id = $1 AND i.company_id = $2 AND i.role = $3 AND i.status = 'published'`, insightID, companyID, role).
		Scan(&raw, &t.TraceID, &t.Status, &t.Outcome, &t.StartedAt, &t.FinishedAt, &plan,
			&t.CriticIterations, &t.Usage.PromptTokens, &t.Usage.CompletionTokens, &cost)
	if errors.Is(err, pgx.ErrNoRows) {
		return insights.Trace{}, insights.ErrNotFound
	}
	if err != nil {
		return insights.Trace{}, err
	}
	t.Usage.CostRUB = cost
	t.StartedAt = t.StartedAt.UTC()
	if t.FinishedAt != nil {
		finished := t.FinishedAt.UTC()
		t.FinishedAt = &finished
	}
	if len(plan) > 0 {
		t.Plan = planSteps(plan)
	}
	card, err := insights.ParseCard(raw)
	if err != nil {
		return insights.Trace{}, err
	}
	t.Sources, t.Features = card.Evidence()

	rows, err := tx.Query(ctx, `SELECT seq, stage, name, status, summary, source_ids, feature_refs, model, duration_ms, started_at
		FROM agent_trace_steps WHERE trace_id = $1 ORDER BY seq`, t.TraceID)
	if err != nil {
		return insights.Trace{}, err
	}
	defer rows.Close()
	for rows.Next() {
		var st insights.TraceStep
		if err := rows.Scan(&st.Seq, &st.Stage, &st.Name, &st.Status, &st.Summary, &st.SourceIDs, &st.FeatureRefs,
			&st.Model, &st.DurationMS, &st.StartedAt); err != nil {
			return insights.Trace{}, err
		}
		st.StartedAt = st.StartedAt.UTC()
		t.Steps = append(t.Steps, st)
	}
	if err := rows.Err(); err != nil {
		return insights.Trace{}, err
	}
	return t, tx.Commit(ctx)
}

// planSteps — план из agent_traces.plan (JSON-массив, CHECK в 0007): строки как есть, прочее — JSON-текстом,
// чтобы шаг плана не пропал из панели, если py-ai положит объект.
func planSteps(raw []byte) []string {
	var items []json.RawMessage
	if json.Unmarshal(raw, &items) != nil {
		return []string{}
	}
	out := make([]string, 0, len(items))
	for _, it := range items {
		var s string
		if json.Unmarshal(it, &s) == nil {
			out = append(out, s)
		} else {
			out = append(out, string(it))
		}
	}
	return out
}
