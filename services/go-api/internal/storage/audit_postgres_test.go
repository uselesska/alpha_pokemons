package storage

import (
	"context"
	"testing"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/audit"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/quota"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/testdb"
)

func TestAuditAndTokenUsagePostgres(t *testing.T) {
	db := testdb.New(t, "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0007_audit.up.sql")
	ctx := context.Background()

	// Журнал: пачка через фоновый писатель, с деталями и без, с расходом токенов.
	tokens, cost := int64(1500), 0.42
	log := audit.Start(Audit{DB: db}, 10)
	log.Record(audit.Event{Kind: audit.KindHTTPRequest, RequestID: "req_1", UserID: "usr_cfo", CompanyID: "U_9000001",
		AccessRole: "company_user", Action: "GET /feed", Status: audit.StatusOK, HTTPStatus: 200, Duration: 12 * time.Millisecond})
	log.Record(audit.Event{Kind: audit.KindAICall, RequestID: "req_2", TraceID: "tr_chat_1", UserID: "usr_cfo",
		Action: "POST /agent/chat", Target: "ins_u9000001_key_rate", Status: audit.StatusError, PromptTokens: &tokens,
		CompletionTokens: &tokens, CostRUB: &cost, Details: map[string]any{"code": "ask_timeout"}})
	if err := log.Close(ctx); err != nil || log.Dropped() != 0 {
		t.Fatalf("%v dropped=%d", err, log.Dropped())
	}
	var n int
	var details *string
	var duration *int
	if err := db.QueryRow(ctx, `SELECT count(*) FROM audit_events WHERE source = 'go-api'`).Scan(&n); err != nil || n != 2 {
		t.Fatalf("записей %d: %v", n, err)
	}
	if err := db.QueryRow(ctx, `SELECT details::text, duration_ms FROM audit_events WHERE request_id = 'req_1'`).Scan(&details, &duration); err != nil ||
		details != nil || duration == nil || *duration != 12 {
		t.Fatalf("без деталей: %v %v %v", details, duration, err)
	}
	var code string
	var costRUB float64
	if err := db.QueryRow(ctx, `SELECT details->>'code', cost_rub::float8 FROM audit_events WHERE trace_id = 'tr_chat_1'`).Scan(&code, &costRUB); err != nil ||
		code != "ask_timeout" || costRUB != 0.42 {
		t.Fatalf("детали: %s %v %v", code, costRUB, err)
	}

	// Расход пользователя — его прогоны агента за московские сутки; фоновый предрасчёт и вчерашние не считаются.
	now := time.Date(2026, 10, 21, 12, 0, 0, 0, time.UTC)
	dayStart := quota.DayStart(now)
	for _, tr := range []struct {
		id, user string
		at       time.Time
		tokens   int
	}{
		{"tr_1", "usr_cfo", dayStart.Add(time.Hour), 1000},
		{"tr_2", "usr_cfo", dayStart.Add(2 * time.Hour), 500},
		{"tr_3", "usr_cfo", dayStart.Add(-time.Minute), 9000}, // вчера по Москве
		{"tr_4", "usr_owner", dayStart.Add(time.Hour), 7000},
		{"tr_5", "", dayStart.Add(time.Hour), 50000}, // предрасчёт ленты
	} {
		if _, err := db.Exec(ctx, `INSERT INTO agent_traces (id, purpose, user_id, started_at, prompt_tokens, completion_tokens)
			VALUES ($1, 'chat', nullif($2, ''), $3, $4, $4)`, tr.id, tr.user, tr.at, tr.tokens/2); err != nil {
			t.Fatal(err)
		}
	}
	limiter := &quota.Limiter{Limit: 2000, Usage: TokenUsage{DB: db}, Now: func() time.Time { return now }}
	st, err := limiter.Check(ctx, "usr_cfo")
	if err != nil || st.Used != 1500 || st.Remaining != 500 {
		t.Fatalf("usr_cfo: %+v %v", st, err)
	}
	if _, err := limiter.Check(ctx, "usr_owner"); err == nil {
		t.Fatal("usr_owner превысил лимит, а Check пропустил")
	}
	if st, err := limiter.Check(ctx, "usr_new"); err != nil || st.Used != 0 {
		t.Fatalf("новый пользователь: %+v %v", st, err)
	}
	// План — только JSON-массив: панель трассы показывает его строками.
	if _, err := db.Exec(ctx, `INSERT INTO agent_traces (id, purpose, plan) VALUES ('tr_bad', 'feed', '{"steps": []}')`); err == nil {
		t.Fatal("план-объект записан")
	}
}
