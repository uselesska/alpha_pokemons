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

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/config"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/httpapi"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mockdata"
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

	deps := httpapi.Deps{DB: db, CORSOrigins: cfg.CORSOrigins}
	if cfg.Mocks {
		mocks, err := mockdata.Load(cfg.MockFixturesDir)
		if err != nil {
			return err
		}
		deps.Insights, deps.Mock = mocks, true
		deps.Auth = auth.DemoTokens{Default: mocks.DefaultViewer(), Known: mocks.HasCompany}
		slog.Warn("mock-режим: /feed и /insights отдают фикстуры", "dir", cfg.MockFixturesDir,
			"insights", mocks.Len(), "companies", mocks.Companies())
	}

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
