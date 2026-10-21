package httpapi

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/aiclient"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/analyses"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mockdata"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/storage"
)

type articleFetcherFunc func(context.Context, string) (analyses.Article, error)

func (f articleFetcherFunc) Fetch(ctx context.Context, link string) (analyses.Article, error) {
	return f(ctx, link)
}

type analyzerFunc func(context.Context, analyses.AIRequest) (analyses.Result, error)

func (f analyzerFunc) Analyze(ctx context.Context, in analyses.AIRequest) (analyses.Result, error) {
	return f(ctx, in)
}

func TestAdminAnalysesPostgres(t *testing.T) {
	url := os.Getenv("TEST_DATABASE_URL")
	if url == "" {
		t.Skip("TEST_DATABASE_URL не задан")
	}
	ctx := context.Background()
	adminDB, err := pgxpool.New(ctx, url)
	if err != nil {
		t.Fatal(err)
	}
	defer adminDB.Close()
	schema := fmt.Sprintf("analyses_test_%d", time.Now().UnixNano())
	if _, err := adminDB.Exec(ctx, "CREATE SCHEMA "+schema); err != nil {
		t.Fatal(err)
	}
	defer func() {
		if _, err := adminDB.Exec(ctx, "DROP SCHEMA "+schema+" CASCADE"); err != nil {
			t.Error(err)
		}
	}()
	cfg, err := pgxpool.ParseConfig(url)
	if err != nil {
		t.Fatal(err)
	}
	cfg.ConnConfig.RuntimeParams["search_path"] = schema
	db, err := pgxpool.NewWithConfig(ctx, cfg)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	migration, err := os.ReadFile(filepath.Join("..", "..", "migrations", "0004_analyses.up.sql"))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(ctx, string(migration)); err != nil {
		t.Fatal(err)
	}
	mocks, err := mockdata.Load(filepath.Join(contractsDir, "fixtures"))
	if err != nil {
		t.Fatal(err)
	}
	card, err := os.ReadFile(filepath.Join(contractsDir, "fixtures", "insights", "U_9000001__key_rate.json"))
	if err != nil {
		t.Fatal(err)
	}
	var aiStatus atomic.Int64
	aiStatus.Store(200)
	var aiCalls atomic.Int64
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		aiCalls.Add(1)
		var in analyses.AIRequest
		if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
			t.Error(err)
		}
		if in.UserID != "usr_admin" || in.CompanyID != "U_9000001" || in.Role != "cfo" || in.Profile.DataSource != "demo_fixture" || in.News.Text == "" || in.RequestID == "" {
			t.Error("trusted context missing")
		}
		w.WriteHeader(int(aiStatus.Load()))
		_ = json.NewEncoder(w).Encode(analyses.Result{Outcome: "relevant", Explanation: "Влияет на стоимость финансирования", Insight: card})
	}))
	defer server.Close()
	ai, err := aiclient.New(server.URL, filepath.Join(contractsDir, "schemas", "insight.schema.json"))
	if err != nil {
		t.Fatal(err)
	}
	repo := storage.Analyses{DB: db}
	svc := &analyses.Service{Repo: repo, Companies: mocks, AI: ai, Timeout: time.Second,
		Fetcher: articleFetcherFunc(func(context.Context, string) (analyses.Article, error) {
			return analyses.Article{Link: "https://example.com/x", Title: "Свежая новость", Text: "Содержимое свежей новости для проверки"}, nil
		})}
	h := NewRouter(Deps{Auth: fixedAuth{viewer: auth.Viewer{UserID: "usr_admin", AccessRole: auth.Admin}}, Analyses: svc})
	a := &api{t: t, handler: h, schemas: compileSchemas(t)}
	create := func(text bool) analyses.Job {
		body := `{"company_id":"U_9000001","role":"cfo","link":"https://example.com/x"}`
		if text {
			body = `{"company_id":"U_9000001","role":"cfo","title":"Новость","text":"Текст новости"}`
		}
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, httptest.NewRequest("POST", "/admin/analyses", strings.NewReader(body)))
		a.expect(response{code: rec.Code, header: rec.Header(), body: rec.Body.Bytes()}, 202, "Analysis")
		var j analyses.Job
		if err := json.Unmarshal(rec.Body.Bytes(), &j); err != nil {
			t.Fatal(err)
		}
		if rec.Header().Get("Location") != "/admin/analyses/"+j.ID || j.Status != "queued" {
			t.Fatal("not queued")
		}
		return j
	}
	get := func(id string) analyses.Job {
		r := a.get("/admin/analyses/" + id)
		a.expect(r, 200, "Analysis")
		var j analyses.Job
		if err := json.Unmarshal(r.body, &j); err != nil {
			t.Fatal(err)
		}
		return j
	}
	first := create(false)
	if err := svc.ProcessNext(ctx); err != nil {
		t.Fatal(err)
	}
	j := get(first.ID)
	if j.Status != "completed" || j.Result == nil || j.Result.Outcome != "relevant" || j.Error != nil {
		t.Fatalf("unexpected result: %+v", j)
	}
	// Новый экземпляр хранилища читает сохранённый результат, а не память обработчика.
	if persisted, err := (storage.Analyses{DB: db}).Get(ctx, first.ID); err != nil || persisted.Result == nil {
		t.Fatalf("not persisted: %v", err)
	}
	aiStatus.Store(404)
	second := create(true)
	if err := svc.ProcessNext(ctx); err != nil {
		t.Fatal(err)
	}
	j = get(second.ID)
	if j.Status != "failed" || j.Error == nil || j.Error.Code != "ai_not_implemented" || j.Result != nil {
		t.Fatalf("fake success: %+v", j)
	}
	third := create(true)
	if _, err := repo.Claim(ctx, -time.Second); err != nil {
		t.Fatal(err)
	}
	if err := svc.ProcessNext(ctx); err != nil {
		t.Fatal(err)
	}
	j = get(third.ID)
	if j.Status != "failed" || j.Error == nil || j.Error.Code != "analysis_interrupted" || aiCalls.Load() != 2 {
		t.Fatalf("interrupted task retried: %+v calls=%d", j, aiCalls.Load())
	}
	// Даже если AI вернул nil error после истечения контекста, поздний результат не принимается.
	svc.Timeout = 10 * time.Millisecond
	svc.AI = analyzerFunc(func(ctx context.Context, _ analyses.AIRequest) (analyses.Result, error) {
		<-ctx.Done()
		return analyses.Result{Outcome: "not_relevant", Explanation: "late response"}, nil
	})
	timed := create(true)
	if err := svc.ProcessNext(ctx); err != nil {
		t.Fatal(err)
	}
	j = get(timed.ID)
	if j.Status != "failed" || j.Error == nil || j.Error.Code != "analysis_timeout" {
		t.Fatalf("late result accepted: %+v", j)
	}
	create(true)
	create(true)
	type claim struct {
		job analyses.Job
		err error
	}
	claims := make(chan claim, 2)
	for i := 0; i < 2; i++ {
		go func() { j, err := repo.Claim(ctx, time.Minute); claims <- claim{j, err} }()
	}
	c1, c2 := <-claims, <-claims
	if c1.err != nil || c2.err != nil || c1.job.ID == c2.job.ID {
		t.Fatalf("duplicate claim: %v %v", c1.err, c2.err)
	}
	a.expect(a.get("/admin/analyses/an_missing"), 404, "Problem")
	down, err := os.ReadFile(filepath.Join("..", "..", "migrations", "0004_analyses.down.sql"))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(ctx, string(down)); err != nil {
		t.Fatal(err)
	}
}
