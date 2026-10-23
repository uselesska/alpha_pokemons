package sources

import (
	"strings"
	"testing"
)

func TestFeedNextPage(t *testing.T) {
	for _, doc := range []string{
		`<rss xmlns:atom="http://www.w3.org/2005/Atom"><channel><link>https://example.com/</link><atom:link rel="next" href="?page=2"/></channel></rss>`,
		`<feed xmlns="http://www.w3.org/2005/Atom"><title>News</title><link rel="alternate" href="https://example.com/"/><link rel="next" href="?page=2"/></feed>`,
	} {
		feed, err := Parse(strings.NewReader(doc))
		if err != nil || feed.Next != "?page=2" || feed.Link != "https://example.com/" {
			t.Fatalf("pagination: %+v %v", feed, err)
		}
	}
}
