// Package config загружает настройки go-api из переменных окружения (см. корневой .env.example).
package config

import (
	"fmt"
	"os"
	"strconv"
	"strings"
)

type Config struct {
	Port            string
	DatabaseURL     string
	AIServiceURL    string
	CORSOrigins     []string
	Mocks           bool   // /feed и /insights отдают фикстуры, пока агент не готов
	MockFixturesDir string // папка contracts/fixtures
}

// Load читает env и падает с понятной ошибкой, если обязательных переменных нет.
func Load() (Config, error) {
	cfg := Config{
		Port:            getenv("API_PORT", "8080"),
		DatabaseURL:     os.Getenv("DATABASE_URL"),
		AIServiceURL:    getenv("AI_SERVICE_URL", "http://py-ai:8000"),
		CORSOrigins:     splitList(getenv("CORS_ORIGINS", "http://localhost:5173")),
		MockFixturesDir: getenv("MOCK_FIXTURES_DIR", "../../contracts/fixtures"),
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
	if len(missing) > 0 {
		return Config{}, fmt.Errorf("не заданы переменные окружения: %s", strings.Join(missing, ", "))
	}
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
