package auth

import (
	"context"
	"errors"
	"net/http/httptest"
	"testing"
	"time"
)

type testSession struct {
	userID    string
	expiresAt time.Time
}

type memoryRepository struct {
	users    map[string]User
	sessions map[string]testSession
}

func (m *memoryRepository) FindUser(_ context.Context, login string) (User, error) {
	u, ok := m.users[login]
	if !ok {
		return User{}, ErrUnauthorized
	}
	return u, nil
}

func (m *memoryRepository) CreateSession(_ context.Context, userID, hash string, expires time.Time) error {
	m.sessions[hash] = testSession{userID, expires}
	return nil
}

func (m *memoryRepository) FindSession(_ context.Context, hash string, now time.Time) (Viewer, error) {
	s, ok := m.sessions[hash]
	if ok && s.expiresAt.After(now) {
		for _, u := range m.users {
			if u.UserID == s.userID && u.Active {
				return u.Viewer, nil
			}
		}
	}
	return Viewer{}, ErrUnauthorized
}

func (m *memoryRepository) DeleteSession(_ context.Context, hash string) error {
	delete(m.sessions, hash)
	return nil
}

func TestSessions(t *testing.T) {
	ctx := context.Background()
	hash, err := HashPassword("test-password-123")
	if err != nil {
		t.Fatal(err)
	}
	u := User{Viewer: Viewer{UserID: "usr_1", CompanyID: "U_1", Role: "cfo", AccessRole: CompanyUser}, PasswordHash: hash, Active: true}
	repo := &memoryRepository{users: map[string]User{"alice": u}, sessions: map[string]testSession{}}
	svc := NewService(repo, time.Hour)
	now := time.Date(2026, 10, 21, 0, 0, 0, 0, time.UTC)
	svc.now = func() time.Time { return now }
	for _, login := range []string{"alice", "missing"} {
		if _, err := svc.Login(ctx, login, "wrong"); !errors.Is(err, ErrUnauthorized) {
			t.Fatalf("%s: %v", login, err)
		}
	}
	u.Active = false
	repo.users["alice"] = u
	if _, err := svc.Login(ctx, "alice", "test-password-123"); !errors.Is(err, ErrUnauthorized) {
		t.Fatalf("disabled login: %v", err)
	}
	u.Active = true
	repo.users["alice"] = u
	first, err := svc.Login(ctx, "alice", "test-password-123")
	if err != nil {
		t.Fatal(err)
	}
	second, err := svc.Login(ctx, "alice", "test-password-123")
	if err != nil {
		t.Fatal(err)
	}
	if first.AccessToken == second.AccessToken || !first.ExpiresAt.Equal(now.Add(time.Hour)) {
		t.Fatal("invalid issued sessions")
	}
	if _, rawStored := repo.sessions[first.AccessToken]; rawStored {
		t.Fatal("raw token was stored")
	}
	if _, ok := repo.sessions[tokenHash(first.AccessToken)]; !ok {
		t.Fatal("hash missing")
	}
	req := httptest.NewRequest("GET", "/me", nil)
	req.Header.Set("Authorization", "Bearer "+first.AccessToken)
	v, err := svc.Authenticate(req)
	if err != nil || v.SessionID != tokenHash(first.AccessToken) {
		t.Fatalf("viewer: %+v %v", v, err)
	}
	if v.SessionID = ""; v != u.Viewer {
		t.Fatalf("viewer: %+v", v)
	}
	// Права читаются заново при каждом запросе, без перевыпуска токена.
	u.Role = "owner"
	repo.users["alice"] = u
	v, err = svc.Authenticate(req)
	if err != nil || v.Role != "owner" {
		t.Fatalf("stale permissions: %+v %v", v, err)
	}
	if err := svc.Logout(ctx, req); err != nil {
		t.Fatal(err)
	}
	if _, err := svc.Authenticate(req); !errors.Is(err, ErrUnauthorized) {
		t.Fatalf("revoked: %v", err)
	}
	req.Header.Set("Authorization", "Bearer "+second.AccessToken)
	if v, err := svc.Authenticate(req); err != nil || v.SessionID != tokenHash(second.AccessToken) {
		t.Fatalf("other session revoked: %+v %v", v, err)
	}
	u.Active = false
	repo.users["alice"] = u
	if _, err := svc.Authenticate(req); !errors.Is(err, ErrUnauthorized) {
		t.Fatalf("disabled: %v", err)
	}
	u.Active = true
	repo.users["alice"] = u
	now = second.ExpiresAt
	if _, err := svc.Authenticate(req); !errors.Is(err, ErrUnauthorized) {
		t.Fatalf("expired: %v", err)
	}
	for _, header := range []string{"", "Basic abc", "Bearer demo:U_1:cfo", "Bearer " + second.AccessToken + " extra", "Bearer " + second.AccessToken[:42]} {
		req.Header.Set("Authorization", header)
		if _, err := svc.Authenticate(req); !errors.Is(err, ErrUnauthorized) {
			t.Fatalf("header %q: %v", header, err)
		}
	}
}

func TestPasswordHashesAreSalted(t *testing.T) {
	a, err := HashPassword("test-password-123")
	if err != nil {
		t.Fatal(err)
	}
	b, err := HashPassword("test-password-123")
	if err != nil {
		t.Fatal(err)
	}
	if a == b || !checkPassword("test-password-123", a) || checkPassword("wrong", a) {
		t.Fatal("password verification failed")
	}
	if _, err := HashPassword("short"); err == nil {
		t.Fatal("short seed password accepted")
	}
}
