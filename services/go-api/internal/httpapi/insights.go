package httpapi

import (
	"encoding/json"
	"errors"
	"log/slog"
	"net/http"
	"regexp"
	"strconv"
	"strings"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
)

const (
	defaultFeedLimit = 20
	maxFeedLimit     = 50
)

var insightIDRe = regexp.MustCompile(`^ins_[A-Za-z0-9_-]+$`)

// getFeed — GET /feed: лента компании из токена.
func (d Deps) getFeed(w http.ResponseWriter, r *http.Request) {
	v := mustViewer(r)
	q := r.URL.Query()
	role, ok := roleParam(w, r, v)
	if !ok {
		return
	}
	impact := q.Get("impact")
	if impact != "" && impact != "risk" && impact != "opportunity" {
		writeProblem(w, http.StatusBadRequest, "invalid_parameter", "impact: risk или opportunity")
		return
	}
	var bankView bool
	if s := q.Get("bank_view"); s != "" {
		var err error
		bankView, err = strconv.ParseBool(s)
		if err != nil {
			writeProblem(w, http.StatusBadRequest, "invalid_parameter", "bank_view: true или false")
			return
		}
	}
	limit := defaultFeedLimit
	if s := q.Get("limit"); s != "" {
		n, err := strconv.Atoi(s)
		if err != nil || n < 1 || n > maxFeedLimit {
			writeProblem(w, http.StatusBadRequest, "invalid_parameter", "limit: целое от 1 до "+strconv.Itoa(maxFeedLimit))
			return
		}
		limit = n
	}

	page, err := d.Insights.Feed(r.Context(), insights.FeedQuery{
		CompanyID: v.CompanyID, Role: role, Impact: impact, BankView: bankView, Limit: limit, Cursor: q.Get("cursor"),
	})
	switch {
	case errors.Is(err, insights.ErrBadCursor):
		writeProblem(w, http.StatusBadRequest, "invalid_parameter", "cursor: возьмите next_cursor из предыдущего ответа")
	case err != nil:
		internalError(w, r, err)
	default:
		writeJSON(w, http.StatusOK, page)
	}
}

// getInsight — GET /insights/{insight_id}: полная карточка как её собрал агент.
func (d Deps) getInsight(w http.ResponseWriter, r *http.Request) {
	role, ok := roleParam(w, r, mustViewer(r))
	if !ok {
		return
	}
	raw, ok := d.loadInsight(w, r, role)
	if !ok {
		return
	}
	writeRaw(w, http.StatusOK, raw)
}

// getInsightSources — GET /insights/{insight_id}/sources.
func (d Deps) getInsightSources(w http.ResponseWriter, r *http.Request) {
	role, ok := roleParam(w, r, mustViewer(r))
	if !ok {
		return
	}
	raw, ok := d.loadInsight(w, r, role)
	if !ok {
		return
	}
	sources, err := insights.Sources(raw)
	if err != nil {
		internalError(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]json.RawMessage{"items": sources})
}

func (d Deps) loadInsight(w http.ResponseWriter, r *http.Request, role string) (json.RawMessage, bool) {
	id := r.PathValue("insight_id")
	if !insightIDRe.MatchString(id) {
		writeProblem(w, http.StatusBadRequest, "invalid_parameter", "insight_id: вида ins_...")
		return nil, false
	}
	raw, err := d.Insights.Insight(r.Context(), mustViewer(r).CompanyID, role, id)
	switch {
	case errors.Is(err, insights.ErrNotFound):
		writeProblem(w, http.StatusNotFound, "insight_not_found", "карточки "+id+" нет у вашей компании")
		return nil, false
	case err != nil:
		internalError(w, r, err)
		return nil, false
	}
	return raw, true
}

// roleParam — роль из ?role= (переключатель демо) или из токена.
func roleParam(w http.ResponseWriter, r *http.Request, v auth.Viewer) (string, bool) {
	role := r.URL.Query().Get("role")
	if role == "" {
		return v.Role, true
	}
	if !auth.ValidRole(role) {
		writeProblem(w, http.StatusBadRequest, "invalid_parameter", "role: одна из "+strings.Join(auth.Roles, ", "))
		return "", false
	}
	if role != v.Role && !v.Demo {
		writeProblem(w, http.StatusForbidden, "role_forbidden", "бизнес-роль определяется учётной записью")
		return "", false
	}
	return role, true
}

func mustViewer(r *http.Request) auth.Viewer {
	v, _ := auth.FromContext(r.Context())
	return v
}

func internalError(w http.ResponseWriter, r *http.Request, err error) {
	slog.Error("request failed", "method", r.Method, "path", r.URL.Path, "err", err)
	writeProblem(w, http.StatusInternalServerError, "internal_error", "внутренняя ошибка, подробности в логах go-api")
}

func writeRaw(w http.ResponseWriter, code int, raw json.RawMessage) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	_, _ = w.Write(raw)
}
