package httpapi

import (
	"errors"
	"net/http"

	"github.com/jackc/pgx/v5"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
)

type groupCompany struct {
	ID   string `json:"id"`
	Name string `json:"name"`
}

func (d Deps) groupOnly(next http.HandlerFunc) http.Handler {
	return d.authenticated(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if v := mustViewer(r); v.AccessRole != auth.GroupUser || v.Demo || !auth.ValidRole(v.Role) {
			writeProblem(w, http.StatusForbidden, "group_required", "нужна учётная запись руководителя группы")
			return
		}
		next(w, r)
	}))
}

const groupMembership = `
	FROM group_accounts a
	JOIN group_account_companies m ON m.user_id=a.user_id
	JOIN companies c ON c.synthetic_u=m.company_id AND c.group_id=a.group_id
	WHERE a.user_id=$1`

func (d Deps) groupCompanyRead(next http.HandlerFunc) http.Handler {
	return d.groupOnly(func(w http.ResponseWriter, r *http.Request) {
		v := mustViewer(r)
		company := r.PathValue("company_id")
		var allowed bool
		err := d.DB.QueryRow(r.Context(), "SELECT EXISTS (SELECT 1 "+groupMembership+" AND m.company_id=$2)", v.UserID, company).Scan(&allowed)
		if err != nil {
			internalError(w, r, err)
			return
		}
		if !allowed {
			writeProblem(w, http.StatusNotFound, "group_company_not_found", "компания недоступна в этой группе")
			return
		}
		v.CompanyID = company
		next(w, r.WithContext(auth.WithViewer(r.Context(), v)))
	})
}

func (d Deps) getGroupOverview(w http.ResponseWriter, r *http.Request) {
	ctx := r.Context()
	v := mustViewer(r)
	tx, err := d.DB.BeginTx(ctx, pgx.TxOptions{IsoLevel: pgx.RepeatableRead, AccessMode: pgx.ReadOnly})
	if err != nil {
		internalError(w, r, err)
		return
	}
	defer tx.Rollback(ctx)
	result := struct {
		GroupID   string         `json:"group_id"`
		Label     string         `json:"label"`
		Role      string         `json:"role"`
		Companies []groupCompany `json:"companies"`
	}{Role: v.Role, Companies: []groupCompany{}}
	err = tx.QueryRow(ctx, "SELECT group_id,label FROM group_accounts WHERE user_id=$1", v.UserID).Scan(&result.GroupID, &result.Label)
	if errors.Is(err, pgx.ErrNoRows) {
		writeProblem(w, http.StatusNotFound, "group_not_found", "группа недоступна")
		return
	}
	if err != nil {
		internalError(w, r, err)
		return
	}
	rows, err := tx.Query(ctx, "SELECT m.company_id,coalesce(c.mainokved_name,'') "+groupMembership+" ORDER BY m.company_id", v.UserID)
	if err != nil {
		internalError(w, r, err)
		return
	}
	for rows.Next() {
		var company groupCompany
		if err = rows.Scan(&company.ID, &company.Name); err != nil {
			break
		}
		result.Companies = append(result.Companies, company)
	}
	rows.Close()
	if err == nil {
		err = rows.Err()
	}
	if err != nil {
		internalError(w, r, err)
		return
	}

	if err = tx.Commit(ctx); err != nil {
		internalError(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, result)
}
