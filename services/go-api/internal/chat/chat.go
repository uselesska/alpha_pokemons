// Package chat — уточняющий вопрос по карточке (POST /insights/{insight_id}/ask, критерии 10 и 11).
// Go проверяет вопрос, права, квоту и один прогон за раз, берёт карточку и профиль из тех же хранилищ,
// что лента, запускает агента (py-ai — aiclient.Chat, демо — mockdata.DemoAsker) и отдаёт его шаги потоком.
//
// Поток всегда одинаковой формы: run_started, step…, answer или error, последним done — даже если агент
// упал, оборвал поток или нарушил контракт. Ответ со ссылкой на источник, которого нет ни в карточке,
// ни в самом ответе, пользователю не показывается.
package chat

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/audit"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/quota"
)

// Типы событий — contracts/schemas/agent-event.schema.json.
const (
	EventRunStarted = "run_started"
	EventStep       = "step"
	EventAnswer     = "answer"
	EventError      = "error"
	EventDone       = "done"
)

// Event — событие потока: Type совпадает с полем type в Data (JSON по agent-event.schema.json).
type Event struct {
	Type string
	Data json.RawMessage
}

// Request — запрос к агенту (ChatRequest в contracts/internal-api/ai-api.yaml).
type Request struct {
	RequestID string             `json:"request_id"`
	UserID    string             `json:"user_id"`
	CompanyID string             `json:"company_id"`
	Role      string             `json:"role"`
	InsightID string             `json:"insight_id"`
	History   []Turn             `json:"history,omitempty"`
	Question  string             `json:"question"`
	Insight   json.RawMessage    `json:"insight"`
	Profile   *companies.Profile `json:"profile"`
	Budget    Budget             `json:"budget"`
}

// Turn keeps prompt text and the validated answer used to resolve follow-ups.
type Turn struct {
	Question string          `json:"question"`
	Answer   string          `json:"answer"`
	Snapshot json.RawMessage `json:"snapshot,omitempty"`
}

type HistoryStore interface {
	Recent(context.Context, Request) ([]Turn, error)
	Append(context.Context, Request, Turn) error
}

// Budget — сколько токенов может потратить прогон: остаток дневного лимита пользователя, nil — без лимита.
type Budget struct {
	MaxTokens *int64 `json:"max_tokens"`
}

// Asker — агент, отвечающий на вопрос. Ask передаёт события в emit по порядку: step…, answer или error,
// последним done; nil — поток дошёл до done. Ошибка emit (пользователь ушёл) прерывает прогон.
type Asker interface {
	Ask(ctx context.Context, req Request, emit func(Event) error) error
}

// MaxQuestionChars — длинный «вопрос» почти всегда вставленный текст, а не вопрос по карточке.
const MaxQuestionChars = 1000

var ErrInvalidQuestion = errors.New("invalid question")

// Failure — ошибка с кодом и текстом для события error.
type Failure struct{ Code, Message string }

func (f Failure) Error() string                   { return f.Code + ": " + f.Message }
func (f Failure) PublicFailure() (string, string) { return f.Code, f.Message }

func invalidResponse(format string, args ...any) error {
	slog.Warn("агент нарушил контракт потока", "reason", fmt.Sprintf(format, args...))
	return Failure{"ai_invalid_response", "AI-сервис вернул ответ, не соответствующий контракту"}
}

// Service — вопросы по карточкам.
type Service struct {
	History   HistoryStore
	Insights  insights.Store
	Companies companies.Store
	AI        Asker
	Quota     *quota.Limiter
	InFlight  *quota.InFlight
	Audit     *audit.Log
	Timeout   time.Duration // лимит всего прогона
}

// Run — принятый вопрос: всё проверено, остаётся отдать поток.
type Run struct {
	svc     *Service
	req     Request
	card    insights.Card
	viewer  auth.Viewer
	release func()
}

// Start проверяет вопрос и готовит прогон. Ошибки — до начала потока: ErrInvalidQuestion,
// quota.ErrBusy, quota.ErrUserBusy, insights.ErrNotFound, *quota.ExceededError.
func (s *Service) Start(ctx context.Context, v auth.Viewer, role, insightID, question, requestID string) (*Run, error) {
	question = strings.TrimSpace(question)
	if question == "" || !utf8.ValidString(question) || utf8.RuneCountInString(question) > MaxQuestionChars {
		return nil, ErrInvalidQuestion
	}
	release, err := s.InFlight.Acquire(v.UserID, v.SessionID)
	if err != nil {
		return nil, err
	}
	run, err := s.prepare(ctx, v, role, insightID, question, requestID)
	if err != nil {
		release()
		return nil, err
	}
	run.release = release
	return run, nil
}

func (s *Service) prepare(ctx context.Context, v auth.Viewer, role, insightID, question, requestID string) (*Run, error) {
	raw, err := s.Insights.Insight(ctx, v.CompanyID, role, insightID)
	if err != nil {
		return nil, err
	}
	card, err := insights.ParseCard(raw)
	if err != nil {
		return nil, err
	}
	status, err := s.Quota.Check(ctx, v.UserID)
	if err != nil {
		return nil, err
	}
	// Профиль — контекст для агента; компании нет в загруженных данных — агент обойдётся карточкой.
	var profile *companies.Profile
	if s.Companies != nil {
		p, err := s.Companies.Profile(ctx, v.CompanyID)
		switch {
		case err == nil:
			profile = &p
		case !errors.Is(err, companies.ErrNotFound):
			return nil, err
		}
	}
	req := Request{
		RequestID: requestID, UserID: v.UserID, CompanyID: v.CompanyID, Role: role, InsightID: insightID,
		Question: question, Insight: raw, Profile: profile, Budget: Budget{MaxTokens: status.MaxTokens()},
	}
	if s.History != nil {
		req.History, err = s.History.Recent(ctx, req)
		if err != nil {
			return nil, err
		}
	}
	return &Run{svc: s, card: card, viewer: v, req: req}, nil
}

// Stream отдаёт поток в emit и освобождает слот пользователя. Ошибки агента становятся событиями error и done.
func (r *Run) Stream(ctx context.Context, emit func(Event) error) {
	defer r.release()
	started := time.Now()
	runCtx := ctx
	if r.svc.Timeout > 0 {
		var cancel context.CancelFunc
		runCtx, cancel = context.WithTimeout(ctx, r.svc.Timeout)
		defer cancel()
	}

	_ = emit(mustEvent(EventRunStarted, map[string]any{"type": EventRunStarted, "request_id": r.req.RequestID, "insight_id": r.req.InsightID}))
	p := &protocol{card: r.card}
	err := r.svc.AI.Ask(runCtx, r.req, func(ev Event) error {
		if err := p.accept(ev); err != nil {
			return err
		}
		if ev.Type == EventDone && p.answered && r.svc.History != nil {
			if err := r.svc.History.Append(runCtx, r.req, p.answer); err != nil {
				slog.Error("could not save chat history", "request_id", r.req.RequestID, "err", err)
			}
		}
		return emit(ev)
	})
	if err == nil && !p.done {
		err = invalidResponse("поток закончился без done")
	}
	code, message := "", ""
	if !p.done {
		code, message = failure(ctx, runCtx, err)
		if !p.failed {
			_ = emit(mustEvent(EventError, map[string]any{"type": EventError, "code": code, "message": message}))
		}
		_ = emit(mustEvent(EventDone, map[string]any{"type": EventDone, "trace_id": nil, "usage": nil}))
	}
	r.record(started, p, code)
}

// failure — код и текст для события error.
func failure(clientCtx, runCtx context.Context, err error) (string, string) {
	var public interface{ PublicFailure() (string, string) }
	switch {
	case clientCtx.Err() != nil:
		return "client_closed", "пользователь закрыл соединение"
	case errors.Is(runCtx.Err(), context.DeadlineExceeded):
		return "ask_timeout", "агент не успел ответить; попробуйте ещё раз или переформулируйте вопрос"
	case errors.As(err, &public):
		return public.PublicFailure()
	}
	slog.Error("вопрос по карточке не обработан", "err", err)
	return "ai_unavailable", "AI-сервис не смог ответить"
}

func (r *Run) record(started time.Time, p *protocol, failCode string) {
	e := audit.Event{
		Kind: audit.KindAICall, RequestID: r.req.RequestID, TraceID: p.traceID, UserID: r.viewer.UserID,
		CompanyID: r.viewer.CompanyID, AccessRole: r.viewer.AccessRole, Action: "POST /agent/chat", Target: r.req.InsightID,
		Status: audit.StatusOK, Duration: time.Since(started),
		Details: map[string]any{"role": r.req.Role, "question_chars": utf8.RuneCountInString(r.req.Question)},
	}
	if p.usage != nil {
		e.PromptTokens, e.CompletionTokens, e.CostRUB = &p.usage.PromptTokens, &p.usage.CompletionTokens, p.usage.CostRUB
	}
	if p.outcome != "" {
		e.Details["outcome"] = p.outcome
	}
	if code := firstNonEmpty(p.errorCode, failCode); code != "" { // код от агента точнее нашего
		e.Status, e.Details["code"] = audit.StatusError, code
	}
	r.svc.Audit.Record(e)
}

// protocol следит за порядком событий от агента и ссылками в ответе.
type protocol struct {
	card      insights.Card
	answer    Turn
	answered  bool
	failed    bool
	done      bool
	outcome   string
	errorCode string
	traceID   string
	usage     *insights.Usage
}

func (p *protocol) accept(ev Event) error {
	var head struct {
		Type string `json:"type"`
	}
	if err := json.Unmarshal(ev.Data, &head); err != nil || head.Type != ev.Type {
		return invalidResponse("type события %q, в data %q", ev.Type, head.Type)
	}
	if p.done {
		return invalidResponse("событие %s после done", ev.Type)
	}
	switch ev.Type {
	case EventStep:
		if p.answered || p.failed {
			return invalidResponse("шаг после ответа или ошибки")
		}
	case EventAnswer:
		if p.answered || p.failed {
			return invalidResponse("второй ответ")
		}
		outcome, err := checkAnswer(p.card, ev.Data)
		if err != nil {
			return invalidResponse("ответ: %v", err)
		}
		var answer struct {
			Claims []insights.Claim `json:"claims"`
			Gaps   []string         `json:"data_gaps"`
		}
		if err := json.Unmarshal(ev.Data, &answer); err != nil {
			return err
		}
		var parts []string
		for _, claim := range answer.Claims {
			parts = append(parts, claim.Text)
		}
		parts = append(parts, answer.Gaps...)
		runes := []rune(strings.Join(parts, "\n"))
		p.answer = Turn{Answer: string(runes[:min(len(runes), 2000)]), Snapshot: append(json.RawMessage(nil), ev.Data...)}
		p.answered, p.outcome = true, outcome
	case EventError:
		if p.answered || p.failed {
			return invalidResponse("ошибка после ответа")
		}
		var e struct {
			Code string `json:"code"`
		}
		_ = json.Unmarshal(ev.Data, &e)
		p.failed, p.errorCode = true, e.Code
	case EventDone:
		if !p.answered && !p.failed {
			return invalidResponse("done без ответа и без ошибки")
		}
		var d struct {
			TraceID *string         `json:"trace_id"`
			Usage   *insights.Usage `json:"usage"`
		}
		if err := json.Unmarshal(ev.Data, &d); err != nil {
			return invalidResponse("done: %v", err)
		}
		if d.TraceID != nil {
			p.traceID = *d.TraceID
		}
		p.usage, p.done = d.Usage, true
	default:
		return invalidResponse("неожиданное событие %s", ev.Type)
	}
	return nil
}

// checkAnswer — ссылки ответа разрешаются: источник есть в карточке или среди новых источников ответа,
// признак — в relevance.matched_features карточки. То же правило, что для карточки (aiclient.checkReferences).
func checkAnswer(card insights.Card, data json.RawMessage) (string, error) {
	var a struct {
		Outcome string           `json:"outcome"`
		Claims  []insights.Claim `json:"claims"`
		Sources []struct {
			ID string `json:"id"`
		} `json:"sources"`
	}
	if err := json.Unmarshal(data, &a); err != nil {
		return "", err
	}
	known, features := card.SourceIDs(), card.FeatureRefs()
	for _, s := range a.Sources {
		if known[s.ID] {
			return "", fmt.Errorf("источник %s уже есть в карточке или повторяется", s.ID)
		}
		known[s.ID] = true
	}
	for _, c := range a.Claims {
		for _, id := range c.SourceIDs {
			if !known[id] {
				return "", fmt.Errorf("source_id %s не найден", id)
			}
		}
		for _, ref := range c.FeatureRefs {
			if !features[ref] {
				return "", fmt.Errorf("feature_ref %s не найден", ref)
			}
		}
	}
	return a.Outcome, nil
}

func mustEvent(typ string, data map[string]any) Event {
	raw, err := json.Marshal(data)
	if err != nil {
		panic(err) // только строки и nil: не бывает
	}
	return Event{Type: typ, Data: raw}
}

// NewEvent — событие из значения, которое сериализуется в JSON по agent-event.schema.json.
func NewEvent(typ string, v any) (Event, error) {
	raw, err := json.Marshal(v)
	if err != nil {
		return Event{}, err
	}
	return Event{Type: typ, Data: raw}, nil
}

func firstNonEmpty(values ...string) string {
	for _, v := range values {
		if v != "" {
			return v
		}
	}
	return ""
}
