// Package normalize приводит запись ленты к единому виду: текст без разметки, дата в UTC, канонический URL, язык.
// Шумные поля не роняют конвейер: кривая дата заменяется временем обхода с пометкой, лишние метки из ссылки
// вырезаются. Отбрасывается только запись, которую нельзя показать и процитировать: без текста или без ссылки.
package normalize

import (
	"errors"
	"net/url"
	"slices"
	"strings"
	"time"
	"unicode"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
)

// News — новость после нормализации, готовая к дедупу и сохранению.
type News struct {
	SourceID    string
	GUID        string // id записи в ленте; пусто — ключом служит URL
	Title       string
	Text        string // полный текст или лид без разметки, абзацы через \n
	URL         string
	PublishedAt time.Time // UTC
	DateGuessed bool      // в ленте не было даты или она кривая — подставлено время обхода
	Lang        string    // ru | en | "" (не определили)
	Author      string
	Categories  []string
}

var (
	ErrEmpty = errors.New("запись без заголовка и текста")
	ErrNoURL = errors.New("запись без ссылки на первоисточник")
)

// maxTitle — заголовок, собранный из текста, режем по слову.
const maxTitle = 200

// futureSkew — насколько дата может быть впереди времени обхода (рассинхрон часов, округление).
// Дальше — почти всегда перепутанный часовой пояс; такую дату не берём.
const futureSkew = time.Hour

// Item нормализует запись ленты. base — адрес сайта или ленты для относительных ссылок, now — время обхода.
func Item(sourceID string, base *url.URL, it sources.Item, now time.Time) (News, error) {
	n := News{
		SourceID:   sourceID,
		GUID:       strings.TrimSpace(it.GUID),
		Title:      oneLine(HTMLToText(it.Title)),
		Text:       HTMLToText(it.Content),
		Author:     oneLine(it.Author),
		Categories: slices.Clone(it.Categories),
	}
	if n.Text == "" {
		n.Text = HTMLToText(it.Summary)
	}
	if n.Title == "" {
		n.Title = cutWords(firstLine(n.Text), maxTitle)
	}
	if n.Title == "" {
		return News{}, ErrEmpty
	}

	u, err := CanonicalURL(base, it.Link)
	if err != nil {
		return News{}, ErrNoURL
	}
	n.URL = u

	now = now.UTC()
	if t, ok := ParseDate(it.Published); ok && !t.After(now.Add(futureSkew)) {
		n.PublishedAt = t.UTC()
	} else {
		n.PublishedAt, n.DateGuessed = now, true
	}
	n.Lang = DetectLang(n.Title + " " + n.Text)
	return n, nil
}

// DetectLang — ru, если кириллицы больше латиницы; en — если есть только латиница; "" — букв нет.
func DetectLang(s string) string {
	var cyr, lat int
	for _, r := range s {
		switch {
		case unicode.Is(unicode.Cyrillic, r):
			cyr++
		case unicode.Is(unicode.Latin, r):
			lat++
		}
	}
	switch {
	case cyr > lat:
		return "ru"
	case lat > 0:
		return "en"
	}
	return ""
}

func oneLine(s string) string { return strings.Join(strings.Fields(s), " ") }

func firstLine(s string) string {
	line, _, _ := strings.Cut(s, "\n")
	return line
}

func cutWords(s string, limit int) string {
	if len([]rune(s)) <= limit {
		return s
	}
	r := []rune(s)[:limit]
	if i := strings.LastIndexFunc(string(r), unicode.IsSpace); i > 0 {
		return strings.TrimSpace(string(r)[:i]) + "…"
	}
	return string(r) + "…"
}
