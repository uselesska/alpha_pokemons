package storage

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"strings"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mlinput"
)

// Recommendations stores immutable inputs and company/role calculations (0009).
// The old enrichment queue and Insight publishing remain separate workflows.
type Recommendations struct{ DB *pgxpool.Pool }

var ErrLeaseLost = errors.New("recommendation job lease lost")

func (r Recommendations) SaveNewsInput(ctx context.Context, n mlinput.News) (int64, error) {
	raw, err := n.JSON()
	if err != nil {
		return 0, err
	}
	var id int64
	// DO NOTHING + a subsequent SELECT works under READ COMMITTED after concurrent inserts.
	err = r.DB.QueryRow(ctx, `INSERT INTO news_input_versions(news_id,source_news_id,schema_version,input_hash,payload)
 VALUES ((SELECT id FROM news WHERE id=$1),$1,$2,$3,$4)
 ON CONFLICT(source_news_id,schema_version,input_hash) DO NOTHING RETURNING id`, n.ID, n.SchemaVersion, mlinput.Hash(raw), json.RawMessage(raw)).Scan(&id)
	if errors.Is(err, pgx.ErrNoRows) {
		err = r.DB.QueryRow(ctx, `SELECT id FROM news_input_versions WHERE source_news_id=$1 AND schema_version=$2 AND input_hash=$3`, n.ID, n.SchemaVersion, mlinput.Hash(raw)).Scan(&id)
	}
	return id, err
}

// HasNewsInputs reports whether any full-text input is stored (the offline snapshot loads only into an empty table).
func (r Recommendations) HasNewsInputs(ctx context.Context) (bool, error) {
	var exists bool
	err := r.DB.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM news_input_versions)`).Scan(&exists)
	return exists, err
}

// ImportNewsInputs validates the complete batch and imports it atomically.
// It neither starts inference nor alters the legacy news/annotation pipeline.
func (r Recommendations) ImportNewsInputs(ctx context.Context, inputs []mlinput.News) (int, error) {
	raw := make([]json.RawMessage, len(inputs))
	for i, n := range inputs {
		value, err := n.JSON()
		if err != nil {
			return 0, err
		}
		raw[i] = value
	}
	tx, err := r.DB.Begin(ctx)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))
	added := 0
	for i, n := range inputs {
		tag, err := tx.Exec(ctx, `INSERT INTO news_input_versions(news_id,source_news_id,schema_version,input_hash,payload)
   VALUES ((SELECT id FROM news WHERE id=$1),$1,$2,$3,$4) ON CONFLICT(source_news_id,schema_version,input_hash) DO NOTHING`, n.ID, n.SchemaVersion, mlinput.Hash(raw[i]), raw[i])
		if err != nil {
			return 0, err
		}
		added += int(tag.RowsAffected())
	}
	if err := tx.Commit(ctx); err != nil {
		return 0, err
	}
	return added, nil
}

func (r Recommendations) SaveCompanyProfile(ctx context.Context, companyID, schema string, profile json.RawMessage) (int64, error) {
	if strings.TrimSpace(schema) == "" {
		return 0, errors.New("profile schema version required")
	}
	raw, err := mlinput.ProfileJSON(companyID, profile)
	if err != nil {
		return 0, err
	}
	var id int64
	err = r.DB.QueryRow(ctx, `INSERT INTO company_profile_versions(company_id,schema_version,input_hash,payload)
 VALUES($1,$2,$3,$4) ON CONFLICT(company_id,schema_version,input_hash) DO NOTHING RETURNING id`, companyID, schema, mlinput.Hash(raw), json.RawMessage(raw)).Scan(&id)
	if errors.Is(err, pgx.ErrNoRows) {
		err = r.DB.QueryRow(ctx, `SELECT id FROM company_profile_versions WHERE company_id=$1 AND schema_version=$2 AND input_hash=$3`, companyID, schema, mlinput.Hash(raw)).Scan(&id)
	}
	return id, err
}

func (r Recommendations) Enqueue(ctx context.Context, newsVersion, profileVersion int64, companyID, role, pipeline string) (int64, error) {
	if !auth.ValidRole(role) || !mlinput.CompanyID.MatchString(companyID) || strings.TrimSpace(pipeline) == "" {
		return 0, errors.New("invalid recommendation context")
	}
	var id int64
	err := r.DB.QueryRow(ctx, `INSERT INTO recommendation_jobs(news_input_version_id,company_profile_version_id,company_id,role,pipeline_version)
 VALUES($1,$2,$3,$4,$5) ON CONFLICT(news_input_version_id,company_profile_version_id,role,pipeline_version) DO NOTHING RETURNING id`, newsVersion, profileVersion, companyID, role, pipeline).Scan(&id)
	if errors.Is(err, pgx.ErrNoRows) {
		err = r.DB.QueryRow(ctx, `SELECT id FROM recommendation_jobs WHERE news_input_version_id=$1 AND company_profile_version_id=$2 AND role=$3 AND pipeline_version=$4 AND company_id=$5`, newsVersion, profileVersion, role, pipeline, companyID).Scan(&id)
	}
	return id, err
}

// RecommendationInput is what a Python worker needs: full text, exact company profile and role.
// This is a new contract; legacy ML NewsSnapshot must not receive it unchanged.
type RecommendationInput struct {
	SchemaVersion           string          `json:"schema_version"`
	JobID                   int64           `json:"job_id"`
	CompanyID               string          `json:"company_id"`
	Role                    string          `json:"role"`
	PipelineVersion         string          `json:"pipeline_version"`
	NewsInputVersionID      int64           `json:"news_input_version_id"`
	CompanyProfileVersionID int64           `json:"company_profile_version_id"`
	ProfileSchemaVersion    string          `json:"profile_schema_version"`
	News                    json.RawMessage `json:"news"`
	CompanyProfile          json.RawMessage `json:"company_profile"`
}

type RecommendationLease struct {
	Input     RecommendationInput
	Token     string
	ExpiresAt time.Time
}

// Claim recovers expired leases and atomically claims one job. ErrNoRows means idle.
// Token fencing prevents an old worker from completing a job reclaimed by another worker.
func (r Recommendations) Claim(ctx context.Context, lease time.Duration) (RecommendationLease, error) {
	if lease < time.Second || lease > 10*time.Minute {
		return RecommendationLease{}, errors.New("lease must be between 1s and 10m")
	}
	tokenBytes := make([]byte, 24)
	if _, err := rand.Read(tokenBytes); err != nil {
		return RecommendationLease{}, err
	}
	token := hex.EncodeToString(tokenBytes)
	tx, err := r.DB.Begin(ctx)
	if err != nil {
		return RecommendationLease{}, err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))
	_, err = tx.Exec(ctx, `UPDATE recommendation_jobs SET status=CASE WHEN attempts>=max_attempts THEN 'failed' ELSE 'queued' END,
 finished_at=CASE WHEN attempts>=max_attempts THEN now() ELSE NULL END,lease_token=NULL,lease_expires_at=NULL,last_error='lease_expired'
 WHERE status='running' AND lease_expires_at<=now()`)
	if err != nil {
		return RecommendationLease{}, err
	}
	var result RecommendationLease
	result.Token = token
	result.Input.SchemaVersion = "recommendation-input/1"
	err = tx.QueryRow(ctx, `WITH picked AS (
 SELECT id FROM recommendation_jobs WHERE status='queued' AND available_at<=now() AND attempts<max_attempts
 ORDER BY available_at,id FOR UPDATE SKIP LOCKED LIMIT 1
 ), claimed AS (
 UPDATE recommendation_jobs j SET status='running',attempts=attempts+1,started_at=now(),lease_token=$1,
 lease_expires_at=now()+$2*interval '1 second' FROM picked WHERE j.id=picked.id RETURNING j.*)
 SELECT j.id,j.company_id,j.role,j.pipeline_version,j.news_input_version_id,j.company_profile_version_id,
 p.schema_version,n.payload,p.payload,j.lease_expires_at
 FROM claimed j JOIN news_input_versions n ON n.id=j.news_input_version_id JOIN company_profile_versions p ON p.id=j.company_profile_version_id`, token, lease.Seconds()).Scan(
		&result.Input.JobID, &result.Input.CompanyID, &result.Input.Role, &result.Input.PipelineVersion, &result.Input.NewsInputVersionID, &result.Input.CompanyProfileVersionID,
		&result.Input.ProfileSchemaVersion, &result.Input.News, &result.Input.CompanyProfile, &result.ExpiresAt)
	if errors.Is(err, pgx.ErrNoRows) {
		// Commit recovery even when every expired job has exhausted its attempts.
		if commitErr := tx.Commit(ctx); commitErr != nil {
			return RecommendationLease{}, commitErr
		}
		return RecommendationLease{}, pgx.ErrNoRows
	}
	if err != nil {
		return RecommendationLease{}, err
	}
	return result, tx.Commit(ctx)
}

// Finish commits a candidate (requiring review) or an explicit no-card outcome.
// Full ML evidence validation is owned by the worker; this layer checks identity and state.
func (r Recommendations) Finish(ctx context.Context, jobID int64, token, outcome string, candidate json.RawMessage) error {
	if outcome != "candidate" && outcome != "not_relevant" && outcome != "insufficient_data" {
		return errors.New("invalid recommendation outcome")
	}
	if outcome != "candidate" && len(candidate) != 0 {
		return errors.New("candidate only allowed for candidate outcome")
	}
	tx, err := r.DB.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))
	var companyID, newsID, role string
	err = tx.QueryRow(ctx, `SELECT j.company_id,n.source_news_id,j.role FROM recommendation_jobs j JOIN news_input_versions n ON n.id=j.news_input_version_id
 WHERE j.id=$1 AND j.status='running' AND j.lease_token=$2 AND j.lease_expires_at>now() FOR UPDATE OF j`, jobID, token).Scan(&companyID, &newsID, &role)
	if errors.Is(err, pgx.ErrNoRows) {
		return ErrLeaseLost
	}
	if err != nil {
		return err
	}
	if outcome == "candidate" {
		var header struct {
			Schema    string `json:"schema_version"`
			CompanyID string `json:"company_id"`
			NewsID    string `json:"news_id"`
			Status    string `json:"verification_status"`
			Role      string `json:"role"`
		}
		if err := json.Unmarshal(candidate, &header); err != nil || (header.Schema != "insight-candidate/1" && header.Schema != "insight-candidate/2") || (header.Schema == "insight-candidate/2" && header.Role != role) || header.CompanyID != companyID || header.NewsID != newsID || header.Status != "review_required" {
			return errors.New("candidate identity or review status mismatch")
		}
		_, err = tx.Exec(ctx, `INSERT INTO insight_candidates(job_id,company_id,payload) VALUES($1,$2,$3)`, jobID, companyID, candidate)
		if err != nil {
			return err
		}
	}
	_, err = tx.Exec(ctx, `UPDATE recommendation_jobs SET status='completed',outcome=$2,finished_at=now(),lease_token=NULL,lease_expires_at=NULL,last_error=NULL WHERE id=$1`, jobID, outcome)
	if err != nil {
		return err
	}
	return tx.Commit(ctx)
}

// Fail retries only explicitly transient failures, with bounded attempts and delay.
// code is a diagnostic slug, never raw provider output or a secret.
func (r Recommendations) Fail(ctx context.Context, jobID int64, token, code string, retry bool, delay time.Duration) error {
	if code == "" || len(code) > 100 || strings.Trim(code, "abcdefghijklmnopqrstuvwxyz0123456789_") != "" || delay < 0 || delay > 24*time.Hour {
		return errors.New("invalid failure code or retry delay")
	}
	tag, err := r.DB.Exec(ctx, `UPDATE recommendation_jobs SET
 status=CASE WHEN $4 AND attempts<max_attempts THEN 'queued' ELSE 'failed' END,
 finished_at=CASE WHEN $4 AND attempts<max_attempts THEN NULL ELSE now() END,
 available_at=now()+$5*interval '1 second',lease_token=NULL,lease_expires_at=NULL,last_error=$3
 WHERE id=$1 AND status='running' AND lease_token=$2 AND lease_expires_at>now()`, jobID, token, code, retry, delay.Seconds())
	if err != nil {
		return err
	}
	if tag.RowsAffected() == 0 {
		return ErrLeaseLost
	}
	return nil
}
