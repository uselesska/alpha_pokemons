package httpapi

import (
	"encoding/json"
	"errors"
	"io"
	"net/http"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/feedback"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
)

// Оценка карточки «полезно / нет» (критерий 8). Оценить, посмотреть и снять можно только карточку,
// которую пользователь видит: компания и роль — из сессии, чужая карточка — 404, как в GET /insights/{id}.

// getFeedback — GET /insights/{insight_id}/feedback: своя оценка карточки.
func (d Deps) getFeedback(w http.ResponseWriter, r *http.Request) {
	v := mustViewer(r)
	if _, ok := d.loadInsight(w, r, v.Role); !ok {
		return
	}
	f, err := d.Feedback.Get(r.Context(), v.UserID, r.PathValue("insight_id"))
	switch {
	case errors.Is(err, feedback.ErrNotFound):
		writeProblem(w, http.StatusNotFound, "feedback_not_found", "вы ещё не оценивали эту карточку")
	case err != nil:
		internalError(w, r, err)
	default:
		writeJSON(w, http.StatusOK, f)
	}
}

// putFeedback — PUT /insights/{insight_id}/feedback: поставить или заменить оценку.
func (d Deps) putFeedback(w http.ResponseWriter, r *http.Request) {
	v := mustViewer(r)
	in, ok := decodeFeedback(w, r)
	if !ok {
		return
	}
	raw, ok := d.loadInsight(w, r, v.Role)
	if !ok {
		return
	}
	card, err := insights.ParseCard(raw)
	if err != nil {
		internalError(w, r, err)
		return
	}
	source := insights.TraceFromAgent
	if d.Mock {
		source = insights.TraceFromFixture
	}
	f, err := d.Feedback.Put(r.Context(), feedback.Target{
		UserID: v.UserID, InsightID: r.PathValue("insight_id"), CompanyID: v.CompanyID, Role: v.Role,
		TraceID: card.TraceID, DataSource: source,
	}, in)
	if err != nil {
		internalError(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, f)
}

// deleteFeedback — DELETE /insights/{insight_id}/feedback: снять оценку; идемпотентно.
func (d Deps) deleteFeedback(w http.ResponseWriter, r *http.Request) {
	v := mustViewer(r)
	if _, ok := d.loadInsight(w, r, v.Role); !ok {
		return
	}
	if err := d.Feedback.Delete(r.Context(), v.UserID, r.PathValue("insight_id")); err != nil {
		internalError(w, r, err)
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

func decodeFeedback(w http.ResponseWriter, r *http.Request) (feedback.Input, bool) {
	r.Body = http.MaxBytesReader(w, r.Body, 8<<10)
	var in feedback.Input
	dec := json.NewDecoder(r.Body)
	dec.DisallowUnknownFields()
	err := dec.Decode(&in)
	if err == nil {
		if err = dec.Decode(new(any)); err == io.EOF {
			err = nil
		} else if err == nil {
			err = errors.New("лишние данные после объекта")
		}
	}
	var sizeErr *http.MaxBytesError
	switch {
	case errors.As(err, &sizeErr):
		writeProblem(w, http.StatusRequestEntityTooLarge, "body_too_large", "тело запроса больше 8 КиБ")
		return in, false
	case err != nil:
		writeProblem(w, http.StatusBadRequest, "invalid_request",
			`ожидается JSON {"rating": "useful" | "not_useful", "reasons": [...], "comment": "..."}`)
		return in, false
	}
	in, err = in.Normalize()
	if err != nil {
		writeProblem(w, http.StatusBadRequest, "invalid_request", err.Error())
		return in, false
	}
	return in, true
}
