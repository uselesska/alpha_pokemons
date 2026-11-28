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

type groupCard struct {
	ID          string `json:"id"`
	CompanyID   string `json:"company_id"`
	Publication string `json:"publication"`
	Headline    string `json:"headline"`
	EventTitle  string `json:"event_title"`
	Impact      string `json:"impact"`
	Action      string `json:"action"`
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
		Cards     []groupCard    `json:"cards"`
	}{Role: v.Role, Companies: []groupCompany{}, Cards: []groupCard{}}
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

	rows, err = tx.Query(ctx, `WITH allowed AS (SELECT m.company_id `+groupMembership+`)
	SELECT i.id,i.company_id,coalesce(n.source_news_id,nullif(i.card#>>'{sources,0,url}',''),i.id),
		   coalesce(i.card->>'headline',''),coalesce(i.card#>>'{event,title}',i.card->>'headline',''),
		   coalesce(i.card#>>'{why_it_matters,0,text}',''),coalesce(i.card#>>'{actions,0,text}','')
	FROM allowed a CROSS JOIN LATERAL (
	  SELECT c.* FROM current_insights c
	  WHERE c.company_id=a.company_id AND c.role=$2 AND c.status='published'
	  ORDER BY c.impact_score DESC NULLS LAST,c.event_published_at DESC NULLS LAST,c.id LIMIT 20
	) i LEFT JOIN news_input_versions n ON n.id=i.news_version_id
	ORDER BY i.impact_score DESC NULLS LAST,i.event_published_at DESC NULLS LAST,i.id`, v.UserID, v.Role)
	if err != nil {
		internalError(w, r, err)
		return
	}
	for rows.Next() {
		var card groupCard
		if err = rows.Scan(&card.ID, &card.CompanyID, &card.Publication, &card.Headline, &card.EventTitle, &card.Impact, &card.Action); err != nil {
			break
		}
		result.Cards = append(result.Cards, card)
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
