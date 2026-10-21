// Package seed загружает CSV кейса (юрлица, связи с физлицами, платежи) в Postgres: валидация,
// очистка пустых и кривых значений, отчёт о том, что и почему не загружено.
package seed

import (
	"context"
	"errors"
	"fmt"
	"io"
	"time"

	"github.com/jackc/pgx/v5"
)

// loaderVersion — версия правил очистки. Поменяли правила — подняли версию: следующий запуск
// перезагрузит данные, даже если файлы не менялись.
const loaderVersion = 1

// advisoryLockKey — ключ pg_advisory_lock, чтобы два seed не грузили одновременно.
const advisoryLockKey int64 = 0x5EED0001

// Options — параметры загрузки.
type Options struct {
	Force bool // грузить, даже если эти же файлы уже загружены той же версией загрузчика
}

// Result — итог запуска.
type Result struct {
	RunID    int64
	Dataset  Dataset
	Skipped  bool
	Files    []*FileStats
	Duration time.Duration
}

// Print пишет человекочитаемый отчёт.
func (r Result) Print(w io.Writer) {
	switch {
	case r.Skipped:
		fmt.Fprintf(w, "seed: набор %s (%s) уже загружен в запуске #%d — пропускаю (-force, чтобы перезагрузить)\n",
			r.Dataset.Name, r.Dataset.Dir, r.RunID)
		return
	case r.RunID == 0:
		fmt.Fprintf(w, "seed: проверка набора %s (%s) без загрузки в БД, %s\n",
			r.Dataset.Name, r.Dataset.Dir, r.Duration.Round(time.Millisecond))
	default:
		fmt.Fprintf(w, "seed: набор %s (%s) загружен, запуск #%d, %s\n",
			r.Dataset.Name, r.Dataset.Dir, r.RunID, r.Duration.Round(time.Millisecond))
	}
	for _, f := range r.Files {
		f.Print(w)
	}
}

// Check разбирает файлы без БД (seed -dry-run). Отчёт тот же, кроме слияния повторов в платежах — оно делается в БД.
func Check(ds Dataset) (Result, error) {
	start := time.Now()
	res := Result{Dataset: ds}
	companies := newStats(CompaniesFile)
	links := newStats(LinksFile)
	payments := newStats(PaymentsFile)
	res.Files = []*FileStats{companies, links, payments}

	if _, err := parseCompanies(ds.path(CompaniesFile), companies); err != nil {
		return res, err
	}
	if _, err := parseLinks(ds.path(LinksFile), links); err != nil {
		return res, err
	}
	pr, err := openPayments(ds.path(PaymentsFile), payments)
	if err != nil {
		return res, err
	}
	defer pr.Close()
	for {
		row, err := pr.Next()
		if err != nil {
			return res, err
		}
		if row == nil {
			break
		}
	}
	payments.RowsLoaded = pr.n
	res.Duration = time.Since(start)
	return res, nil
}

// Load загружает набор в БД. Повторный запуск с теми же файлами ничего не делает (идемпотентность по sha256
// из data_load_runs). Загрузка идёт в одной транзакции: при любой ошибке в БД остаются прежние данные.
func Load(ctx context.Context, conn *pgx.Conn, ds Dataset, opt Options) (Result, error) {
	start := time.Now()
	res := Result{Dataset: ds}

	sums, err := ds.checksums()
	if err != nil {
		return res, err
	}
	if _, err := conn.Exec(ctx, "SELECT pg_advisory_lock($1)", advisoryLockKey); err != nil {
		return res, fmt.Errorf("блокировка загрузки: %w", err)
	}
	// Блокировка сессионная: если unlock не прошёл, её снимет закрытие соединения.
	defer func() { _, _ = conn.Exec(context.WithoutCancel(ctx), "SELECT pg_advisory_unlock($1)", advisoryLockKey) }()

	if !opt.Force {
		var lastID int64
		var same bool
		err := conn.QueryRow(ctx, `
			SELECT id, dataset = $1 AND loader_version = $2 AND files = $3
			FROM data_load_runs WHERE status = 'success' ORDER BY id DESC LIMIT 1`,
			ds.Name, loaderVersion, sums).Scan(&lastID, &same)
		switch {
		case err == nil && same:
			res.RunID, res.Skipped = lastID, true
			return res, nil
		case err != nil && !errors.Is(err, pgx.ErrNoRows):
			return res, fmt.Errorf("журнал загрузок (миграции применены?): %w", err)
		}
	}

	if err := conn.QueryRow(ctx, `
		INSERT INTO data_load_runs (dataset, status, loader_version, files)
		VALUES ($1, 'running', $2, $3) RETURNING id`,
		ds.Name, loaderVersion, sums).Scan(&res.RunID); err != nil {
		return res, err
	}

	files, err := load(ctx, conn, ds, res.RunID, sums)
	res.Files = files
	res.Duration = time.Since(start)
	if err != nil {
		_, _ = conn.Exec(context.WithoutCancel(ctx), `
			UPDATE data_load_runs SET status = 'failed', error = $2, finished_at = now() WHERE id = $1`,
			res.RunID, err.Error())
		return res, err
	}
	if _, err := conn.Exec(ctx, `
		UPDATE data_load_runs SET status = 'success', stats = $2, finished_at = now() WHERE id = $1`,
		res.RunID, files); err != nil {
		return res, err
	}
	// Статистика планировщика после массовой загрузки, иначе первые запросы профилей идут вслепую.
	if _, err := conn.Exec(ctx, "ANALYZE companies, company_person_links, payments"); err != nil {
		return res, err
	}
	return res, nil
}

func load(ctx context.Context, conn *pgx.Conn, ds Dataset, runID int64, sums map[string]string) ([]*FileStats, error) {
	companies := newStats(CompaniesFile)
	links := newStats(LinksFile)
	payments := newStats(PaymentsFile)
	files := []*FileStats{companies, links, payments}
	for _, f := range files {
		f.SHA256 = sums[f.File]
	}

	tx, err := conn.Begin(ctx)
	if err != nil {
		return files, err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))

	if _, err := tx.Exec(ctx, "TRUNCATE companies, company_person_links, payments"); err != nil {
		return files, err
	}

	rows, err := parseCompanies(ds.path(CompaniesFile), companies)
	if err != nil {
		return files, err
	}
	if _, err := tx.CopyFrom(ctx, pgx.Identifier{"companies"}, companyColumns, pgx.CopyFromRows(rows)); err != nil {
		return files, fmt.Errorf("%s: %w", CompaniesFile, err)
	}

	rows, err = parseLinks(ds.path(LinksFile), links)
	if err != nil {
		return files, err
	}
	if _, err := tx.CopyFrom(ctx, pgx.Identifier{"company_person_links"}, linkColumns, pgx.CopyFromRows(rows)); err != nil {
		return files, fmt.Errorf("%s: %w", LinksFile, err)
	}

	if err := loadPayments(ctx, tx, ds.path(PaymentsFile), payments); err != nil {
		return files, fmt.Errorf("%s: %w", PaymentsFile, err)
	}

	var rejects [][]any
	for _, f := range files {
		for _, r := range f.Samples() {
			rejects = append(rejects, []any{runID, f.File, r.Line, r.Reason, r.Raw})
		}
	}
	if _, err := tx.CopyFrom(ctx, pgx.Identifier{"data_load_rejects"},
		[]string{"run_id", "file", "line", "reason", "raw"}, pgx.CopyFromRows(rejects)); err != nil {
		return files, err
	}
	return files, tx.Commit(ctx)
}

// loadPayments льёт платежи во временную таблицу и оттуда — в payments с суммированием повторов пар.
func loadPayments(ctx context.Context, tx pgx.Tx, path string, st *FileStats) error {
	pr, err := openPayments(path, st)
	if err != nil {
		return err
	}
	defer pr.Close()

	if _, err := tx.Exec(ctx, `
		CREATE TEMP TABLE payments_stage (payer text, beneficiary text, pay_amt numeric(20, 2), pay_cnt bigint)
		ON COMMIT DROP`); err != nil {
		return err
	}
	staged, err := tx.CopyFrom(ctx, pgx.Identifier{"payments_stage"}, paymentColumns, pgx.CopyFromFunc(pr.Next))
	if err != nil {
		return err
	}
	tag, err := tx.Exec(ctx, `
		INSERT INTO payments (payer, beneficiary, pay_amt, pay_cnt, source_rows)
		SELECT payer, beneficiary, sum(pay_amt), sum(pay_cnt), count(*)
		FROM payments_stage GROUP BY payer, beneficiary`)
	if err != nil {
		return err
	}
	st.RowsLoaded = int(tag.RowsAffected())
	st.exclude("duplicate_pair_merged", int(staged)-st.RowsLoaded)
	return nil
}
