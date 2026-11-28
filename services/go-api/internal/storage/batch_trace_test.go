package storage

import (
	"encoding/json"
	"strings"
	"testing"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
)

func TestBatchTraceUsesSelectedEvidenceAndConditions(t *testing.T) {
	const raw = `{
	  "event_id":"selected","trace":{"news_id":"n","company_id":"U_1","role":"cfo",
	  "events":[{"event_id":"selected","news_id":"n","facts":[{"field":"body","start":3,"end":7,"quote":"мост"}]}],
	  "discovery":[{"event_id":"unrelated","match":{"event_id":"unrelated","company_id":"U_1","primary":"trade"}},
	  {"event_id":"selected","match":{"event_id":"selected","company_id":"U_1","primary":"activity"}}],
	  "analyses":[{"critic":null},{"critic":{"decision":"accept_for_review"}}],
	  "output":{"outcome":"candidate","candidate":{"news_id":"n","company_id":"U_1","role":"cfo",
	    "facts":[{"field":"body","start":3,"end":7,"quote":"мост","source_ref":"news:n"}],
	    "ml_payload":{"event":{"event_id":"selected"},
	      "semantic":{"result":{"event_id":"selected","company_id":"U_1","decision":"supported_conditional",
	         "realization_conditions":["если рейсы идут через мост"],"company_feature_refs":["profile:U_1:raw.OKVED","profile:U_2:raw.CITY"]}},
	      "business_analysis":{"revision":1,"gate_version":"quality-gate/5","findings":[],
	        "critic":{"decision":"accept_for_review"}}
	    }
	  }}
	}}`
	var b batchTrace
	if err := json.Unmarshal([]byte(raw), &b); err != nil {
		t.Fatal(err)
	}
	card := insights.Card{
		Sources:  []insights.CardSource{{ID: "news:n"}},
		Features: []insights.CardFeature{{Ref: "OKVED"}, {Ref: "CITY"}},
	}
	var result insights.Trace
	b.restore(&result, card, "U_1", "cfo", "n", "", "На мост")
	if result.DataSource != insights.TraceFromBatch || len(result.Steps) != 6 || result.CriticIterations != 1 {
		t.Fatalf("unexpected trace: %+v", result)
	}
	if len(result.Steps[1].FeatureRefs) != 1 || result.Steps[1].FeatureRefs[0] != "OKVED" ||
		!strings.Contains(*result.Steps[1].Summary, "вид деятельности") ||
		!strings.Contains(*result.Steps[2].Summary, "если рейсы идут через мост") ||
		!strings.Contains(*result.Steps[4].Summary, "доработанная") {
		t.Fatalf("wrong evidence, condition or revision: %+v", result.Steps)
	}
	for _, step := range result.Steps {
		if !step.StartedAt.IsZero() || step.DurationMS != nil || step.Model != nil {
			t.Fatalf("synthetic telemetry: %+v", step)
		}
	}
	for _, bad := range []struct{ company, role, body string }{
		{"U_2", "cfo", "На мост"},
		{"U_1", "ceo", "На мост"},
		{"U_1", "cfo", "На порт"},
	} {
		var rejected insights.Trace
		b.restore(&rejected, card, bad.company, bad.role, "n", "", bad.body)
		if len(rejected.Steps) != 0 {
			t.Fatalf("misbound archive was accepted: %+v", bad)
		}
	}
}
