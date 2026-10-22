// Package snapshot — резервный снапшот новостей (data/news-snapshot): если источники заблокируют обход или упадут
// во время демо, ингест загружает новости из снапшота. Он же — общая база для eval-разметки: id новостей
// стабильны (<источник>_<хэш ссылки>), поэтому разметка ссылается на одни и те же новости на любой машине.
//
// Формат — JSON Lines (news.jsonl, по новости на строку) и manifest.json с источниками. Хранятся заголовок,
// анонс до LeadMaxChars символов и ссылка: полные тексты изданий не перепубликуем (THIRD_PARTY_NOTICES.md).
package snapshot

import (
	"bufio"
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"
)

const (
	Format       = "radar-news-snapshot/1"
	NewsFile     = "news.jsonl"
	ManifestFile = "manifest.json"
	LeadMaxChars = 500
)

// Note — что лежит в снапшоте и почему; пишется в manifest.json.
const Note = "Резервный снапшот ингеста: заголовок, анонс до 500 символов и ссылка на первоисточник. " +
	"Полные тексты изданий не хранятся; права на материалы принадлежат изданиям (THIRD_PARTY_NOTICES.md)."

// Manifest — описание снапшота.
type Manifest struct {
	Format       string    `json:"format"`
	GeneratedAt  time.Time `json:"generated_at"`
	Since        time.Time `json:"since"` // новости, опубликованные не раньше
	Count        int       `json:"count"`
	LeadMaxChars int       `json:"lead_max_chars"`
	Note         string    `json:"note"`
	Sources      []Source  `json:"sources"`
}

// Source — источник новостей снапшота: при загрузке регистрируется, если его уже нет в конфиге.
type Source struct {
	ID        string `json:"id"`
	Name      string `json:"name"`
	Publisher string `json:"publisher"`
	Kind      string `json:"kind"`
	URL       string `json:"url"`
	Lang      string `json:"lang,omitempty"`
}

// News — новость снапшота.
type News struct {
	ID          string    `json:"id"`
	SourceID    string    `json:"source_id"`
	URL         string    `json:"url"`
	Title       string    `json:"title"`
	Lead        string    `json:"lead"`
	PublishedAt time.Time `json:"published_at"`
	DateGuessed bool      `json:"date_guessed,omitempty"`
	Lang        string    `json:"lang,omitempty"`
	Categories  []string  `json:"categories,omitempty"`
}

// Lead — анонс: начало текста до LeadMaxChars символов, обрезанное по концу предложения или по слову.
func Lead(text string) string {
	text = strings.Join(strings.Fields(text), " ") // абзацы и переводы строк — в пробелы: анонс одной строкой
	if utf8.RuneCountInString(text) <= LeadMaxChars {
		return text
	}
	r := []rune(text)[:LeadMaxChars]
	cut := string(r)
	// Конец предложения во второй половине анонса — режем по нему, иначе по последнему пробелу.
	if i := strings.LastIndexAny(cut, ".!?…"); i >= len(cut)/2 {
		return cut[:i+len(string([]rune(cut[i:])[0]))]
	}
	if i := strings.LastIndexFunc(cut, unicode.IsSpace); i > 0 {
		return strings.TrimRightFunc(cut[:i], func(r rune) bool { return unicode.IsPunct(r) || unicode.IsSpace(r) }) + "…"
	}
	return cut + "…"
}

// Write записывает снапшот в dir: сначала во временные файлы, потом переименовывает — прерванная выгрузка
// не оставит половину снапшота.
func Write(dir string, m Manifest, news []News) error {
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}
	m.Format, m.Count, m.LeadMaxChars, m.Note = Format, len(news), LeadMaxChars, Note
	var lines bytes.Buffer
	enc := json.NewEncoder(&lines)
	enc.SetEscapeHTML(false)
	for _, n := range news {
		if err := enc.Encode(n); err != nil {
			return err
		}
	}
	manifest, err := json.MarshalIndent(m, "", "  ")
	if err != nil {
		return err
	}
	if err := writeAtomic(filepath.Join(dir, NewsFile), lines.Bytes()); err != nil {
		return err
	}
	return writeAtomic(filepath.Join(dir, ManifestFile), append(manifest, '\n'))
}

func writeAtomic(path string, data []byte) error {
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, data, 0o644); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

// ErrNoSnapshot — в папке нет снапшота.
var ErrNoSnapshot = errors.New("снапшота нет")

// Read читает снапшот и проверяет его целостность: формат, число новостей, источник каждой новости в манифесте.
func Read(dir string) (Manifest, []News, error) {
	raw, err := os.ReadFile(filepath.Join(dir, ManifestFile))
	if errors.Is(err, os.ErrNotExist) {
		return Manifest{}, nil, ErrNoSnapshot
	}
	if err != nil {
		return Manifest{}, nil, err
	}
	var m Manifest
	if err := json.Unmarshal(raw, &m); err != nil {
		return Manifest{}, nil, fmt.Errorf("%s: %w", ManifestFile, err)
	}
	if m.Format != Format {
		return Manifest{}, nil, fmt.Errorf("%s: формат %q, ожидается %q", ManifestFile, m.Format, Format)
	}
	known := map[string]bool{}
	for _, s := range m.Sources {
		known[s.ID] = true
	}
	f, err := os.Open(filepath.Join(dir, NewsFile))
	if err != nil {
		return Manifest{}, nil, err
	}
	defer f.Close()
	var news []News
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 64<<10), 1<<20)
	line := 0
	for sc.Scan() {
		line++
		if strings.TrimSpace(sc.Text()) == "" {
			continue
		}
		dec := json.NewDecoder(strings.NewReader(sc.Text()))
		dec.DisallowUnknownFields()
		var n News
		if err := dec.Decode(&n); err != nil {
			return Manifest{}, nil, fmt.Errorf("%s:%d: %w", NewsFile, line, err)
		}
		if n.ID == "" || n.URL == "" || n.Title == "" || n.PublishedAt.IsZero() || !known[n.SourceID] {
			return Manifest{}, nil, fmt.Errorf("%s:%d: нужны id, url, title, published_at и source_id из манифеста", NewsFile, line)
		}
		news = append(news, n)
	}
	if err := sc.Err(); err != nil {
		return Manifest{}, nil, err
	}
	if len(news) != m.Count {
		return Manifest{}, nil, fmt.Errorf("в %s %d новостей, в манифесте %d — снапшот записан не до конца", NewsFile, len(news), m.Count)
	}
	return m, news, nil
}
