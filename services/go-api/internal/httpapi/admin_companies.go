package httpapi

import (
	"context"
	"errors"
	"net/http"
	"regexp"
	"strconv"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
)

var companyIDPattern = regexp.MustCompile(`^U_[0-9]+$`)

// searchCompanies — GET /admin/companies: выбрать компанию для проверки новости.
func (d Deps) searchCompanies(w http.ResponseWriter, r *http.Request) {
	q := r.URL.Query()
	in := companies.SearchQuery{Query: q.Get("query"), Cursor: q.Get("cursor")}
	if s := q.Get("limit"); s != "" {
		n, err := strconv.Atoi(s)
		if err != nil || n < 1 || n > companies.MaxSearchLimit {
			writeProblem(w, http.StatusBadRequest, "invalid_parameter", "limit: целое от 1 до "+strconv.Itoa(companies.MaxSearchLimit))
			return
		}
		in.Limit = n
	}
	if s := q.Get("large"); s != "" {
		large, err := strconv.ParseBool(s)
		if err != nil {
			writeProblem(w, http.StatusBadRequest, "invalid_parameter", "large: true или false")
			return
		}
		in.LargeOnly = large
	}
	ctx, cancel := context.WithTimeout(r.Context(), 5*time.Second)
	defer cancel()
	page, err := d.Directory.Search(ctx, in)
	switch {
	case errors.Is(err, companies.ErrBadQuery):
		writeProblem(w, http.StatusBadRequest, "invalid_parameter", "query: до "+strconv.Itoa(companies.MaxQueryChars)+" символов")
	case errors.Is(err, companies.ErrBadCursor):
		writeProblem(w, http.StatusBadRequest, "invalid_parameter", "cursor: возьмите next_cursor из предыдущего ответа")
	case err != nil:
		internalError(w, r, err)
	default:
		writeJSON(w, http.StatusOK, page)
	}
}

// getAdminCompanyProfile — GET /admin/companies/{company_id}/profile: тот же профиль, что видит пользователь
// компании, — чтобы администратор понимал, с каким контекстом агент будет проверять новость.
func (d Deps) getAdminCompanyProfile(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("company_id")
	if !companyIDPattern.MatchString(id) {
		writeProblem(w, http.StatusBadRequest, "invalid_parameter", "company_id: вида U_<число>")
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 5*time.Second)
	defer cancel()
	p, err := d.Companies.Profile(ctx, id)
	switch {
	case errors.Is(err, companies.ErrNotFound):
		writeProblem(w, http.StatusNotFound, "company_profile_not_found", "компании "+id+" нет в загруженных данных")
	case err != nil:
		internalError(w, r, err)
	default:
		writeJSON(w, http.StatusOK, p)
	}
}
