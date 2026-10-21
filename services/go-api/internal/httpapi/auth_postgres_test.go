package httpapi

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mockdata"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/seed"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/storage"
)

// Работает в отдельной временной схеме: TEST_DATABASE_URL не должен указывать на production.
func TestAuthPostgres(t *testing.T) {
	url := os.Getenv("TEST_DATABASE_URL")
	if url == "" {
		t.Skip("TEST_DATABASE_URL не задан")
	}
	ctx := context.Background()
	admin, err := pgxpool.New(ctx, url)
	if err != nil {
		t.Fatal(err)
	}
	defer admin.Close()
	schema := fmt.Sprintf("auth_test_%d", time.Now().UnixNano())
	if _, err := admin.Exec(ctx, "CREATE SCHEMA "+schema); err != nil {
		t.Fatal(err)
	}
	defer func() {
		if _, err := admin.Exec(ctx, "DROP SCHEMA "+schema+" CASCADE"); err != nil {
			t.Error(err)
		}
	}()
	cfg, err := pgxpool.ParseConfig(url)
	if err != nil {
		t.Fatal(err)
	}
	cfg.ConnConfig.RuntimeParams["search_path"] = schema
	db, err := pgxpool.NewWithConfig(ctx, cfg)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	for _, name := range []string{"0002_company_data.up.sql", "0003_auth.up.sql"} {
		migration, err := os.ReadFile(filepath.Join("..", "..", "migrations", name))
		if err != nil {
			t.Fatal(err)
		}
		if _, err := db.Exec(ctx, string(migration)); err != nil {
			t.Fatal(err)
		}
	}
	conn, err := db.Acquire(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if err := seed.DemoUsers(ctx, conn.Conn(), "test-password-123"); err != nil {
		t.Fatal(err)
	}
	// Повторная загрузка не меняет пароли уже существующих аккаунтов.
	if err := seed.DemoUsers(ctx, conn.Conn(), "another-password-456"); err != nil {
		t.Fatal(err)
	}
	conn.Release()
	var count int
	if err := db.QueryRow(ctx, "SELECT count(*) FROM users").Scan(&count); err != nil || count != 6 {
		t.Fatalf("users=%d err=%v", count, err)
	}
	// Новая таблица пользователей не должна ломать существующий CSV-loader.
	if _, err := db.Exec(ctx, "TRUNCATE companies, company_person_links, payments"); err != nil {
		t.Fatal(err)
	}
	mocks, err := mockdata.Load(filepath.Join(contractsDir, "fixtures"))
	if err != nil {
		t.Fatal(err)
	}
	svc := auth.NewService(storage.Auth{DB: db}, time.Hour)
	h := NewRouter(Deps{DB: db, Auth: svc, Sessions: svc, Insights: mocks, Companies: mocks, Mock: true})
	a := &api{t: t, handler: h, schemas: compileSchemas(t)}
	call := func(method, path, body, token string) response {
		req := httptest.NewRequest(method, path, strings.NewReader(body))
		if token != "" {
			req.Header.Set("Authorization", "Bearer "+token)
		}
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, req)
		return response{code: rec.Code, header: rec.Header(), body: rec.Body.Bytes()}
	}
	login := func(user string) auth.Session {
		r := call("POST", "/auth/login", `{"login":"`+user+`","password":"test-password-123"}`, "")
		a.expect(r, 200, "Session")
		if r.header.Get("Cache-Control") != "no-store" {
			t.Fatal("session response is cacheable")
		}
		var s auth.Session
		if err := json.Unmarshal(r.body, &s); err != nil {
			t.Fatal(err)
		}
		return s
	}
	a.expect(call("GET", "/me", "", ""), 401, "Problem")
	a.expect(call("GET", "/feed", "", "demo:U_9000001:cfo"), 401, "Problem")
	for _, body := range []string{`{"login":"demo_cfo_1","password":"wrong"}`, `{"login":"missing","password":"wrong"}`} {
		r := call("POST", "/auth/login", body, "")
		a.expect(r, 401, "Problem")
		if !strings.Contains(string(r.body), `"code":"invalid_credentials"`) {
			t.Fatalf("wrong credentials response: %s", r.body)
		}
	}
	first := login("demo_cfo_1")
	second := login("demo_cfo_1")
	r := call("GET", "/me", "", first.AccessToken)
	a.expect(r, 200, "Viewer")
	if !strings.Contains(string(r.body), `"company_id":"U_9000001"`) || !strings.Contains(string(r.body), `"business_role":"cfo"`) {
		t.Fatalf("wrong identity: %s", r.body)
	}
	a.expect(call("GET", "/feed?company_id=U_9000002", "", first.AccessToken), 200, "FeedPage")
	a.expect(call("GET", "/company/profile?company_id=U_9000002", "", first.AccessToken), 200, "CompanyProfile")
	page := decodeFeed(t, call("GET", "/feed?company_id=U_9000002", "", first.AccessToken))
	if page.CompanyID != "U_9000001" {
		t.Fatal("company override accepted")
	}
	a.expect(call("GET", "/feed?role=owner", "", first.AccessToken), 403, "Problem")
	a.expect(call("GET", "/insights/ins_u9000002_key_rate", "", first.AccessToken), 404, "Problem")
	r = call("POST", "/auth/logout", "", first.AccessToken)
	if r.code != http.StatusNoContent || len(r.body) != 0 {
		t.Fatalf("logout: %d %s", r.code, r.body)
	}
	a.expect(call("GET", "/me", "", first.AccessToken), 401, "Problem")
	a.expect(call("GET", "/me", "", second.AccessToken), 200, "Viewer")
	if _, err := db.Exec(ctx, "UPDATE auth_sessions SET expires_at = now() - interval '1 second'"); err != nil {
		t.Fatal(err)
	}
	a.expect(call("GET", "/me", "", second.AccessToken), 401, "Problem")
	third := login("demo_cfo_1")
	if _, err := db.Exec(ctx, "UPDATE users SET active = false WHERE login = 'demo_cfo_1'"); err != nil {
		t.Fatal(err)
	}
	a.expect(call("GET", "/me", "", third.AccessToken), 401, "Problem")
	a.expect(call("POST", "/auth/login", `{"login":"demo_cfo_1","password":"test-password-123"}`, ""), 401, "Problem")
	adminSession := login("demo_admin")
	r = call("GET", "/me", "", adminSession.AccessToken)
	a.expect(r, 200, "Viewer")
	if !strings.Contains(string(r.body), `"company_id":null`) || !strings.Contains(string(r.body), `"access_role":"admin"`) {
		t.Fatalf("admin: %s", r.body)
	}
	a.expect(call("GET", "/feed", "", adminSession.AccessToken), 403, "Problem")
	a.expect(call("GET", "/company/profile", "", adminSession.AccessToken), 403, "Problem")
	// Миграция откатывается без изменения таблиц данных компаний.
	down, err := os.ReadFile(filepath.Join("..", "..", "migrations", "0003_auth.down.sql"))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(ctx, string(down)); err != nil {
		t.Fatal(err)
	}
}
