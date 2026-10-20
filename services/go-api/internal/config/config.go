// Package config загружает настройки go-api из переменных окружения (см. корневой .env.example).
package config

import (
	"fmt"
	"os"
	"strings"
)

type Config struct {
	Port         string
	DatabaseURL  string
	AIServiceURL string
	CORSOrigins  []string
}

// Load читает env и падает с понятной ошибкой, если обязательных переменных нет.
func Load() (Config, error) {
	cfg := Config{
		Port:         getenv("API_PORT", "8080"),
		DatabaseURL:  os.Getenv("DATABASE_URL"),
		AIServiceURL: getenv("AI_SERVICE_URL", "http://py-ai:8000"),
		CORSOrigins:  splitList(os.Getenv("CORS_ORIGINS")),
	}

	var missing []string
	if cfg.DatabaseURL == "" {
		missing = append(missing, "DATABASE_URL")
	}
	if len(missing) > 0 {
		return Config{}, fmt.Errorf("не заданы переменные окружения: %s", strings.Join(missing, ", "))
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
