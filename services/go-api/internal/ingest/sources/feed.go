// Package sources — адаптеры источников новостей. RSS 2.0, RSS 1.0 (RDF) и Atom разбираются одним парсером,
// поэтому новая лента подключается строкой в config/sources.yaml, а не кодом.
//
// Парсер только достаёт поля как они есть в ленте (HTML, даты строкой, относительные ссылки).
// Очистка, дата в UTC и канонический URL — в ingest/normalize.
package sources

import (
	"encoding/xml"
	"errors"
	"fmt"
	"io"
	"strings"

	"golang.org/x/net/html/charset"
)

// Item — запись ленты без обработки.
type Item struct {
	GUID       string
	Title      string
	Link       string // может быть относительной — разрешается относительно Feed.Link
	Summary    string // description / summary: обычно лид, часто с HTML
	Content    string // полный текст, если лента его отдаёт: content:encoded, yandex:full-text, atom:content
	Published  string // дата строкой как в ленте; пусто — даты нет
	Author     string
	Categories []string
}

// Feed — разобранная лента.
type Feed struct {
	Format string // rss2 | rss1 | atom
	Title  string
	Link   string // сайт источника
	Items  []Item
	Next   string // explicit rel=next pagination, if provided by the publisher
}

// ErrNotFeed — по адресу ленты пришёл не RSS/Atom (часто HTML-страница после переезда ленты).
var ErrNotFeed = errors.New("not an RSS/Atom feed")

// Parse разбирает ленту. Кодировка берётся из XML-пролога (windows-1251 у части русских изданий),
// HTML-сущности вроде &nbsp; вне CDATA не роняют разбор. Обрезанная или битая лента — ошибка целиком:
// планировщик повторит обход, а не сохранит половину.
func Parse(r io.Reader) (Feed, error) {
	d := xml.NewDecoder(r)
	d.CharsetReader = charset.NewReaderLabel
	// Нестрогий режим + таблица HTML-сущностей. AutoClose не включаем: в нём <link> считается пустым тегом
	// и RSS-ссылка теряется.
	d.Strict = false
	d.Entity = xml.HTMLEntity

	for {
		tok, err := d.Token()
		if err == io.EOF {
			return Feed{}, ErrNotFeed
		}
		if err != nil {
			return Feed{}, fmt.Errorf("feed: %w", err)
		}
		start, ok := tok.(xml.StartElement)
		if !ok {
			continue
		}
		switch strings.ToLower(start.Name.Local) {
		case "rss":
			var doc rssDoc
			if err := d.DecodeElement(&doc, &start); err != nil {
				return Feed{}, fmt.Errorf("rss: %w", err)
			}
			return doc.Channel.feed("rss2", doc.Channel.Items), nil
		case "rdf":
			var doc rdfDoc
			if err := d.DecodeElement(&doc, &start); err != nil {
				return Feed{}, fmt.Errorf("rdf: %w", err)
			}
			return doc.Channel.feed("rss1", doc.Items), nil
		case "feed":
			var doc atomFeed
			if err := d.DecodeElement(&doc, &start); err != nil {
				return Feed{}, fmt.Errorf("atom: %w", err)
			}
			return doc.feed(), nil
		default:
			return Feed{}, ErrNotFeed
		}
	}
}

// link — и RSS-овский <link>текст</link>, и <atom:link href rel/>: у них одно локальное имя.
type link struct {
	Href string `xml:"href,attr"`
	Rel  string `xml:"rel,attr"`
	Type string `xml:"type,attr"`
	Text string `xml:",chardata"`
}

// pickLink — ссылка на страницу материала: текст RSS-ссылки, иначе alternate из Atom.
func pickLink(links []link) string {
	for _, l := range links {
		if s := strings.TrimSpace(l.Text); s != "" {
			return s
		}
	}
	for _, l := range links {
		if (l.Rel == "" || l.Rel == "alternate") && strings.TrimSpace(l.Href) != "" {
			return strings.TrimSpace(l.Href)
		}
	}
	return ""
}

type rssDoc struct {
	Channel rssChannel `xml:"channel"`
}

type rdfDoc struct {
	Channel rssChannel `xml:"channel"`
	Items   []rssItem  `xml:"item"` // в RSS 1.0 записи — соседи channel, а не его дети
}

type rssChannel struct {
	Title string    `xml:"title"`
	Links []link    `xml:"link"`
	Items []rssItem `xml:"item"`
}

func (c rssChannel) feed(format string, items []rssItem) Feed {
	f := Feed{Format: format, Title: strings.TrimSpace(c.Title), Link: pickLink(c.Links)}
	f.Next = nextLink(c.Links)
	for _, it := range items {
		f.Items = append(f.Items, it.item())
	}
	return f
}

type rssGUID struct {
	IsPermaLink string `xml:"isPermaLink,attr"`
	Value       string `xml:",chardata"`
}

type rssItem struct {
	Title       string   `xml:"title"`
	Links       []link   `xml:"link"`
	GUID        rssGUID  `xml:"guid"`
	About       string   `xml:"about,attr"` // rdf:about в RSS 1.0
	Description string   `xml:"description"`
	Encoded     string   `xml:"encoded"`   // content:encoded
	FullText    string   `xml:"full-text"` // yandex:full-text
	PubDate     string   `xml:"pubDate"`
	Date        string   `xml:"date"` // dc:date
	Author      string   `xml:"author"`
	Creator     string   `xml:"creator"` // dc:creator
	Categories  []string `xml:"category"`
	Subjects    []string `xml:"subject"` // dc:subject
}

func (it rssItem) item() Item {
	guid := strings.TrimSpace(it.GUID.Value)
	out := Item{
		GUID:       firstNonEmpty(guid, it.About),
		Title:      strings.TrimSpace(it.Title),
		Link:       pickLink(it.Links),
		Summary:    strings.TrimSpace(it.Description),
		Content:    strings.TrimSpace(firstNonEmpty(it.FullText, it.Encoded)),
		Published:  strings.TrimSpace(firstNonEmpty(it.PubDate, it.Date)),
		Author:     strings.TrimSpace(firstNonEmpty(it.Creator, it.Author)),
		Categories: cleanList(append(it.Categories, it.Subjects...)),
	}
	// guid без isPermaLink="false" по спецификации RSS 2.0 — ссылка на материал.
	if out.Link == "" && it.GUID.IsPermaLink != "false" && strings.HasPrefix(guid, "http") {
		out.Link = guid
	}
	if out.Link == "" && strings.HasPrefix(it.About, "http") {
		out.Link = it.About
	}
	return out
}

type atomFeed struct {
	Title   atomText    `xml:"title"`
	Links   []link      `xml:"link"`
	Entries []atomEntry `xml:"entry"`
}

// atomText: type="text" и "html" — HTML строкой в chardata, type="xhtml" — разметка внутри элемента.
type atomText struct {
	Type  string `xml:"type,attr"`
	Text  string `xml:",chardata"`
	Inner string `xml:",innerxml"`
}

func (t atomText) String() string {
	if t.Type == "xhtml" {
		return strings.TrimSpace(t.Inner)
	}
	return strings.TrimSpace(t.Text)
}

type atomEntry struct {
	ID        string   `xml:"id"`
	Title     atomText `xml:"title"`
	Links     []link   `xml:"link"`
	Published string   `xml:"published"`
	Updated   string   `xml:"updated"`
	Summary   atomText `xml:"summary"`
	Content   atomText `xml:"content"`
	Authors   []struct {
		Name string `xml:"name"`
	} `xml:"author"`
	Categories []struct {
		Term  string `xml:"term,attr"`
		Label string `xml:"label,attr"`
	} `xml:"category"`
}

func (a atomFeed) feed() Feed {
	f := Feed{Format: "atom", Title: a.Title.String(), Link: pickLink(a.Links)}
	f.Next = nextLink(a.Links)
	for _, e := range a.Entries {
		it := Item{
			GUID:      strings.TrimSpace(e.ID),
			Title:     e.Title.String(),
			Link:      pickLink(e.Links),
			Summary:   e.Summary.String(),
			Content:   e.Content.String(),
			Published: strings.TrimSpace(firstNonEmpty(e.Published, e.Updated)),
		}
		if len(e.Authors) > 0 {
			it.Author = strings.TrimSpace(e.Authors[0].Name)
		}
		var cats []string
		for _, c := range e.Categories {
			cats = append(cats, firstNonEmpty(c.Label, c.Term))
		}
		it.Categories = cleanList(cats)
		f.Items = append(f.Items, it)
	}
	return f
}

func nextLink(links []link) string {
	for _, l := range links {
		if strings.EqualFold(l.Rel, "next") {
			return strings.TrimSpace(l.Href)
		}
	}
	return ""
}

func firstNonEmpty(values ...string) string {
	for _, v := range values {
		if strings.TrimSpace(v) != "" {
			return v
		}
	}
	return ""
}

func cleanList(in []string) []string {
	var out []string
	seen := map[string]bool{}
	for _, s := range in {
		s = strings.TrimSpace(s)
		if s != "" && !seen[s] {
			seen[s] = true
			out = append(out, s)
		}
	}
	return out
}
