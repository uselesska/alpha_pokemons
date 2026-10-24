package httpapi

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/feedback"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mockdata"
)

// recordingFeedback запоминает, с каким срезом сохранена последняя оценка.
type recordingFeedback struct {
	feedback.Memory
	last feedback.Target
}

func (s *recordingFeedback) Put(ctx context.Context, t feedback.Target, in feedback.Input) (feedback.Feedback, error) {
	s.last = t
	return s.Memory.Put(ctx, t, in)
}

func newFeedbackAPI(t *testing.T, store feedback.Store) *api {
	t.Helper()
	mocks, err := mockdata.Load(filepath.Join(contractsDir, "fixtures"))
	if err != nil {
		t.Fatal(err)
	}
	h := NewRouter(Deps{Insights: mocks, Companies: mocks, Feedback: store, Mock: true,
		Auth: auth.DemoTokens{Default: mocks.DefaultViewer(), Known: mocks.HasCompany}, CORSOrigins: []string{"http://localhost:5173"}})
	return &api{t: t, handler: h, schemas: compileSchemas(t), mocks: mocks}
}

func (a *api) do(method, path, body string, headers ...string) response {
	a.t.Helper()
	req := httptest.NewRequest(method, path, strings.NewReader(body))
	req.Header.Set("Content-Type", "application/json")
	for i := 0; i+1 < len(headers); i += 2 {
		req.Header.Set(headers[i], headers[i+1])
	}
	rec := httptest.NewRecorder()
	a.handler.ServeHTTP(rec, req)
	return response{code: rec.Code, header: rec.Header(), body: rec.Body.Bytes()}
}

func decodeFeedbackBody(t *testing.T, r response) feedback.Feedback {
	t.Helper()
	var f feedback.Feedback
	if err := json.Unmarshal(r.body, &f); err != nil {
		t.Fatal(err)
	}
	return f
}

func problemCode(t *testing.T, r response) string {
	t.Helper()
	var p problem
	if err := json.Unmarshal(r.body, &p); err != nil {
		t.Fatal(err)
	}
	return p.Code
}

func TestFeedbackLifecycle(t *testing.T) {
	store := &recordingFeedback{}
	a := newFeedbackAPI(t, store)
	const path = "/insights/ins_u9000001_key_rate/feedback"
	cfo := token("U_9000001", "cfo")

	r := a.do(http.MethodGet, path, "", "Authorization", cfo)
	a.expect(r, http.StatusNotFound, "Problem")
	if code := problemCode(t, r); code != "feedback_not_found" {
		t.Fatalf("до оценки: %s", code)
	}

	r = a.do(http.MethodPut, path, `{"rating":"useful"}`, "Authorization", cfo)
	a.expect(r, http.StatusOK, "Feedback")
	first := decodeFeedbackBody(t, r)
	if first.InsightID != "ins_u9000001_key_rate" || first.Rating != feedback.Useful || len(first.Reasons) != 0 || first.Comment != nil {
		t.Fatalf("оценка: %+v", first)
	}
	// Срез для метрик — из сессии и карточки, а не из тела запроса.
	want := feedback.Target{UserID: "demo:U_9000001:cfo", InsightID: "ins_u9000001_key_rate", CompanyID: "U_9000001",
		Role: "cfo", TraceID: "tr_mock_u9000001_key_rate", DataSource: "demo_fixture"}
	if store.last != want {
		t.Fatalf("срез оценки: %+v", store.last)
	}

	// Повторный PUT заменяет оценку целиком; дата первой оценки сохраняется.
	r = a.do(http.MethodPut, path, `{"rating":"not_useful","reasons":["obvious","not_relevant"],"comment":"  Пересказ новости  "}`,
		"Authorization", cfo)
	a.expect(r, http.StatusOK, "Feedback")
	second := decodeFeedbackBody(t, r)
	if second.Rating != feedback.NotUseful || !slices.Equal(second.Reasons, []string{"obvious", "not_relevant"}) ||
		second.Comment == nil || *second.Comment != "Пересказ новости" || !second.CreatedAt.Equal(first.CreatedAt) ||
		second.UpdatedAt.Before(first.UpdatedAt) {
		t.Fatalf("замена оценки: %+v", second)
	}
	r = a.do(http.MethodGet, path, "", "Authorization", cfo)
	a.expect(r, http.StatusOK, "Feedback")
	if got := decodeFeedbackBody(t, r); got.Rating != feedback.NotUseful || *got.Comment != "Пересказ новости" {
		t.Fatalf("GET после замены: %+v", got)
	}

	// Пустой комментарий — null.
	r = a.do(http.MethodPut, path, `{"rating":"not_useful","comment":"   "}`, "Authorization", cfo)
	a.expect(r, http.StatusOK, "Feedback")
	if got := decodeFeedbackBody(t, r); got.Comment != nil || len(got.Reasons) != 0 {
		t.Fatalf("пустой комментарий: %+v", got)
	}

	// Оценка своя у каждого пользователя: казначей той же компании её не видит.
	r = a.do(http.MethodGet, path, "", "Authorization", token("U_9000001", "treasurer"))
	if r.code != http.StatusNotFound || problemCode(t, r) != "feedback_not_found" {
		t.Fatalf("чужая оценка: %d %s", r.code, r.body)
	}

	r = a.do(http.MethodDelete, path, "", "Authorization", cfo)
	if r.code != http.StatusNoContent || len(r.body) != 0 {
		t.Fatalf("DELETE: %d %s", r.code, r.body)
	}
	if r = a.do(http.MethodGet, path, "", "Authorization", cfo); r.code != http.StatusNotFound {
		t.Fatalf("после DELETE: %d %s", r.code, r.body)
	}
	if r = a.do(http.MethodDelete, path, "", "Authorization", cfo); r.code != http.StatusNoContent {
		t.Fatalf("повторный DELETE: %d %s", r.code, r.body)
	}
}

func TestFeedbackRejectsInvalid(t *testing.T) {
	a := newFeedbackAPI(t, &feedback.Memory{})
	const path = "/insights/ins_u9000001_key_rate/feedback"
	cfo := token("U_9000001", "cfo")
	for name, tc := range map[string]struct {
		body string
		code int
	}{
		"нет rating":              {`{}`, http.StatusBadRequest},
		"чужой rating":            {`{"rating":"meh"}`, http.StatusBadRequest},
		"причины у полезной":      {`{"rating":"useful","reasons":["other"]}`, http.StatusBadRequest},
		"неизвестная причина":     {`{"rating":"not_useful","reasons":["boring"]}`, http.StatusBadRequest},
		"повтор причины":          {`{"rating":"not_useful","reasons":["other","other"]}`, http.StatusBadRequest},
		"лишнее поле":             {`{"rating":"useful","score":5}`, http.StatusBadRequest},
		"два объекта":             {`{"rating":"useful"}{"rating":"useful"}`, http.StatusBadRequest},
		"не JSON":                 {`useful`, http.StatusBadRequest},
		"комментарий 1001 символ": {`{"rating":"not_useful","comment":"` + strings.Repeat("я", 1001) + `"}`, http.StatusBadRequest},
		"тело больше 8 КиБ":       {`{"rating":"not_useful","comment":"` + strings.Repeat("a", 9000) + `"}`, http.StatusRequestEntityTooLarge},
	} {
		t.Run(name, func(t *testing.T) {
			r := a.do(http.MethodPut, path, tc.body, "Authorization", cfo)
			a.expect(r, tc.code, "Problem")
		})
	}
	// Граница: ровно 1000 символов кириллицы проходит.
	r := a.do(http.MethodPut, path, `{"rating":"not_useful","comment":"`+strings.Repeat("я", 1000)+`"}`, "Authorization", cfo)
	a.expect(r, http.StatusOK, "Feedback")
}

func TestFeedbackOnlyForVisibleCards(t *testing.T) {
	store := &feedback.Memory{}
	a := newFeedbackAPI(t, store)
	cfo := token("U_9000001", "cfo")
	// Карточка другой компании: ни оценить, ни посмотреть, ни снять — как будто её нет.
	for _, method := range []string{http.MethodGet, http.MethodPut, http.MethodDelete} {
		r := a.do(method, "/insights/ins_u9000002_key_rate/feedback", `{"rating":"useful"}`, "Authorization", cfo)
		a.expect(r, http.StatusNotFound, "Problem")
		if code := problemCode(t, r); code != "insight_not_found" {
			t.Fatalf("%s чужой карточки: %s", method, code)
		}
	}
	if _, err := store.Get(context.Background(), "demo:U_9000001:cfo", "ins_u9000002_key_rate"); err == nil {
		t.Fatal("оценка чужой карточки сохранена")
	}
	r := a.do(http.MethodPut, "/insights/ins_bad.id/feedback", `{"rating":"useful"}`, "Authorization", cfo)
	if r.code != http.StatusBadRequest || problemCode(t, r) != "invalid_parameter" {
		t.Fatalf("кривой id: %d", r.code)
	}
}

func TestFeedbackCORSPreflight(t *testing.T) {
	a := newFeedbackAPI(t, &feedback.Memory{})
	r := a.do(http.MethodOptions, "/insights/ins_u9000001_key_rate/feedback", "",
		"Origin", "http://localhost:5173", "Access-Control-Request-Method", http.MethodPut)
	if r.code != http.StatusNoContent {
		t.Fatalf("preflight: %d", r.code)
	}
	methods := r.header.Get("Access-Control-Allow-Methods")
	if !strings.Contains(methods, "PUT") || !strings.Contains(methods, "DELETE") {
		t.Fatalf("Access-Control-Allow-Methods: %q", methods)
	}
}
