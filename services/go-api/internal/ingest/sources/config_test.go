package sources

import (
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// Закоммиченный config/sources.yaml должен грузиться: сломанный конфиг уронил бы сервис ingest при старте.
func TestRepositoryConfigLoads(t *testing.T) {
	srcs, err := LoadConfig(filepath.Join("..", "..", "..", "config", "sources.yaml"), 15*time.Minute)
	if err != nil {
		t.Fatal(err)
	}
	var regulators, media int
	for _, s := range srcs {
		if !s.Enabled || s.Timeout != 20*time.Second || !strings.HasPrefix(s.URL, "https://") {
			t.Errorf("%s: %+v", s.ID, s)
		}
		switch s.Kind {
		case KindRegulator:
			regulators++
		case KindMedia:
			media++
		}
	}
	// Кейс: 5–8 лент СМИ и пресс-релизы ЦБ.
	if regulators == 0 || media < 5 || media > 8 {
		t.Fatalf("regulators=%d media=%d", regulators, media)
	}
	if srcs[0].ID != "cbr_press" || srcs[0].Interval != 10*time.Minute || srcs[1].Interval != 15*time.Minute {
		t.Fatalf("interval по умолчанию и свой: %+v %+v", srcs[0], srcs[1])
	}
}

func TestParseConfig(t *testing.T) {
	const valid = `
defaults:
  timeout: 5s
sources:
  - id: cbr_press
    name: ЦБ
    publisher: Банк России
    kind: regulator
    url: https://www.cbr.ru/rss/RssPress
    interval: 30m
    timeout: 40s
  - id: old_feed
    name: Старая лента
    publisher: Издание
    kind: media
    url: http://news.example/rss
    enabled: false
`
	srcs, err := ParseConfig(strings.NewReader(valid), time.Hour)
	if err != nil {
		t.Fatal(err)
	}
	if len(srcs) != 2 || srcs[0].Interval != 30*time.Minute || srcs[0].Timeout != 40*time.Second ||
		srcs[1].Interval != time.Hour || srcs[1].Timeout != 5*time.Second || srcs[1].Enabled {
		t.Fatalf("%+v", srcs)
	}

	entry := func(fields string) string {
		return "sources:\n  - id: a\n    name: A\n    publisher: P\n    kind: media\n    url: https://a.example/rss\n" + fields
	}
	for name, doc := range map[string]string{
		"опечатка в поле":     entry("    intervl: 5m\n"),
		"повтор id":           entry("") + "  - id: a\n    name: B\n    publisher: P\n    kind: media\n    url: https://b.example/rss\n",
		"id с заглавной":      strings.Replace(entry(""), "id: a", "id: Abc", 1),
		"неизвестный kind":    strings.Replace(entry(""), "kind: media", "kind: blog", 1),
		"относительный url":   strings.Replace(entry(""), "https://a.example/rss", "/rss", 1),
		"ftp":                 strings.Replace(entry(""), "https://", "ftp://", 1),
		"слишком частый":      entry("    interval: 10s\n"),
		"кривой interval":     entry("    interval: часто\n"),
		"таймаут больше 2m":   entry("    timeout: 5m\n"),
		"все выключены":       entry("    enabled: false\n"),
		"пустой файл":         "",
		"без publisher":       strings.Replace(entry(""), "publisher: P", "publisher: ' '", 1),
		"неизвестный lang":    entry("    lang: de\n"),
		"кривой default":      "defaults:\n  timeout: 0s\n" + entry(""),
		"неизвестная секция":  "extra: 1\n" + entry(""),
		"источник не словарь": "sources:\n  - https://a.example/rss\n",
	} {
		if _, err := ParseConfig(strings.NewReader(doc), time.Hour); err == nil {
			t.Errorf("%s: конфиг принят", name)
		}
	}
}
