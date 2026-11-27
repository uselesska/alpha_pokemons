package storage

import (
	"context"
	"slices"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/chat"
)

type ChatHistory struct{ DB *pgxpool.Pool }

func (h ChatHistory) Recent(ctx context.Context, req chat.Request) ([]chat.Turn, error) {
	rows, err := h.DB.Query(ctx, `SELECT question,answer,snapshot FROM chat_turns
		WHERE user_id=$1 AND company_id=$2 AND role=$3 AND insight_id=$4
		ORDER BY id DESC LIMIT 4`, req.UserID, req.CompanyID, req.Role, req.InsightID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var turns []chat.Turn
	for rows.Next() {
		var t chat.Turn
		if err := rows.Scan(&t.Question, &t.Answer, &t.Snapshot); err != nil {
			return nil, err
		}
		turns = append(turns, t)
	}
	slices.Reverse(turns)
	return turns, rows.Err()
}

func (h ChatHistory) Append(ctx context.Context, req chat.Request, turn chat.Turn) error {
	_, err := h.DB.Exec(ctx, `INSERT INTO chat_turns(user_id,company_id,role,insight_id,question,answer,snapshot) VALUES($1,$2,$3,$4,$5,$6,$7)`, req.UserID, req.CompanyID, req.Role, req.InsightID, req.Question, turn.Answer, turn.Snapshot)
	return err
}
