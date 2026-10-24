package storage

import (
	"context"
	"errors"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/dedup"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/scheduler"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/snapshot"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
)

// News — новости, кластеры событий, очередь обогащения и состояние обхода источников (0005_news).
type News struct{ DB *pgxpool.Pool }

var (
	_ ingest.Repository = News{}
	_ scheduler.Store   = News{}
)

// EnrichmentChannel — канал NOTIFY: id новой новости, которую ждёт воркер обогащения py-ai.
const EnrichmentChannel = "news_enrichment"

func (r News) KnownURLs(ctx context.Context, urls []string) (map[string]bool, error) {
	rows, err := r.DB.Query(ctx, `SELECT url FROM news WHERE url = ANY($1)`, urls)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	known := map[string]bool{}
	for rows.Next() {
		var u string
		if err := rows.Scan(&u); err != nil {
			return nil, err
		}
		known[u] = true
	}
	return known, rows.Err()
}

func (r News) Recent(ctx context.Context, since time.Time) ([]ingest.Stored, error) {
	rows, err := r.DB.Query(ctx, `SELECT url, simhash, published_at, cluster_id FROM news WHERE published_at >= $1`, since)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []ingest.Stored
	for rows.Next() {
		var s ingest.Stored
		var simhash int64
		var cluster int64
		if err := rows.Scan(&s.URL, &simhash, &s.PublishedAt, &cluster); err != nil {
			return nil, err
		}
		s.Simhash, s.Cluster = dedup.Fingerprint(uint64(simhash)), int(cluster)
		out = append(out, s)
	}
	return out, rows.Err()
}

// Insert сохраняет новость одной транзакцией: новый кластер или пересчёт старого, новость, задача обогащения
// и NOTIFY (уходит при COMMIT). Ссылка уже сохранена — откат, inserted=false.
func (r News) Insert(ctx context.Context, rec ingest.Record) (int, bool, error) {
	tx, err := r.DB.Begin(ctx)
	if err != nil {
		return 0, false, err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))

	cluster, inserted, err := insertNewsTx(ctx, tx, rec)
	if err != nil || !inserted {
		return cluster, inserted, err
	}
	if err := tx.Commit(ctx); err != nil {
		return 0, false, err
	}
	return cluster, true, nil
}

// insertNewsTx lets the full-text parser commit publication and ML snapshot together.
func insertNewsTx(ctx context.Context, tx pgx.Tx, rec ingest.Record) (int, bool, error) {

	n := rec.News
	cluster := int64(rec.Cluster)
	duplicate := cluster != 0
	if !duplicate {
		if err := tx.QueryRow(ctx, `INSERT INTO event_clusters (title, first_published_at, last_published_at)
			VALUES ($1, $2, $2) RETURNING id`, n.Title, n.PublishedAt).Scan(&cluster); err != nil {
			return 0, false, err
		}
	}
	var distance *int
	if duplicate {
		distance = &rec.Distance
	}
	tag, err := tx.Exec(ctx, `INSERT INTO news (id, source_id, guid, url, title, body, lang, author, categories,
			published_at, date_guessed, simhash, cluster_id, is_duplicate, dedup_distance)
		VALUES ($1, $2, nullif($3, ''), $4, $5, $6, nullif($7, ''), nullif($8, ''), $9, $10, $11, $12, $13, $14, $15)
		ON CONFLICT DO NOTHING`,
		rec.ID, n.SourceID, n.GUID, n.URL, n.Title, n.Text, n.Lang, n.Author, nonNil(n.Categories),
		n.PublishedAt, n.DateGuessed, int64(uint64(rec.Simhash)), cluster, duplicate, distance)
	if err != nil {
		return 0, false, err
	}
	if tag.RowsAffected() == 0 {
		return 0, false, nil
	}
	if duplicate {
		_, err = tx.Exec(ctx, `UPDATE event_clusters SET news_count = news_count + 1,
				sources_count = (SELECT count(DISTINCT source_id) FROM news WHERE cluster_id = $1),
				first_published_at = least(first_published_at, $2), last_published_at = greatest(last_published_at, $2),
				updated_at = now()
			WHERE id = $1`, cluster, n.PublishedAt)
	} else {
		_, err = tx.Exec(ctx, `INSERT INTO enrichment_jobs (news_id, priority) VALUES ($1, $2)`, rec.ID, rec.Priority)
		if err == nil {
			_, err = tx.Exec(ctx, `SELECT pg_notify($1, $2)`, EnrichmentChannel, rec.ID)
		}
	}
	if err != nil {
		return 0, false, err
	}
	return int(cluster), true, nil
}

// SyncSources записывает источники из конфига; новый адрес ленты сбрасывает ETag, исчезнувшие из конфига
// источники выключаются (их новости остаются).
func (r News) SyncSources(ctx context.Context, all []sources.Source) (map[string]scheduler.State, error) {
	tx, err := r.DB.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))
	ids := make([]string, 0, len(all))
	for _, s := range all {
		ids = append(ids, s.ID)
		_, err := tx.Exec(ctx, `INSERT INTO ingest_sources (id, name, publisher, kind, url, lang, enabled)
			VALUES ($1, $2, $3, $4, $5, nullif($6, ''), $7)
			ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, publisher = EXCLUDED.publisher, kind = EXCLUDED.kind,
				lang = EXCLUDED.lang, enabled = EXCLUDED.enabled, url = EXCLUDED.url,
				etag = CASE WHEN ingest_sources.url = EXCLUDED.url THEN ingest_sources.etag END,
				last_modified = CASE WHEN ingest_sources.url = EXCLUDED.url THEN ingest_sources.last_modified END,
				next_run_at = CASE WHEN ingest_sources.url = EXCLUDED.url THEN ingest_sources.next_run_at END,
				updated_at = now()`,
			s.ID, s.Name, s.Publisher, s.Kind, s.URL, s.Lang, s.Enabled)
		if err != nil {
			return nil, err
		}
	}
	if _, err := tx.Exec(ctx, `UPDATE ingest_sources SET enabled = false, updated_at = now()
		WHERE enabled AND NOT (id = ANY($1))`, ids); err != nil {
		return nil, err
	}
	rows, err := tx.Query(ctx, `SELECT id, last_attempt_at, last_success_at, next_run_at, consecutive_failures,
		coalesce(last_error, ''), coalesce(last_http_status, 0), coalesce(etag, ''), coalesce(last_modified, '')
		FROM ingest_sources WHERE id = ANY($1)`, ids)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	states := map[string]scheduler.State{}
	for rows.Next() {
		var s scheduler.State
		if err := rows.Scan(&s.SourceID, &s.LastAttemptAt, &s.LastSuccessAt, &s.NextRunAt, &s.ConsecutiveFailures,
			&s.LastError, &s.LastHTTPStatus, &s.Validators.ETag, &s.Validators.LastModified); err != nil {
			return nil, err
		}
		states[s.SourceID] = s
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	return states, tx.Commit(ctx)
}

func (r News) SaveState(ctx context.Context, s scheduler.State, stats ingest.Stats) error {
	// Счётчики ленты обновляем только после обхода с телом: 304 и ошибка их не обнуляют.
	withBody := s.LastError == "" && stats.Items > 0
	tag, err := r.DB.Exec(ctx, `UPDATE ingest_sources SET last_attempt_at = $2, last_success_at = $3, next_run_at = $4,
			consecutive_failures = $5, last_error = nullif($6, ''), last_http_status = nullif($7, 0),
			etag = nullif($8, ''), last_modified = nullif($9, ''),
			last_items = CASE WHEN $10 THEN $11 ELSE last_items END,
			last_new = CASE WHEN $10 THEN $12 ELSE last_new END,
			total_new = total_new + $12, updated_at = now()
		WHERE id = $1`,
		s.SourceID, s.LastAttemptAt, s.LastSuccessAt, s.NextRunAt, s.ConsecutiveFailures, s.LastError, s.LastHTTPStatus,
		s.Validators.ETag, s.Validators.LastModified, withBody, stats.Items, stats.New)
	if err != nil {
		return err
	}
	if tag.RowsAffected() == 0 {
		return errors.New("источник " + s.SourceID + " не зарегистрирован")
	}
	return nil
}

func nonNil(s []string) []string {
	if s == nil {
		return []string{}
	}
	return s
}

// CountNews — сколько новостей в БД: пустая БД при старте ингеста — повод загрузить резервный снапшот.
func (r News) CountNews(ctx context.Context) (int, error) {
	var n int
	err := r.DB.QueryRow(ctx, `SELECT count(*) FROM news`).Scan(&n)
	return n, err
}

// EnsureSources регистрирует источники снапшота, которых нет в ingest_sources, выключенными: их новости можно
// хранить, а ленту не обходим. Существующие источники не меняются — ими управляет config/sources.yaml.
func (r News) EnsureSources(ctx context.Context, all []sources.Source) error {
	for _, s := range all {
		if _, err := r.DB.Exec(ctx, `INSERT INTO ingest_sources (id, name, publisher, kind, url, lang, enabled)
			VALUES ($1, $2, $3, $4, $5, nullif($6, ''), false) ON CONFLICT (id) DO NOTHING`,
			s.ID, s.Name, s.Publisher, s.Kind, s.URL, s.Lang); err != nil {
			return err
		}
	}
	return nil
}

// Snapshot — новости, опубликованные не раньше since, для резервного снапшота: вместо текста — анонс.
// Порядок — по дате публикации, затем по id: повторная выгрузка даёт читаемый дифф.
func (r News) Snapshot(ctx context.Context, since time.Time) ([]snapshot.Source, []snapshot.News, error) {
	tx, err := r.DB.BeginTx(ctx, pgx.TxOptions{IsoLevel: pgx.RepeatableRead, AccessMode: pgx.ReadOnly})
	if err != nil {
		return nil, nil, err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))
	rows, err := tx.Query(ctx, `SELECT id, source_id, url, title, body, published_at, date_guessed, coalesce(lang, ''), categories
		FROM news WHERE published_at >= $1 ORDER BY published_at, id`, since)
	if err != nil {
		return nil, nil, err
	}
	defer rows.Close()
	news := []snapshot.News{}
	used := map[string]bool{}
	for rows.Next() {
		var n snapshot.News
		var body string
		if err := rows.Scan(&n.ID, &n.SourceID, &n.URL, &n.Title, &body, &n.PublishedAt, &n.DateGuessed, &n.Lang, &n.Categories); err != nil {
			return nil, nil, err
		}
		n.PublishedAt, n.Lead = n.PublishedAt.UTC(), snapshot.Lead(body)
		used[n.SourceID] = true
		news = append(news, n)
	}
	if err := rows.Err(); err != nil {
		return nil, nil, err
	}
	srcRows, err := tx.Query(ctx, `SELECT id, name, publisher, kind, url, coalesce(lang, '') FROM ingest_sources ORDER BY id`)
	if err != nil {
		return nil, nil, err
	}
	defer srcRows.Close()
	srcs := []snapshot.Source{}
	for srcRows.Next() {
		var s snapshot.Source
		if err := srcRows.Scan(&s.ID, &s.Name, &s.Publisher, &s.Kind, &s.URL, &s.Lang); err != nil {
			return nil, nil, err
		}
		if used[s.ID] {
			srcs = append(srcs, s)
		}
	}
	if err := srcRows.Err(); err != nil {
		return nil, nil, err
	}
	return srcs, news, tx.Commit(ctx)
}
