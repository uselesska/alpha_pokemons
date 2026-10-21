// Команда seed загружает CSV кейса в Postgres: data/raw, если файлы организаторов на месте, иначе data/synthetic.
//
//	go run ./cmd/seed             # загрузить (повторный запуск с теми же файлами ничего не делает)
//	go run ./cmd/seed -force      # перезагрузить
//	go run ./cmd/seed -dry-run    # только проверить файлы и показать отчёт, без БД
package main

import (
	"context"
	"errors"
	"flag"
	"log/slog"
	"os"
	"os/signal"
	"syscall"

	"github.com/jackc/pgx/v5"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/config"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/seed"
)

func main() {
	if err := run(); err != nil {
		slog.Error("seed failed", "err", err)
		os.Exit(1)
	}
}

func run() error {
	cfg := config.LoadSeed()
	dataDir := flag.String("data", cfg.DataDir, "папка data/ с подпапками raw и synthetic (env SEED_DATA_DIR)")
	dataset := flag.String("dataset", "auto", "какой набор грузить: auto | raw | synthetic")
	force := flag.Bool("force", false, "перезагрузить, даже если эти файлы уже загружены")
	dryRun := flag.Bool("dry-run", false, "только разобрать файлы и показать отчёт, без БД")
	demoUsers := flag.Bool("demo-users", false, "создать тестовые учётки для фикстур (нужен DEMO_AUTH_PASSWORD); CSV не загружать")
	flag.Parse()
	if *demoUsers {
		if *dryRun || *force || *dataset != "auto" {
			return errors.New("-demo-users нельзя совмещать с -dry-run, -force или -dataset")
		}
		if cfg.DatabaseURL == "" {
			return errors.New("не задана DATABASE_URL")
		}
		ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
		defer stop()
		conn, err := pgx.Connect(ctx, cfg.DatabaseURL)
		if err != nil {
			return err
		}
		defer conn.Close(context.Background())
		return seed.DemoUsers(ctx, conn, os.Getenv("DEMO_AUTH_PASSWORD"))
	}

	ds, err := seed.Find(*dataDir, *dataset)
	if errors.Is(err, seed.ErrNoData) && *dataset == "auto" {
		// Чистый git clone без данных не должен ронять docker compose up: API поднимется и без компаний.
		slog.Warn("нечего загружать — пропускаю", "reason", err)
		return nil
	}
	if err != nil {
		return err
	}

	if *dryRun {
		res, err := seed.Check(ds)
		res.Print(os.Stdout)
		return err
	}

	if cfg.DatabaseURL == "" {
		return errors.New("не задана переменная окружения DATABASE_URL")
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	conn, err := pgx.Connect(ctx, cfg.DatabaseURL)
	if err != nil {
		return err
	}
	defer conn.Close(context.Background())

	res, err := seed.Load(ctx, conn, ds, seed.Options{Force: *force})
	res.Print(os.Stdout)
	return err
}
