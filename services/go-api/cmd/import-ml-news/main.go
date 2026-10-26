// import-ml-news saves the parser CSV as immutable full-text PostgreSQL inputs.
package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"os"
	"os/signal"
	"syscall"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mlinput"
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
	fs := flag.NewFlagSet("import-ml-news", flag.ContinueOnError)
	path := fs.String("input", "../../data/news/news.csv", "parser CSV; never modified by this command")
	ifEmpty := fs.Bool("if-empty", false, "import only when news_input_versions has no rows (offline snapshot fallback)")
	optional := fs.Bool("optional", false, "a missing input CSV is not an error")
	if err := fs.Parse(os.Args[1:]); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return nil
		}
		return err
	}
	if fs.NArg() != 0 {
		return errors.New("unexpected positional arguments")
	}
	url := os.Getenv("DATABASE_URL")
	if url == "" {
		return errors.New("DATABASE_URL is required")
	}
	if _, err := os.Stat(*path); err != nil {
		if *optional && errors.Is(err, os.ErrNotExist) {
			fmt.Println("No input CSV; nothing imported.")
			return nil
		}
		return fmt.Errorf("input CSV: %w", err)
	}
	csv, err := newsparser.Open(*path)
	if err != nil {
		return err
	}
	defer func() { runErr = errors.Join(runErr, csv.Close()) }()
	records := csv.Records()
	// Validate every row before writing. A malformed row cannot leave a partial batch.
	inputs := make([]mlinput.News, len(records))
	for i, r := range records {
		inputs[i] = mlinput.News{SchemaVersion: "news-fulltext/1", ID: r.ID, SourceID: r.SourceID, URL: r.URL, Title: r.Title, Body: r.Body,
			PublishedAt: r.PublishedAt, DateGuessed: r.DateGuessed, Lang: r.Lang, Author: r.Author, Categories: r.Categories, TextOrigin: r.TextOrigin, FetchError: r.FetchError}
		if _, err := inputs[i].JSON(); err != nil {
			return fmt.Errorf("CSV row %d: %w", i+2, err)
		}
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	db, err := pgxpool.New(ctx, url)
	if err != nil {
		return errors.New("invalid DATABASE_URL")
	}
	defer db.Close()
	if err := db.Ping(ctx); err != nil {
		return errors.New("cannot connect to PostgreSQL; check DATABASE_URL and container readiness")
	}
	store := storage.Recommendations{DB: db}
	if *ifEmpty {
		exists, err := store.HasNewsInputs(ctx)
		if err != nil {
			return fmt.Errorf("check full-text inputs: %w", err)
		}
		if exists {
			fmt.Println("Full-text inputs already stored; snapshot not imported.")
			return nil
		}
	}
	added, err := store.ImportNewsInputs(ctx, inputs)
	if err != nil {
		return fmt.Errorf("store full-text inputs: %w", err)
	}
	fmt.Printf("CSV rows: %d; new input versions: %d; unchanged: %d\n", len(inputs), added, len(inputs)-added)
	fmt.Println("Stored in news_input_versions. No ML calls or recommendation jobs were started; source CSV was not changed.")
	return nil
}
