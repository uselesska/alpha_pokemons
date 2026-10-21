// Package testdb — временная схема Postgres для интеграционных тестов (*_postgres_test.go).
// Тест пропускается без TEST_DATABASE_URL; схема удаляется после теста, public не меняется.
package testdb

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
)

// New создаёт схему, применяет в ней миграции migrations (имена файлов *.up.sql по порядку) и возвращает пул
// с search_path на неё. Расширение vector живёт в public (его ставит 0001_init), поэтому public — вторым
// в search_path: все таблицы, на которые ссылаются миграции, нужно применить здесь же, иначе ссылка уйдёт в public.
func New(t *testing.T, migrations ...string) *pgxpool.Pool {
	t.Helper()
	url := os.Getenv("TEST_DATABASE_URL")
	if url == "" {
		t.Skip("TEST_DATABASE_URL не задан")
	}
	ctx := context.Background()
	admin, err := pgxpool.New(ctx, url)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(admin.Close)
	ensureVector(t, admin)
	schema := fmt.Sprintf("test_%d", time.Now().UnixNano())
	if _, err := admin.Exec(ctx, "CREATE SCHEMA "+schema); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if _, err := admin.Exec(context.Background(), "DROP SCHEMA "+schema+" CASCADE"); err != nil {
			t.Error(err)
		}
	})
	cfg, err := pgxpool.ParseConfig(url)
	if err != nil {
		t.Fatal(err)
	}
	cfg.ConnConfig.RuntimeParams["search_path"] = schema + ", public"
	db, err := pgxpool.NewWithConfig(ctx, cfg)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(db.Close)
	for _, name := range migrations {
		sql, err := os.ReadFile(filepath.Join(migrationsDir(), name))
		if err != nil {
			t.Fatal(err)
		}
		if _, err := db.Exec(ctx, string(sql)); err != nil {
			t.Fatalf("%s: %v", name, err)
		}
	}
	return db
}

// ensureVector ставит pgvector в public, если его ещё нет (CI: чистая БД). Параллельные пакеты тестов
// могут ставить его одновременно — проигравший получает ошибку, но расширение уже есть.
func ensureVector(t *testing.T, admin *pgxpool.Pool) {
	t.Helper()
	ctx := context.Background()
	if _, err := admin.Exec(ctx, "CREATE EXTENSION IF NOT EXISTS vector SCHEMA public"); err == nil {
		return
	}
	var ok bool
	if err := admin.QueryRow(ctx, "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')").Scan(&ok); err != nil || !ok {
		t.Fatalf("pgvector недоступен: %v", err)
	}
}

func migrationsDir() string {
	_, file, _, _ := runtime.Caller(0)
	return filepath.Join(filepath.Dir(file), "..", "..", "migrations")
}
