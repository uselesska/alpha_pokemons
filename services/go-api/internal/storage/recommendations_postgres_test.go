package storage

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mlinput"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/testdb"
)

func recommendationDB(t *testing.T) *pgxpool.Pool {
	t.Helper()
	return testdb.New(t, "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0009_recommendations.up.sql", "0011_fulltext_candidates.up.sql")
}

func recommendationInputs(t *testing.T, r Recommendations) (int64, int64) {
	t.Helper()
	ctx := context.Background()
	n := mlinput.News{SchemaVersion: "news-fulltext/1", ID: "test_0123456789ab", SourceID: "test", URL: "https://example.com/news", Title: "Новость", Body: strings.Repeat("Полный текст\n", 20000), PublishedAt: time.Now().UTC(), TextOrigin: "article"}
	id, err := r.SaveNewsInput(ctx, n)
	if err != nil {
		t.Fatal(err)
	}
	same, err := r.SaveNewsInput(ctx, n)
	if err != nil || same != id {
		t.Fatalf("news duplicate: %d %d %v", id, same, err)
	}
	p, err := r.SaveCompanyProfile(ctx, "U_1", "ml-profile/1", json.RawMessage(`{"company_id":"U_1","raw":{"amount":9007199254740993}}`))
	if err != nil {
		t.Fatal(err)
	}
	same, err = r.SaveCompanyProfile(ctx, "U_1", "ml-profile/1", json.RawMessage(`{"raw":{"amount":9007199254740993},"company_id":"U_1"}`))
	if err != nil || same != p {
		t.Fatal("profile duplicate", err)
	}
	return id, p
}

func TestRecommendationsFullTextRolesAndCandidatePostgres(t *testing.T) {
	db := recommendationDB(t)
	r := Recommendations{DB: db}
	ctx := context.Background()
	n, p := recommendationInputs(t, r)
	cfo, err := r.Enqueue(ctx, n, p, "U_1", "cfo", "pipeline/1")
	if err != nil {
		t.Fatal(err)
	}
	same, err := r.Enqueue(ctx, n, p, "U_1", "cfo", "pipeline/1")
	if err != nil || same != cfo {
		t.Fatal("duplicate job", err)
	}
	ceo, err := r.Enqueue(ctx, n, p, "U_1", "ceo", "pipeline/1")
	if err != nil || ceo == cfo {
		t.Fatal("role not separated", err)
	}
	if _, err := r.Enqueue(ctx, n, p, "U_2", "cfo", "pipeline/1"); err == nil {
		t.Fatal("cross-company profile accepted")
	}
	lease, err := r.Claim(ctx, time.Minute)
	if err != nil {
		t.Fatal(err)
	}
	var news mlinput.News
	if err := json.Unmarshal(lease.Input.News, &news); err != nil {
		t.Fatal(err)
	}
	if len([]rune(news.Body)) <= 60000 || lease.Input.Role != "cfo" || lease.Input.CompanyID != "U_1" || lease.Input.ProfileSchemaVersion != "ml-profile/1" {
		t.Fatalf("incomplete context: %+v", lease.Input)
	}
	if err := r.Finish(ctx, cfo, "wrong-token", "not_relevant", nil); !errors.Is(err, ErrLeaseLost) {
		t.Fatal("wrong lease accepted", err)
	}
	bad := json.RawMessage(`{"schema_version":"insight-candidate/1","company_id":"U_2","news_id":"test_0123456789ab","verification_status":"review_required"}`)
	if err := r.Finish(ctx, cfo, lease.Token, "candidate", bad); err == nil {
		t.Fatal("wrong candidate accepted")
	}
	candidate := json.RawMessage(`{"schema_version":"insight-candidate/1","company_id":"U_1","news_id":"test_0123456789ab","verification_status":"review_required","facts":[]}`)
	if err := r.Finish(ctx, cfo, lease.Token, "candidate", candidate); err != nil {
		t.Fatal(err)
	}
	var candidates, insights int
	if err := db.QueryRow(ctx, `SELECT (SELECT count(*) FROM insight_candidates),(SELECT count(*) FROM insights)`).Scan(&candidates, &insights); err != nil || candidates != 1 || insights != 0 {
		t.Fatal("candidate was published or missing", err)
	}
	if err := r.Finish(ctx, cfo, lease.Token, "candidate", candidate); !errors.Is(err, ErrLeaseLost) {
		t.Fatal("completed job accepted again", err)
	}
	lease, err = r.Claim(ctx, time.Minute)
	if err != nil || lease.Input.JobID != ceo {
		t.Fatal("second role missing", err)
	}
	candidate2 := json.RawMessage(`{"schema_version":"insight-candidate/2","company_id":"U_1","news_id":"test_0123456789ab","role":"cfo","verification_status":"review_required","title":"News","facts":[{"field":"body","quote":"Полный текст"}]}`)
	if err := r.Finish(ctx, ceo, lease.Token, "candidate", candidate2); err == nil {
		t.Fatal("wrong role in v2 candidate accepted")
	}
	candidate2 = json.RawMessage(strings.ReplaceAll(string(candidate2), `"role":"cfo"`, `"role":"ceo"`))
	if err := r.Finish(ctx, ceo, lease.Token, "candidate", candidate2); err != nil {
		t.Fatal(err)
	}
	owner, err := r.Enqueue(ctx, n, p, "U_1", "owner", "pipeline/1")
	if err != nil {
		t.Fatal(err)
	}
	lease, err = r.Claim(ctx, time.Minute)
	if err != nil || lease.Input.JobID != owner {
		t.Fatal(err)
	}
	if err := r.Finish(ctx, owner, lease.Token, "insufficient_data", nil); err != nil {
		t.Fatal(err)
	}
	if _, err := r.Claim(ctx, time.Minute); !errors.Is(err, pgx.ErrNoRows) {
		t.Fatal("queue not empty", err)
	}
	// A new text/profile/pipeline version must not reuse a completed calculation.
	news.Body += "Обновление"
	nv, err := r.SaveNewsInput(ctx, news)
	if err != nil || nv == n {
		t.Fatal("changed text reused", err)
	}
	pv, err := r.SaveCompanyProfile(ctx, "U_1", "ml-profile/1", json.RawMessage(`{"company_id":"U_1","raw":{"amount":100}}`))
	if err != nil || pv == p {
		t.Fatal("changed profile reused", err)
	}
	for _, v := range []struct {
		news, profile int64
		pipeline      string
	}{{nv, p, "pipeline/1"}, {n, pv, "pipeline/1"}, {n, p, "pipeline/2"}} {
		id, err := r.Enqueue(ctx, v.news, v.profile, "U_1", "cfo", v.pipeline)
		if err != nil || id == cfo {
			t.Fatal("versioned job reused", err)
		}
	}
	for _, table := range []string{"news_input_versions", "company_profile_versions"} {
		if _, err := db.Exec(ctx, `UPDATE `+table+` SET payload=payload || '{"changed":true}'::jsonb`); err == nil {
			t.Fatal("immutable input modified")
		}
	}
}

func TestRecommendationLeaseRecoveryAndConcurrencyPostgres(t *testing.T) {
	db := recommendationDB(t)
	r := Recommendations{DB: db}
	ctx := context.Background()
	n, p := recommendationInputs(t, r)
	job, err := r.Enqueue(ctx, n, p, "U_1", "cfo", "v1")
	if err != nil {
		t.Fatal(err)
	}
	var wg sync.WaitGroup
	leases := make(chan RecommendationLease, 2)
	errs := make(chan error, 2)
	for range 2 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			l, e := r.Claim(ctx, time.Minute)
			if e == nil {
				leases <- l
			} else {
				errs <- e
			}
		}()
	}
	wg.Wait()
	close(leases)
	close(errs)
	if len(leases) != 1 {
		t.Fatalf("claimed %d times", len(leases))
	}
	for err := range errs {
		if !errors.Is(err, pgx.ErrNoRows) {
			t.Fatal(err)
		}
	}
	first := <-leases
	if _, err := db.Exec(ctx, `UPDATE recommendation_jobs SET lease_expires_at=now()-interval '1 second' WHERE id=$1`, job); err != nil {
		t.Fatal(err)
	}
	next, err := r.Claim(ctx, time.Minute)
	if err != nil || next.Token == first.Token || next.Input.JobID != job {
		t.Fatal("reclaim failed", err)
	}
	if err := r.Finish(ctx, job, first.Token, "not_relevant", nil); !errors.Is(err, ErrLeaseLost) {
		t.Fatal("stale worker committed", err)
	}
	if err := r.Fail(ctx, job, next.Token, "timeout", true, 0); err != nil {
		t.Fatal(err)
	}
	last, err := r.Claim(ctx, time.Minute)
	if err != nil {
		t.Fatal(err)
	}
	if err := r.Fail(ctx, job, last.Token, "timeout", true, 0); err != nil {
		t.Fatal(err)
	}
	var status string
	var attempts int
	if err := db.QueryRow(ctx, `SELECT status,attempts FROM recommendation_jobs WHERE id=$1`, job).Scan(&status, &attempts); err != nil || status != "failed" || attempts != 3 {
		t.Fatal("retry cap ignored", status, attempts, err)
	}
	if _, err := r.Claim(ctx, time.Minute); !errors.Is(err, pgx.ErrNoRows) {
		t.Fatal("exhausted job claimed", err)
	}
	// Expired final attempt is terminal even when no other work is queued.
	id, err := r.Enqueue(ctx, n, p, "U_1", "ceo", "v1")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(ctx, `UPDATE recommendation_jobs SET max_attempts=1 WHERE id=$1`, id); err != nil {
		t.Fatal(err)
	}
	lease, err := r.Claim(ctx, time.Minute)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(ctx, `UPDATE recommendation_jobs SET lease_expires_at=now()-interval '1 second' WHERE id=$1`, lease.Input.JobID); err != nil {
		t.Fatal(err)
	}
	if _, err := r.Claim(ctx, time.Minute); !errors.Is(err, pgx.ErrNoRows) {
		t.Fatal(err)
	}
	if err := db.QueryRow(ctx, `SELECT status FROM recommendation_jobs WHERE id=$1`, id).Scan(&status); err != nil || status != "failed" {
		t.Fatal("terminal recovery rolled back", err, status)
	}
}

func TestRecommendationConcurrentEnqueuePostgres(t *testing.T) {
	r := Recommendations{DB: recommendationDB(t)}
	ctx := context.Background()
	n, p := recommendationInputs(t, r)
	ids := make(chan int64, 8)
	errs := make(chan error, 8)
	var wg sync.WaitGroup
	for range 8 {
		wg.Add(1)
		go func() { defer wg.Done(); id, err := r.Enqueue(ctx, n, p, "U_1", "cfo", "v1"); ids <- id; errs <- err }()
	}
	wg.Wait()
	close(ids)
	close(errs)
	for err := range errs {
		if err != nil {
			t.Fatal(err)
		}
	}
	var want int64
	for id := range ids {
		if want == 0 {
			want = id
		}
		if id != want {
			t.Fatalf("duplicate jobs %d/%d", want, id)
		}
	}
}
