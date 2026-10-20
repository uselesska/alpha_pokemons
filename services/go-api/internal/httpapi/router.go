// Package httpapi — HTTP-слой go-api: роутер и хендлеры публичного API (contracts/openapi/public-api.yaml).
package httpapi

import (
	"context"
	"encoding/json"
	"net/http"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
)

type Deps struct {
	DB          *pgxpool.Pool
	Insights    insights.Store     // nil — лента и карточки не подключены, эндпоинты не регистрируются
	Auth        auth.Authenticator // обязателен, если задан Insights
	Mock        bool               // mock-режим: доступны сценарии X-Mock-Scenario
	CORSOrigins []string
}

func NewRouter(d Deps) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", d.health)
	if d.Insights != nil {
		mux.Handle("GET /feed", d.protected(d.getFeed))
		mux.Handle("GET /insights/{insight_id}", d.protected(d.getInsight))
		mux.Handle("GET /insights/{insight_id}/sources", d.protected(d.getInsightSources))
	}
	return cors(d.CORSOrigins, mux)
}

// protected — цепочка для эндпоинтов с данными компании: авторизация, затем (в mock-режиме) сценарии.
func (d Deps) protected(h http.HandlerFunc) http.Handler {
	var next http.Handler = h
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
