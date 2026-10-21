package sources

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"net/url"
	"os"
	"regexp"
	"strings"
	"time"

	"gopkg.in/yaml.v3"
)

// Source — лента из config/sources.yaml. Новый источник подключается записью в конфиге, а не кодом.
type Source struct {
	ID        string        // латиница, цифры и _: входит в id новости, после первого обхода не меняется
	Name      string        // название ленты для логов
	Publisher string        // издание: в карточке инсайта — Source.publisher
	Kind      string        // regulator | media
	URL       string        // адрес RSS/Atom
	Lang      string        // ru | en | "" — язык каждой новости всё равно определяется по тексту
	Interval  time.Duration // как часто обходить
	Timeout   time.Duration // таймаут одного запроса к ленте
	Enabled   bool
}

// Типы источников: регулятор (ЦБ) обогащается раньше СМИ.
const (
	KindRegulator = "regulator"
	KindMedia     = "media"
)

// Границы настроек: чаще раза в минуту ленты не обновляются, реже раза в сутки — уже не новости.
const (
	MinInterval    = time.Minute
	MaxInterval    = 24 * time.Hour
	DefaultTimeout = 20 * time.Second
	maxTimeout     = 2 * time.Minute
)

var sourceIDRe = regexp.MustCompile(`^[a-z][a-z0-9_]{0,63}$`)

type configFile struct {
	Defaults struct {
		Timeout string `yaml:"timeout"`
	} `yaml:"defaults"`
	Sources []sourceEntry `yaml:"sources"`
}

type sourceEntry struct {
	ID        string `yaml:"id"`
	Name      string `yaml:"name"`
	Publisher string `yaml:"publisher"`
	Kind      string `yaml:"kind"`
	URL       string `yaml:"url"`
	Lang      string `yaml:"lang"`
	Interval  string `yaml:"interval"`
	Timeout   string `yaml:"timeout"`
	Enabled   *bool  `yaml:"enabled"`
}

// LoadConfig читает список источников. defaultInterval — INGEST_INTERVAL для записей без своего interval.
// Ошибка в любой записи — ошибка целиком: молча пропущенный источник заметили бы только по пустой ленте.
func LoadConfig(path string, defaultInterval time.Duration) ([]Source, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, fmt.Errorf("список источников (INGEST_SOURCES_FILE): %w", err)
	}
	defer f.Close()
	srcs, err := ParseConfig(f, defaultInterval)
	if err != nil {
		return nil, fmt.Errorf("%s: %w", path, err)
	}
	return srcs, nil
}

// ParseConfig — LoadConfig для уже открытого файла.
func ParseConfig(r io.Reader, defaultInterval time.Duration) ([]Source, error) {
	data, err := io.ReadAll(r)
	if err != nil {
		return nil, err
	}
	var cfg configFile
	dec := yaml.NewDecoder(bytes.NewReader(data))
	dec.KnownFields(true) // опечатка в имени поля — ошибка, а не тихое значение по умолчанию
	if err := dec.Decode(&cfg); err != nil && !errors.Is(err, io.EOF) {
		return nil, err
	}
	timeout := DefaultTimeout
	if cfg.Defaults.Timeout != "" {
		if timeout, err = parseTimeout(cfg.Defaults.Timeout); err != nil {
			return nil, fmt.Errorf("defaults.timeout: %w", err)
		}
	}

	var out []Source
	seen := map[string]bool{}
	enabled := 0
	for i, e := range cfg.Sources {
		s, err := e.source(defaultInterval, timeout)
		if err != nil {
			return nil, fmt.Errorf("sources[%d] %s: %w", i, e.ID, err)
		}
		if seen[s.ID] {
			return nil, fmt.Errorf("sources[%d]: id %s повторяется", i, s.ID)
		}
		seen[s.ID] = true
		if s.Enabled {
			enabled++
		}
		out = append(out, s)
	}
	if enabled == 0 {
		return nil, errors.New("нет ни одного включённого источника")
	}
	return out, nil
}

func (e sourceEntry) source(defaultInterval, defaultTimeout time.Duration) (Source, error) {
	s := Source{
		ID:        strings.TrimSpace(e.ID),
		Name:      strings.TrimSpace(e.Name),
		Publisher: strings.TrimSpace(e.Publisher),
		Kind:      strings.TrimSpace(e.Kind),
		URL:       strings.TrimSpace(e.URL),
		Lang:      strings.TrimSpace(e.Lang),
		Interval:  defaultInterval,
		Timeout:   defaultTimeout,
		Enabled:   e.Enabled == nil || *e.Enabled,
	}
	switch {
	case !sourceIDRe.MatchString(s.ID):
		return s, errors.New("id: латиница в нижнем регистре, цифры и _, начинается с буквы")
	case s.Name == "" || s.Publisher == "":
		return s, errors.New("нужны name и publisher")
	case s.Kind != KindRegulator && s.Kind != KindMedia:
		return s, fmt.Errorf("kind: %s или %s", KindRegulator, KindMedia)
	case s.Lang != "" && s.Lang != "ru" && s.Lang != "en":
		return s, errors.New("lang: ru или en")
	}
	u, err := url.Parse(s.URL)
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Hostname() == "" || u.User != nil {
		return s, errors.New("url: абсолютная http(s)-ссылка без учётных данных")
	}
	if e.Interval != "" {
		if s.Interval, err = time.ParseDuration(e.Interval); err != nil {
			return s, fmt.Errorf("interval: %w", err)
		}
	}
	if s.Interval < MinInterval || s.Interval > MaxInterval {
		return s, fmt.Errorf("interval: от %s до %s", MinInterval, MaxInterval)
	}
	if e.Timeout != "" {
		if s.Timeout, err = parseTimeout(e.Timeout); err != nil {
			return s, fmt.Errorf("timeout: %w", err)
		}
	}
	return s, nil
}

func parseTimeout(s string) (time.Duration, error) {
	d, err := time.ParseDuration(s)
	if err != nil {
		return 0, err
	}
	if d < time.Second || d > maxTimeout {
		return 0, fmt.Errorf("от 1s до %s", maxTimeout)
	}
	return d, nil
}
