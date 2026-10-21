package ingest

import (
	"context"
	"os"
	"path/filepath"
	"regexp"
	"testing"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
)

func savedFeed(t *testing.T, name string) sources.Feed {
	t.Helper()
	f, err := os.Open(filepath.Join("sources", "testdata", name))
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	feed, err := sources.Parse(f)
	if err != nil {
		t.Fatal(err)
	}
	return feed
}

// Конвейер на сохранённых лентах: новость о ставке из издания Б — перепечатка новости из издания А,
// даже если между обходами ингест перезапустился (индекс дедупа прогревается из хранилища).
func TestPipelineSavedFeeds(t *testing.T) {
	ctx := context.Background()
	at := time.Date(2026, 9, 11, 14, 0, 0, 0, time.UTC)
	repo := &MemoryRepo{}
	a := sources.Source{ID: "news_a", Kind: sources.KindMedia, URL: "https://news-a.example/rss"}
	b := sources.Source{ID: "news_b", Kind: sources.KindMedia, URL: "https://news-b.example/rss"}
	cbr := sources.Source{ID: "cbr_press", Kind: sources.KindRegulator, URL: "https://www.cbr.ru/rss/RssPress"}

	first := NewPipeline(repo)
	st, err := first.Save(ctx, a, savedFeed(t, "rss2_fulltext.xml"), at)
	if err != nil {
		t.Fatal(err)
	}
	if st != (Stats{Items: 3, New: 3}) {
		t.Fatalf("первый обход: %+v", st)
	}
	// Повторный обход той же ленты ничего не добавляет.
	if st, err = first.Save(ctx, a, savedFeed(t, "rss2_fulltext.xml"), at.Add(15*time.Minute)); err != nil || st != (Stats{Items: 3, Known: 3}) {
		t.Fatalf("повтор: %+v %v", st, err)
	}

	restarted := NewPipeline(repo)
	if err := restarted.Warm(ctx, at); err != nil {
		t.Fatal(err)
	}
	st, err = restarted.Save(ctx, b, savedFeed(t, "rss2_cp1251.xml"), at.Add(30*time.Minute))
	if err != nil {
		t.Fatal(err)
	}
	if st != (Stats{Items: 4, New: 4, Duplicates: 1}) {
		t.Fatalf("издание Б: %+v", st)
	}
	if _, err := restarted.Save(ctx, cbr, savedFeed(t, "cbr_press.xml"), at.Add(time.Hour)); err != nil {
		t.Fatal(err)
	}

	byTitle := map[string]Record{}
	for _, r := range repo.Records {
		byTitle[r.News.Title] = r
	}
	rateA := byTitle["Банк России сохранил ключевую ставку на уровне 14% годовых"]
	rateB := byTitle["ЦБ сохранил ключевую ставку на уровне 14%"]
	press := byTitle["Банк России принял решение сохранить ключевую ставку на уровне 14,00% годовых"]
	if rateA.Cluster == 0 || rateB.Cluster != rateA.Cluster || rateB.Distance == 0 {
		t.Fatalf("перепечатка не склеилась: %+v / %+v", rateA, rateB)
	}
	if press.Cluster == rateA.Cluster || press.Priority != PriorityRegulator || rateA.Priority != PriorityMedia {
		t.Fatalf("пресс-релиз: %+v", press)
	}
	// На обогащение — только первая новость кластера: перепечатка не тратит бюджет LLM.
	if len(repo.Enqueued) != len(repo.Records)-1 {
		t.Fatalf("в очереди %d из %d", len(repo.Enqueued), len(repo.Records))
	}
	for _, id := range repo.Enqueued {
		if id == rateB.ID {
			t.Fatal("перепечатка поставлена на обогащение")
		}
	}
	// Относительная ссылка ЦБ разрешена от сайта из ленты, id — от канонической ссылки.
	if press.News.URL != "https://www.cbr.ru/press/pr/?file=11092026_133000key.htm" ||
		!regexp.MustCompile(`^cbr_press_[0-9a-f]{12}$`).MatchString(press.ID) || press.ID != NewsID("cbr_press", press.News.URL) {
		t.Fatalf("ссылка и id: %s %s", press.News.URL, press.ID)
	}
}

func TestPipelineRejectsBrokenItems(t *testing.T) {
	feed := sources.Feed{Items: []sources.Item{
		{Title: "Без ссылки", Summary: "текст"},
		{Link: "https://a.example/1"},
		{Title: "Нормальная", Link: "/news/2", Published: "2026-09-11T10:00:00+03:00"},
	}}
	repo := &MemoryRepo{}
	src := sources.Source{ID: "a", Kind: sources.KindMedia, URL: "https://a.example/rss"}
	st, err := NewPipeline(repo).Save(context.Background(), src, feed, time.Date(2026, 9, 11, 12, 0, 0, 0, time.UTC))
	if err != nil || st != (Stats{Items: 3, Rejected: 2, New: 1}) {
		t.Fatalf("%+v %v", st, err)
	}
	if repo.Records[0].News.URL != "https://a.example/news/2" {
		t.Fatalf("относительная ссылка от адреса ленты: %s", repo.Records[0].News.URL)
	}
}
