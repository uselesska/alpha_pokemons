package httpapi

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"regexp"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/analyses"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/quota"
)

var analysisIDPattern = regexp.MustCompile(`^an_[A-Za-z0-9_-]{1,80}$`)

func (d Deps) adminOnly(h http.HandlerFunc) http.Handler {
	return d.authenticated(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		v := mustViewer(r)
		if v.AccessRole != auth.Admin || v.Demo {
			writeProblem(w, http.StatusForbidden, "admin_required", "требуются права администратора")
			return
		}
		h(w, r)
	}))
}

func (d Deps) createAnalysis(w http.ResponseWriter, r *http.Request) {
	r.Body = http.MaxBytesReader(w, r.Body, 256<<10)
	var in analyses.Input
	dec := json.NewDecoder(r.Body)
	dec.DisallowUnknownFields()
	err := dec.Decode(&in)
	if err == nil {
		err = dec.Decode(new(any))
		if err == io.EOF {
			err = nil
		} else if err == nil {
			err = analyses.ErrInvalid
		}
	}
	if err != nil {
		var sizeErr *http.MaxBytesError
		if errors.As(err, &sizeErr) {
			writeProblem(w, 413, "body_too_large", "тело запроса слишком большое")
		} else {
			writeProblem(w, 400, "invalid_request", "ожидается один JSON-объект с company_id, role и link либо title+text")
		}
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 5*time.Second)
	defer cancel()
	// Проверка тратит токены администратора: исчерпан лимит — не ставим задачу, а не падаем в очереди.
	if _, err := d.Quota.Check(ctx, mustViewer(r).UserID); err != nil {
		var exceeded *quota.ExceededError
		if errors.As(err, &exceeded) {
			quotaExceeded(w, exceeded)
		} else {
			internalError(w, r, err)
		}
		return
	}
	j, err := d.Analyses.Create(ctx, mustViewer(r).UserID, in)
	switch {
	case errors.Is(err, analyses.ErrInvalid):
		writeProblem(w, 400, "invalid_request", "нужны company_id, бизнес-роль и либо публичная HTTP(S)-ссылка, либо title+text")
	case errors.Is(err, companies.ErrNotFound):
		writeProblem(w, 404, "company_profile_not_found", "данные выбранной компании не загружены")
	case err != nil:
		internalError(w, r, err)
	default:
		w.Header().Set("Location", "/admin/analyses/"+j.ID)
		writeJSON(w, http.StatusAccepted, j)
	}
}

func (d Deps) getAnalysis(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("analysis_id")
	if !analysisIDPattern.MatchString(id) {
		writeProblem(w, 400, "invalid_parameter", "analysis_id: вида an_...")
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 5*time.Second)
	defer cancel()
	j, err := d.Analyses.Get(ctx, id)
	switch {
	case errors.Is(err, analyses.ErrNotFound):
		writeProblem(w, 404, "analysis_not_found", "проверка не найдена")
	case err != nil:
		internalError(w, r, err)
	default:
		writeJSON(w, 200, j)
	}
}
