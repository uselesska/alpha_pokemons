package snapshot

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
	"unicode/utf8"
)

func TestLead(t *testing.T) {
	short := "Банк России сохранил ключевую ставку.\nСледующее заседание — 23 октября."
	if got := Lead(short); got != "Банк России сохранил ключевую ставку. Следующее заседание — 23 октября." {
		t.Fatalf("короткий текст — одной строкой как есть: %q", got)
	}
	sentence := strings.Repeat("Совет директоров принял решение сохранить ставку. ", 20)
	got := Lead(sentence)
	if utf8.RuneCountInString(got) > LeadMaxChars || !strings.HasSuffix(got, "ставку.") {
		t.Fatalf("по концу предложения: %d символов, %q", utf8.RuneCountInString(got), got[len(got)-20:])
	}
	words := strings.Repeat("ставка инфляция кредит ", 40)
	got = Lead(words)
	if utf8.RuneCountInString(got) > LeadMaxChars+1 || !strings.HasSuffix(got, "…") || strings.HasSuffix(got, " …") {
		t.Fatalf("по слову с многоточием: %q", got)
	}
	if got := Lead(strings.Repeat("я", 600)); utf8.RuneCountInString(got) != LeadMaxChars+1 {
		t.Fatalf("одно длинное слово: %d", utf8.RuneCountInString(got))
	}
}

func TestWriteRead(t *testing.T) {
	dir := t.TempDir()
	at := time.Date(2026, 10, 21, 10, 30, 0, 0, time.UTC)
	m := Manifest{GeneratedAt: at, Since: at.AddDate(0, 0, -30), Sources: []Source{{ID: "cbr_press", Name: "ЦБ", Publisher: "Банк России", Kind: "regulator", URL: "https://www.cbr.ru/rss/RssPress"}}}
	news := []News{{ID: "cbr_press_0123456789ab", SourceID: "cbr_press", URL: "https://www.cbr.ru/press/pr/?file=1&x=<b>", Title: "Ставка",
		Lead: "Совет директоров сохранил ставку «14%».", PublishedAt: at, Categories: []string{"Ставка"}}}
	if err := Write(dir, m, news); err != nil {
		t.Fatal(err)
	}
	raw, _ := os.ReadFile(filepath.Join(dir, NewsFile))
	if !strings.Contains(string(raw), "x=<b>") || strings.Count(string(raw), "\n") != 1 {
		t.Fatalf("JSON Lines без HTML-экранирования: %s", raw)
	}
	gotM, gotN, err := Read(dir)
	if err != nil {
		t.Fatal(err)
	}
	if gotM.Format != Format || gotM.Count != 1 || gotM.Note == "" || len(gotN) != 1 || gotN[0].URL != news[0].URL || !gotN[0].PublishedAt.Equal(at) {
		t.Fatalf("%+v %+v", gotM, gotN)
	}

	if _, _, err := Read(t.TempDir()); !errors.Is(err, ErrNoSnapshot) {
		t.Fatalf("пустая папка: %v", err)
	}
	broken := func(name string, mutate func(manifest, lines string) (string, string)) {
		t.Helper()
		d := t.TempDir()
		mf, _ := os.ReadFile(filepath.Join(dir, ManifestFile))
		mm, ll := mutate(string(mf), string(raw))
		_ = os.WriteFile(filepath.Join(d, ManifestFile), []byte(mm), 0o644)
		_ = os.WriteFile(filepath.Join(d, NewsFile), []byte(ll), 0o644)
		if _, _, err := Read(d); err == nil {
			t.Errorf("%s: снапшот принят", name)
		}
	}
	broken("обрезан", func(m, l string) (string, string) { return strings.Replace(m, `"count": 1`, `"count": 2`, 1), l })
	broken("чужой формат", func(m, l string) (string, string) { return strings.Replace(m, Format, "other/1", 1), l })
	broken("источник не из манифеста", func(m, l string) (string, string) { return m, strings.Replace(l, `"cbr_press"`, `"other"`, 1) })
	broken("лишнее поле", func(m, l string) (string, string) {
		return m, strings.Replace(l, `{"id"`, `{"text":"полный текст","id"`, 1)
	})
	broken("без заголовка", func(m, l string) (string, string) {
		return m, strings.Replace(l, `"title":"Ставка"`, `"title":""`, 1)
	})
}
