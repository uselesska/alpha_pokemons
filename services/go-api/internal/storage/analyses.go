package storage

import (
	"context"
	"encoding/json"
	"errors"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/analyses"
)

type Analyses struct{ DB *pgxpool.Pool }

var _ analyses.Repository = Analyses{}

func (r Analyses) Create(ctx context.Context, j analyses.Job) error {
	input, err := json.Marshal(j.Input)
	if err != nil {
		return err
	}
	profile, err := json.Marshal(j.Profile)
	if err != nil {
		return err
	}
	_, err = r.DB.Exec(ctx, `INSERT INTO admin_analyses (id, requested_by, company_id, business_role, input, profile, created_at)
		VALUES ($1,$2,$3,$4,$5,$6,$7)`, j.ID, j.RequestedBy, j.CompanyID, j.Role, input, profile, j.CreatedAt)
	return err
}

const analysisColumns = `id, requested_by, company_id, business_role, status, created_at, started_at, finished_at, input, profile, result, error`

func scanAnalysis(row pgx.Row) (analyses.Job, error) {
	var j analyses.Job
	var input, profile, result, failure []byte
	err := row.Scan(&j.ID, &j.RequestedBy, &j.CompanyID, &j.Role, &j.Status, &j.CreatedAt, &j.StartedAt, &j.FinishedAt, &input, &profile, &result, &failure)
	if errors.Is(err, pgx.ErrNoRows) {
		return j, analyses.ErrNotFound
	}
	if err != nil {
		return j, err
	}
	if err := json.Unmarshal(input, &j.Input); err != nil {
		return j, err
	}
	if err := json.Unmarshal(profile, &j.Profile); err != nil {
		return j, err
	}
	if len(result) > 0 {
		if err := json.Unmarshal(result, &j.Result); err != nil {
			return j, err
		}
	}
	if len(failure) > 0 {
		if err := json.Unmarshal(failure, &j.Error); err != nil {
			return j, err
		}
	}
	j.CreatedAt = j.CreatedAt.UTC()
	for _, ptr := range []*time.Time{j.StartedAt, j.FinishedAt} {
		if ptr != nil {
			*ptr = ptr.UTC()
		}
	}
	return j, nil
}

func (r Analyses) Get(ctx context.Context, id string) (analyses.Job, error) {
	return scanAnalysis(r.DB.QueryRow(ctx, `SELECT `+analysisColumns+` FROM admin_analyses WHERE id=$1`, id))
}

func (r Analyses) Claim(ctx context.Context, lease time.Duration) (analyses.Job, error) {
	return scanAnalysis(r.DB.QueryRow(ctx, `UPDATE admin_analyses SET status='running', started_at=now(),
		lease_expires_at=now()+($1::bigint * interval '1 millisecond')
		WHERE id=(SELECT id FROM admin_analyses WHERE status='queued' ORDER BY created_at,id FOR UPDATE SKIP LOCKED LIMIT 1)
		RETURNING `+analysisColumns, lease.Milliseconds()))
}

func (r Analyses) Finish(ctx context.Context, id string, result *analyses.Result, failure *analyses.Failure) error {
	status := "completed"
	var resultJSON, errorJSON []byte
	var err error
	if failure != nil {
		status = "failed"
		errorJSON, err = json.Marshal(failure)
	} else {
		resultJSON, err = json.Marshal(result)
	}
	if err != nil {
		return err
	}
	_, err = r.DB.Exec(ctx, `UPDATE admin_analyses SET status=$2, result=$3, error=$4, finished_at=now(), lease_expires_at=NULL
		WHERE id=$1 AND status='running' AND lease_expires_at > now()`, id, status, resultJSON, errorJSON)
	return err
}

func (r Analyses) FailExpired(ctx context.Context) error {
	_, err := r.DB.Exec(ctx, `UPDATE admin_analyses SET status='failed', finished_at=now(), lease_expires_at=NULL,
		error='{"code":"analysis_interrupted","message":"обработчик прервался; создайте новую проверку"}'::jsonb
		WHERE status='running' AND lease_expires_at <= now()`)
	return err
}
