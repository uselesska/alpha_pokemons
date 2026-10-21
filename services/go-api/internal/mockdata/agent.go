package mockdata

import (
	"context"
	"fmt"
	"strings"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/chat"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
)

// Трасса и ответы чата в mock-режиме собираются из самой карточки-фикстуры: шаги показывают, какие источники
// и признаки карточки нашёл бы каждый инструмент агента. Это вёрстка панели «Как получен вывод» и чата,
// а не работа AI: трасса помечена data_source=demo_fixture, демо-ответ — строкой в data_gaps.

var _ insights.TraceStore = (*Factory)(nil)

// demoPlan — план, который показывает демо-трасса.
var demoPlan = []string{
	"Выделить факты события из новости",
	"Сопоставить событие с признаками компании: продукты банка, отрасль, контрагенты",
	"Найти позицию Альфа-Банка в аналитических материалах",
	"Собрать карточку и проверить, что каждое утверждение ссылается на источник",
}

func (f *Factory) Trace(ctx context.Context, companyID, role, id string) (insights.Trace, error) {
	raw, err := f.Insight(ctx, companyID, role, id)
	if err != nil {
		return insights.Trace{}, err
	}
	card, err := insights.ParseCard(raw)
	if err != nil {
		return insights.Trace{}, err
	}
	finished := card.CreatedAt
	outcome := "relevant"
	t := insights.Trace{
		InsightID: card.ID, TraceID: card.TraceID, DataSource: insights.TraceFromFixture, Status: "completed",
		Outcome: &outcome, StartedAt: card.CreatedAt, FinishedAt: &finished, Plan: demoPlan, Steps: demoSteps(card),
	}
	t.Sources, t.Features = card.Evidence()
	return t, nil
}

// demoSteps — шаги агента, восстановленные по источникам и признакам карточки.
func demoSteps(card insights.Card) []insights.TraceStep {
	byType := map[string][]string{}
	for _, s := range card.Sources {
		byType[s.Type] = append(byType[s.Type], s.ID)
	}
	var refs, labels []string
	for _, feat := range card.Features {
		refs = append(refs, feat.Ref)
		labels = append(labels, feat.Label)
	}
	alfa := fmt.Sprintf("Фрагментов аналитики Альфа-Банка: %d", len(byType["alfa"]))
	if len(byType["alfa"]) == 0 {
		alfa = "Материалов банка по теме не нашлось — причина в data_gaps карточки"
	}
	steps := []insights.TraceStep{
		{Stage: "plan", Name: "plan", Summary: ptr(strings.Join(demoPlan, " → "))},
		{Stage: "tool", Name: "get_event_facts", Summary: ptr(fmt.Sprintf("Фактов события: %d", len(card.Facts))), SourceIDs: byType["news"]},
		{Stage: "tool", Name: "get_company_profile", Summary: ptr("Признаки компании: " + strings.Join(labels, "; ")),
			SourceIDs: byType["profile"], FeatureRefs: refs},
		{Stage: "tool", Name: "get_counterparty_exposure", Summary: ptr(fmt.Sprintf("Связей в графе платежей: %d", len(byType["graph"]))),
			SourceIDs: byType["graph"]},
		{Stage: "tool", Name: "search_alfa_research", Summary: ptr(alfa), SourceIDs: byType["alfa"]},
		{Stage: "draft", Name: "draft_insight", Summary: ptr(fmt.Sprintf("Черновик: рисков %d, возможностей %d, действий %d",
			len(card.Risks), len(card.Opportunities), len(card.Actions)))},
		{Stage: "critic", Name: "critic", Summary: ptr("Каждое утверждение ссылается на источник или признак компании")},
		{Stage: "final", Name: "final", Summary: ptr(card.Headline)},
	}
	for i := range steps {
		steps[i].Seq, steps[i].Status = i+1, "ok"
		steps[i].StartedAt = card.CreatedAt.Add(time.Duration(i) * time.Second)
		if steps[i].SourceIDs == nil {
			steps[i].SourceIDs = []string{}
		}
		if steps[i].FeatureRefs == nil {
			steps[i].FeatureRefs = []string{}
		}
	}
	return steps
}

// DemoAsker — ответ на вопрос в mock-режиме: те же события, что пришлёт агент, но собранные из карточки.
// Вопрос не анализируется, токены не тратятся. Delay — пауза между событиями, чтобы был виден поток.
type DemoAsker struct {
	Delay time.Duration
}

var _ chat.Asker = DemoAsker{}

// DemoNotice — пометка демо-ответа: фронт показывает её как «чего не хватило для ответа».
const DemoNotice = "Демо-ответ без AI (API_MOCKS=true): собран из утверждений карточки, сам вопрос не анализировался"

func (d DemoAsker) Ask(ctx context.Context, req chat.Request, emit func(chat.Event) error) error {
	card, err := insights.ParseCard(req.Insight)
	if err != nil {
		return err
	}
	send := func(typ string, v any) error {
		if d.Delay > 0 {
			timer := time.NewTimer(d.Delay)
			select {
			case <-ctx.Done():
				timer.Stop()
				return ctx.Err()
			case <-timer.C:
			}
		}
		ev, err := chat.NewEvent(typ, v)
		if err != nil {
			return err
		}
		return emit(ev)
	}
	// Те же инструменты, что у карточки; вместо черновика карточки, критика и финала — ответ и его проверка.
	steps := demoSteps(card)
	steps = append(steps[:len(steps)-3:len(steps)-3],
		insights.TraceStep{Stage: "llm", Name: "draft_answer", Summary: ptr("Ответ из утверждений карточки по теме вопроса")},
		insights.TraceStep{Stage: "critic", Name: "critic", Summary: ptr("Каждое утверждение ответа ссылается на источник карточки")})
	steps[0].Summary = ptr("План ответа: факты события → признаки компании → позиция Альфа-Банка → ответ → проверка ссылок")
	for i, st := range steps {
		ev := stepEvent{Type: chat.EventStep, Seq: i + 1, Stage: st.Stage, Name: st.Name, Status: "running",
			SourceIDs: []string{}, FeatureRefs: []string{}}
		if err := send(chat.EventStep, ev); err != nil {
			return err
		}
		ms := 0
		ev.Status, ev.Summary, ev.SourceIDs, ev.FeatureRefs, ev.DurationMS = "ok", st.Summary, nonNil(st.SourceIDs), nonNil(st.FeatureRefs), &ms
		if err := send(chat.EventStep, ev); err != nil {
			return err
		}
	}
	claims := []insights.Claim{}
	for _, block := range [][]insights.Claim{card.WhyItMatters, card.BankView, card.Risks, card.Opportunities, card.Actions} {
		if len(block) > 0 && len(claims) < 4 {
			claims = append(claims, block[0])
		}
	}
	if err := send(chat.EventAnswer, map[string]any{"type": chat.EventAnswer, "outcome": "answered", "claims": claims,
		"sources": []any{}, "data_gaps": []string{DemoNotice}}); err != nil {
		return err
	}
	return send(chat.EventDone, map[string]any{"type": chat.EventDone, "trace_id": nil,
		"usage": insights.Usage{PromptTokens: 0, CompletionTokens: 0}})
}

// stepEvent — событие step (Step в agent-event.schema.json).
type stepEvent struct {
	Type        string   `json:"type"`
	Seq         int      `json:"seq"`
	Stage       string   `json:"stage"`
	Name        string   `json:"name"`
	Status      string   `json:"status"`
	Summary     *string  `json:"summary"`
	SourceIDs   []string `json:"source_ids"`
	FeatureRefs []string `json:"feature_refs"`
	DurationMS  *int     `json:"duration_ms"`
}

func ptr(s string) *string { return &s }

func nonNil(s []string) []string {
	if s == nil {
		return []string{}
	}
	return s
}
