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
type Insights struct{ DB *pgxpool.Pool }

var _ insights.Store = Insights{}

// feedFilter — карточки компании и роли из сессии; смешанное влияние попадает и в риски, и в возможности.
const feedFilter = `company_id = $1 AND role = $2 AND status = 'published'
	AND ($3::text = '' OR impact_direction = $3::text OR impact_direction = 'mixed')`

func (s Insights) Feed(ctx context.Context, q insights.FeedQuery) (insights.FeedPage, error) {
	page := insights.FeedPage{CompanyID: q.CompanyID, Role: q.Role, Items: []insights.Summary{}}
	after, err := decodeFeedCursor(q.Cursor)
	if err != nil {
		return page, err
	}
	// Один снимок для total и страницы: карточка, которую py-ai пишет прямо сейчас, не разведёт их.
	tx, err := s.DB.BeginTx(ctx, pgx.TxOptions{IsoLevel: pgx.RepeatableRead, AccessMode: pgx.ReadOnly})
	if err != nil {
		return page, err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))
	if err := tx.QueryRow(ctx, `SELECT count(*) FROM insights WHERE `+feedFilter, q.CompanyID, q.Role, q.Impact).Scan(&page.Total); err != nil {
		return page, err
	}
	// Keyset по ключу сортировки: страницы не съезжают, когда в ленту добавляются карточки.
	rows, err := tx.Query(ctx, `SELECT card, impact_score, event_published_at, id FROM insights
		WHERE `+feedFilter+` AND (NOT $4::boolean OR impact_score < $5
			OR (impact_score = $5 AND (event_published_at < $6 OR (event_published_at = $6 AND id > $7))))
		ORDER BY impact_score DESC, event_published_at DESC, id
		LIMIT $8`,
		q.CompanyID, q.Role, q.Impact, after != nil, after.score(), after.published(), after.id(), q.Limit+1)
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
			next := encodeFeedCursor(last)
			page.NextCursor = &next
			break
		}
		summary, err := insights.Summarize(card)
		if err != nil {
			return page, err
		}
		page.Items = append(page.Items, summary)
		c.PublishedAt = c.PublishedAt.UTC()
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
	err := s.DB.QueryRow(ctx, `SELECT card FROM insights WHERE id = $1 AND company_id = $2 AND role = $3 AND status = 'published'`,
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
}

const feedCursorPrefix = "k1:"

func encodeFeedCursor(c feedCursor) string {
	raw, _ := json.Marshal(c) // поля — число, время и строка: ошибки не бывает
	return base64.RawURLEncoding.EncodeToString(append([]byte(feedCursorPrefix), raw...))
}

func decodeFeedCursor(s string) (*feedCursor, error) {
	if s == "" {
		return nil, nil
	}
	raw, err := base64.RawURLEncoding.DecodeString(s)
	if err != nil {
		return nil, insights.ErrBadCursor
	}
	body, ok := strings.CutPrefix(string(raw), feedCursorPrefix)
	var c feedCursor
	if !ok || json.Unmarshal([]byte(body), &c) != nil || c.ID == "" || c.PublishedAt.IsZero() || c.Score < 0 || c.Score > 1 {
		return nil, insights.ErrBadCursor
	}
	return &c, nil
}

// Значения для SQL, когда курсора нет: условие keyset всё равно отключено ($4 = false).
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
