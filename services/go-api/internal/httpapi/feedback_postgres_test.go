package httpapi

import (
	"context"
	"net/http"
	"testing"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/storage"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/testdb"
)

// API_MOCKS=false: оценки в insight_feedback, карточки — из insights; ответы по тому же OpenAPI, что и в моках.
func TestFeedbackPostgres(t *testing.T) {
	db := testdb.New(t, "0003_auth.up.sql", "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0008_feedback.up.sql", "0009_recommendations.up.sql", "0012_news_and_chat.up.sql", "0013_bank_source_details.up.sql")
	ctx := context.Background()
	card := loadFixtureCards(t)["ins_u9000001_key_rate"]
	putCard(t, db, card, nil)
	if _, err := db.Exec(ctx, `INSERT INTO users (id, login, password_hash, access_role, company_id, business_role)
		VALUES ('usr_cfo', 'cfo', 'x', 'company_user', 'U_9000001', 'cfo')`); err != nil {
		t.Fatal(err)
	}
	a := &api{t: t, schemas: compileSchemas(t), handler: NewRouter(Deps{
		Insights: storage.Insights{DB: db}, Feedback: storage.Feedback{DB: db},
		Auth: fixedAuth{viewer: auth.Viewer{UserID: "usr_cfo", CompanyID: "U_9000001", Role: "cfo", AccessRole: auth.CompanyUser}},
	})}
	const path = "/insights/ins_u9000001_key_rate/feedback"

	r := a.do(http.MethodPut, path, `{"rating":"not_useful","reasons":["inaccurate"],"comment":"Ставка не та"}`)
	a.expect(r, http.StatusOK, "Feedback")
	first := decodeFeedbackBody(t, r)

	// Срез для метрик: компания и роль из сессии, trace_id карточки, источник — агент.
	var company, role, traceID, source string
	if err := db.QueryRow(ctx, `SELECT company_id, role, trace_id, data_source FROM insight_feedback
		WHERE user_id = 'usr_cfo' AND insight_id = 'ins_u9000001_key_rate'`).Scan(&company, &role, &traceID, &source); err != nil {
		t.Fatal(err)
	}
	if company != "U_9000001" || role != "cfo" || traceID != card["trace_id"] || source != "agent" {
		t.Fatalf("срез оценки: %s %s %s %s", company, role, traceID, source)
	}

	// Повторная оценка заменяет прежнюю: строка одна, причины и комментарий очищены, created_at прежний.
	r = a.do(http.MethodPut, path, `{"rating":"useful"}`)
	a.expect(r, http.StatusOK, "Feedback")
	second := decodeFeedbackBody(t, r)
	if second.Rating != "useful" || len(second.Reasons) != 0 || second.Comment != nil ||
		!second.CreatedAt.Equal(first.CreatedAt) || second.UpdatedAt.Before(first.UpdatedAt) {
		t.Fatalf("замена: %+v → %+v", first, second)
	}
	var rows int
	if err := db.QueryRow(ctx, `SELECT count(*) FROM insight_feedback`).Scan(&rows); err != nil || rows != 1 {
		t.Fatalf("строк %d: %v", rows, err)
	}
	r = a.do(http.MethodGet, path, "")
	a.expect(r, http.StatusOK, "Feedback")
	if got := decodeFeedbackBody(t, r); got.Rating != "useful" || !got.UpdatedAt.Equal(second.UpdatedAt) {
		t.Fatalf("GET: %+v", got)
	}

	// Скрытая карточка недоступна и для оценки.
	if _, err := db.Exec(ctx, `UPDATE insights SET status = 'hidden' WHERE id = 'ins_u9000001_key_rate'`); err != nil {
		t.Fatal(err)
	}
	if r = a.do(http.MethodPut, path, `{"rating":"useful"}`); r.code != http.StatusNotFound || problemCode(t, r) != "insight_not_found" {
		t.Fatalf("скрытая карточка: %d %s", r.code, r.body)
	}
	if _, err := db.Exec(ctx, `UPDATE insights SET status = 'published' WHERE id = 'ins_u9000001_key_rate'`); err != nil {
		t.Fatal(err)
	}

	if r = a.do(http.MethodDelete, path, ""); r.code != http.StatusNoContent {
		t.Fatalf("DELETE: %d %s", r.code, r.body)
	}
	if r = a.do(http.MethodGet, path, ""); r.code != http.StatusNotFound || problemCode(t, r) != "feedback_not_found" {
		t.Fatalf("после DELETE: %d %s", r.code, r.body)
	}

	// Ограничения таблицы держат справочник и правила и без go-api (py-ai и аналитики пишут в ту же БД).
	insert := `INSERT INTO insight_feedback (user_id, insight_id, company_id, role, data_source, rating, reasons, comment)
		VALUES ('usr_cfo', $1, 'U_9000001', 'cfo', 'agent', $2, $3, $4)`
	for name, args := range map[string][]any{
		"причины у полезной": {"ins_x1", "useful", []string{"other"}, nil},
		"чужая причина":      {"ins_x2", "not_useful", []string{"boring"}, nil},
		"пустой комментарий": {"ins_x3", "not_useful", []string{}, ""},
		"неизвестная оценка": {"ins_x4", "meh", []string{}, nil},
		"кривой id карточки": {"bad id", "useful", []string{}, nil},
	} {
		if _, err := db.Exec(ctx, insert, args...); err == nil {
			t.Errorf("%s: строка принята", name)
		}
	}
	if _, err := db.Exec(ctx, insert, "ins_x5", "not_useful", []string{"obvious", "no_action"}, "ок"); err != nil {
		t.Fatalf("правильная строка: %v", err)
	}

	// Удалённый пользователь уносит свои оценки.
	if _, err := db.Exec(ctx, `DELETE FROM users WHERE id = 'usr_cfo'`); err != nil {
		t.Fatal(err)
	}
	if err := db.QueryRow(ctx, `SELECT count(*) FROM insight_feedback`).Scan(&rows); err != nil || rows != 0 {
		t.Fatalf("после удаления пользователя осталось %d: %v", rows, err)
	}
}
