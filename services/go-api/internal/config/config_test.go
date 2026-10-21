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

func TestIngestConfig(t *testing.T) {
	t.Setenv("INGEST_INTERVAL", "")
	t.Setenv("INGEST_SOURCES_FILE", "")
	cfg, err := LoadIngest()
	if err != nil || cfg.Interval != 15*time.Minute || cfg.SourcesFile != "config/sources.yaml" {
		t.Fatalf("default: %+v %v", cfg, err)
	}
	t.Setenv("INGEST_INTERVAL", "1h")
	if cfg, err := LoadIngest(); err != nil || cfg.Interval != time.Hour {
		t.Fatalf("1h: %+v %v", cfg, err)
	}
	for _, value := range []string{"30s", "25h", "-1m", "часто"} {
		t.Setenv("INGEST_INTERVAL", value)
		if _, err := LoadIngest(); err == nil {
			t.Fatalf("accepted INGEST_INTERVAL %s", value)
		}
	}
}
