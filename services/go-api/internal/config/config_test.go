package config

import (
	"path/filepath"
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
	t.Setenv("ANALYSIS_TIMEOUT", "10m")
	if cfg, err := Load(); err != nil || cfg.AnalysisTimeout != 10*time.Minute {
		t.Fatalf("analysis timeout 10m: %+v %v", cfg, err)
	}
	for _, value := range []string{"0", "-1s", "16m", "bad"} {
		t.Setenv("ANALYSIS_TIMEOUT", value)
		if _, err := Load(); err == nil {
			t.Fatalf("accepted analysis timeout %s", value)
		}
	}
}

func TestChatDemoConfig(t *testing.T) {
	t.Setenv("DATABASE_URL", "postgres://unused")
	for _, tc := range []struct {
		mocks, chatDemo string
		want            bool
	}{
		{"true", "", true}, // по умолчанию — как API_MOCKS
		{"false", "", false},
		{"true", "false", false}, // карточки из фикстур, чат — настоящий агент
		{"false", "true", true},
	} {
		t.Setenv("API_MOCKS", tc.mocks)
		t.Setenv("CHAT_DEMO", tc.chatDemo)
		cfg, err := Load()
		if err != nil || cfg.ChatDemo != tc.want {
			t.Fatalf("API_MOCKS=%s CHAT_DEMO=%q: ChatDemo=%v, хотели %v (%v)", tc.mocks, tc.chatDemo, cfg.ChatDemo, tc.want, err)
		}
	}
	t.Setenv("CHAT_DEMO", "иногда")
	if _, err := Load(); err == nil {
		t.Fatal("accepted CHAT_DEMO=иногда")
	}
}

func TestAgentConfig(t *testing.T) {
	t.Setenv("DATABASE_URL", "postgres://unused")
	t.Setenv("INSIGHT_SCHEMA_FILE", "/app/schemas/insight.schema.json")
	t.Setenv("ASK_TIMEOUT", "")
	t.Setenv("USER_DAILY_TOKEN_LIMIT", "")
	t.Setenv("ASK_MAX_PARALLEL_PER_USER", "")
	cfg, err := Load()
	if err != nil || cfg.AskTimeout != 2*time.Minute || cfg.UserDailyTokenLimit != 0 || cfg.AskMaxParallelPerUser != 3 ||
		filepath.ToSlash(cfg.AgentEventSchemaFile) != "/app/schemas/agent-event.schema.json" {
		t.Fatalf("default: %+v %v", cfg, err)
	}
	t.Setenv("USER_DAILY_TOKEN_LIMIT", " 200000 ")
	t.Setenv("ASK_TIMEOUT", "90s")
	t.Setenv("ASK_MAX_PARALLEL_PER_USER", "5")
	if cfg, err := Load(); err != nil || cfg.UserDailyTokenLimit != 200000 || cfg.AskTimeout != 90*time.Second ||
		cfg.AskMaxParallelPerUser != 5 {
		t.Fatalf("заданы: %+v %v", cfg, err)
	}
	for key, value := range map[string]string{"USER_DAILY_TOKEN_LIMIT": "-1", "ASK_TIMEOUT": "1s",
		"ASK_MAX_PARALLEL_PER_USER": "0"} {
		t.Setenv(key, value)
		if _, err := Load(); err == nil {
			t.Fatalf("accepted %s=%s", key, value)
		}
		t.Setenv(key, "")
	}
	t.Setenv("USER_DAILY_TOKEN_LIMIT", "много")
	if _, err := Load(); err == nil {
		t.Fatal("accepted USER_DAILY_TOKEN_LIMIT=много")
	}
	t.Setenv("USER_DAILY_TOKEN_LIMIT", "")
	t.Setenv("ASK_MAX_PARALLEL_PER_USER", "много")
	if _, err := Load(); err == nil {
		t.Fatal("accepted ASK_MAX_PARALLEL_PER_USER=много")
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
