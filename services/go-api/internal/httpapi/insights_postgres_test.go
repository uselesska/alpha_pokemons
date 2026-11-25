package httpapi

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"net/http"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strings"
	"testing"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/chat"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/storage"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/testdb"
)

// API_MOCKS=false: лента и карточки из таблицы insights, ответы — по тому же OpenAPI, что и моки.
// Карточки — фикстуры contracts/fixtures, записанные так, как их будет писать py-ai.
func TestFeedAndInsightsPostgres(t *testing.T) {
	db := testdb.New(t, "0003_auth.up.sql", "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0009_recommendations.up.sql", "0012_news_and_chat.up.sql", "0013_bank_source_details.up.sql")
	ctx := context.Background()
	cards := loadFixtureCards(t)
	for _, c := range cards {
		putCard(t, db, c, nil)
	}
	// Та же компания, другая роль: казначею — своя карточка, финдиректору она не видна.
	treasurer := withCard(cards["ins_u9000001_key_rate"], map[string]any{"id": "ins_u9000001_key_rate_treasurer", "role": "treasurer"})
	putCard(t, db, treasurer, nil)
	// Снятая с ленты карточка не видна ни в ленте, ни по ссылке.
	hidden := withCard(cards["ins_u9000001_labour"], map[string]any{"id": "ins_u9000001_hidden"})
	putCard(t, db, hidden, nil)
	if _, err := db.Exec(ctx, `UPDATE insights SET status = 'hidden' WHERE id = 'ins_u9000001_hidden'`); err != nil {
		t.Fatal(err)
	}
	// Две карточки с одинаковыми score и датой: порядок — по id, курсор не теряет и не повторяет их.
	tieA := withCard(cards["ins_u9000003_consumption"], map[string]any{
		"id": "ins_u9000003_tie_a", "why_it_matters": cards["ins_u9000003_consumption"]["bank_view"], "bank_view": []any{},
	})
	tieB := withCard(cards["ins_u9000003_consumption"], map[string]any{"id": "ins_u9000003_tie_b"})
	putCard(t, db, tieA, nil)
	putCard(t, db, tieB, nil)

	schemas := compileSchemas(t)
	as := func(company, role string) *api {
		h := NewRouter(Deps{Insights: storage.Insights{DB: db},
			Auth: fixedAuth{viewer: auth.Viewer{UserID: "usr_" + role, CompanyID: company, Role: role, AccessRole: auth.CompanyUser}}})
		return &api{t: t, handler: h, schemas: schemas}
	}

	cfo := as("U_9000001", "cfo")
	r := cfo.get("/feed")
	cfo.expect(r, http.StatusOK, "FeedPage")
	page := decodeFeed(t, r)
	if page.CompanyID != "U_9000001" || page.Role != "cfo" || page.Total != 3 || len(page.Items) != 3 || page.NextCursor != nil {
		t.Fatalf("лента: %+v", page)
	}
	if !slices.IsSortedFunc(page.Items, func(x, y insights.Summary) int {
		if x.Impact.Score != y.Impact.Score {
			return -compareFloat(x.Impact.Score, y.Impact.Score)
		}
		return y.Event.PublishedAt.Compare(x.Event.PublishedAt)
	}) || page.Items[0].ID != "ins_u9000001_key_rate" {
		t.Fatalf("сортировка по impact.score: %v", ids(page.Items))
	}
	// Карточка ленты совпадает с той, что строят моки из той же фикстуры.
	want, err := insights.Summarize(mustJSON(t, cards["ins_u9000001_key_rate"]))
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(normalizeJSON(t, page.Items[0]), normalizeJSON(t, want)) {
		t.Fatalf("сводка разошлась с фикстурой:\n%+v\n%+v", page.Items[0], want)
	}

	// Курсор: по одной карточке — тот же порядок, без пропусков и повторов.
	for _, tc := range []struct {
		company string
		query   string
	}{{"U_9000001", ""}, {"U_9000003", ""}, {"U_9000001", "&impact=risk"}, {"U_9000001", "&bank_view=true"}} {
		a := as(tc.company, "cfo")
		full := decodeFeed(t, a.get("/feed?limit=50"+tc.query))
		var got []string
		cursor := ""
		for range 10 {
			r := a.get("/feed?limit=1" + tc.query + cursor)
			a.expect(r, http.StatusOK, "FeedPage")
			p := decodeFeed(t, r)
			if p.Total != full.Total {
				t.Fatalf("total на странице %d, во всей ленте %d", p.Total, full.Total)
			}
			got = append(got, ids(p.Items)...)
			if p.NextCursor == nil {
				break
			}
			cursor = "&cursor=" + *p.NextCursor
		}
		if !slices.Equal(got, ids(full.Items)) {
			t.Fatalf("%s%s: постранично %v, целиком %v", tc.company, tc.query, got, ids(full.Items))
		}
	}
	ties := ids(decodeFeed(t, as("U_9000003", "cfo").get("/feed")).Items)
	if i := slices.Index(ties, "ins_u9000003_tie_a"); i < 0 || ties[i+1] != "ins_u9000003_tie_b" {
		t.Fatalf("равные score и дата — по id: %v", ties)
	}

	// Фильтр: только риски и смешанное влияние.
	risks := decodeFeed(t, cfo.get("/feed?impact=risk"))
	for _, it := range risks.Items {
		if it.Impact.Direction != "risk" && it.Impact.Direction != "mixed" {
			t.Fatalf("в рисках %s: %s", it.ID, it.Impact.Direction)
		}
	}
	opportunities := decodeFeed(t, cfo.get("/feed?impact=opportunity"))
	if risks.Total == 0 || risks.Total+opportunities.Total < page.Total-countDirection(page.Items, "neutral") {
		t.Fatalf("фильтры: risks=%d opportunities=%d all=%d", risks.Total, opportunities.Total, page.Total)
	}
	bankFeed := decodeFeed(t, cfo.get("/feed?bank_view=true"))
	wantBank := []string{"ins_u9000001_key_rate", "ins_u9000001_labour"}
	if bankFeed.Total != len(wantBank) || !slices.Equal(ids(bankFeed.Items), wantBank) || bankFeed.NextCursor != nil {
		t.Fatalf("фильтр позиции банка: %+v", bankFeed)
	}
	if unfiltered := decodeFeed(t, cfo.get("/feed?bank_view=false")); unfiltered.Total != page.Total || !slices.Equal(ids(unfiltered.Items), ids(page.Items)) {
		t.Fatalf("отключённый фильтр позиции банка: %+v", unfiltered)
	}
	if bank3 := decodeFeed(t, as("U_9000003", "cfo").get("/feed?bank_view=true")); !slices.Equal(ids(bank3.Items), ties) {
		t.Fatalf("фильтр пропустил позицию банка в why_it_matters: %v, ожидали %v", ids(bank3.Items), ties)
	}

	// Роль из сессии: у казначея своя лента из одной карточки.
	tr := decodeFeed(t, as("U_9000001", "treasurer").get("/feed"))
	if tr.Total != 1 || tr.Items[0].ID != "ins_u9000001_key_rate_treasurer" || tr.Items[0].Role != "treasurer" {
		t.Fatalf("лента казначея: %+v", tr)
	}

	// Полная карточка — как её записал агент.
	r = cfo.get("/insights/ins_u9000001_key_rate")
	cfo.expect(r, http.StatusOK, "Insight")
	var got map[string]any
	if err := json.Unmarshal(r.body, &got); err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(got, cards["ins_u9000001_key_rate"]) {
		t.Fatal("карточка из БД отличается от записанной")
	}
	cfo.expect(cfo.get("/insights/ins_u9000001_key_rate/sources"), http.StatusOK, "SourceList")

	if _, err := db.Exec(ctx, `INSERT INTO research_documents (id,file,title,published,pages,url)
		VALUES ('key_rate_0911','test.pdf','Документ о ключевой ставке','2026-09',2,'https://bank.example/report')`); err != nil {
		t.Fatal(err)
	}
	r = cfo.get("/insights/ins_u9000001_key_rate/sources")
	cfo.expect(r, http.StatusOK, "SourceList")
	var sources struct {
		Items []map[string]any `json:"items"`
	}
	if err := json.Unmarshal(r.body, &sources); err != nil {
		t.Fatal(err)
	}
	index := slices.IndexFunc(sources.Items, func(s map[string]any) bool { return s["id"] == "alfa:key_rate_0911#p1" })
	if index < 0 {
		t.Fatalf("источник банка отсутствует: %s", r.body)
	}
	bank := sources.Items[index]
	wantDoc := map[string]any{"id": "key_rate_0911", "date": "2026-09", "page": float64(1)}
	if !reflect.DeepEqual(bank["bank_document"], wantDoc) || bank["title"] != "Документ о ключевой ставке" ||
		bank["url"] != "https://bank.example/report" {
		t.Fatalf("данные каталога отсутствуют: %+v", bank)
	}

	for path, code := range map[string]int{
		"/insights/ins_u9000002_key_rate":                                     http.StatusNotFound,   // другой компании
		"/insights/ins_u9000001_key_rate_treasurer":                           http.StatusNotFound,   // другой роли
		"/insights/ins_u9000001_hidden":                                       http.StatusNotFound,   // снята с ленты
		"/insights/ins_u9000001_hidden/sources":                               http.StatusNotFound,   //
		"/feed?cursor=garbage":                                                http.StatusBadRequest, // не base64
		"/feed?cursor=" + base64.RawURLEncoding.EncodeToString([]byte("o:3")): http.StatusBadRequest, // курсор моков
		"/feed?cursor=" + base64.RawURLEncoding.EncodeToString([]byte(`k1:{"s":2,"p":"2026-09-11T10:30:00Z","i":"ins_x"}`)): http.StatusBadRequest,
		"/feed?role=owner": http.StatusForbidden, // роль задаётся сессией
	} {
		cfo.expect(cfo.get(path), code, "Problem")
	}
	if p := decodeFeed(t, as("U_1", "cfo").get("/feed")); p.Total != 0 || len(p.Items) != 0 || p.NextCursor != nil {
		t.Fatalf("компания без карточек: %+v", p)
	}
}

func TestPublishedFeedWhileAnalysisRunsAndFails(t *testing.T) {
	db := testdb.New(t, "0003_auth.up.sql", "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0009_recommendations.up.sql", "0012_news_and_chat.up.sql")
	ctx := context.Background()
	putCard(t, db, loadFixtureCards(t)["ins_u9000001_key_rate"], nil)
	if _, err := db.Exec(ctx, `
		WITH n AS (
			INSERT INTO news_input_versions(source_news_id,schema_version,input_hash,payload)
			VALUES ('test_123456789abc','news-fulltext/1',repeat('a',64),
			'{"id":"test_123456789abc","schema_version":"news-fulltext/1","title":"Test","body":"Test"}')
			RETURNING id
		), p AS (
			INSERT INTO company_profile_versions(company_id,schema_version,input_hash,payload)
			VALUES ('U_9000001','1.0',repeat('b',64),'{"company_id":"U_9000001"}')
			RETURNING id
		)
		INSERT INTO recommendation_jobs (news_input_version_id,company_profile_version_id,company_id,role,
			pipeline_version,status,lease_token,lease_expires_at)
		SELECT n.id,p.id,'U_9000001','cfo','test','running','test',now()+interval '1 hour' FROM n,p`); err != nil {
		t.Fatal(err)
	}
	calls := 0
	h := NewRouter(Deps{Insights: storage.Insights{DB: db},
		Auth: fixedAuth{viewer: auth.Viewer{CompanyID: "U_9000001", Role: "cfo", AccessRole: auth.CompanyUser}},
		Chat: &chat.Service{AI: askerFunc(func(context.Context, chat.Request, func(chat.Event) error) error {
			calls++
			return errors.New("model unavailable")
		})},
	})
	a := api{t: t, handler: h, schemas: compileSchemas(t)}
	check := func() {
		r := a.get("/feed")
		a.expect(r, http.StatusOK, "FeedPage")
		if p := decodeFeed(t, r); !slices.Equal(ids(p.Items), []string{"ins_u9000001_key_rate"}) || calls != 0 {
			t.Fatalf("saved feed: %+v, model calls: %d", p, calls)
		}
	}
	check()
	if _, err := db.Exec(ctx, `UPDATE recommendation_jobs SET status='failed', lease_token=NULL,
		lease_expires_at=NULL, finished_at=now(), last_error='gateway_timeout'`); err != nil {
		t.Fatal(err)
	}
	check()
}

// Колонки ленты выводятся из карточки триггером; повторный расчёт события заменяет карточку, а не дублирует её.
func TestInsightsTablePostgres(t *testing.T) {
	db := testdb.New(t, "0003_auth.up.sql", "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0009_recommendations.up.sql", "0012_news_and_chat.up.sql")
	ctx := context.Background()
	card := loadFixtureCards(t)["ins_u9000002_gdp"]
	var cluster int64
	if err := db.QueryRow(ctx, `INSERT INTO event_clusters (title, first_published_at, last_published_at)
		VALUES ('ВВП', now(), now()) RETURNING id`).Scan(&cluster); err != nil {
		t.Fatal(err)
	}
	putCard(t, db, card, &cluster)
	updated := withCard(card, map[string]any{"impact": map[string]any{"direction": "opportunity", "level": "low", "score": 0.12}})
	putCard(t, db, updated, &cluster)

	var n int
	var direction string
	var score float64
	if err := db.QueryRow(ctx, `SELECT count(*), min(impact_direction), min(impact_score) FROM insights`).Scan(&n, &direction, &score); err != nil {
		t.Fatal(err)
	}
	if n != 1 || direction != "opportunity" || score != 0.12 {
		t.Fatalf("после пересчёта: rows=%d direction=%s score=%v", n, direction, score)
	}
	// Карточка чужой компании под этим id и карточка без трассы не записываются.
	if _, err := db.Exec(ctx, `INSERT INTO insights (id, company_id, role, card) VALUES ('ins_x', 'U_9000001', 'cfo', $1)`, mustJSON(t, card)); err == nil {
		t.Fatal("id и компания в колонках расходятся с карточкой")
	}
	orphan := withCard(card, map[string]any{"id": "ins_orphan", "trace_id": "tr_missing"})
	if _, err := db.Exec(ctx, `INSERT INTO insights (id, company_id, role, card) VALUES ('ins_orphan', 'U_9000002', 'cfo', $1)`, mustJSON(t, orphan)); err == nil {
		t.Fatal("карточка без трассы записана")
	}

	// Чанки аналитики: ссылка alfa:<документ>#p<страница> и полнотекстовый поиск, вектор — только вместе с моделью.
	if _, err := db.Exec(ctx, `INSERT INTO research_documents (id, file, title, published, pages, topics)
			VALUES ('key_rate_0911', 'ALFA-Macro_Insights-Policy_Rate_11Sep.pdf', 'Ключевая ставка', '2026-09-11', 4, '{key_rate}');
		INSERT INTO research_chunks (document_id, page, chunk_no, content, extractor, embedding, embedding_model)
			VALUES ('key_rate_0911', 2, 0, 'Ставка сохранена на уровне 14%, риторика стала жестче', 'tesseract', '[0.1,0.2,0.3]', 'test-model')`); err != nil {
		t.Fatal(err)
	}
	var ref string
	if err := db.QueryRow(ctx, `SELECT source_ref FROM research_chunks
		WHERE tsv @@ plainto_tsquery('russian', 'ставки') ORDER BY embedding <=> '[0.1,0.2,0.25]' LIMIT 1`).Scan(&ref); err != nil || ref != "alfa:key_rate_0911#p2" {
		t.Fatalf("поиск по чанкам: %q %v", ref, err)
	}
	if _, err := db.Exec(ctx, `INSERT INTO research_chunks (document_id, page, chunk_no, content, extractor, embedding)
		VALUES ('key_rate_0911', 3, 0, 'текст', 'tesseract', '[1,2]')`); err == nil {
		t.Fatal("вектор без модели записан")
	}
}

func loadFixtureCards(t *testing.T) map[string]map[string]any {
	t.Helper()
	paths, err := filepath.Glob(filepath.Join(contractsDir, "fixtures", "insights", "*.json"))
	if err != nil || len(paths) == 0 {
		t.Fatalf("нет фикстур: %v", err)
	}
	out := map[string]map[string]any{}
	for _, p := range paths {
		raw, err := os.ReadFile(p)
		if err != nil {
			t.Fatal(err)
		}
		var card map[string]any
		if err := json.Unmarshal(raw, &card); err != nil {
			t.Fatal(err)
		}
		out[card["id"].(string)] = card
	}
	return out
}

// putCard пишет карточку так, как это делает py-ai: трасса, затем карточка (с кластером — upsert по событию).
func putCard(t *testing.T, db *pgxpool.Pool, card map[string]any, cluster *int64) {
	t.Helper()
	ctx := context.Background()
	if _, err := db.Exec(ctx, `INSERT INTO agent_traces (id, purpose, company_id, role, status, outcome, finished_at)
		VALUES ($1, 'feed', $2, $3, 'completed', 'relevant', now()) ON CONFLICT (id) DO NOTHING`,
		card["trace_id"], card["company_id"], card["role"]); err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(ctx, `INSERT INTO insights (id, company_id, role, cluster_id, card) VALUES ($1, $2, $3, $4, $5)
		ON CONFLICT (cluster_id, company_id, role) WHERE cluster_id IS NOT NULL
		DO UPDATE SET card = EXCLUDED.card, news_id = EXCLUDED.news_id`,
		card["id"], card["company_id"], card["role"], cluster, mustJSON(t, card)); err != nil {
		t.Fatalf("%s: %v", card["id"], err)
	}
}

// withCard — копия карточки с заменёнными полями верхнего уровня.
func withCard(card map[string]any, patch map[string]any) map[string]any {
	out := make(map[string]any, len(card))
	for k, v := range card {
		out[k] = v
	}
	for k, v := range patch {
		out[k] = v
	}
	return out
}

func mustJSON(t *testing.T, v any) json.RawMessage {
	t.Helper()
	raw, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

// normalizeJSON — значение после JSON-круга: порядок ключей и представление чисел не важны для сравнения.
func normalizeJSON(t *testing.T, v any) any {
	t.Helper()
	var out any
	if err := json.Unmarshal(mustJSON(t, v), &out); err != nil {
		t.Fatal(err)
	}
	return out
}

func ids(items []insights.Summary) []string {
	out := make([]string, len(items))
	for i, it := range items {
		out[i] = it.ID
	}
	return out
}

func countDirection(items []insights.Summary, direction string) int {
	n := 0
	for _, it := range items {
		if it.Impact.Direction == direction {
			n++
		}
	}
	return n
}

func compareFloat(a, b float64) int {
	switch {
	case a < b:
		return -1
	case a > b:
		return 1
	}
	return 0
}

// GET /insights/{id}/trace на Postgres: трасса и шаги, которые пишет py-ai, по контракту InsightTrace.
func TestTracePostgres(t *testing.T) {
	db := testdb.New(t, "0003_auth.up.sql", "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0007_audit.up.sql", "0009_recommendations.up.sql", "0012_news_and_chat.up.sql", "0013_bank_source_details.up.sql")
	ctx := context.Background()
	card := loadFixtureCards(t)["ins_u9000001_key_rate"]
	putCard(t, db, card, nil)
	traceID := card["trace_id"].(string)
	if _, err := db.Exec(ctx, `UPDATE agent_traces SET plan = '["Найти позицию Альфа-Банка по ставке", {"tool": "get_company_profile"}]',
			critic_iterations = 1, prompt_tokens = 5200, completion_tokens = 900, cost_rub = 1.25, user_id = NULL
		WHERE id = $1`, traceID); err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(ctx, `INSERT INTO agent_trace_steps (trace_id, seq, stage, name, status, summary, source_ids, feature_refs, model, duration_ms, input, output)
		VALUES ($1, 2, 'tool', 'search_alfa_research', 'ok', 'Найдено 2 фрагмента аналитики', '{alfa:key_rate_0911#p1}', '{}', NULL, 140,
				'{"query": "ставка"}', '{"chunks": ["сырой текст"]}'),
			($1, 1, 'plan', 'plan', 'ok', NULL, '{}', '{CL_PRODUCT_LOA_MARK}', 'glm-5.3-flash', NULL, NULL, NULL),
			($1, 3, 'critic', 'critic', 'error', 'Нет источника у утверждения о лизинге', '{}', '{}', 'glm-5.3-flash', 800, NULL, NULL)`,
		traceID); err != nil {
		t.Fatal(err)
	}
	h := NewRouter(Deps{Insights: storage.Insights{DB: db}, Traces: storage.Insights{DB: db},
		Auth: fixedAuth{viewer: auth.Viewer{UserID: "usr_cfo", CompanyID: "U_9000001", Role: "cfo", AccessRole: auth.CompanyUser}}})
	a := &api{t: t, handler: h, schemas: compileSchemas(t)}
	r := a.get("/insights/ins_u9000001_key_rate/trace")
	a.expect(r, http.StatusOK, "InsightTrace")
	var tr insights.Trace
	if err := json.Unmarshal(r.body, &tr); err != nil {
		t.Fatal(err)
	}
	if tr.TraceID != traceID || tr.DataSource != insights.TraceFromAgent || tr.Status != "completed" || *tr.Outcome != "relevant" ||
		tr.CriticIterations != 1 || tr.Usage.PromptTokens != 5200 || *tr.Usage.CostRUB != 1.25 || tr.FinishedAt == nil {
		t.Fatalf("трасса: %+v", tr)
	}
	if !slices.Equal(tr.Plan, []string{"Найти позицию Альфа-Банка по ставке", `{"tool": "get_company_profile"}`}) {
		t.Fatalf("план: %q", tr.Plan)
	}
	if len(tr.Steps) != 3 || tr.Steps[0].Seq != 1 || tr.Steps[0].Summary != nil || *tr.Steps[0].Model != "glm-5.3-flash" ||
		tr.Steps[1].SourceIDs[0] != "alfa:key_rate_0911#p1" || tr.Steps[2].Status != "error" {
		t.Fatalf("шаги: %+v", tr.Steps)
	}
	if len(tr.Sources) != len(card["sources"].([]any)) || len(tr.Features) != len(card["relevance"].(map[string]any)["matched_features"].([]any)) {
		t.Fatalf("источники %d, признаки %d", len(tr.Sources), len(tr.Features))
	}
	if strings.Contains(string(r.body), "сырой текст") {
		t.Fatal("сырой ответ инструмента ушёл наружу")
	}

	other := NewRouter(Deps{Insights: storage.Insights{DB: db}, Traces: storage.Insights{DB: db},
		Auth: fixedAuth{viewer: auth.Viewer{UserID: "usr_3", CompanyID: "U_9000003", Role: "cfo", AccessRole: auth.CompanyUser}}})
	b := &api{t: t, handler: other, schemas: a.schemas}
	b.expect(b.get("/insights/ins_u9000001_key_rate/trace"), http.StatusNotFound, "Problem")
	if _, err := db.Exec(ctx, `UPDATE insights SET status = 'hidden'`); err != nil {
		t.Fatal(err)
	}
	a.expect(a.get("/insights/ins_u9000001_key_rate/trace"), http.StatusNotFound, "Problem")
}

func TestPostgresChatHistoryScopeAndOrder(t *testing.T) {
	db := testdb.New(t, "0003_auth.up.sql", "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0009_recommendations.up.sql", "0012_news_and_chat.up.sql")
	ctx := t.Context()
	cardID := "ins_u9000001_key_rate"
	putCard(t, db, loadFixtureCards(t)[cardID], nil)
	_, err := db.Exec(ctx, `INSERT INTO users(id,login,password_hash,access_role,company_id,business_role) VALUES('u1','one','x','company_user','U_9000001','cfo')`)
	if err != nil {
		t.Fatal(err)
	}
	history := storage.ChatHistory{DB: db}
	req := chat.Request{UserID: "u1", CompanyID: "U_9000001", Role: "cfo", InsightID: cardID, Question: "Вопрос"}
	for _, s := range []string{"a", "b", "c", "d", "e"} {
		if err := history.Append(ctx, req, s); err != nil {
			t.Fatal(err)
		}
	}
	turns, err := history.Recent(ctx, req)
	if err != nil || len(turns) != 4 || turns[0].Answer != "b" || turns[3].Answer != "e" {
		t.Fatalf("turns=%v error=%v", turns, err)
	}
	for _, mutate := range []func(*chat.Request){
		func(r *chat.Request) { r.UserID = "u2" }, func(r *chat.Request) { r.Role = "ceo" },
		func(r *chat.Request) { r.CompanyID = "U_9000002" }, func(r *chat.Request) { r.InsightID = "ins_other" },
	} {
		other := req
		mutate(&other)
		turns, err := history.Recent(ctx, other)
		if err != nil || len(turns) != 0 {
			t.Fatalf("context leaked: %v %v", turns, err)
		}
	}
}

func TestFeedRankAndDatePostgres(t *testing.T) {
	db := testdb.New(t, "0003_auth.up.sql", "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0009_recommendations.up.sql", "0012_news_and_chat.up.sql")
	ctx := context.Background()
	cards := loadFixtureCards(t)
	older := cards["ins_u9000001_key_rate"]
	newer := cards["ins_u9000001_steel_demand"]
	putCard(t, db, older, nil)
	putCard(t, db, newer, nil)
	migration, err := os.ReadFile(filepath.Join("..", "..", "migrations", "0014_feed_ranking.up.sql"))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(ctx, string(migration)); err != nil {
		t.Fatal(err)
	}
	var score int
	if err := db.QueryRow(ctx, "SELECT rank_score FROM current_insights WHERE id=$1", older["id"]).Scan(&score); err != nil || score == 0 {
		t.Fatalf("legacy rank backfill: score=%d err=%v", score, err)
	}
	var fresh, stale, future int
	if err := db.QueryRow(ctx, `SELECT feed_freshness('2026-11-24 23:30:00-01'::timestamptz, '2026-11-25'::date),
		feed_freshness('2026-11-13 00:00:00Z'::timestamptz, '2026-11-25'::date),
		feed_freshness('2026-11-26 00:00:00Z'::timestamptz, '2026-11-25'::date)`).Scan(&fresh, &stale, &future); err != nil ||
		fresh != 12 || stale != 0 || future != 0 {
		t.Fatalf("freshness: today=%d stale=%d future=%d err=%v", fresh, stale, future, err)
	}
	expected := 36 + 16 + 4 + 9 + 4
	ranked := withCard(older, map[string]any{"ranking": map[string]any{
		"version": "reading-order/2",
		"score":   expected,
		"components": map[string]int{
			"company_match": 36, "modality": 16, "source": 4, "company_evidence": 9, "role_action": 4,
		},
	}})
	if _, err := db.Exec(ctx, "UPDATE insights SET card=$1 WHERE id=$2", mustJSON(t, ranked), older["id"]); err != nil {
		t.Fatal(err)
	}
	var updated int
	if err := db.QueryRow(ctx, "SELECT rank_score FROM current_insights WHERE id=$1", older["id"]).Scan(&updated); err != nil || updated != expected || updated <= score {
		t.Fatalf("rank trigger: score=%d expected=%d old=%d err=%v", updated, expected, score, err)
	}
	query := insights.FeedQuery{CompanyID: "U_9000001", Role: "cfo", Limit: 1}
	rank := storage.Insights{DB: db, FeedOrder: "rank"}
	byDate := storage.Insights{DB: db, FeedOrder: "date"}
	rankPage, err := rank.Feed(ctx, query)
	if err != nil || !slices.Equal(ids(rankPage.Items), []string{older["id"].(string)}) || rankPage.NextCursor == nil {
		t.Fatalf("rank page: %+v err=%v", rankPage, err)
	}
	datePage, err := byDate.Feed(ctx, query)
	if err != nil || !slices.Equal(ids(datePage.Items), []string{newer["id"].(string)}) || datePage.NextCursor == nil {
		t.Fatalf("date page: %+v err=%v", datePage, err)
	}
	query.Cursor = *rankPage.NextCursor
	second, err := rank.Feed(ctx, query)
	if err != nil || !slices.Equal(ids(second.Items), []string{newer["id"].(string)}) || second.NextCursor != nil {
		t.Fatalf("next rank page: %+v err=%v", second, err)
	}
	if _, err = byDate.Feed(ctx, query); !errors.Is(err, insights.ErrBadCursor) {
		t.Fatalf("rank cursor after switching to date: %v", err)
	}
	// Simulate continuing a cursor opened on the publication day. Recomputing
	// freshness with today's date would make the first card appear again.
	rawCursor, err := base64.RawURLEncoding.DecodeString(query.Cursor)
	if err != nil {
		t.Fatal(err)
	}
	body, ok := strings.CutPrefix(string(rawCursor), "k3:rank:")
	var anchored map[string]any
	if !ok || json.Unmarshal([]byte(body), &anchored) != nil || anchored["d"] == nil {
		t.Fatalf("rank cursor did not include its evaluation day: %q", rawCursor)
	}
	anchored["d"] = "2026-09-11"
	anchored["s"] = expected + 12
	query.Cursor = base64.RawURLEncoding.EncodeToString(append([]byte("k3:rank:"), mustJSON(t, anchored)...))
	second, err = rank.Feed(ctx, query)
	if err != nil || !slices.Equal(ids(second.Items), []string{newer["id"].(string)}) || second.NextCursor != nil {
		t.Fatalf("rank page using the original evaluation day: %+v err=%v", second, err)
	}
	rollback, err := os.ReadFile(filepath.Join("..", "..", "migrations", "0014_feed_ranking.down.sql"))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(ctx, string(rollback)); err != nil {
		t.Fatal(err)
	}
	query.Cursor = *datePage.NextCursor
	second, err = byDate.Feed(ctx, query)
	if err != nil || !slices.Equal(ids(second.Items), []string{older["id"].(string)}) || second.NextCursor != nil {
		t.Fatalf("date page after rollback: %+v err=%v", second, err)
	}
}
