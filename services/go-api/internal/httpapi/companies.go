package httpapi

import (
	"context"
	"errors"
	"net/http"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
)

func (d Deps) getCompanyProfile(w http.ResponseWriter, r *http.Request) {
	// company_id из URL, query и тела не участвует в выборе компании.
	ctx, cancel := context.WithTimeout(r.Context(), 5*time.Second)
	defer cancel()
	p, err := d.Companies.Profile(ctx, mustViewer(r).CompanyID)
	switch {
	case errors.Is(err, companies.ErrNotFound):
		writeProblem(w, http.StatusNotFound, "company_profile_not_found", "данные вашей компании ещё не загружены")
	case err != nil:
		internalError(w, r, err)
	default:
		writeJSON(w, http.StatusOK, p)
	}
}
