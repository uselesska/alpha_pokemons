package dedup

import (
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/normalize"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
)

const keyRate = `Банк России сохранил ключевую ставку на уровне 14% годовых
Совет директоров Банка России 11 сентября принял решение сохранить ключевую ставку на уровне 14% годовых. Это первая пауза после длинной серии снижений, начавшейся летом прошлого года.
Регулятор указал, что инфляционное давление остаётся повышенным, а кредитование растёт быстрее ожиданий. По оценке Банка России, денежно-кредитные условия должны оставаться жёсткими достаточно долго, чтобы инфляция вернулась к цели в следующем году.
Следующее заседание совета директоров по ключевой ставке запланировано на 23 октября.`

// Тот же шаблон новости через полтора месяца: другое решение и другие числа — другое событие.
var nextMeeting = strings.NewReplacer(
	"сохранил ключевую ставку на уровне 14%", "снизил ключевую ставку до 13%",
	"сохранить ключевую ставку на уровне 14%", "снизить ключевую ставку до 13%",
	"11 сентября", "23 октября", "на 23 октября", "на 18 декабря",
	"Это первая пауза после длинной серии снижений, начавшейся летом прошлого года.", "Снижение возобновлено после паузы в сентябре.",
).Replace(keyRate)

func TestSimhashIgnoresFormatting(t *testing.T) {
	shouted := strings.ToUpper(strings.NewReplacer(",", " ;", ".", "!", "ё", "е").Replace(keyRate))
	if d := Distance(Simhash(keyRate), Simhash(shouted)); d != 0 {
		t.Fatalf("регистр, ё и пунктуация изменили отпечаток: %d бит", d)
	}
	if Simhash("") != 0 || Simhash("...") != 0 {
		t.Fatal("пустой текст")
	}
	if Simhash("ставка") == 0 {
		t.Fatal("одно слово тоже даёт отпечаток")
	}
	if got := Tokens("Ставка — 14,5%! Ёлки"); strings.Join(got, "|") != "ставка|14|5|елки" {
		t.Fatalf("tokens: %q", got)
	}
}

func TestSimhashDistances(t *testing.T) {
	lastParagraph := keyRate[:strings.LastIndex(keyRate, "\n")]
	withBoilerplate := keyRate + "\nЧитайте также: курс рубля, нефть и биржевые новости в нашем канале."
	for _, tc := range []struct {
		name string
		text string
		dup  bool
	}{
		{"без последнего абзаца", lastParagraph, true},
		{"с подвалом «Читайте также»", withBoilerplate, true},
		{"шаблон следующего заседания", nextMeeting, false},
		{"другая тема", "Цены на горячекатаный прокат снизились на 4% за месяц. Трейдеры связывают падение со слабым спросом со стороны строителей, производители сокращают отгрузки.", false},
	} {
		d := Distance(Simhash(keyRate), Simhash(tc.text))
		if (d <= DefaultThreshold) != tc.dup {
			t.Errorf("%s: %d бит при пороге %d, ожидали dup=%v", tc.name, d, DefaultThreshold, tc.dup)
		}
	}
}

func TestIndexClusters(t *testing.T) {
	at := time.Date(2026, 9, 11, 10, 35, 0, 0, time.UTC)
	ix := NewIndex()

	first := ix.Add(Doc{URL: "https://news-a.example/key-rate", Text: keyRate, PublishedAt: at})
	if first.Duplicate || first.Cluster != 1 {
		t.Fatalf("first: %+v", first)
	}
	// Та же ссылка, пришедшая второй раз (другая лента того же издания, повторный обход).
	if m := ix.Add(Doc{URL: "https://news-a.example/key-rate", Text: "совсем другой текст", PublishedAt: at}); !m.Duplicate || m.Cluster != 1 || m.Distance != 0 {
		t.Fatalf("same url: %+v", m)
	}
	// Перепечатка без последнего абзаца через 7 минут.
	reprint := ix.Add(Doc{URL: "https://news-b.example/1", Text: keyRate[:strings.LastIndex(keyRate, "\n")], PublishedAt: at.Add(7 * time.Minute)})
	if !reprint.Duplicate || reprint.Cluster != 1 || reprint.Distance == 0 {
		t.Fatalf("reprint: %+v", reprint)
	}
	// Тот же текст через 6 недель — новое событие: шаблон совпал, но окно перепечатки прошло.
	if m := ix.Add(Doc{URL: "https://news-a.example/key-rate-oct", Text: keyRate, PublishedAt: at.Add(42 * 24 * time.Hour)}); m.Duplicate || m.Cluster != 2 {
		t.Fatalf("outside window: %+v", m)
	}
	// Короткий текст (только заголовок) по simhash не склеиваем — слишком шумно.
	if m := ix.Add(Doc{URL: "https://news-c.example/2", Text: "Банк России сохранил ключевую ставку", PublishedAt: at}); m.Duplicate {
		t.Fatalf("title only: %+v", m)
	}
	// Новость без ссылки не попадает в индекс по пустому URL.
	if a, b := ix.Add(Doc{Text: "первый текст без ссылки"}), ix.Add(Doc{Text: "второй текст без ссылки"}); a.Cluster == b.Cluster {
		t.Fatalf("empty url merged: %+v %+v", a, b)
	}
}

// TestDedupSavedFeeds — сохранённые ленты через весь конвейер: parse → normalize → dedup.
// Новость о ставке в изданиях А и Б — одно событие; пресс-релиз ЦБ написан своими словами — для simhash
// это другой текст (его склеит смысловой поиск в py-ai); остальные новости — каждая сама по себе.
func TestDedupSavedFeeds(t *testing.T) {
	ix := NewIndex()
	clusters := map[string]int{}
	for _, name := range []string{"rss2_fulltext.xml", "rss2_cp1251.xml", "cbr_press.xml", "atom.xml", "rss1_rdf.xml"} {
		f, err := os.Open(filepath.Join("..", "sources", "testdata", name))
		if err != nil {
			t.Fatal(err)
		}
		feed, err := sources.Parse(f)
		f.Close()
		if err != nil {
			t.Fatal(err)
		}
		base, _ := url.Parse(feed.Link)
		for _, it := range feed.Items {
			n, err := normalize.Item(name, base, it, time.Date(2026, 9, 16, 15, 0, 0, 0, time.UTC))
			if err != nil {
				t.Fatal(err)
			}
			clusters[n.Title] = ix.Add(Doc{URL: n.URL, Text: n.Title + "\n" + n.Text, PublishedAt: n.PublishedAt}).Cluster
		}
	}
	a := clusters["Банк России сохранил ключевую ставку на уровне 14% годовых"]
	b := clusters["ЦБ сохранил ключевую ставку на уровне 14%"]
	cbr := clusters["Банк России принял решение сохранить ключевую ставку на уровне 14,00% годовых"]
	if a == 0 || a != b {
		t.Fatalf("перепечатка в двух изданиях не склеилась: %d %d", a, b)
	}
	if cbr == a {
		t.Fatal("пресс-релиз своими словами склеен по simhash")
	}
	seen := map[int]int{}
	for _, c := range clusters {
		seen[c]++
	}
	if len(clusters) != 14 || len(seen) != 13 {
		t.Fatalf("ожидали 14 новостей в 13 кластерах: %d / %d", len(clusters), len(seen))
	}
}

// Номера кластеров выдаёт хранилище: индекс, прогретый из БД после перезапуска, склеивает перепечатку
// со старым кластером, а Prune забывает новости за окном.
func TestIndexExternalClusters(t *testing.T) {
	at := time.Date(2026, 9, 11, 10, 35, 0, 0, time.UTC)
	ix := NewIndex()
	ix.PutFingerprint("https://news-a.example/key-rate", Simhash(keyRate), at, 41)

	if m := ix.Lookup(Doc{URL: "https://news-a.example/key-rate", Text: keyRate, PublishedAt: at}); !m.SameURL || m.Cluster != 41 {
		t.Fatalf("same url: %+v", m)
	}
	reprint := Doc{URL: "https://news-b.example/1", Text: keyRate[:strings.LastIndex(keyRate, "\n")], PublishedAt: at.Add(time.Hour)}
	if m := ix.Lookup(reprint); !m.Duplicate || m.SameURL || m.Cluster != 41 {
		t.Fatalf("reprint: %+v", m)
	}
	if ix.Len() != 1 {
		t.Fatal("Lookup не должен ничего записывать")
	}
	other := Doc{URL: "https://news-c.example/steel", Text: "Цены на горячекатаный прокат снизились на 4% за месяц. Трейдеры связывают падение со слабым спросом со стороны строителей, производители сокращают отгрузки.", PublishedAt: at}
	if m := ix.Lookup(other); m.Duplicate || m.Cluster != 0 {
		t.Fatalf("new event: %+v", m)
	}
	ix.Put(other, 42)
	// Add после внешних номеров не выдаёт занятый.
	if m := ix.Add(Doc{URL: "https://news-d.example/gold", Text: "Золото подешевело", PublishedAt: at}); m.Cluster != 43 {
		t.Fatalf("add after put: %+v", m)
	}

	ix.Prune(at.Add(time.Minute))
	if ix.Len() != 0 {
		t.Fatalf("после Prune осталось %d", ix.Len())
	}
	if m := ix.Lookup(Doc{URL: "https://news-a.example/key-rate", Text: keyRate, PublishedAt: at}); m.Duplicate {
		t.Fatalf("забытая ссылка: %+v", m)
	}
}
