package storage

import (
	"context"
	"slices"
	"testing"
	"time"
	"unicode/utf8"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/snapshot"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/testdb"
)

// Снапшот: выгрузка из одной БД и загрузка в чистую дают те же новости с теми же id, кластерами и очередью
// обогащения; повторная загрузка ничего не дублирует.
func TestSnapshotRoundTripPostgres(t *testing.T) {
	ctx := context.Background()
	at := time.Date(2026, 9, 11, 14, 0, 0, 0, time.UTC)
	a := sources.Source{ID: "news_a", Name: "А", Publisher: "Издание А", Kind: sources.KindMedia, URL: "https://news-a.example/rss", Lang: "ru", Enabled: true}
	b := sources.Source{ID: "news_b", Name: "Б", Publisher: "Издание Б", Kind: sources.KindMedia, URL: "https://news-b.example/rss", Enabled: true}

	src := News{DB: testdb.New(t, "0005_news.up.sql")}
	if _, err := src.SyncSources(ctx, []sources.Source{a, b}); err != nil {
		t.Fatal(err)
	}
	p := ingest.NewPipeline(src)
	for _, f := range []struct {
		s    sources.Source
		file string
	}{{a, "rss2_fulltext.xml"}, {b, "rss2_cp1251.xml"}} {
		if _, err := p.Save(ctx, f.s, savedFeed(t, f.file), at); err != nil {
			t.Fatal(err)
		}
	}
	srcs, news, err := src.Snapshot(ctx, at.AddDate(0, 0, -30))
	if err != nil {
		t.Fatal(err)
	}
	if len(news) != 7 || len(srcs) != 2 || srcs[0].Publisher != "Издание А" {
		t.Fatalf("выгрузка: %d новостей, источники %+v", len(news), srcs)
	}
	for _, n := range news {
		if utf8.RuneCountInString(n.Lead) > snapshot.LeadMaxChars+1 || n.PublishedAt.Location() != time.UTC {
			t.Fatalf("анонс %d символов: %+v", utf8.RuneCountInString(n.Lead), n)
		}
	}
	dir := t.TempDir()
	if err := snapshot.Write(dir, snapshot.Manifest{GeneratedAt: at, Since: at.AddDate(0, 0, -30), Sources: srcs}, news); err != nil {
		t.Fatal(err)
	}
	m, read, err := snapshot.Read(dir)
	if err != nil {
		t.Fatal(err)
	}

	// Чистая БД: в конфиге только издание А, издание Б приходит из снапшота выключенным.
	dst := News{DB: testdb.New(t, "0005_news.up.sql")}
	if _, err := dst.SyncSources(ctx, []sources.Source{a}); err != nil {
		t.Fatal(err)
	}
	var snapSources []sources.Source
	for _, s := range m.Sources {
		snapSources = append(snapSources, ingest.SourceOf(s))
	}
	if err := dst.EnsureSources(ctx, snapSources); err != nil {
		t.Fatal(err)
	}
	read = append(read, snapshot.News{ID: "news_a_000000000000", SourceID: "news_a", URL: "https://news-a.example/forged",
		Title: "Подделка", PublishedAt: at})
	st, err := ingest.NewPipeline(dst).ImportSnapshot(ctx, m, read, at)
	if err != nil || st.New != 7 || st.Duplicates != 1 || st.Rejected != 1 {
		t.Fatalf("загрузка: %+v %v", st, err)
	}
	ids := func(db News) []string {
		rows, err := db.DB.Query(ctx, `SELECT id FROM news ORDER BY id`)
		if err != nil {
			t.Fatal(err)
		}
		defer rows.Close()
		var out []string
		for rows.Next() {
			var id string
			_ = rows.Scan(&id)
			out = append(out, id)
		}
		return out
	}
	if !slices.Equal(ids(src), ids(dst)) {
		t.Fatalf("id разошлись:\n%v\n%v", ids(src), ids(dst))
	}
	var jobs, clusters int
	var enabledB bool
	if err := dst.DB.QueryRow(ctx, `SELECT (SELECT count(*) FROM enrichment_jobs), (SELECT count(*) FROM event_clusters),
		(SELECT enabled FROM ingest_sources WHERE id = 'news_b')`).Scan(&jobs, &clusters, &enabledB); err != nil {
		t.Fatal(err)
	}
	if jobs != 6 || clusters != 6 || enabledB {
		t.Fatalf("jobs=%d clusters=%d news_b enabled=%v", jobs, clusters, enabledB)
	}
	if n, err := dst.CountNews(ctx); err != nil || n != 7 {
		t.Fatalf("CountNews %d %v", n, err)
	}
	if st, err := ingest.NewPipeline(dst).ImportSnapshot(ctx, m, read[:7], at); err != nil || st.Known != 7 || st.New != 0 {
		t.Fatalf("повторная загрузка: %+v %v", st, err)
	}
}
