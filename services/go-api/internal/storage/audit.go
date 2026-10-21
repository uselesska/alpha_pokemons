package storage

import (
	"context"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/audit"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/quota"
)

// Audit — журнал audit_events (0007_audit); go-api пишет с source = 'go-api'.
type Audit struct{ DB *pgxpool.Pool }

var _ audit.Sink = Audit{}

func (a Audit) Write(ctx context.Context, events []audit.Event) error {
	b := &pgx.Batch{}
	for _, e := range events {
		var duration *int64
		if e.Duration > 0 {
			ms := e.Duration.Milliseconds()
			duration = &ms
		}
		b.Queue(`INSERT INTO audit_events (at, source, kind, request_id, trace_id, user_id, company_id, access_role,
				action, target, status, http_status, duration_ms, model, prompt_tokens, completion_tokens, cost_rub, details)
			VALUES ($1, 'go-api', $2, nullif($3, ''), nullif($4, ''), nullif($5, ''), nullif($6, ''), nullif($7, ''),
				$8, nullif($9, ''), $10, nullif($11, 0), $12, nullif($13, ''), $14, $15, $16, $17)`,
			e.At, e.Kind, e.RequestID, e.TraceID, e.UserID, e.CompanyID, e.AccessRole,
			e.Action, e.Target, e.Status, e.HTTPStatus, duration, e.Model, e.PromptTokens, e.CompletionTokens, e.CostRUB, nilIfEmpty(e.Details))
	}
	return a.DB.SendBatch(ctx, b).Close()
}

// nilIfEmpty — SQL NULL без деталей: пустой объект в журнале ничего не говорит.
func nilIfEmpty(m map[string]any) any {
	if len(m) == 0 {
		return nil
	}
	return m
}

// TokenUsage — расход токенов пользователя по трассам агента: py-ai пишет каждый прогон с user_id.
type TokenUsage struct{ DB *pgxpool.Pool }

var _ quota.Usage = TokenUsage{}

func (u TokenUsage) TokensUsed(ctx context.Context, userID string, since time.Time) (int64, error) {
	var n int64
	err := u.DB.QueryRow(ctx, `SELECT coalesce(sum(prompt_tokens + completion_tokens), 0)::bigint
		FROM agent_traces WHERE user_id = $1 AND started_at >= $2`, userID, since).Scan(&n)
	return n, err
}
