package normalize

import (
	"errors"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
)

var crawledAt = time.Date(2026, 9, 16, 15, 0, 0, 0, time.UTC)

func TestParseDate(t *testing.T) {
	for _, tc := range []struct {
		in, want string // want в UTC, пусто — дату не узнали
	}{
		{"Fri, 11 Sep 2026 13:35:00 +0300", "2026-09-11T10:35:00Z"},
		{"Fri, 11 Sep 2026 13:42:00 MSK", "2026-09-11T10:42:00Z"},   // без подмены Go прочитал бы как UTC
		{"Fri, 11 Sep 2026 13:30:00 GMT+3", "2026-09-11T10:30:00Z"}, // time.Parse дал бы 13:30Z
		{"Fri, 11 Sep 2026 05:00:00 UTC-05:30", "2026-09-11T10:30:00Z"},
		{"Fri, 11 Sep 2026 10:30:00 GMT", "2026-09-11T10:30:00Z"},
		{"Fri, 11 Sep 2026 10:30:00 UTC", "2026-09-11T10:30:00Z"},
		{"Fri, 11 Sep 2026 06:30:00 EDT", "2026-09-11T10:30:00Z"},
		{"Tue, 8 Sep 2026 09:05:00 +0300", "2026-09-08T06:05:00Z"},
		{"Tue, 08 Sep 2026 09:05 +0300", "2026-09-08T06:05:00Z"},
		{"8 Sep 2026 09:05:00 +0300", "2026-09-08T06:05:00Z"},
		{"  Wed,  09 Sep 2026   10:00:00 +0300 ", "2026-09-09T07:00:00Z"},
		{"Thu, 09 Sep 2026 10:00:00 +0300", "2026-09-09T07:00:00Z"}, // день недели не тот — Go его не сверяет
		{"2026-09-16T12:30:00+03:00", "2026-09-16T09:30:00Z"},
		{"2026-09-10T16:00:00Z", "2026-09-10T16:00:00Z"},
		{"2026-09-10T16:00:00.250Z", "2026-09-10T16:00:00.25Z"},
		{"2026-09-16T12:30:00+0300", "2026-09-16T09:30:00Z"},
		{"2026-09-16 12:30:00", "2026-09-16T09:30:00Z"}, // без пояса — московское время
		{"2026-09-15", "2026-09-14T21:00:00Z"},
		{"Fri, 11 Sep 2026 13:42:00 YEKT", ""}, // неизвестный пояс: лучше «нет даты», чем сдвиг на 5 часов
		{"вчера, 15:40", ""},
		{"", ""},
		{"31/12/2026", ""},
	} {
		got, ok := ParseDate(tc.in)
		if tc.want == "" {
			if ok {
				t.Errorf("%q: ожидали отказ, получили %s", tc.in, got)
			}
			continue
		}
		if !ok || got.Format(time.RFC3339Nano) != tc.want {
			t.Errorf("%q: %s ok=%v, want %s", tc.in, got.Format(time.RFC3339Nano), ok, tc.want)
		}
	}
}

func TestCanonicalURL(t *testing.T) {
	base, _ := url.Parse("https://www.cbr.ru/")
	for _, tc := range []struct{ in, want string }{
		{"https://news-a.example/finance/2026/09/11/key-rate/?utm_source=rss&utm_medium=feed&utm_campaign=finance",
			"https://news-a.example/finance/2026/09/11/key-rate/"},
		{"https://news-b.example/news/1048576.html#comments", "https://news-b.example/news/1048576.html"},
		{"HTTPS://News-B.Example:443/news/1?b=2&a=1&from=rss&yclid=42", "https://news-b.example/news/1?a=1&b=2"},
		{"http://news-b.example:8080/x", "http://news-b.example:8080/x"},
		{"https://news-b.example", "https://news-b.example/"},
		{"/press/pr/?file=11092026_133000key.htm", "https://www.cbr.ru/press/pr/?file=11092026_133000key.htm"},
		{"  https://user:pass@news-b.example/x  ", "https://news-b.example/x"},
		{"ftp://news-b.example/x", ""},
		{"javascript:alert(1)", ""},
		{"", ""},
		{"https://", ""},
	} {
		got, err := CanonicalURL(base, tc.in)
		if tc.want == "" {
			if err == nil {
				t.Errorf("%q: ожидали ошибку, получили %q", tc.in, got)
			}
			continue
		}
		if err != nil || got != tc.want {
			t.Errorf("%q: %q %v, want %q", tc.in, got, err, tc.want)
		}
	}
	if _, err := CanonicalURL(nil, "/press/pr/"); err == nil {
		t.Error("относительная ссылка без базы принята")
	}
}

func TestHTMLToText(t *testing.T) {
	for _, tc := range []struct{ in, want string }{
		{"<p>Первый абзац.</p><p>Второй&nbsp;абзац.</p>", "Первый абзац.\nВторой абзац."},
		{"Строка<br>ещё строка<br/><br/>и ещё", "Строка\nещё строка\nи ещё"},
		{"<p>Текст</p><script>track('x')</script><style>p{}</style>", "Текст"},
		{"<ul><li>раз</li><li>два</li></ul>", "раз\nдва"},
		{"«Ёлки» &amp; палки &laquo;тест&raquo;", "«Ёлки» & палки «тест»"},
		{"пере\u00adнос и\u200bневидимый", "перенос иневидимый"},
		{"  обычный   текст \r\n без   разметки ", "обычный текст\nбез разметки"},
		{"<p>   </p>", ""},
		{"", ""},
	} {
		if got := HTMLToText(tc.in); got != tc.want {
			t.Errorf("%q: %q, want %q", tc.in, got, tc.want)
		}
	}
}

func TestDetectLang(t *testing.T) {
	for in, want := range map[string]string{
		"ЦБ сохранил ключевую ставку":            "ru",
		"Нефть Brent подорожала":                 "ru",
		"Gold hits record high":                  "en",
		"14,00% 2026":                            "",
		"ОФЗ-ПД 26238 (RU000A1038V6) разместили": "ru",
	} {
		if got := DetectLang(in); got != want {
			t.Errorf("%q: %q, want %q", in, got, want)
		}
	}
}

// normalizeFeed — сохранённая лента целиком через normalize; ключ — заголовок.
func normalizeFeed(t *testing.T, name string) map[string]News {
	t.Helper()
	f, err := os.Open(filepath.Join("..", "sources", "testdata", name))
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	feed, err := sources.Parse(f)
	if err != nil {
		t.Fatal(err)
	}
	base, err := url.Parse(feed.Link)
	if err != nil {
		t.Fatal(err)
	}
	out := map[string]News{}
	for _, it := range feed.Items {
		n, err := Item("test", base, it, crawledAt)
		if err != nil {
			t.Fatalf("%s: %q: %v", name, it.Title, err)
		}
		if n.PublishedAt.Location() != time.UTC {
			t.Fatalf("%q: дата не в UTC", n.Title)
		}
		out[n.Title] = n
	}
	return out
}

func TestNormalizeSavedFeeds(t *testing.T) {
	a := normalizeFeed(t, "rss2_fulltext.xml")
	rate := a["Банк России сохранил ключевую ставку на уровне 14% годовых"]
	if rate.URL != "https://news-a.example/finance/2026/09/11/key-rate/" || rate.Lang != "ru" || rate.DateGuessed {
		t.Fatalf("rate: %+v", rate)
	}
	if !strings.HasPrefix(rate.Text, "Совет директоров") || strings.Contains(rate.Text, "adsQueue") || strings.Count(rate.Text, "\n") != 2 {
		t.Fatalf("полный текст без скрипта, три абзаца: %q", rate.Text)
	}
	if _, ok := a["Цены на горячекатаный прокат снизились на 4% за месяц «на фоне слабого спроса»"]; !ok {
		t.Fatalf("неразрывный пробел в заголовке не заменён: %v", keys(a))
	}
	if bare := a["Правительство продлило льготную ипотеку для семей с детьми"]; bare.Text != "" || bare.URL == "" {
		t.Fatalf("запись только с заголовком: %+v", bare)
	}

	b := normalizeFeed(t, "rss2_cp1251.xml")
	if got := b["ЦБ сохранил ключевую ставку на уровне 14%"]; got.PublishedAt != time.Date(2026, 9, 11, 10, 42, 0, 0, time.UTC) ||
		got.URL != "https://news-b.example/news/1048576.html" || strings.Contains(got.Text, "<br>") {
		t.Fatalf("MSK и якорь: %+v", got)
	}
	for _, title := range []string{"Экспортёры увеличили продажу валютной выручки", "Импортёры заранее закупают валюту перед сезоном"} {
		if got := b[title]; !got.DateGuessed || !got.PublishedAt.Equal(crawledAt) {
			t.Fatalf("нет даты или «вчера, 15:40» → время обхода с пометкой: %+v", got)
		}
	}

	cbr := normalizeFeed(t, "cbr_press.xml")
	if got := cbr["Банк России принял решение сохранить ключевую ставку на уровне 14,00% годовых"]; got.URL != "https://www.cbr.ru/press/pr/?file=11092026_133000key.htm" ||
		got.PublishedAt != time.Date(2026, 9, 11, 10, 30, 0, 0, time.UTC) || got.GUID != "11092026_133000key" {
		t.Fatalf("относительная ссылка и GMT+3: %+v", got)
	}

	atomFeed := normalizeFeed(t, "atom.xml")
	if got := atomFeed["Нефть Brent подорожала на фоне сокращения запасов в США"]; !strings.Contains(got.Text, "ОПЕК+") || got.Categories[0] != "Нефть" {
		t.Fatalf("atom html: %+v", got)
	}
	if got := atomFeed["Никель дешевеет третью неделю подряд"]; got.Text != "Цены на никель на Лондонской бирже металлов снизились до минимума с весны.\nЗапасы на складах биржи растут.\nСпрос со стороны производителей батарей слабее прогнозов." {
		t.Fatalf("atom xhtml: %q", got.Text)
	}
	if got := atomFeed["Gold hits record high as central banks keep buying"]; got.Lang != "en" {
		t.Fatalf("lang: %+v", got)
	}

	rdf := normalizeFeed(t, "rss1_rdf.xml")
	if got := rdf["Корпоративные заёмщики возвращаются на рынок облигаций"]; got.PublishedAt != time.Date(2026, 9, 14, 21, 0, 0, 0, time.UTC) {
		t.Fatalf("dc:date без времени — полночь по Москве: %+v", got)
	}
}

func TestNormalizeRejectsUnusableItems(t *testing.T) {
	base, _ := url.Parse("https://news-a.example/")
	if _, err := Item("s", base, sources.Item{Link: "https://news-a.example/1", Summary: "<p> </p>"}, crawledAt); !errors.Is(err, ErrEmpty) {
		t.Fatalf("пустая запись: %v", err)
	}
	if _, err := Item("s", base, sources.Item{Title: "Без ссылки"}, crawledAt); !errors.Is(err, ErrNoURL) {
		t.Fatalf("без ссылки: %v", err)
	}
	if _, err := Item("s", nil, sources.Item{Title: "Относительная", Link: "/x"}, crawledAt); !errors.Is(err, ErrNoURL) {
		t.Fatalf("относительная без базы: %v", err)
	}

	// Заголовка нет — берём первую строку текста, длинную режем по слову.
	long := strings.Repeat("слово ", 60)
	n, err := Item("s", base, sources.Item{Link: "/2", Summary: "<p>" + long + "</p><p>Второй абзац</p>"}, crawledAt)
	if err != nil || !strings.HasSuffix(n.Title, "слово…") || len([]rune(n.Title)) > maxTitle+1 {
		t.Fatalf("заголовок из текста: %q %v", n.Title, err)
	}

	// Дата из будущего — почти всегда перепутанный пояс; не даём новости висеть первой в ленте.
	n, err = Item("s", base, sources.Item{Title: "Из будущего", Link: "/3", Published: "Thu, 17 Sep 2026 15:00:00 +0300"}, crawledAt)
	if err != nil || !n.DateGuessed || !n.PublishedAt.Equal(crawledAt) {
		t.Fatalf("дата из будущего: %+v %v", n, err)
	}
	n, _ = Item("s", base, sources.Item{Title: "Почти сейчас", Link: "/4", Published: "Wed, 16 Sep 2026 18:30:00 +0300"}, crawledAt)
	if n.DateGuessed {
		t.Fatalf("расхождение в пределах futureSkew допустимо: %+v", n)
	}
}

func keys(m map[string]News) []string {
	var out []string
	for k := range m {
		out = append(out, k)
	}
	return out
}
