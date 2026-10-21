package config

import (
	"testing"
	"time"
)

func TestAuthConfig(t *testing.T) {
	t.Setenv("DATABASE_URL", "postgres://unused")
	t.Setenv("API_MOCKS", "true")
	t.Setenv("AUTH_DEMO_TOKENS", "false")
	t.Setenv("AUTH_SESSION_TTL", "24h")
	t.Setenv("ANALYSIS_TIMEOUT", "2m")
	cfg, err := Load()
	if err != nil || cfg.DemoAuth || cfg.SessionTTL != 24*time.Hour {
		t.Fatalf("default: %+v %v", cfg, err)
	}
	for _, ttl := range []string{"0", "-1h", "721h", "invalid"} {
		t.Setenv("AUTH_SESSION_TTL", ttl)
		if _, err := Load(); err == nil {
			t.Fatalf("accepted TTL %s", ttl)
		}
	}
	t.Setenv("AUTH_SESSION_TTL", "1h")
	t.Setenv("AUTH_DEMO_TOKENS", "true")
	t.Setenv("API_MOCKS", "false")
	if _, err := Load(); err == nil {
		t.Fatal("demo auth accepted without mocks")
	}
	t.Setenv("AUTH_DEMO_TOKENS", "false")
	for _, value := range []string{"0", "-1s", "6m", "bad"} {
		t.Setenv("ANALYSIS_TIMEOUT", value)
		if _, err := Load(); err == nil {
			t.Fatalf("accepted analysis timeout %s", value)
		}
	}
}
