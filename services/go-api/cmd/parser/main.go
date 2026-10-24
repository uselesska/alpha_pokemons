// parser collects full news into CSV or PostgreSQL without LLM calls.
package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"syscall"
	"text/tabwriter"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/news"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/newsparser"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/storage"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run() (runErr error) {
	fs := flag.NewFlagSet("parser", flag.ContinueOnError)
	backend := fs.String("storage", env("PARSER_STORAGE", "csv"), "storage backend: csv or postgres")
	reportOutput := fs.String("report-output", "", "PostgreSQL report path; default: ../../data/news/postgres.report.json")
	sourcesPath := fs.String("sources", env("INGEST_SOURCES_FILE", "config/sources.yaml"), "RSS/Atom source config")
	period := fs.String("period", "day", "rolling lookback: day, week, 7d, 48h")
	until := fs.String("until", "", "optional RFC3339 end instant; default: now")
	output := fs.String("output", "../../data/news/news.csv", "persistent full-text CSV")
	mlOutput := fs.String("ml-output", "", "ML v1 JSONL for this window; default: CSV path with .ml.jsonl extension")
	selected := fs.String("source", "", "comma-separated source IDs; default: all enabled sources")
	workers := fs.Int("workers", 4, "maximum concurrent sources (1..32)")
	retries := fs.Int("retries", 1, "extra attempts per request (0..5)")
	delay := fs.Duration("request-delay", 250*time.Millisecond, "minimum delay between requests to the same host")
	maxPages := fs.Int("max-pages", 0, "explicit page limit per feed; 0 means follow all rel=next pages")
	limit := fs.Int("limit-per-source", 0, "explicit limit of article attempts per source; 0 means unlimited")
	maxMB := fs.Int64("max-response-mb", 32, "HTTP body safety ceiling in MiB; 0 disables it; oversized responses are rejected, not cut")
	timeout := fs.Duration("article-timeout", 30*time.Second, "timeout per article attempt")
	includeUndated := fs.Bool("include-undated", false, "include unknown publication dates using observation time and date_guessed=true")
	if err := fs.Parse(os.Args[1:]); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return nil
		}
		return err
	}
	if *backend != "csv" && *backend != "postgres" {
		return errors.New("-storage must be csv or postgres")
	}
	if *backend == "csv" && *reportOutput != "" {
		return errors.New("-report-output is PostgreSQL-only; CSV report follows -output")
	}
	if fs.NArg() != 0 {
		return errors.New("unexpected positional arguments")
	}
	if *workers < 1 || *workers > 32 || *retries < 0 || *retries > 5 || *delay < 0 || *maxPages < 0 || *limit < 0 || *maxMB < 0 || *maxMB > 1<<20 || *timeout <= 0 {
		return errors.New("invalid worker, retry, delay, limit or timeout option")
	}
	lookback, err := newsparser.Period(*period)
	if err != nil {
		return err
	}
	now := time.Now().UTC()
	end, err := newsparser.ParseUntil(*until, now)
	if err != nil {
		return fmt.Errorf("-until: %w", err)
	}
	opts := newsparser.Options{Storage: *backend, Since: end.Add(-lookback), Until: end, RetentionSince: now.Add(-7 * 24 * time.Hour), Workers: *workers, Retries: *retries, RequestDelay: *delay,
		MaxPages: *maxPages, Limit: *limit, IncludeUndated: *includeUndated}
	srcs, err := sources.LoadConfig(*sourcesPath, 15*time.Minute)
	if err != nil {
		return err
	}
	allSources := srcs
	srcs, err = selectSources(srcs, *selected)
	if err != nil {
		return err
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	if *backend == "postgres" {
		explicitCSV := false
		fs.Visit(func(f *flag.Flag) {
			if f.Name == "output" {
				explicitCSV = true
			}
		})
		if explicitCSV || *mlOutput != "" {
			return errors.New("-output/-ml-output are CSV-only")
		}
		if *reportOutput == "" {
			*reportOutput = "../../data/news/postgres.report.json"
		}
		if !strings.HasSuffix(*reportOutput, ".report.json") {
			return errors.New("PostgreSQL -report-output must end with .report.json")
		}
		return runPostgres(ctx, allSources, srcs, opts, *reportOutput, *maxMB, *timeout)
	}
	if *mlOutput == "" {
		*mlOutput = strings.TrimSuffix(*output, filepath.Ext(*output)) + ".ml.jsonl"
	}
	for _, reserved := range []string{*output, *output + ".lock", *output + ".report.json"} {
		if samePath(reserved, *mlOutput) {
			return errors.New("ML output must differ from CSV, lock and report paths")
		}
	}
	// Do not overwrite the frozen ML evidence snapshot by accident.
	if strings.HasSuffix(filepath.ToSlash(filepath.Clean(*mlOutput)), "data/news-snapshot/news.jsonl") {
		return errors.New("use a new ML output, not the existing annotated news-snapshot/news.jsonl")
	}
	store, err := newsparser.Open(*output)
	if err != nil {
		return err
	}
	defer func() { runErr = errors.Join(runErr, store.Close()) }()
	runner := newsparser.Runner{Store: store, Feeds: sources.NewFetcher(), Articles: news.NewFullTextFetcher(*maxMB<<20, *timeout), Options: opts}
	report, parseErr := runner.Run(ctx, srcs)
	if !report.Saved {
		return parseErr
	}
	rows, skipped, exportErr := newsparser.ExportML(*mlOutput, store.Records(), opts)
	report.MLRows, report.MLSkipped = rows, skipped
	reportErr := newsparser.WriteReport(*output+".report.json", report)
	printErr := printReport(os.Stdout, report, *output, *mlOutput)
	return errors.Join(parseErr, exportErr, reportErr, printErr)
}

func runPostgres(ctx context.Context, all, selected []sources.Source, opts newsparser.Options, reportPath string, maxMB int64, timeout time.Duration) (runErr error) {
	url := os.Getenv("DATABASE_URL")
	if url == "" {
		return errors.New("DATABASE_URL is required for -storage postgres")
	}
	db, err := pgxpool.New(ctx, url)
	if err != nil {
		return errors.New("invalid DATABASE_URL")
	}
	defer db.Close()
	setupCtx, cancel := context.WithTimeout(ctx, 15*time.Second)
	defer cancel()
	if err := db.Ping(setupCtx); err != nil {
		return errors.New("cannot connect to PostgreSQL; check DATABASE_URL and readiness")
	}
	if _, err := (storage.News{DB: db}).SyncSources(setupCtx, all); err != nil {
		return fmt.Errorf("sync sources: %w", err)
	}
	store, err := storage.OpenParser(setupCtx, db, opts.RetentionSince)
	if err != nil {
		return err
	}
	defer func() { runErr = errors.Join(runErr, store.Close()) }()
	runner := newsparser.Runner{Store: store, Feeds: sources.NewFetcher(), Articles: news.NewFullTextFetcher(maxMB<<20, timeout), Options: opts}
	report, parseErr := runner.Run(ctx, selected)
	if !report.Saved {
		return parseErr
	}
	return errors.Join(parseErr, newsparser.WriteReport(reportPath, report), printReport(os.Stdout, report, reportPath, ""))
}

func samePath(a, b string) bool { aa, _ := filepath.Abs(a); bb, _ := filepath.Abs(b); return aa == bb }

func selectSources(all []sources.Source, selected string) ([]sources.Source, error) {
	requested := map[string]bool{}
	if selected != "" {
		for _, id := range strings.Split(selected, ",") {
			requested[strings.TrimSpace(id)] = true
		}
	}
	var out []sources.Source
	for _, src := range all {
		if selected != "" && !requested[src.ID] {
			continue
		}
		delete(requested, src.ID)
		if src.Enabled {
			out = append(out, src)
		}
	}
	if len(requested) > 0 {
		return nil, fmt.Errorf("unknown source IDs: %v", requested)
	}
	if len(out) == 0 {
		return nil, errors.New("no enabled sources selected")
	}
	return out, nil
}

func printReport(out io.Writer, report newsparser.Report, csvPath, mlPath string) error {
	if _, err := fmt.Fprintf(out, "Window: [%s, %s] UTC\n", report.Since.Format(time.RFC3339), report.Until.Format(time.RFC3339)); err != nil {
		return err
	}
	if _, err := fmt.Fprintf(out, "Retention: keep publications since %s UTC; expired rows removed: %d\n", report.RetentionSince.Format(time.RFC3339), report.ExpiredRemoved); err != nil {
		return err
	}
	w := tabwriter.NewWriter(out, 0, 0, 2, ' ', 0)
	if _, err := fmt.Fprintln(w, "SOURCE\tPAGES\tSEEN\tADDED\tUPDATED\tKNOWN\tARTICLE_ERRORS\tUNDATED\tHISTORY_BOUNDARY\tERROR"); err != nil {
		return err
	}
	for _, s := range report.Sources {
		if _, err := fmt.Fprintf(w, "%s\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%t\t%s\n", s.ID, s.Pages, s.Seen, s.Added, s.Updated, s.Known, s.ArticleErrors, s.Undated, s.HistoryBoundaryReached, s.Error); err != nil {
			return err
		}
	}
	if err := w.Flush(); err != nil {
		return err
	}
	for _, s := range report.Sources {
		if s.PageLimitReached || s.ItemLimitReached {
			if _, err := fmt.Fprintf(out, "WARNING %s: explicit page/article limit reached; this run is partial.\n", s.ID); err != nil {
				return err
			}
		} else if s.Error == "" && !s.HistoryBoundaryReached {
			if _, err := fmt.Fprintf(out, "WARNING %s: source did not expose the start of the requested window; historical completeness is unverified.\n", s.ID); err != nil {
				return err
			}
		}
	}
	if report.Storage == "postgres" {
		_, err := fmt.Fprintf(out, "PostgreSQL: %d active news rows; full-text ML inputs saved transactionally.\nDetails: %s\nHistorical PostgreSQL inputs are retained; no physical history cleanup was performed.\n", report.Rows, csvPath)
		return err
	}
	_, err := fmt.Fprintf(out, "CSV: %s (%d rows total)\nML: %s (%d rows in window, %d incompatible rows skipped)\nDetails: %s.report.json\nHistory coverage is limited to pages exposed by each source; see oldest_seen and boundary flags.\n", csvPath, report.CSVRows, mlPath, report.MLRows, report.MLSkipped, csvPath)
	return err
}

func env(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}
