package storage

import (
	"context"
	"errors"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/feedback"
)

// Feedback — оценки карточек (таблица insight_feedback, 0008_feedback).
type Feedback struct{ DB *pgxpool.Pool }

var _ feedback.Store = Feedback{}

const feedbackColumns = `insight_id, rating, reasons, comment, created_at, updated_at`

func (s Feedback) Get(ctx context.Context, userID, insightID string) (feedback.Feedback, error) {
	f, err := scanFeedback(s.DB.QueryRow(ctx, `SELECT `+feedbackColumns+` FROM insight_feedback
		WHERE user_id = $1 AND insight_id = $2`, userID, insightID))
	if errors.Is(err, pgx.ErrNoRows) {
		return feedback.Feedback{}, feedback.ErrNotFound
	}
	return f, err
}

// Put — upsert по (user_id, insight_id): created_at первой оценки сохраняется, срез и trace_id — на момент последней.
func (s Feedback) Put(ctx context.Context, t feedback.Target, in feedback.Input) (feedback.Feedback, error) {
	return scanFeedback(s.DB.QueryRow(ctx, `INSERT INTO insight_feedback
			(user_id, insight_id, company_id, role, trace_id, data_source, rating, reasons, comment)
		VALUES ($1, $2, $3, $4, NULLIF($5, ''), $6, $7, $8, $9)
		ON CONFLICT (user_id, insight_id) DO UPDATE SET
			company_id = EXCLUDED.company_id, role = EXCLUDED.role, trace_id = EXCLUDED.trace_id,
			data_source = EXCLUDED.data_source, rating = EXCLUDED.rating, reasons = EXCLUDED.reasons,
			comment = EXCLUDED.comment, updated_at = now()
		RETURNING `+feedbackColumns,
		t.UserID, t.InsightID, t.CompanyID, t.Role, t.TraceID, t.DataSource, in.Rating, in.Reasons, in.Comment))
}

func (s Feedback) Delete(ctx context.Context, userID, insightID string) error {
	_, err := s.DB.Exec(ctx, `DELETE FROM insight_feedback WHERE user_id = $1 AND insight_id = $2`, userID, insightID)
	return err
}

func scanFeedback(row pgx.Row) (feedback.Feedback, error) {
	var f feedback.Feedback
	if err := row.Scan(&f.InsightID, &f.Rating, &f.Reasons, &f.Comment, &f.CreatedAt, &f.UpdatedAt); err != nil {
		return feedback.Feedback{}, err
	}
	f.CreatedAt, f.UpdatedAt = f.CreatedAt.UTC(), f.UpdatedAt.UTC()
	return f, nil
}
