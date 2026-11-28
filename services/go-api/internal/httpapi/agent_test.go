package httpapi

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/santhosh-tekuri/jsonschema/v6"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/aiclient"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/audit"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/chat"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mockdata"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/quota"
)

// agentAPI — mock-режим с трассами и чатом; ai — агент чата (по умолчанию демо-поток без задержек).
func agentAPI(t *testing.T, svc func(*chat.Service), deps func(*Deps)) *api {
	t.Helper()
	mocks, err := mockdata.Load(filepath.Join(contractsDir, "fixtures"))
	if err != nil {
		t.Fatal(err)
	}
	s := &chat.Service{Insights: mocks, Companies: mocks, AI: mockdata.DemoAsker{}, InFlight: &quota.InFlight{}, Timeout: 5 * time.Second}
	if svc != nil {
		svc(s)
	}
	d := Deps{Insights: mocks, Companies: mocks, Traces: mocks, Chat: s, Mock: true,
		Auth: auth.DemoTokens{Default: mocks.DefaultViewer(), Known: mocks.HasCompany}}
	if deps != nil {
		deps(&d)
	}
	return &api{t: t, handler: NewRouter(d), schemas: compileSchemas(t), mocks: mocks}
}

func (a *api) post(path, body string, headers ...string) response {
	a.t.Helper()
	req := httptest.NewRequest(http.MethodPost, path, strings.NewReader(body))
	req.Header.Set("Content-Type", "application/json")
	for i := 0; i+1 < len(headers); i += 2 {
		req.Header.Set(headers[i], headers[i+1])
	}
	rec := httptest.NewRecorder()
	a.handler.ServeHTTP(rec, req)
	return response{code: rec.Code, header: rec.Header(), body: rec.Body.Bytes()}
}

type sseEvent struct {
	id, name string
	data     map[string]any
	raw      []byte
}

// readStream разбирает ответ /ask и проверяет каждое событие по agent-event.schema.json.
func (a *api) readStream(r response) []sseEvent {
	a.t.Helper()
	if r.code != http.StatusOK || r.header.Get("Content-Type") != "text/event-stream" {
		a.t.Fatalf("поток: %d %s %s", r.code, r.header.Get("Content-Type"), r.body)
	}
	var out []sseEvent
	var cur sseEvent
	sc := bufio.NewScanner(bytes.NewReader(r.body))
	sc.Buffer(nil, 1<<20)
	for sc.Scan() {
		line := sc.Text()
		switch {
		case line == "":
			if cur.raw != nil {
				out = append(out, cur)
			}
			cur = sseEvent{}
		case strings.HasPrefix(line, ":"):
		case strings.HasPrefix(line, "id: "):
			cur.id = strings.TrimPrefix(line, "id: ")
		case strings.HasPrefix(line, "event: "):
			cur.name = strings.TrimPrefix(line, "event: ")
		case strings.HasPrefix(line, "data: "):
			cur.raw = []byte(strings.TrimPrefix(line, "data: "))
			if err := json.Unmarshal(cur.raw, &cur.data); err != nil {
				a.t.Fatalf("data не JSON: %s", cur.raw)
			}
			inst, _ := jsonschema.UnmarshalJSON(bytes.NewReader(cur.raw))
			if err := a.schemas["AgentEvent"].Validate(inst); err != nil {
				a.t.Fatalf("событие не по схеме: %v\n%s", err, cur.raw)
			}
		default:
			a.t.Fatalf("строка не по формату SSE: %q", line)
		}
	}
	for i, ev := range out {
		if ev.name != ev.data["type"] || ev.id != strconv.Itoa(i+1) {
			a.t.Fatalf("событие %d: event=%s type=%v id=%s", i, ev.name, ev.data["type"], ev.id)
		}
	}
	return out
}

func types(events []sseEvent) []string {
	var out []string
	for _, ev := range events {
		out = append(out, ev.name)
	}
	return out
}

func TestTraceFollowsContract(t *testing.T) {
	a := agentAPI(t, nil, nil)
	for _, company := range a.mocks.Companies() {
		page := decodeFeed(t, a.get("/feed", "Authorization", token(company, "cfo")))
		for _, item := range page.Items {
			r := a.get("/insights/"+item.ID+"/trace", "Authorization", token(company, "cfo"))
			a.expect(r, http.StatusOK, "InsightTrace")
			var tr insights.Trace
			if err := json.Unmarshal(r.body, &tr); err != nil {
				t.Fatal(err)
			}
			if tr.InsightID != item.ID || tr.TraceID != item.TraceID || tr.DataSource != insights.TraceFromFixture || len(tr.Steps) == 0 {
				t.Fatalf("%s: %+v", item.ID, tr)
			}
			// Каждый источник и признак, найденный на шаге, есть в итоговых источниках и признаках карточки.
			sources, features := map[string]bool{}, map[string]bool{}
			for _, s := range tr.Sources {
				var src struct{ ID string }
				_ = json.Unmarshal(s, &src)
				sources[src.ID] = true
			}
			for _, f := range tr.Features {
				var feat struct{ Ref string }
				_ = json.Unmarshal(f, &feat)
				features[feat.Ref] = true
			}
			var used int
			for _, st := range tr.Steps {
				for _, id := range st.SourceIDs {
					used++
					if !sources[id] {
						t.Errorf("%s: шаг %s ссылается на %s вне карточки", item.ID, st.Name, id)
					}
				}
				for _, ref := range st.FeatureRefs {
					if !features[ref] {
						t.Errorf("%s: шаг %s ссылается на признак %s вне карточки", item.ID, st.Name, ref)
					}
				}
			}
			if used != len(tr.Sources) {
				t.Errorf("%s: шаги нашли %d источников из %d", item.ID, used, len(tr.Sources))
			}
		}
	}
	own := decodeFeed(t, a.get("/feed", "Authorization", token("U_9000001", "cfo"))).Items[0].ID
	a.expect(a.get("/insights/"+own+"/trace", "Authorization", token("U_9000002", "cfo")), http.StatusNotFound, "Problem")
	a.expect(a.get("/insights/42/trace"), http.StatusBadRequest, "Problem")
	a.expect(a.get("/insights/"+own+"/trace?role=boss"), http.StatusBadRequest, "Problem")
}

func TestAskStreamsDemoAnswer(t *testing.T) {
	a := agentAPI(t, nil, nil)
	for _, company := range a.mocks.Companies() {
		for _, item := range decodeFeed(t, a.get("/feed", "Authorization", token(company, "cfo"))).Items {
			r := a.post("/insights/"+item.ID+"/ask", `{"question":"  Что это значит для наших кредитов?  "}`, "Authorization", token(company, "cfo"))
			events := a.readStream(r)
			got := types(events)
			if got[0] != chat.EventRunStarted || got[len(got)-2] != chat.EventAnswer || got[len(got)-1] != chat.EventDone ||
				slices.Contains(got, chat.EventError) {
				t.Fatalf("%s: порядок событий %v", item.ID, got)
			}
			if events[0].data["request_id"] != r.header.Get("X-Request-Id") || events[0].data["insight_id"] != item.ID {
				t.Fatalf("run_started: %v, X-Request-Id %s", events[0].data, r.header.Get("X-Request-Id"))
			}
			answer := events[len(events)-2].data
			if gaps, _ := answer["data_gaps"].([]any); len(gaps) != 1 || gaps[0] != mockdata.DemoNotice {
				t.Fatalf("демо-ответ без пометки: %v", answer)
			}
			// Каждый шаг: сначала running, потом итог с тем же seq.
			status := map[float64][]string{}
			for _, ev := range events {
				if ev.name == chat.EventStep {
					status[ev.data["seq"].(float64)] = append(status[ev.data["seq"].(float64)], ev.data["status"].(string))
				}
			}
			for seq, s := range status {
				if !slices.Equal(s, []string{"running", "ok"}) {
					t.Fatalf("шаг %v: %v", seq, s)
				}
			}
		}
	}
}

func TestAskErrorsBeforeStream(t *testing.T) {
	var limited bool
	release := make(chan struct{})
	a := agentAPI(t, func(s *chat.Service) {
		s.Quota = &quota.Limiter{Limit: 100, Usage: usageFunc(func() int64 {
			if limited {
				return 100
			}
			return 0
		})}
	}, nil)
	own := "ins_u9000001_key_rate"
	ask := func(body string, headers ...string) response {
		return a.post("/insights/"+own+"/ask", body, append([]string{"Authorization", token("U_9000001", "cfo")}, headers...)...)
	}
	for name, tc := range map[string]struct {
		body string
		code int
	}{
		"не JSON":            {`вопрос`, http.StatusBadRequest},
		"пустой вопрос":      {`{"question":"   "}`, http.StatusBadRequest},
		"длинный вопрос":     {`{"question":"` + strings.Repeat("я", 1001) + `"}`, http.StatusBadRequest},
		"лишнее поле":        {`{"question":"ок","company_id":"U_9000002"}`, http.StatusBadRequest},
		"два объекта":        {`{"question":"ок"}{"question":"ещё"}`, http.StatusBadRequest},
		"больше 8 КиБ":       {`{"question":"` + strings.Repeat("a", 9000) + `"}`, http.StatusRequestEntityTooLarge},
		"нет карточки":       {`{"question":"ок"}`, http.StatusNotFound},
		"кривая роль":        {`{"question":"ок"}`, http.StatusBadRequest},
		"сценарий error":     {`{"question":"ок"}`, http.StatusInternalServerError},
		"1000 символов — ок": {`{"question":"` + strings.Repeat("я", 1000) + `"}`, http.StatusOK},
	} {
		t.Run(name, func(t *testing.T) {
			a.t = t
			var r response
			switch name {
			case "нет карточки":
				r = a.post("/insights/ins_nope/ask", tc.body, "Authorization", token("U_9000001", "cfo"))
			case "кривая роль":
				r = a.post("/insights/"+own+"/ask?role=boss", tc.body, "Authorization", token("U_9000001", "cfo"))
			case "сценарий error":
				r = ask(tc.body, "X-Mock-Scenario", "error")
			default:
				r = ask(tc.body)
			}
			if tc.code == http.StatusOK {
				a.readStream(r)
				return
			}
			a.expect(r, tc.code, "Problem")
		})
	}
	a.t = t

	limited = true
	r := ask(`{"question":"ок"}`)
	a.expect(r, http.StatusTooManyRequests, "Problem")
	if !strings.Contains(string(r.body), "quota_exceeded") {
		t.Fatalf("лимит: %s", r.body)
	}
	if n, err := strconv.Atoi(r.header.Get("Retry-After")); err != nil || n < 1 || n > 24*3600 {
		t.Fatalf("Retry-After %q", r.header.Get("Retry-After"))
	}
	limited = false

	// Второй вопрос того же пользователя, пока первый в работе, — 429; другой пользователь не ждёт.
	started := make(chan struct{})
	var once sync.Once
	blocking := agentAPI(t, func(s *chat.Service) {
		s.AI = askerFunc(func(ctx context.Context, req chat.Request, emit func(chat.Event) error) error {
			if req.UserID == "demo:U_9000001:cfo" {
				once.Do(func() { close(started) })
				<-release
			}
			return emit(mustEvent(t, map[string]any{"type": "error", "code": "ai_unavailable", "message": "нет"}))
		})
	}, nil)
	first := make(chan response)
	go func() {
		first <- blocking.post("/insights/"+own+"/ask", `{"question":"ок"}`, "Authorization", token("U_9000001", "cfo"))
	}()
	<-started
	busy := blocking.post("/insights/"+own+"/ask", `{"question":"ещё"}`, "Authorization", token("U_9000001", "cfo"))
	blocking.expect(busy, http.StatusTooManyRequests, "Problem")
	if !strings.Contains(string(busy.body), "ask_in_progress") {
		t.Fatalf("второй вопрос: %s", busy.body)
	}
	blocking.readStream(blocking.post("/insights/"+own+"/ask", `{"question":"ок"}`, "Authorization", token("U_9000001", "treasurer")))
	close(release)
	r = <-first
	blocking.t = t
	if got := types(blocking.readStream(r)); !slices.Equal(got, []string{"run_started", "error", "done"}) {
		t.Fatalf("после ошибки агента: %v", got)
	}
	// Слот освобождён: следующий вопрос снова принимается.
	blocking.readStream(blocking.post("/insights/"+own+"/ask", `{"question":"ок"}`, "Authorization", token("U_9000001", "cfo")))
}

// sessionAuth — вход по сессиям: «Bearer <сессия>» — один пользователь usr_cfo, у каждого ноутбука своя сессия.
type sessionAuth struct{ viewer auth.Viewer }

func (a sessionAuth) Authenticate(r *http.Request) (auth.Viewer, error) {
	v := a.viewer
	v.SessionID = strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer ")
	return v, nil
}

// Несколько ноутбуков под одним аккаунтом спрашивают одновременно; с одного входа — по-прежнему один вопрос.
func TestAskParallelSessionsOfOneUser(t *testing.T) {
	own := "ins_u9000001_key_rate"
	release := make(chan struct{})
	started := make(chan string, 4)
	a := agentAPI(t, func(s *chat.Service) {
		s.InFlight = &quota.InFlight{MaxPerUser: 2}
		s.AI = askerFunc(func(ctx context.Context, req chat.Request, emit func(chat.Event) error) error {
			started <- req.Question
			<-release
			return emit(mustEvent(t, map[string]any{"type": "error", "code": "ai_unavailable", "message": "нет"}))
		})
	}, func(d *Deps) {
		d.Auth = sessionAuth{viewer: auth.Viewer{UserID: "usr_cfo", CompanyID: "U_9000001", Role: "cfo", AccessRole: auth.CompanyUser}}
	})
	ask := func(session, question string) response {
		return a.post("/insights/"+own+"/ask", `{"question":"`+question+`"}`, "Authorization", "Bearer "+session)
	}
	results := make(chan response, 2)
	for _, session := range []string{"laptop1", "laptop2"} {
		go func() { results <- ask(session, session) }()
	}
	// Оба вопроса дошли до агента одновременно: ни один не ждёт другого.
	got := []string{<-started, <-started}
	slices.Sort(got)
	if !slices.Equal(got, []string{"laptop1", "laptop2"}) {
		t.Fatalf("параллельно: %v", got)
	}
	same := ask("laptop1", "ещё")
	a.expect(same, http.StatusTooManyRequests, "Problem")
	if !strings.Contains(string(same.body), "ask_in_progress") || !strings.Contains(string(same.body), "предыдущий вопрос") {
		t.Fatalf("тот же вход: %s", same.body)
	}
	third := ask("laptop3", "третий")
	a.expect(third, http.StatusTooManyRequests, "Problem")
	if !strings.Contains(string(third.body), "других устройств") {
		t.Fatalf("сверх ASK_MAX_PARALLEL_PER_USER: %s", third.body)
	}
	close(release)
	for range 2 {
		if got := types(a.readStream(<-results)); !slices.Equal(got, []string{"run_started", "error", "done"}) {
			t.Fatalf("поток: %v", got)
		}
	}
	// Слоты освобождены.
	a.readStream(ask("laptop3", "теперь можно"))
}

// Агент упал, завис или нарушил контракт — поток всё равно заканчивается error и done, а не обрывом.
func TestAskAgentFailures(t *testing.T) {
	step := map[string]any{"type": "step", "seq": 1, "stage": "tool", "name": "search_alfa_research", "status": "running",
		"summary": nil, "source_ids": []string{}, "feature_refs": []string{}, "duration_ms": nil}
	answer := func(sourceID string) map[string]any {
		return map[string]any{"type": "answer", "outcome": "answered", "sources": []any{}, "data_gaps": []any{},
			"claims": []any{map[string]any{"kind": "ai_inference", "text": "Вывод", "source_ids": []string{sourceID}, "feature_refs": []string{}}}}
	}
	done := map[string]any{"type": "done", "trace_id": "tr_chat_1", "usage": map[string]any{"prompt_tokens": 10, "completion_tokens": 5, "cost_rub": 0.01}}
	for _, tc := range []struct {
		name   string
		events []map[string]any
		err    error
		code   string
		want   []string
	}{
		{"не реализовано", nil, aiclient.Error{Code: "ai_not_implemented", Message: "нет"}, "ai_not_implemented", []string{"run_started", "error", "done"}},
		{"ответ со ссылкой в никуда", []map[string]any{step, answer("news:nowhere")}, nil, "ai_invalid_response", []string{"run_started", "step", "error", "done"}},
		{"done без ответа", []map[string]any{step, done}, nil, "ai_invalid_response", []string{"run_started", "step", "error", "done"}},
		{"поток без done", []map[string]any{step, answer("news:cbr_rate_20260911")}, nil, "ai_invalid_response", []string{"run_started", "step", "answer", "error", "done"}},
		{"зависание", []map[string]any{step}, nil, "ask_timeout", []string{"run_started", "step", "error", "done"}},
		{"нормальный ответ", []map[string]any{step, answer("news:cbr_rate_20260911"), done}, nil, "", []string{"run_started", "step", "answer", "done"}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			sink := &auditSink{}
			log := audit.Start(sink, 10)
			a := agentAPI(t, func(s *chat.Service) {
				s.Timeout, s.Audit = 200*time.Millisecond, log
				s.AI = askerFunc(func(ctx context.Context, req chat.Request, emit func(chat.Event) error) error {
					if req.RequestID == "" || req.Question != "ок" || req.InsightID != "ins_u9000001_key_rate" || req.Profile == nil || len(req.Insight) == 0 {
						t.Errorf("запрос к агенту: %+v", req)
					}
					for _, ev := range tc.events {
						if err := emit(mustEvent(t, ev)); err != nil {
							return err
						}
					}
					if tc.name == "зависание" {
						<-ctx.Done()
						return ctx.Err()
					}
					return tc.err
				})
			}, nil)
			events := a.readStream(a.post("/insights/ins_u9000001_key_rate/ask", `{"question":"ок"}`, "Authorization", token("U_9000001", "cfo")))
			if got := types(events); !slices.Equal(got, tc.want) {
				t.Fatalf("события %v, ждали %v", got, tc.want)
			}
			if tc.code != "" && events[len(events)-2].data["code"] != tc.code {
				t.Fatalf("код ошибки %v, ждали %s", events[len(events)-2].data["code"], tc.code)
			}
			if err := log.Close(context.Background()); err != nil {
				t.Fatal(err)
			}
			calls := sink.of(audit.KindAICall)
			if len(calls) != 1 || calls[0].Target != "ins_u9000001_key_rate" || calls[0].RequestID != events[0].data["request_id"] {
				t.Fatalf("аудит вызова агента: %+v", calls)
			}
			if tc.code == "" && (calls[0].Status != audit.StatusOK || calls[0].TraceID != "tr_chat_1" || *calls[0].PromptTokens != 10) ||
				tc.code != "" && (calls[0].Status != audit.StatusError || calls[0].Details["code"] != tc.code) {
				t.Fatalf("аудит: %+v", calls[0])
			}
			if _, leaked := calls[0].Details["question"]; leaked {
				t.Fatal("текст вопроса попал в журнал")
			}
		})
	}
}

func TestAskWithoutDeadline(t *testing.T) {
	a := agentAPI(t, func(s *chat.Service) {
		s.Timeout = 0
		s.AI = askerFunc(func(ctx context.Context, req chat.Request, emit func(chat.Event) error) error {
			if _, ok := ctx.Deadline(); ok {
				t.Error("ASK_TIMEOUT=0s created a deadline")
			}
			return (mockdata.DemoAsker{}).Ask(ctx, req, emit)
		})
	}, nil)
	events := types(a.readStream(a.post("/insights/ins_u9000001_key_rate/ask", `{"question":"ок"}`, "Authorization", token("U_9000001", "cfo"))))
	if !slices.Contains(events, "answer") || slices.Contains(events, "error") {
		t.Fatalf("unexpected events: %v", events)
	}
}

func TestAuditRecordsRequests(t *testing.T) {
	sink := &auditSink{}
	log := audit.Start(sink, 100)
	a := agentAPI(t, func(s *chat.Service) { s.Audit = log }, func(d *Deps) { d.Audit = log })
	feed := a.get("/feed", "Authorization", token("U_9000001", "treasurer"))
	a.get("/insights/ins_nope", "Authorization", token("U_9000001", "cfo"))
	a.get("/feed", "Authorization", "Bearer garbage")
	a.get("/health/none")
	ask := a.post("/insights/ins_u9000001_key_rate/ask", `{"question":"ок"}`, "Authorization", token("U_9000001", "cfo"))
	if err := log.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	reqs := sink.of(audit.KindHTTPRequest)
	if len(reqs) != 5 {
		t.Fatalf("записей %d: %+v", len(reqs), reqs)
	}
	f, missing, unauth, unknown, asked := reqs[0], reqs[1], reqs[2], reqs[3], reqs[4]
	if f.Action != "GET /feed" || f.Status != audit.StatusOK || f.HTTPStatus != 200 || f.UserID != "demo:U_9000001:treasurer" ||
		f.CompanyID != "U_9000001" || f.AccessRole != auth.CompanyUser || f.RequestID != feed.header.Get("X-Request-Id") || f.RequestID == "" {
		t.Fatalf("лента: %+v", f)
	}
	if missing.Action != "GET /insights/{insight_id}" || missing.Target != "ins_nope" || missing.Status != audit.StatusError || missing.Details["code"] != "insight_not_found" {
		t.Fatalf("404: %+v", missing)
	}
	if unauth.Status != audit.StatusDenied || unauth.UserID != "" || unauth.Details["code"] != "unauthorized" {
		t.Fatalf("401: %+v", unauth)
	}
	if unknown.Action != "GET unmatched" {
		t.Fatalf("неизвестный путь: %+v", unknown)
	}
	if asked.Action != "POST /insights/{insight_id}/ask" || asked.RequestID != ask.header.Get("X-Request-Id") ||
		len(sink.of(audit.KindAICall)) != 1 || sink.of(audit.KindAICall)[0].RequestID != asked.RequestID {
		t.Fatalf("вопрос: %+v / %+v", asked, sink.of(audit.KindAICall))
	}
}

type askerFunc func(ctx context.Context, req chat.Request, emit func(chat.Event) error) error

func (f askerFunc) Ask(ctx context.Context, req chat.Request, emit func(chat.Event) error) error {
	return f(ctx, req, emit)
}

type usageFunc func() int64

func (f usageFunc) TokensUsed(context.Context, string, time.Time) (int64, error) { return f(), nil }

type auditSink struct {
	mu     sync.Mutex
	events []audit.Event
}

func (s *auditSink) Write(_ context.Context, events []audit.Event) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.events = append(s.events, events...)
	return nil
}

func (s *auditSink) of(kind string) []audit.Event {
	s.mu.Lock()
	defer s.mu.Unlock()
	var out []audit.Event
	for _, e := range s.events {
		if e.Kind == kind {
			out = append(out, e)
		}
	}
	return out
}

func mustEvent(t *testing.T, data map[string]any) chat.Event {
	ev, err := chat.NewEvent(data["type"].(string), data)
	if err != nil {
		t.Fatal(err)
	}
	return ev
}

type testChatHistory struct{ turns []chat.Turn }

func (h *testChatHistory) Recent(context.Context, chat.Request) ([]chat.Turn, error) {
	return slices.Clone(h.turns), nil
}
func (h *testChatHistory) Append(_ context.Context, req chat.Request, turn chat.Turn) error {
	turn.Question = req.Question
	h.turns = append(h.turns, turn)
	return nil
}

func TestFollowupCarriesCompletedExchange(t *testing.T) {
	var requests []chat.Request
	history := &testChatHistory{}
	a := agentAPI(t, func(s *chat.Service) {
		s.History = history
		next := s.AI
		s.AI = askerFunc(func(ctx context.Context, req chat.Request, emit func(chat.Event) error) error {
			requests = append(requests, req)
			return next.Ask(ctx, req, emit)
		})
	}, nil)
	for _, body := range []string{`{"question":"Какие риски?"}`, `{"question":"А почему?"}`} {
		events := a.readStream(a.post("/insights/ins_u9000001_key_rate/ask", body, "Authorization", token("U_9000001", "cfo")))
		if !slices.Contains(types(events), chat.EventAnswer) {
			t.Fatalf("events: %v", types(events))
		}
	}
	if len(requests) != 2 || len(requests[0].History) != 0 || len(requests[1].History) != 1 {
		t.Fatalf("unexpected history sizes")
	}
	previous := requests[1].History[0]
	if previous.Question != "Какие риски?" || previous.Answer == "" || !json.Valid(previous.Snapshot) || !bytes.Equal(previous.Snapshot, history.turns[0].Snapshot) {
		t.Fatalf("incomplete previous exchange: %+v", previous)
	}
}
