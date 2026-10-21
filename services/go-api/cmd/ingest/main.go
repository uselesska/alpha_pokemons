// Команда ingest — воркер сбора новостей: по расписанию обходит источники из config/sources.yaml, сохраняет
// новости и кластеры событий в Postgres и ставит новые события в очередь обогащения py-ai.
//
//	go run ./cmd/ingest            # работать по расписанию (INGEST_INTERVAL или interval источника)
//	go run ./cmd/ingest -once      # один обход всех источников и выход
//	go run ./cmd/ingest -dry-run   # один обход без БД: что пришло из лент и сколько записей прошло нормализацию
package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"io"
	"log/slog"
	"os"
	"os/signal"
	"sync"
	"syscall"
	"text/tabwriter"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/config"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/scheduler"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/storage"
)

func main() {
	if err := run(); err != nil {
		slog.Error("ingest stopped", "err", err)
		os.Exit(1)
	}
}

func run() error {
	cfg, err := config.LoadIngest()
	if err != nil {
		return err
	}
	sourcesFile := flag.String("sources", cfg.SourcesFile, "список источников (env INGEST_SOURCES_FILE)")
	once := flag.Bool("once", false, "обойти все источники один раз и выйти")
	dryRun := flag.Bool("dry-run", false, "обойти источники без БД и показать, что пришло")
	flag.Parse()

	srcs, err := sources.LoadConfig(*sourcesFile, cfg.Interval)
	if err != nil {
		return err
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	if *dryRun {
		return dryRunAll(ctx, srcs, os.Stdout)
	}
	if cfg.DatabaseURL == "" {
		return errors.New("не задана переменная окружения DATABASE_URL")
	}
	db, err := pgxpool.New(ctx, cfg.DatabaseURL)
	if err != nil {
		return err
	}
	defer db.Close()

	store := storage.News{DB: db}
	pipeline := ingest.NewPipeline(store)
	if err := pipeline.Warm(ctx, time.Now()); err != nil {
		return err
	}
	s := &scheduler.Scheduler{Sources: srcs, Store: store, Fetcher: sources.NewFetcher(), Sink: pipeline}
	if *once {
		_, err := s.RunOnce(ctx)
		return err
	}
	slog.Info("ingest started", "sources", len(srcs), "interval", cfg.Interval.String())
	return s.Run(ctx)
}

// dryRunAll — один параллельный обход без БД и без повторов: проверить новые ленты и доступность источников.
func dryRunAll(ctx context.Context, srcs []sources.Source, out io.Writer) error {
	fetcher := sources.NewFetcher()
	type row struct {
		src  sources.Source
		resp sources.Response
		st   ingest.Stats
		err  error
	}
	rows := make([]row, len(srcs))
	var wg sync.WaitGroup
	for i, src := range srcs {
		rows[i].src = src
		if !src.Enabled {
			continue
		}
		wg.Add(1)
		go func() {
			defer wg.Done()
			r := &rows[i]
			r.resp, r.err = fetcher.Fetch(ctx, src, sources.Validators{})
			if r.err == nil {
				// У каждого источника своё хранилище в памяти: показываем, что даёт сама лента.
				r.st, r.err = ingest.NewPipeline(&ingest.MemoryRepo{}).Save(ctx, src, r.resp.Feed, time.Now())
			}
		}()
	}
	wg.Wait()

	w := tabwriter.NewWriter(out, 0, 0, 2, ' ', 0)
	_, _ = fmt.Fprintln(w, "ИСТОЧНИК\tФОРМАТ\tЗАПИСЕЙ\tПРОШЛО\tОТБРОШЕНО\tДУБЛЕЙ\tОШИБКА")
	failed := 0
	for _, r := range rows {
		switch {
		case !r.src.Enabled:
			_, _ = fmt.Fprintf(w, "%s\t\t\t\t\t\tвыключен\n", r.src.ID)
		case r.err != nil:
			failed++
			_, _ = fmt.Fprintf(w, "%s\t\t\t\t\t\t%v\n", r.src.ID, r.err)
		default:
			_, _ = fmt.Fprintf(w, "%s\t%s\t%d\t%d\t%d\t%d\t\n", r.src.ID, r.resp.Feed.Format, r.st.Items, r.st.New, r.st.Rejected, r.st.Duplicates)
		}
	}
	if err := w.Flush(); err != nil {
		return err
	}
	if failed > 0 {
		return fmt.Errorf("не удалось обойти источников: %d", failed)
	}
	return nil
}
