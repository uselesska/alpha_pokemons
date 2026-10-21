package sources

import (
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

func parseFile(t *testing.T, name string) Feed {
	t.Helper()
	f, err := os.Open(filepath.Join("testdata", name))
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	feed, err := Parse(f)
	if err != nil {
		t.Fatalf("%s: %v", name, err)
	}
	return feed
}

func TestParseRSS2FullText(t *testing.T) {
	feed := parseFile(t, "rss2_fulltext.xml")
	if feed.Format != "rss2" || feed.Title != "Издание А — Финансы" || len(feed.Items) != 3 {
		t.Fatalf("feed: %+v", feed)
	}
	// atom:link rel=self стоит раньше <link> канала, но ссылка канала — на сайт, а не на саму ленту.
	if feed.Link != "https://news-a.example/finance/" {
		t.Fatalf("channel link %q", feed.Link)
	}

	rate := feed.Items[0]
	if rate.GUID != "news-a-7731" || rate.Published != "Fri, 11 Sep 2026 13:35:00 +0300" {
		t.Fatalf("item: %+v", rate)
	}
	if !strings.Contains(rate.Link, "/2026/09/11/key-rate/?utm_source=rss&utm_medium=feed") {
		t.Fatalf("link %q: &amp; должен раскрыться, utm чистит normalize", rate.Link)
	}
	// yandex:full-text важнее description: в нём полный текст статьи.
	if !strings.Contains(rate.Content, "Следующее заседание") || !strings.HasPrefix(rate.Summary, "<p>Совет директоров") {
		t.Fatalf("content/summary: %q / %q", rate.Content, rate.Summary)
	}
	if !slices.Equal(rate.Categories, []string{"Экономика", "Финансы"}) {
		t.Fatalf("categories без повторов: %q", rate.Categories)
	}
	if rate.Author != "editor@news-a.example (Редакция)" {
		t.Fatalf("author %q", rate.Author)
	}

	steel := feed.Items[1]
	// &nbsp; и &laquo; вне CDATA — не XML-сущности, но лента не должна падать.
	if steel.Title != "Цены на горячекатаный прокат снизились\u00a0на 4% за месяц «на фоне слабого спроса»" {
		t.Fatalf("title %q", steel.Title)
	}
	if !strings.Contains(steel.Content, "доменных печей") {
		t.Fatalf("content:encoded: %q", steel.Content)
	}

	// Запись только с заголовком не теряется: решать, что с ней делать, — normalize.
	bare := feed.Items[2]
	if bare.Title == "" || bare.Summary != "" || bare.Content != "" || bare.Link == "" {
		t.Fatalf("title-only item: %+v", bare)
	}
}

func TestParseWindows1251(t *testing.T) {
	feed := parseFile(t, "rss2_cp1251.xml")
	if feed.Title != "Издание Б — Лента новостей" || len(feed.Items) != 4 {
		t.Fatalf("feed: %+v", feed)
	}
	first := feed.Items[0]
	if first.Title != "ЦБ сохранил ключевую ставку на уровне 14%" || first.Published != "Fri, 11 Sep 2026 13:42:00 MSK" {
		t.Fatalf("item: %+v", first)
	}
	if !strings.Contains(first.Summary, "денежно-кредитные условия") {
		t.Fatalf("summary not decoded from windows-1251: %q", first.Summary)
	}
	if first.GUID != "https://news-b.example/news/1048576.html" {
		t.Fatalf("guid %q", first.GUID)
	}
	if feed.Items[2].Published != "" || feed.Items[2].GUID != "" {
		t.Fatalf("item without date and guid: %+v", feed.Items[2])
	}
	if feed.Items[3].Published != "вчера, 15:40" {
		t.Fatalf("raw date kept as is for normalize: %q", feed.Items[3].Published)
	}
}

func TestParseAtom(t *testing.T) {
	feed := parseFile(t, "atom.xml")
	if feed.Format != "atom" || feed.Title != "Издание В — Сырьё" || feed.Link != "https://news-c.example/" || len(feed.Items) != 3 {
		t.Fatalf("feed: %+v", feed)
	}
	brent := feed.Items[0]
	// rel=enclosure — картинка, ссылка на материал — alternate.
	if brent.Link != "https://news-c.example/commodities/brent-0911" {
		t.Fatalf("link %q", brent.Link)
	}
	// published важнее updated.
	if brent.Published != "2026-09-11T08:40:00+03:00" || brent.Author != "Отдел сырьевых рынков" {
		t.Fatalf("item: %+v", brent)
	}
	// type="html": экранированный HTML раскрывается в разметку, которую чистит normalize.
	if !strings.HasPrefix(brent.Content, "<p>Котировки Brent") || brent.Title != "Нефть Brent подорожала на фоне сокращения запасов в&nbsp;США" {
		t.Fatalf("html text: %q / %q", brent.Title, brent.Content)
	}
	if !slices.Equal(brent.Categories, []string{"Нефть", "commodities"}) {
		t.Fatalf("categories: label, иначе term: %q", brent.Categories)
	}

	nickel := feed.Items[1]
	// Нет published — берём updated; type="xhtml" — разметка внутри элемента.
	if nickel.Published != "2026-09-10T16:00:00Z" || nickel.Link != "https://news-c.example/commodities/nickel-0910" {
		t.Fatalf("item: %+v", nickel)
	}
	if !strings.Contains(nickel.Content, "<li>Запасы на складах биржи растут.</li>") {
		t.Fatalf("xhtml content: %q", nickel.Content)
	}
}

func TestParseRSS1(t *testing.T) {
	feed := parseFile(t, "rss1_rdf.xml")
	if feed.Format != "rss1" || feed.Link != "https://news-d.example/" || len(feed.Items) != 2 {
		t.Fatalf("feed: %+v", feed)
	}
	ofz := feed.Items[0]
	if ofz.Published != "2026-09-16T12:30:00+03:00" || ofz.Author != "Анна Облигациева" ||
		!slices.Equal(ofz.Categories, []string{"ОФЗ", "Минфин"}) || ofz.GUID != "https://news-d.example/ofz-0916" {
		t.Fatalf("item: %+v", ofz)
	}
	// Нет <link> — ссылкой служит rdf:about.
	if feed.Items[1].Link != "https://news-d.example/corp-bonds-0915" {
		t.Fatalf("link from rdf:about: %q", feed.Items[1].Link)
	}
}

func TestParseCBRPressReleases(t *testing.T) {
	feed := parseFile(t, "cbr_press.xml")
	if len(feed.Items) != 2 || feed.Link != "https://www.cbr.ru/" {
		t.Fatalf("feed: %+v", feed)
	}
	// Ссылки относительные; guid с isPermaLink="false" ссылкой не считается.
	if feed.Items[0].Link != "/press/pr/?file=11092026_133000key.htm" || feed.Items[0].GUID != "11092026_133000key" {
		t.Fatalf("item: %+v", feed.Items[0])
	}
}

func TestParseRejectsNonFeeds(t *testing.T) {
	for _, tc := range []struct {
		name, body string
		notFeed    bool
	}{
		{"html page", mustRead(t, "not_a_feed.html"), true},
		{"empty", "", true},
		{"json", `{"items":[]}`, true},
		{"truncated", mustRead(t, "truncated.xml"), false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			_, err := Parse(strings.NewReader(tc.body))
			if err == nil {
				t.Fatal("expected error")
			}
			if errors.Is(err, ErrNotFeed) != tc.notFeed {
				t.Fatalf("ErrNotFeed=%v, err=%v", !tc.notFeed, err)
			}
		})
	}
}

func mustRead(t *testing.T, name string) string {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join("testdata", name))
	if err != nil {
		t.Fatal(err)
	}
	return string(raw)
}
