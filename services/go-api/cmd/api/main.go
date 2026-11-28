package main

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/aiclient"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/analyses"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/audit"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/chat"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/config"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/feedback"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/httpapi"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mockdata"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/news"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/quota"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/storage"
)

func main() {
	if err := run(); err != nil {
		slog.Error("api stopped", "err", err)
		os.Exit(1)
	}
}

func run() error {
	cfg, err := config.Load()
	if err != nil {
		return err
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	db, err := pgxpool.New(ctx, cfg.DatabaseURL)
	if err != nil {
		return err
	}
	defer db.Close()

	// Журнал аудита пишется в фоне; при остановке дописывается после HTTP-сервера и обработчика проверок.
	auditLog := audit.Start(storage.Audit{DB: db}, audit.DefaultBuffer)
	defer func() {
		flushCtx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		if err := auditLog.Close(flushCtx); err != nil {
			slog.Error("журнал аудита не дописан", "err", err, "dropped", auditLog.Dropped())
		}
	}()
	limiter := &quota.Limiter{Limit: cfg.UserDailyTokenLimit, Usage: storage.TokenUsage{DB: db}}
	deps := httpapi.Deps{DB: db, CORSOrigins: cfg.CORSOrigins, Audit: auditLog, Quota: limiter}
	sessions := auth.NewService(storage.Auth{DB: db}, cfg.SessionTTL)
	deps.Auth, deps.Sessions = sessions, sessions
	deps.Companies = storage.Companies{DB: db}
	deps.Directory = storage.Companies{DB: db}
	// Карточки, предрасчитанные агентом py-ai; пока он не записал ни одной, лента пустая.
	deps.Insights = storage.Insights{DB: db}
	deps.Traces = storage.Insights{DB: db}
	deps.Feedback = storage.Feedback{DB: db}
	var asker chat.Asker
	if cfg.Mocks {
		mocks, err := mockdata.Load(cfg.MockFixturesDir)
		if err != nil {
			return err
		}
		deps.Insights, deps.Mock = mocks, true
		deps.Companies, deps.Directory = mocks, mocks
		deps.Traces = mocks
		if cfg.DemoAuth {
			deps.Auth = auth.DemoTokens{Default: mocks.DefaultViewer(), Known: mocks.HasCompany}
			deps.Sessions = nil
			// Демо-пользователей нет в таблице users: оценки карточек — в памяти, до перезапуска.
			deps.Feedback = &feedback.Memory{}
			slog.Warn("AUTH_DEMO_TOKENS=true: вход отключён, доступны демо-токены и запросы без токена")
		}
		slog.Warn("mock-режим: /feed, /insights и /company/profile отдают фикстуры", "dir", cfg.MockFixturesDir,
			"insights", mocks.Len(), "companies", mocks.Companies())
	}

	if dir := os.Getenv("BANK_PDF_DIR"); dir != "" && !cfg.DemoAuth {
		pdfs, err := httpapi.OpenBankPDFs(dir)
		if err != nil {
			return err
		}
		defer pdfs.Close()
		deps.BankPDFs = pdfs
	}

	if cfg.ChatDemo {
		// Демо-поток из утверждений карточки: чат и панель трассы верстаются без py-ai и без расхода токенов.
		asker = mockdata.DemoAsker{Delay: 300 * time.Millisecond}
	} else if cfg.Mocks {
		slog.Warn("CHAT_DEMO=false: карточки из фикстур, вопросы по ним разбирает агент py-ai")
	}

	ai, err := aiclient.New(cfg.AIServiceURL, cfg.InsightSchemaFile)
	if err != nil {
		return err
	}
	if asker == nil {
		if asker, err = aiclient.NewChat(cfg.AIServiceURL, cfg.InsightSchemaFile, cfg.AgentEventSchemaFile); err != nil {
			return err
		}
	}
	deps.Chat = &chat.Service{Insights: deps.Insights, Companies: deps.Companies, AI: asker, Quota: limiter,
		InFlight: &quota.InFlight{MaxPerUser: cfg.AskMaxParallelPerUser}, Audit: auditLog, Timeout: cfg.AskTimeout}
	if !cfg.Mocks {
		deps.Chat.History = storage.ChatHistory{DB: db}
	}
	deps.Analyses = &analyses.Service{Repo: storage.Analyses{DB: db}, Companies: deps.Companies,
		Fetcher: news.NewFetcher(), AI: ai, Timeout: cfg.AnalysisTimeout, Audit: auditLog}
	workerCtx, cancelWorker := context.WithCancel(ctx)
	workerDone := make(chan struct{})
	go func() { defer close(workerDone); deps.Analyses.Run(workerCtx) }()
	defer func() { cancelWorker(); <-workerDone }()

	srv := &http.Server{
		Addr:              ":" + cfg.Port,
		Handler:           httpapi.NewRouter(deps),
		ReadHeaderTimeout: 10 * time.Second,
	}

	errCh := make(chan error, 1)
	go func() {
		slog.Info("api listening", "addr", srv.Addr)
		if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			errCh <- err
		}
		close(errCh)
	}()

	select {
	case err := <-errCh:
		return err
	case <-ctx.Done():
	}

	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	return srv.Shutdown(shutdownCtx)
}
