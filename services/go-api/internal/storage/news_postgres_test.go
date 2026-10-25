package storage

import (
	"context"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/scheduler"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/testdb"
)

func savedFeed(t *testing.T, name string) sources.Feed {
	t.Helper()
	f, err := os.Open(filepath.Join("..", "ingest", "sources", "testdata", name))
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	feed, err := sources.Parse(f)
	if err != nil {
		t.Fatal(err)
	}
	return feed
}

// Конвейер ингеста на Postgres: перепечатка из второго издания попадает в кластер первого и после перезапуска,
// на обогащение ставится только первая новость кластера, повторный обход ничего не дублирует.
func TestNewsPostgres(t *testing.T) {
	db := testdb.New(t, "0005_news.up.sql")
	ctx := context.Background()
	store := News{DB: db}
	a := sources.Source{ID: "news_a", Name: "А", Publisher: "Издание А", Kind: sources.KindMedia, URL: "https://news-a.example/rss", Lang: "ru", Enabled: true}
	b := sources.Source{ID: "news_b", Name: "Б", Publisher: "Издание Б", Kind: sources.KindMedia, URL: "https://news-b.example/rss", Enabled: true}
	cbr := sources.Source{ID: "cbr_press", Name: "ЦБ", Publisher: "Банк России", Kind: sources.KindRegulator, URL: "https://www.cbr.ru/rss/RssPress", Enabled: true}
	if _, err := store.SyncSources(ctx, []sources.Source{a, b, cbr}); err != nil {
		t.Fatal(err)
	}

	conn, err := db.Acquire(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Release()
	if _, err := conn.Exec(ctx, "LISTEN "+EnrichmentChannel); err != nil {
		t.Fatal(err)
	}

	at := time.Date(2026, 9, 11, 14, 0, 0, 0, time.UTC)
	if st, err := ingest.NewPipeline(store).Save(ctx, a, savedFeed(t, "rss2_fulltext.xml"), at); err != nil || st.New != 3 {
		t.Fatalf("издание А: %+v %v", st, err)
	}
	restarted := ingest.NewPipeline(store)
	if err := restarted.Warm(ctx, at); err != nil {
		t.Fatal(err)
	}
	if st, err := restarted.Save(ctx, b, savedFeed(t, "rss2_cp1251.xml"), at.Add(time.Hour)); err != nil || st.New != 4 || st.Duplicates != 1 {
		t.Fatalf("издание Б: %+v %v", st, err)
	}
	if st, err := restarted.Save(ctx, cbr, savedFeed(t, "cbr_press.xml"), at.Add(time.Hour)); err != nil || st.New != 2 {
		t.Fatalf("ЦБ: %+v %v", st, err)
	}
	if st, err := restarted.Save(ctx, a, savedFeed(t, "rss2_fulltext.xml"), at.Add(2*time.Hour)); err != nil || st.Known != 3 || st.New != 0 {
		t.Fatalf("повтор: %+v %v", st, err)
	}

	var newsCount, clusters, jobs, regulatorJobs int
	if err := db.QueryRow(ctx, `SELECT (SELECT count(*) FROM news), (SELECT count(*) FROM event_clusters),
		(SELECT count(*) FROM enrichment_jobs WHERE status = 'queued'),
		(SELECT count(*) FROM enrichment_jobs WHERE priority = 10)`).Scan(&newsCount, &clusters, &jobs, &regulatorJobs); err != nil {
		t.Fatal(err)
	}
	if newsCount != 9 || clusters != 8 || jobs != 8 || regulatorJobs != 2 {
		t.Fatalf("news=%d clusters=%d jobs=%d regulator=%d", newsCount, clusters, jobs, regulatorJobs)
	}
	var newsCountInCluster, sourcesInCluster, distance int
	var duplicateQueued bool
	if err := db.QueryRow(ctx, `SELECT c.news_count, c.sources_count, n.dedup_distance,
			EXISTS (SELECT 1 FROM enrichment_jobs j WHERE j.news_id = n.id)
		FROM news n JOIN event_clusters c ON c.id = n.cluster_id
		WHERE n.title = 'ЦБ сохранил ключевую ставку на уровне 14%'`).Scan(&newsCountInCluster, &sourcesInCluster, &distance, &duplicateQueued); err != nil {
		t.Fatal(err)
	}
	if newsCountInCluster != 2 || sourcesInCluster != 2 || distance == 0 || duplicateQueued {
		t.Fatalf("кластер перепечатки: news=%d sources=%d distance=%d queued=%v", newsCountInCluster, sourcesInCluster, distance, duplicateQueued)
	}
	// Каждая задача обогащения — уведомление воркеру py-ai с id новости.
	waitCtx, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	n, err := conn.Conn().WaitForNotification(waitCtx)
	if err != nil {
		t.Fatal(err)
	}
	var queued bool
	if err := db.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM enrichment_jobs WHERE news_id = $1)`, n.Payload).Scan(&queued); err != nil || !queued {
		t.Fatalf("NOTIFY %q без задачи: %v", n.Payload, err)
	}

	// Состояние обхода: успех, затем сбой; смена адреса сбрасывает ETag, исчезнувший источник выключается.
	ok := at.Add(3 * time.Hour)
	next := ok.Add(15 * time.Minute)
	if err := store.SaveState(ctx, scheduler.State{SourceID: "news_a", LastAttemptAt: &ok, LastSuccessAt: &ok, NextRunAt: &next,
		LastHTTPStatus: 200, Validators: sources.Validators{ETag: `"v1"`}}, ingest.Stats{Items: 3, New: 3}); err != nil {
		t.Fatal(err)
	}
	failed := ok.Add(15 * time.Minute)
	retryAt := failed.Add(30 * time.Minute)
	if err := store.SaveState(ctx, scheduler.State{SourceID: "news_a", LastAttemptAt: &failed, LastSuccessAt: &ok, NextRunAt: &retryAt,
		ConsecutiveFailures: 2, LastError: "http 503", LastHTTPStatus: 503, Validators: sources.Validators{ETag: `"v1"`}}, ingest.Stats{}); err != nil {
		t.Fatal(err)
	}
	states, err := store.SyncSources(ctx, []sources.Source{a, b})
	if err != nil {
		t.Fatal(err)
	}
	sa := states["news_a"]
	if sa.LastSuccessAt == nil || !sa.LastSuccessAt.Equal(ok) || !sa.NextRunAt.Equal(retryAt) || sa.ConsecutiveFailures != 2 ||
		sa.LastError != "http 503" || sa.Validators.ETag != `"v1"` || sa.LastHTTPStatus != 503 {
		t.Fatalf("state: %+v", sa)
	}
	var lastItems, totalNew int
	if err := db.QueryRow(ctx, `SELECT last_items, total_new FROM ingest_sources WHERE id = 'news_a'`).Scan(&lastItems, &totalNew); err != nil || lastItems != 3 || totalNew != 3 {
		t.Fatalf("счётчики: items=%d total=%d %v", lastItems, totalNew, err)
	}
	var cbrEnabled bool
	if err := db.QueryRow(ctx, `SELECT enabled FROM ingest_sources WHERE id = 'cbr_press'`).Scan(&cbrEnabled); err != nil || cbrEnabled {
		t.Fatalf("исчезнувший из конфига источник не выключен: %v", err)
	}
	moved := a
	moved.URL = "https://news-a.example/rss/v2"
	if states, err = store.SyncSources(ctx, []sources.Source{moved}); err != nil || states["news_a"].Validators.ETag != "" || states["news_a"].NextRunAt != nil {
		t.Fatalf("новый адрес ленты: %+v %v", states["news_a"], err)
	}
	if err := store.SaveState(ctx, scheduler.State{SourceID: "unknown"}, ingest.Stats{}); err == nil {
		t.Fatal("состояние незарегистрированного источника сохранено")
	}
}

// Каждая миграция откатывается и накатывается заново (0001 не трогаем: DROP EXTENSION vector задел бы public).
func TestMigrationsRoundTrip(t *testing.T) {
	names := migrationNames(t)
	var ups []string
	for _, n := range names {
		ups = append(ups, n+".up.sql")
	}
	db := testdb.New(t, ups...)
	ctx := context.Background()
	for i := len(names) - 1; i >= 0; i-- {
		apply(t, db, names[i]+".down.sql")
	}
	var left int
	if err := db.QueryRow(ctx, `SELECT count(*) FROM pg_tables WHERE schemaname = current_schema()`).Scan(&left); err != nil || left != 0 {
		t.Fatalf("после отката осталось таблиц: %d %v", left, err)
	}
	for _, n := range ups {
		apply(t, db, n)
	}
}

func apply(t *testing.T, db *pgxpool.Pool, name string) {
	t.Helper()
	sql, err := os.ReadFile(filepath.Join("..", "..", "migrations", name))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(context.Background(), string(sql)); err != nil {
		t.Fatalf("%s: %v", name, err)
	}
}

// Read the actual manifest so a newly added migration cannot be missed by the
// round-trip test, and duplicate version numbers fail before deployment.
func migrationNames(t *testing.T) []string {
	t.Helper()
	entries, err := os.ReadDir(filepath.Join("..", "..", "migrations"))
	if err != nil {
		t.Fatal(err)
	}
	versions := map[string]string{}
	pairs := map[string]int{}
	for _, entry := range entries {
		file := entry.Name()
		if entry.IsDir() || !strings.HasSuffix(file, ".sql") {
			continue
		}
		stem, up := strings.CutSuffix(file, ".up.sql")
		bit := 1
		if !up {
			var down bool
			stem, down = strings.CutSuffix(file, ".down.sql")
			bit = 2
			if !down {
				t.Fatalf("invalid migration filename: %s", file)
			}
		}
		version, _, ok := strings.Cut(stem, "_")
		if n, err := strconv.Atoi(version); !ok || len(version) != 4 || err != nil || n < 1 {
			t.Fatalf("invalid migration version: %s", file)
		}
		if previous, ok := versions[version]; ok && previous != stem {
			t.Fatalf("duplicate migration version %s: %s and %s", version, previous, stem)
		}
		versions[version] = stem
		pairs[stem] |= bit
	}
	var names []string
	for stem, pair := range pairs {
		if pair != 3 {
			t.Fatalf("missing up/down migration pair: %s", stem)
		}
		if !strings.HasPrefix(stem, "0001_") {
			names = append(names, stem)
		}
	}
	slices.Sort(names)
	return names
}
