package aiclient

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/analyses"
)

func TestInsightContract(t *testing.T) {
	root := filepath.Join("..", "..", "..", "..", "contracts")
	card, err := os.ReadFile(filepath.Join(root, "fixtures", "insights", "U_9000001__key_rate.json"))
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name, outcome, explanation string
		card                       json.RawMessage
		status                     int
		valid                      bool
	}{
		{"relevant", "relevant", "Затрагивает кредитное финансирование", card, 200, true},
		{"irrelevant", "not_relevant", "Связь с компанией не обнаружена", nil, 200, true},
		{"insufficient", "insufficient_data", "Не хватает данных", nil, 200, true},
		{"missing card", "relevant", "Есть влияние", nil, 200, false},
		{"invalid card", "relevant", "Есть влияние", json.RawMessage(`{"company_id":"U_9000001"}`), 200, false},
		{"contradiction", "not_relevant", "Нет влияния", card, 200, false},
		{"empty explanation", "not_relevant", "", nil, 200, false},
		{"unknown outcome", "ok", "Есть влияние", nil, 200, false},
		{"not implemented", "", "", nil, 404, false},
		{"upstream failure", "", "", nil, 503, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.URL.Path != "/agent/insight" || r.Header.Get("X-Request-Id") != "an_test" || r.Header.Get("Accept") != "application/json" {
					t.Error("wrong request")
				}
				var in analyses.AIRequest
				if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
					t.Error(err)
				}
				if in.CompanyID != "U_9000001" || in.UserID != "usr_admin" || (in.Role != "cfo" && in.Role != "owner") || in.RequestID != "an_test" {
					t.Error("context lost")
				}
				w.WriteHeader(tc.status)
				_ = json.NewEncoder(w).Encode(analyses.Result{Outcome: tc.outcome, Explanation: tc.explanation, Insight: tc.card})
			}))
			defer server.Close()
			client, err := New(server.URL, filepath.Join(root, "schemas", "insight.schema.json"))
			if err != nil {
				t.Fatal(err)
			}
			in := analyses.AIRequest{RequestID: "an_test", UserID: "usr_admin", CompanyID: "U_9000001", Role: "cfo"}
			_, err = client.Analyze(context.Background(), in)
			if (err == nil) != tc.valid {
				t.Fatalf("valid=%v err=%v", tc.valid, err)
			}
			if tc.name == "relevant" {
				in.Role = "owner"
				// Чужая роль в корректной по JSON Schema карточке также отклоняется.
				if _, err := client.Analyze(context.Background(), in); err == nil {
					t.Fatal("wrong-role card accepted")
				}
			}
		})
	}
}
