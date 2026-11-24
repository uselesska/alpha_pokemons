package aiclient

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/chat"
)

const (
	stepRunning = `{"type":"step","seq":1,"stage":"tool","name":"search_alfa_research","status":"running","summary":null,"source_ids":[],"feature_refs":[],"duration_ms":null}`
	stepOK      = `{"type":"step","seq":1,"stage":"tool","name":"search_alfa_research","status":"ok","summary":"Найдено 2 фрагмента","source_ids":["alfa:key_rate_0911#p1"],"feature_refs":["CL_PRODUCT_LOA_MARK"],"duration_ms":120}`
	answerOK    = `{"type":"answer","outcome":"answered","claims":[{"kind":"alfa_view","text":"Банк ждёт паузы","source_ids":["alfa:key_rate_0911#p1"],"feature_refs":[]}],"sources":[],"data_gaps":[]}`
	doneOK      = `{"type":"done","trace_id":"tr_chat_1","usage":{"prompt_tokens":1200,"completion_tokens":300,"cost_rub":0.42}}`
)

func sse(events ...string) string {
	var b strings.Builder
	for _, e := range events {
		var head struct{ Type string }
		_ = json.Unmarshal([]byte(e), &head)
		b.WriteString("event: " + head.Type + "\ndata: " + e + "\n\n")
	}
	return b.String()
}

func chatClient(t *testing.T, status int, contentType, body string, check func(*http.Request)) *Chat {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if check != nil {
			check(r)
		}
		w.Header().Set("Content-Type", contentType)
		w.WriteHeader(status)
		_, _ = w.Write([]byte(body))
	}))
	t.Cleanup(srv.Close)
	root := filepath.Join("..", "..", "..", "..", "contracts", "schemas")
	c, err := NewChat(srv.URL, filepath.Join(root, "insight.schema.json"), filepath.Join(root, "agent-event.schema.json"))
	if err != nil {
		t.Fatal(err)
	}
	return c
}

func collect(c *Chat, req chat.Request) ([]string, error) {
	var got []string
	err := c.Ask(context.Background(), req, func(ev chat.Event) error {
		got = append(got, ev.Type)
		return nil
	})
	return got, err
}

func TestChatRelaysValidStream(t *testing.T) {
	card, err := os.ReadFile(filepath.Join("..", "..", "..", "..", "contracts", "fixtures", "insights", "U_9000001__key_rate.json"))
	if err != nil {
		t.Fatal(err)
	}
	max := int64(5000)
	req := chat.Request{RequestID: "req_1", UserID: "usr_cfo", CompanyID: "U_9000001", Role: "cfo", InsightID: "ins_u9000001_key_rate",
		Question: "Что с кредитами?", Insight: card, Budget: chat.Budget{MaxTokens: &max}}
	// Комментарии, CRLF, data в несколько строк и события после done — как бывает у настоящих SSE-серверов.
	cut := strings.Index(stepOK, `"stage"`) // между полями: перевод строки внутри JSON — просто пробел
	body := ": hello\r\n\r\n" + sse(stepRunning) + "event: step\ndata: " + stepOK[:cut] + "\ndata: " + stepOK[cut:] + "\n\n" +
		sse(answerOK, doneOK) + sse(stepRunning)
	c := chatClient(t, 200, "text/event-stream; charset=utf-8", body, func(r *http.Request) {
		var in map[string]any
		if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
			t.Error(err)
		}
		if r.URL.Path != "/agent/chat" || r.Header.Get("Accept") != "text/event-stream" || r.Header.Get("X-Request-Id") != "req_1" ||
			in["question"] != "Что с кредитами?" || in["user_id"] != "usr_cfo" || in["insight"] == nil ||
			in["budget"].(map[string]any)["max_tokens"] != float64(5000) || in["profile"] != nil {
			t.Errorf("запрос к py-ai: %s %v", r.URL.Path, in)
		}
	})
	got, err := collect(c, req)
	if err != nil || strings.Join(got, ",") != "step,step,answer,done" {
		t.Fatalf("%v %v", got, err)
	}
}

type chatTransport func(*http.Request) (*http.Response, error)

func (f chatTransport) RoundTrip(req *http.Request) (*http.Response, error) { return f(req) }

func TestChatForwardsHistoryInRequestBody(t *testing.T) {
	root := filepath.Join("..", "..", "..", "..", "contracts", "schemas")
	c, err := NewChat("http://test-ai", filepath.Join(root, "insight.schema.json"), filepath.Join(root, "agent-event.schema.json"))
	if err != nil {
		t.Fatal(err)
	}
	previous := chat.Turn{Question: "Какие риски?", Answer: "Банк ждёт паузы"}
	c.http.Transport = chatTransport(func(r *http.Request) (*http.Response, error) {
		var body struct {
			InsightID string `json:"insight_id"`
			Question  string `json:"question"`
			History   []struct {
				Question string `json:"question"`
				Answer   string `json:"answer"`
			} `json:"history"`
		}
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
			t.Fatal(err)
		}
		if r.Method != http.MethodPost || r.URL.Path != "/agent/chat" || body.InsightID != "ins_u9000001_key_rate" || body.Question != "А почему?" ||
			len(body.History) != 1 || body.History[0].Question != previous.Question || body.History[0].Answer != previous.Answer {
			t.Fatalf("unexpected request to py-ai: %+v", body)
		}
		return &http.Response{StatusCode: http.StatusOK, Header: http.Header{"Content-Type": {"text/event-stream"}}, Body: io.NopCloser(strings.NewReader(sse(answerOK, doneOK)))}, nil
	})
	if _, err := collect(c, chat.Request{
		InsightID: "ins_u9000001_key_rate", Question: "А почему?", History: []chat.Turn{previous},
	}); err != nil {
		t.Fatal(err)
	}
}

func TestChatRejectsBrokenStreams(t *testing.T) {
	for _, tc := range []struct {
		name, contentType, body string
		status                  int
		code                    string
	}{
		{"не реализовано", "application/json", `{}`, 501, "ai_not_implemented"},
		{"нет эндпоинта", "text/plain", "404", 404, "ai_not_implemented"},
		{"бюджет исчерпан", "application/json", `{}`, 503, "ai_unavailable"},
		{"500", "text/plain", "", 500, "ai_unavailable"},
		{"JSON вместо потока", "application/json", doneOK, 200, "ai_invalid_response"},
		{"событие не по схеме", "text/event-stream", sse(`{"type":"step","seq":0}`), 200, "ai_invalid_response"},
		{"run_started от py-ai", "text/event-stream", sse(`{"type":"run_started","request_id":"x","insight_id":"ins_x"}`), 200, "ai_invalid_response"},
		{"имя события не совпадает", "text/event-stream", "event: done\ndata: " + stepOK + "\n\n", 200, "ai_invalid_response"},
		{"не JSON", "text/event-stream", "event: step\ndata: {oops\n\n", 200, "ai_invalid_response"},
		{"обрыв без done", "text/event-stream", sse(stepRunning, answerOK), 200, "ai_unavailable"},
		{"огромное событие", "text/event-stream", "data: " + strings.Repeat("x", maxEventBytes+10) + "\n\n", 200, "ai_invalid_response"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			_, err := collect(chatClient(t, tc.status, tc.contentType, tc.body, nil), chat.Request{RequestID: "req_1"})
			var public Error
			if !errors.As(err, &public) || public.Code != tc.code {
				t.Fatalf("ждали %s, получили %v", tc.code, err)
			}
		})
	}
}

// Пользователь ушёл — ошибка emit прерывает чтение потока и возвращается как есть.
func TestChatStopsWhenClientLeaves(t *testing.T) {
	gone := errors.New("client gone")
	c := chatClient(t, 200, "text/event-stream", sse(stepRunning, stepOK, answerOK, doneOK), nil)
	n := 0
	err := c.Ask(context.Background(), chat.Request{RequestID: "req_1"}, func(chat.Event) error {
		n++
		return gone
	})
	if !errors.Is(err, gone) || n != 1 {
		t.Fatalf("n=%d err=%v", n, err)
	}
}
