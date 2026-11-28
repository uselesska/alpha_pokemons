// Package httpapi — HTTP-слой go-api: роутер и хендлеры публичного API (contracts/openapi/public-api.yaml).
package httpapi

import (
	"context"
	"encoding/json"
	"net/http"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/analyses"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/audit"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/chat"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/feedback"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/quota"
)

type Deps struct {
	DB          *pgxpool.Pool
	Insights    insights.Store      // nil — лента и карточки не подключены, эндпоинты не регистрируются
	Auth        auth.Authenticator  // обязателен, если задан Insights
	Sessions    *auth.Service       // nil — вход/выход отключены (старый демо-режим)
	Companies   companies.Store     // профиль фактов и агрегатов компании
	Directory   companies.Directory // поиск компании администратором; nil — /admin/companies не регистрируются
	Analyses    *analyses.Service   // административная очередь предпросмотров
	Traces      insights.TraceStore // nil — GET /insights/{id}/trace не регистрируется
	Chat        *chat.Service       // nil — POST /insights/{id}/ask не регистрируется
	Feedback    feedback.Store      // оценки карточек; nil — /insights/{id}/feedback не регистрируется
	Quota       *quota.Limiter      // дневной лимит токенов; nil — без лимита
	Audit       *audit.Log          // журнал запросов; nil — не пишется
	Mock        bool                // mock-режим: доступны сценарии X-Mock-Scenario
	BankPDFs    http.Handler
	CORSOrigins []string
}

func NewRouter(d Deps) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", d.health)
	if d.Auth != nil {
		mux.Handle("GET /me", d.authenticated(http.HandlerFunc(d.me)))
	}
	if d.Auth != nil && d.BankPDFs != nil {
		mux.Handle("GET /research/documents/{document_id}/pdf", d.authenticated(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if mustViewer(r).AccessRole == auth.GroupUser {
				writeProblem(w, http.StatusForbidden, "document_access_forbidden", "документ недоступен в групповом кабинете")
				return
			}
			d.BankPDFs.ServeHTTP(w, r)
		})))
	}
	if d.Sessions != nil {
		mux.HandleFunc("POST /auth/login", d.login)
		mux.Handle("POST /auth/logout", d.authenticated(http.HandlerFunc(d.logout)))
	}
	if d.Insights != nil {
		mux.Handle("GET /feed", d.protected(d.getFeed))
		mux.Handle("GET /insights/{insight_id}", d.protected(d.getInsight))
		mux.Handle("GET /insights/{insight_id}/sources", d.protected(d.getInsightSources))
	}
	if d.Traces != nil {
		mux.Handle("GET /insights/{insight_id}/trace", d.protected(d.getInsightTrace))
	}
	if d.Auth != nil && d.DB != nil && d.Insights != nil {
		mux.Handle("GET /group", d.groupOnly(d.getGroupOverview))
		mux.Handle("GET /group/companies/{company_id}/feed", d.groupCompanyRead(d.getFeed))
		mux.Handle("GET /group/companies/{company_id}/insights/{insight_id}", d.groupCompanyRead(d.getInsight))
		if d.Traces != nil {
			mux.Handle("GET /group/companies/{company_id}/insights/{insight_id}/trace", d.groupCompanyRead(d.getInsightTrace))
		}
		if d.Companies != nil {
			mux.Handle("GET /group/companies/{company_id}/company/profile", d.groupCompanyRead(d.getCompanyProfile))
		}
	}
	if d.Chat != nil {
		mux.Handle("POST /insights/{insight_id}/ask", d.protected(d.askInsight))
	}
	if d.Feedback != nil && d.Insights != nil {
		mux.Handle("GET /insights/{insight_id}/feedback", d.protected(d.getFeedback))
		mux.Handle("PUT /insights/{insight_id}/feedback", d.protected(d.putFeedback))
		mux.Handle("DELETE /insights/{insight_id}/feedback", d.protected(d.deleteFeedback))
	}
	if d.Companies != nil {
		mux.Handle("GET /company/profile", d.protected(d.getCompanyProfile))
	}
	if d.Directory != nil && d.Companies != nil {
		mux.Handle("GET /admin/companies", d.adminOnly(d.searchCompanies))
		mux.Handle("GET /admin/companies/{company_id}/profile", d.adminOnly(d.getAdminCompanyProfile))
	}
	if d.Analyses != nil {
		mux.Handle("POST /admin/analyses", d.adminOnly(d.createAnalysis))
		mux.Handle("GET /admin/analyses/{analysis_id}", d.adminOnly(d.getAnalysis))
	}
	return d.observe(cors(d.CORSOrigins, mux))
}

// protected — цепочка для эндпоинтов с данными компании: авторизация, затем (в mock-режиме) сценарии.
func (d Deps) protected(h http.HandlerFunc) http.Handler {
	var next http.Handler = http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if mustViewer(r).CompanyID == "" {
			writeProblem(w, http.StatusForbidden, "company_required", "нужна учётная запись пользователя компании")
			return
		}
		h(w, r)
	})
	if d.Mock {
		next = mockScenarios(next)
	}
	return d.authenticated(next)
}

// health используется healthcheck'ом docker-compose: 200 только если доступна БД.
func (d Deps) health(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
	defer cancel()

	status, code := "ok", http.StatusOK
	if err := d.DB.Ping(ctx); err != nil {
		status, code = "db unavailable", http.StatusServiceUnavailable
	}
	writeJSON(w, code, map[string]string{"status": status})
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}
