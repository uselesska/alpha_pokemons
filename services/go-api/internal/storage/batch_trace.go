package storage

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"time"

	"github.com/jackc/pgx/v5"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
)

// The batch ran before agent_trace_steps was connected to its publisher. Read
// the selected artifact, without treating its results as instrumented calls.
func restoreBatchTrace(ctx context.Context, tx pgx.Tx, trace *insights.Trace, card insights.Card, companyID, role string) error {
	var readable, editsReadable bool
	err := tx.QueryRow(ctx, `
		SELECT CASE WHEN has_schema_privilege(to_regnamespace('radar_batch_main'), 'USAGE')
		THEN COALESCE(has_table_privilege(to_regclass('radar_batch_main.news_map'), 'SELECT'), false)
		 AND COALESCE(has_table_privilege(to_regclass('radar_batch_main.run_artifacts'), 'SELECT'), false)
		ELSE false END,
		COALESCE(has_table_privilege(to_regclass('public.insight_action_edits'), 'SELECT'), false)`).
		Scan(&readable, &editsReadable)
	if err != nil || !readable {
		return err
	}
	var raw []byte
	var newsID, title, body string
	cardMatch := "a.payload->'card'=i.card"
	if editsReadable {
		// The action rewrite changed published wording after the batch. Trust
		// it only when the journal matches both versions and the rest is identical.
		cardMatch += ` OR (
			(a.payload->'card')-'actions'=i.card-'actions'
			AND EXISTS (
				SELECT 1 FROM public.insight_action_edits e
				WHERE e.insight_id=i.id
				  AND e.old_actions=a.payload->'card'->'actions'
				  AND e.new_actions=i.card->'actions'
			)
		)`
	}
	err = tx.QueryRow(ctx, `
		SELECT a.payload - 'card', i.news_id, n.payload->>'title', n.payload->>'body'
		FROM public.insights i
		JOIN radar_batch_main.news_map m ON m.target_version_id=i.news_version_id
		JOIN public.news_input_versions n ON n.id=m.target_version_id AND n.source_news_id=m.source_news_id
		JOIN radar_batch_main.run_artifacts a ON a.arm='main' AND a.stage='role'
		 AND a.artifact_key=encode(sha256(convert_to(
		  format('[%s,%s,%s]',m.source_idx,to_json(i.company_id)::text,to_json(i.role)::text),'UTF8')),'hex')
		WHERE i.id=$1 AND i.company_id=$2 AND i.role=$3 AND i.trace_id=$4 AND i.status='published'
		  AND i.news_id=m.source_news_id AND a.payload->>'status'='card'
		  AND (`+cardMatch+`)`, card.ID, companyID, role, card.TraceID).Scan(&raw, &newsID, &title, &body)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil
	}
	if err != nil {
		return err
	}
	var artifact batchTrace
	if err := json.Unmarshal(raw, &artifact); err != nil {
		// A malformed historical artifact must not make a valid card unavailable.
		return nil
	}
	artifact.restore(trace, card, companyID, role, newsID, title, body)
	return nil
}

type batchFact struct {
	ID        string `json:"id"`
	Field     string `json:"field"`
	Quote     string `json:"quote"`
	SourceRef string `json:"source_ref"`
	Start     int    `json:"start"`
	End       int    `json:"end"`
}

type batchTrace struct {
	EventID string `json:"event_id"`
	Trace   struct {
		NewsID    string `json:"news_id"`
		CompanyID string `json:"company_id"`
		Role      string `json:"role"`
		Events    []struct {
			ID     string      `json:"event_id"`
			NewsID string      `json:"news_id"`
			Facts  []batchFact `json:"facts"`
		} `json:"events"`
		Discovery []struct {
			EventID string `json:"event_id"`
			Match   *struct {
				EventID   string `json:"event_id"`
				CompanyID string `json:"company_id"`
				Primary   string `json:"primary"`
			} `json:"match"`
		} `json:"discovery"`
		Analyses []struct {
			Critic json.RawMessage `json:"critic"`
		} `json:"analyses"`
		Output struct {
			Outcome   string `json:"outcome"`
			Candidate struct {
				NewsID    string      `json:"news_id"`
				CompanyID string      `json:"company_id"`
				Role      string      `json:"role"`
				Facts     []batchFact `json:"facts"`
				ML        struct {
					Event struct {
						ID string `json:"event_id"`
					} `json:"event"`
					Semantic struct {
						Result struct {
							EventID     string   `json:"event_id"`
							CompanyID   string   `json:"company_id"`
							Decision    string   `json:"decision"`
							Conditions  []string `json:"realization_conditions"`
							FeatureRefs []string `json:"company_feature_refs"`
						} `json:"result"`
					} `json:"semantic"`
					Analysis struct {
						Revision int               `json:"revision"`
						Gate     string            `json:"gate_version"`
						Findings []json.RawMessage `json:"findings"`
						Critic   struct {
							Decision string `json:"decision"`
						} `json:"critic"`
					} `json:"business_analysis"`
				} `json:"ml_payload"`
			} `json:"candidate"`
		} `json:"output"`
	} `json:"trace"`
}

var discoveryChannel = map[string]string{
	"activity": "вид деятельности", "counterparty": "отрасль контрагентов",
	"trade": "внешняя торговля", "financing": "финансовые продукты",
	"workforce": "численность сотрудников", "macro": "макроэкономический канал",
}

func (b batchTrace) restore(t *insights.Trace, card insights.Card, companyID, role, newsID, title, body string) {
	c := b.Trace.Output.Candidate
	r := c.ML.Semantic.Result
	a := c.ML.Analysis
	if b.EventID == "" || b.Trace.Output.Outcome != "candidate" ||
		b.Trace.NewsID != newsID || b.Trace.CompanyID != companyID || b.Trace.Role != role ||
		c.NewsID != newsID || c.CompanyID != companyID || c.Role != role || c.ML.Event.ID != b.EventID ||
		r.EventID != b.EventID || r.CompanyID != companyID ||
		(r.Decision != "direct" && r.Decision != "supported_conditional") ||
		a.Gate == "" || a.Findings == nil || len(a.Findings) != 0 || a.Critic.Decision != "accept_for_review" {
		return
	}
	claim, ok := chosenQuote(b, card.SourceIDs(), title, body)
	if !ok {
		return
	}
	features := batchFeatures(card.FeatureRefs(), companyID, r.FeatureRefs)
	news := []string{claim.SourceRef}
	add := func(stage, name, summary string, sources, refs []string) {
		t.Steps = append(t.Steps, insights.TraceStep{
			Seq: len(t.Steps) + 1, Stage: stage, Name: name, Status: "ok",
			Summary: &summary, SourceIDs: sources, FeatureRefs: refs,
		})
	}
	t.DataSource = insights.TraceFromBatch
	t.StartedAt, t.FinishedAt = time.Time{}, nil
	t.Outcome = nil            // The selected Semantic decision is stated explicitly below.
	t.Usage = insights.Usage{} // Individual gateway usage was not in the saved trace.
	t.CriticIterations = 0
	for _, analysis := range b.Trace.Analyses {
		if len(analysis.Critic) > 0 && string(analysis.Critic) != "null" {
			t.CriticIterations++
		}
	}
	add("tool", "get_event_facts", "Извлечение. Дословный фрагмент сохранённой новости: «"+claim.Quote+"»", news, []string{})
	for _, d := range b.Trace.Discovery {
		if d.EventID != b.EventID || d.Match == nil || d.Match.EventID != b.EventID || d.Match.CompanyID != companyID {
			continue
		}
		summary := "Discovery. По наблюдаемым данным событие отобрано для проверки связи с компанией."
		if channel := discoveryChannel[d.Match.Primary]; channel != "" {
			summary = "Discovery. Канал отбора: " + channel + ". Затем связь проверил Semantic."
		}
		add("tool", "get_company_profile", summary, news, features)
		break
	}
	semantic := "Semantic. Связь подтверждена для выбранного события."
	if r.Decision == "supported_conditional" {
		semantic = "Semantic. Связь подтверждена условно."
		if len(r.Conditions) > 0 {
			semantic += " Условие: " + strings.Join(r.Conditions, ". ")
		}
	}
	add("llm", "semantic", semantic, news, features)
	analyst := "Analyst. Сформирован вывод для выбранной роли."
	if len(card.WhyItMatters) > 0 {
		analyst += " " + card.WhyItMatters[0].Text
	}
	add("draft", "draft_insight", analyst, news, features)
	review := "Gate и Critic. В принятой версии Gate не оставил замечаний, Критик принял черновик."
	if a.Revision > 0 {
		review += " Принята доработанная версия."
	}
	add("critic", "critic", review, news, features)
	add("final", "final", "Карточка опубликована. Показаны сохранённые результаты этапов. Сводное время и расход токенов по карточке не измерены.", news, features)
}

func chosenQuote(b batchTrace, sources map[string]bool, title, body string) (batchFact, bool) {
	for _, e := range b.Trace.Events {
		if e.ID != b.EventID || e.NewsID != b.Trace.NewsID {
			continue
		}
		for _, fact := range b.Trace.Output.Candidate.Facts {
			if !sources[fact.SourceRef] || strings.TrimSpace(fact.Quote) == "" {
				continue
			}
			var source []rune
			switch fact.Field {
			case "title":
				source = []rune(title)
			case "body":
				source = []rune(body)
			}
			if fact.Start < 0 || fact.End <= fact.Start || fact.End > len(source) ||
				string(source[fact.Start:fact.End]) != fact.Quote {
				continue
			}
			for _, evidence := range e.Facts {
				if evidence.Field == fact.Field && evidence.Start == fact.Start &&
					evidence.End == fact.End && evidence.Quote == fact.Quote {
					return fact, true
				}
			}
		}
	}
	return batchFact{}, false
}

func batchFeatures(known map[string]bool, companyID string, refs []string) []string {
	out := []string{}
	seen := map[string]bool{}
	for _, ref := range refs {
		if path, ok := strings.CutPrefix(ref, "profile:"+companyID+":"); !known[ref] && ok {
			index := strings.LastIndexByte(path, '.')
			ref = path[index+1:]
		}
		if known[ref] && !seen[ref] {
			out = append(out, ref)
			seen[ref] = true
		}
	}
	return out
}
