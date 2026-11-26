package httpapi

import (
	"encoding/json"
	"errors"
	"net/http"
	"slices"
	"strings"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mockdata"
)

// problem — тело ошибки по RFC 9457; фронт опирается на code.
type problem struct {
	Type   string `json:"type"`
	Title  string `json:"title"`
	Status int    `json:"status"`
	Detail string `json:"detail,omitempty"`
	Code   string `json:"code"`
}

func writeProblem(w http.ResponseWriter, status int, code, detail string) {
	noteProblem(w, code)
	w.Header().Set("Content-Type", "application/problem+json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(problem{
		Type: "about:blank", Title: http.StatusText(status), Status: status, Detail: detail, Code: code,
	})
}

// authenticated кладёт пользователя из токена в контекст; без пользователя дальше запрос не идёт.
func (d Deps) authenticated(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		v, err := d.Auth.Authenticate(r)
		if err != nil {
			if errors.Is(err, auth.ErrUnauthorized) {
				w.Header().Set("WWW-Authenticate", "Bearer")
				writeProblem(w, http.StatusUnauthorized, "unauthorized", "требуется действующая сессия")
			} else {
				internalError(w, r, err)
			}
			return
		}
		if info := infoFrom(r.Context()); info != nil {
			info.viewer = &v
		}
		next.ServeHTTP(w, r.WithContext(auth.WithViewer(r.Context(), v)))
	})
}

// mockSlowDelay — задержка сценария slow: хватает, чтобы увидеть скелетон загрузки.
const mockSlowDelay = 2 * time.Second

// mockScenarios — состояния экрана для вёрстки: X-Mock-Scenario: empty | error | slow (или ?mock_scenario=).
func mockScenarios(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		s := r.Header.Get("X-Mock-Scenario")
		if s == "" {
			s = r.URL.Query().Get("mock_scenario")
		}
		switch s {
		case "":
		case mockdata.ScenarioError:
			writeProblem(w, http.StatusInternalServerError, "internal_error", "mock: сценарий error")
			return
		case mockdata.ScenarioSlow:
			select {
			case <-time.After(mockSlowDelay):
			case <-r.Context().Done():
				return
			}
		case mockdata.ScenarioEmpty:
			r = r.WithContext(mockdata.WithScenario(r.Context(), s))
		default:
			writeProblem(w, http.StatusBadRequest, "invalid_parameter",
				"X-Mock-Scenario: одно из "+strings.Join(mockdata.Scenarios, ", "))
			return
		}
		next.ServeHTTP(w, r)
	})
}

// cors разрешает фронту с CORS_ORIGINS ходить в API из браузера (Vite на :5173, API на :8080).
func cors(origins []string, next http.Handler) http.Handler {
	anyOrigin := slices.Contains(origins, "*")
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		origin := r.Header.Get("Origin")
		if origin == "" || !(anyOrigin || slices.Contains(origins, origin)) {
			next.ServeHTTP(w, r)
			return
		}
		h := w.Header()
		h.Set("Access-Control-Allow-Origin", origin)
		h.Add("Vary", "Origin")
		if r.Method == http.MethodOptions && r.Header.Get("Access-Control-Request-Method") != "" {
			h.Set("Access-Control-Allow-Methods", "GET, HEAD, POST, PUT, DELETE, OPTIONS")
			h.Set("Access-Control-Allow-Headers", "Authorization, Content-Type, X-Mock-Scenario, X-Request-Id")
			h.Set("Access-Control-Max-Age", "600")
			h.Set("Access-Control-Expose-Headers", corsExposed)
			w.WriteHeader(http.StatusNoContent)
			return
		}
		h.Set("Access-Control-Expose-Headers", corsExposed)
		next.ServeHTTP(w, r)
	})
}

// corsExposed — заголовки ответа, которые фронт читает из JS: id запроса для обращения в поддержку,
// Location новой проверки, Retry-After при исчерпанном лимите.
const corsExposed = "X-Request-Id, Location, Retry-After"
