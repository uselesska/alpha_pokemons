// Package config загружает настройки go-api из переменных окружения (см. корневой .env.example).
package config

import (
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

type Config struct {
	Port            string
	DatabaseURL     string
	AIServiceURL    string
	CORSOrigins     []string
	Mocks           bool   // /feed и /insights отдают фикстуры, пока агент не готов
	MockFixturesDir string // папка contracts/fixtures
	DemoAuth        bool   // явное включение старых демо-токенов без входа
	// ChatDemo — ответы чата собираются из утверждений карточки, без py-ai. По умолчанию совпадает с Mocks;
	// CHAT_DEMO=false при API_MOCKS=true — карточки из фикстур, а вопросы по ним разбирает настоящий агент.
	ChatDemo          bool
	SessionTTL        time.Duration
	AnalysisTimeout   time.Duration
	InsightSchemaFile string
	// AgentEventSchemaFile — схема событий агента; лежит рядом со схемой карточки и ссылается на неё.
	AgentEventSchemaFile string
	AskTimeout           time.Duration // лимит одного вопроса по карточке, включая поток шагов
	UserDailyTokenLimit  int64         // токенов LLM на пользователя в сутки по Москве; 0 — без лимита
	// AskMaxParallelPerUser — одновременных вопросов одного пользователя с разных входов (один вход — один вопрос).
	AskMaxParallelPerUser int
}

// Load читает env и падает с понятной ошибкой, если обязательных переменных нет.
func Load() (Config, error) {
	cfg := Config{
		Port:              getenv("API_PORT", "8080"),
		DatabaseURL:       os.Getenv("DATABASE_URL"),
		AIServiceURL:      getenv("AI_SERVICE_URL", "http://py-ai:8000"),
		CORSOrigins:       splitList(getenv("CORS_ORIGINS", "http://localhost:5173")),
		MockFixturesDir:   getenv("MOCK_FIXTURES_DIR", "../../contracts/fixtures"),
		InsightSchemaFile: getenv("INSIGHT_SCHEMA_FILE", "../../contracts/schemas/insight.schema.json"),
	}

	var missing []string
	if cfg.DatabaseURL == "" {
		missing = append(missing, "DATABASE_URL")
	}
	mocks, err := strconv.ParseBool(getenv("API_MOCKS", "false"))
	if err != nil {
		return Config{}, fmt.Errorf("API_MOCKS: ожидается true или false, получено %q", os.Getenv("API_MOCKS"))
	}
	cfg.Mocks = mocks
	cfg.DemoAuth, err = strconv.ParseBool(getenv("AUTH_DEMO_TOKENS", "false"))
	if err != nil {
		return Config{}, fmt.Errorf("AUTH_DEMO_TOKENS: ожидается true или false")
	}
	if cfg.DemoAuth && !cfg.Mocks {
		return Config{}, fmt.Errorf("AUTH_DEMO_TOKENS=true требует API_MOCKS=true")
	}
	cfg.ChatDemo, err = strconv.ParseBool(getenv("CHAT_DEMO", strconv.FormatBool(cfg.Mocks)))
	if err != nil {
		return Config{}, fmt.Errorf("CHAT_DEMO: ожидается true или false, получено %q", os.Getenv("CHAT_DEMO"))
	}
	cfg.SessionTTL, err = time.ParseDuration(getenv("AUTH_SESSION_TTL", "24h"))
	if err != nil || cfg.SessionTTL <= 0 || cfg.SessionTTL > 30*24*time.Hour {
		return Config{}, fmt.Errorf("AUTH_SESSION_TTL: длительность больше 0 и не больше 720h")
	}
	if len(missing) > 0 {
		return Config{}, fmt.Errorf("не заданы переменные окружения: %s", strings.Join(missing, ", "))
	}
	cfg.AnalysisTimeout, err = time.ParseDuration(getenv("ANALYSIS_TIMEOUT", "2m"))
	if err != nil || cfg.AnalysisTimeout < time.Second || cfg.AnalysisTimeout > 15*time.Minute {
		return Config{}, fmt.Errorf("ANALYSIS_TIMEOUT: от 1s до 15m")
	}
	cfg.AskTimeout, err = time.ParseDuration(getenv("ASK_TIMEOUT", "0s"))
	if err != nil || (cfg.AskTimeout != 0 && (cfg.AskTimeout < 5*time.Second || cfg.AskTimeout > 5*time.Minute)) {
		return Config{}, fmt.Errorf("ASK_TIMEOUT: 0s или от 5s до 5m")
	}
	if s := strings.TrimSpace(os.Getenv("USER_DAILY_TOKEN_LIMIT")); s != "" {
		cfg.UserDailyTokenLimit, err = strconv.ParseInt(s, 10, 64)
		if err != nil || cfg.UserDailyTokenLimit < 0 {
			return Config{}, fmt.Errorf("USER_DAILY_TOKEN_LIMIT: целое число токенов, 0 или пусто — без лимита")
		}
	}
	cfg.AskMaxParallelPerUser, err = strconv.Atoi(strings.TrimSpace(getenv("ASK_MAX_PARALLEL_PER_USER", "3")))
	if err != nil || cfg.AskMaxParallelPerUser < 1 || cfg.AskMaxParallelPerUser > 20 {
		return Config{}, fmt.Errorf("ASK_MAX_PARALLEL_PER_USER: целое от 1 до 20")
	}
	cfg.AgentEventSchemaFile = filepath.Join(filepath.Dir(cfg.InsightSchemaFile), "agent-event.schema.json")
	return cfg, nil
}

// Seed — настройки cmd/seed.
type Seed struct {
	DatabaseURL string
	DataDir     string // папка data/ с подпапками raw и synthetic
}

// LoadSeed читает env для cmd/seed. DATABASE_URL проверяет вызывающий: для -dry-run БД не нужна.
func LoadSeed() Seed {
	return Seed{
		DatabaseURL: os.Getenv("DATABASE_URL"),
		DataDir:     getenv("SEED_DATA_DIR", "../../data"),
	}
}

// Ingest — настройки cmd/ingest.
type Ingest struct {
	DatabaseURL string        // для -dry-run не нужна — проверяет вызывающий
	SourcesFile string        // config/sources.yaml
	Interval    time.Duration // интервал обхода для источников без своего interval
	SnapshotDir string        // резервный снапшот: загружается при старте, если в БД нет новостей; пусто — не загружается
}

// LoadIngest читает env для cmd/ingest.
func LoadIngest() (Ingest, error) {
	cfg := Ingest{
		DatabaseURL: os.Getenv("DATABASE_URL"),
		SourcesFile: getenv("INGEST_SOURCES_FILE", "config/sources.yaml"),
		SnapshotDir: os.Getenv("INGEST_SNAPSHOT_DIR"),
	}
	var err error
	cfg.Interval, err = time.ParseDuration(getenv("INGEST_INTERVAL", "15m"))
	if err != nil || cfg.Interval < time.Minute || cfg.Interval > 24*time.Hour {
		return Ingest{}, fmt.Errorf("INGEST_INTERVAL: длительность от 1m до 24h")
	}
	return cfg, nil
}

func getenv(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

func splitList(s string) []string {
	var out []string
	for _, part := range strings.Split(s, ",") {
		if part = strings.TrimSpace(part); part != "" {
			out = append(out, part)
		}
	}
	return out
}
