package normalize

import (
	"strings"

	"golang.org/x/net/html"
	"golang.org/x/net/html/atom"
)

// HTMLToText — текст из HTML-фрагмента ленты: сущности раскрыты, скрипты и стили выброшены,
// блочные теги дают перевод строки, пробелы внутри абзаца схлопнуты. Обычный текст проходит без изменений.
func HTMLToText(s string) string {
	if strings.TrimSpace(s) == "" {
		return ""
	}
	nodes, err := html.ParseFragment(strings.NewReader(s), &html.Node{Type: html.ElementNode, DataAtom: atom.Body, Data: "body"})
	if err != nil {
		return cleanLines(s)
	}
	var b strings.Builder
	var walk func(*html.Node)
	walk = func(n *html.Node) {
		switch n.Type {
		case html.TextNode:
			b.WriteString(n.Data)
		case html.ElementNode:
			switch n.DataAtom {
			case atom.Script, atom.Style, atom.Noscript, atom.Iframe, atom.Template:
				return
			case atom.Br:
				b.WriteByte('\n')
				return
			}
		}
		for c := n.FirstChild; c != nil; c = c.NextSibling {
			walk(c)
		}
		if n.Type == html.ElementNode && blockTags[n.DataAtom] {
			b.WriteByte('\n')
		}
	}
	for _, n := range nodes {
		walk(n)
	}
	return cleanLines(b.String())
}

var blockTags = map[atom.Atom]bool{
	atom.P: true, atom.Div: true, atom.Li: true, atom.Ul: true, atom.Ol: true, atom.Blockquote: true,
	atom.H1: true, atom.H2: true, atom.H3: true, atom.H4: true, atom.H5: true, atom.H6: true,
	atom.Tr: true, atom.Table: true, atom.Section: true, atom.Article: true, atom.Figure: true, atom.Figcaption: true,
}

// invisible — символы, которые ломают поиск и дедуп, но не видны читателю.
var invisible = strings.NewReplacer(
	"\u00a0", " ", // неразрывный пробел
	"\u00ad", "", // мягкий перенос
	"\u200b", "", "\u200c", "", "\u200d", "", "\ufeff", "",
	"\r\n", "\n", "\r", "\n",
)

// cleanLines схлопывает пробелы внутри строк и убирает пустые строки.
func cleanLines(s string) string {
	var out []string
	for _, line := range strings.Split(invisible.Replace(s), "\n") {
		if line = strings.Join(strings.Fields(line), " "); line != "" {
			out = append(out, line)
		}
	}
	return strings.Join(out, "\n")
}
