package storage

import (
	"context"
	"encoding/json"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mlinput"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/newsparser"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/testdb"
)

func reprintParser(t *testing.T) (*pgxpool.Pool, *Parser, newsparser.Record, newsparser.Record) {
	t.Helper()
	db := testdb.New(t, "0003_auth.up.sql", "0004_analyses.up.sql", "0005_news.up.sql", "0006_agent.up.sql", "0009_recommendations.up.sql", "0010_parser_metadata.up.sql", "0012_news_and_chat.up.sql")
	now := time.Now().UTC().Truncate(time.Second)
	srcs := []sources.Source{
		{ID: "orig", Name: "Original", Publisher: "Original", Kind: sources.KindRegulator, URL: "https://original.example/feed", Enabled: true},
		{ID: "copy", Name: "Reprint", Publisher: "Reprint", Kind: sources.KindMedia, URL: "https://reprint.example/feed", Enabled: true},
	}
	if _, err := (News{DB: db}).SyncSources(t.Context(), srcs); err != nil {
		t.Fatal(err)
	}
	store, err := OpenParser(t.Context(), db, now.Add(-24*time.Hour))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if err := store.Close(); err != nil {
			t.Error(err)
		}
	})
	records := make([]newsparser.Record, 0, 2)
	for i, src := range srcs {
		link := strings.Replace(src.URL, "/feed", "/article", 1)
		r := newsparser.Record{ID: ingest.NewsID(src.ID, link), SourceID: src.ID, URL: link,
			Title:       "Банк России принял решение по ключевой ставке",
			Body:        "Совет директоров Банка России принял решение сохранить ключевую ставку на уровне 15 процентов годовых.",
			PublishedAt: now.Add(time.Duration(i) * time.Minute), FetchedAt: now, TextOrigin: "article", Lang: "ru"}
		store.Put(r)
		records = append(records, r)
	}
	if err := store.Save(); err != nil {
		t.Fatal(err)
	}
	return db, store, records[0], records[1]
}

func TestRevisedReprintBecomesIndependentAndQueuesRequestedContexts(t *testing.T) {
	db, store, original, copy := reprintParser(t)
	ctx := t.Context()
	var originalCluster, originalVersion int64
	if err := db.QueryRow(ctx, `SELECT n.cluster_id,h.version_id FROM news n JOIN news_input_heads h ON h.source_news_id=n.id WHERE n.id=$1`, original.ID).
		Scan(&originalCluster, &originalVersion); err != nil {
		t.Fatal(err)
	}
	repo := Recommendations{DB: db}
	profile, err := repo.SaveCompanyProfile(ctx, "U_1", "1.0", json.RawMessage(`{"company_id":"U_1"}`))
	if err != nil {
		t.Fatal(err)
	}
	for _, role := range []string{"cfo", "ceo"} {
		if _, err := repo.Enqueue(ctx, originalVersion, profile, "U_1", role, "fulltext-role-alfa/2"); err != nil {
			t.Fatal(err)
		}
	}
	// A demo card can have a source URL and profile but no recommendation job.
	if _, err := repo.SaveCompanyProfile(ctx, "U_2", "1.0", json.RawMessage(`{"company_id":"U_2"}`)); err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(ctx, `INSERT INTO agent_traces(id,purpose,company_id,role,status,outcome,finished_at)
		VALUES('tr_reprint_demo','feed','U_2','cfo','completed','relevant',now())`); err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(ctx, `INSERT INTO insights(id,company_id,role,card) VALUES('ins_reprint_demo','U_2','cfo',
		jsonb_build_object('id','ins_reprint_demo','company_id','U_2','role','cfo','schema_version','1.0',
		'trace_id','tr_reprint_demo','created_at',now(),'impact',jsonb_build_object('direction','neutral','score',0),
		'event',jsonb_build_object('published_at',now()),'sources',jsonb_build_array(jsonb_build_object('url',$1::text))))`, original.URL); err != nil {
		t.Fatal(err)
	}
	copy.Body = strings.Replace(copy.Body, "15", "14", 1)
	if result := store.Put(copy); result != "updated" {
		t.Fatal(result)
	}
	if err := store.Save(); err != nil {
		t.Fatal(err)
	}
	var cluster int64
	var duplicate bool
	var visible int
	if err := db.QueryRow(ctx, `SELECT n.cluster_id,n.is_duplicate,(SELECT count(*) FROM current_news_inputs WHERE source_news_id=n.id) FROM news n WHERE n.id=$1`, copy.ID).
		Scan(&cluster, &duplicate, &visible); err != nil || cluster == originalCluster || duplicate || visible != 1 {
		t.Fatalf("revised reprint suppressed: cluster=%d duplicate=%v visible=%d err=%v", cluster, duplicate, visible, err)
	}
	var jobs, cfo, ceo int
	if err := db.QueryRow(ctx, `SELECT count(*),count(*) FILTER(WHERE role='cfo'),count(*) FILTER(WHERE role='ceo')
		FROM recommendation_jobs WHERE news_input_version_id=(SELECT version_id FROM news_input_heads WHERE source_news_id=$1)
		AND status='queued' AND from_correction AND pipeline_version='fulltext-role-alfa/2'`, copy.ID).Scan(&jobs, &cfo, &ceo); err != nil || jobs != 3 || cfo != 2 || ceo != 1 {
		t.Fatalf("missing requested contexts: jobs=%d cfo=%d ceo=%d err=%v", jobs, cfo, ceo, err)
	}
	var count, sourcesCount int
	if err := db.QueryRow(ctx, `SELECT news_count,sources_count FROM event_clusters WHERE id=$1`, originalCluster).Scan(&count, &sourcesCount); err != nil || count != 1 || sourcesCount != 1 {
		t.Fatalf("old cluster statistics: %d %d %v", count, sourcesCount, err)
	}
	// Another fetch must neither split again nor create more versions/jobs.
	copy.FetchedAt = copy.FetchedAt.Add(time.Hour)
	store.Put(copy)
	if err := store.Save(); err != nil {
		t.Fatal(err)
	}
	var versions, clusters int
	if err := db.QueryRow(ctx, `SELECT (SELECT count(*) FROM news_input_versions),(SELECT count(*) FROM event_clusters),(SELECT count(*) FROM recommendation_jobs)`).
		Scan(&versions, &clusters, &jobs); err != nil || versions != 3 || clusters != 2 || jobs != 5 {
		t.Fatalf("repeat created duplicates: versions=%d clusters=%d jobs=%d err=%v", versions, clusters, jobs, err)
	}
}

func TestParserMetadataUpdatesPersistAndVersionOnlyMLChanges(t *testing.T) {
	db, store, _, copy := reprintParser(t)
	ctx := context.Background()
	copy.Author, copy.Categories = "Corrected author", []string{"updated"}
	copy.ResolvedURL = "https://reprint.example/redirected"
	store.Put(copy)
	if err := store.Save(); err != nil {
		t.Fatal(err)
	}
	var author, resolved string
	var categories []string
	var duplicate bool
	if err := db.QueryRow(ctx, `SELECT author,categories,resolved_url,is_duplicate FROM news WHERE id=$1`, copy.ID).
		Scan(&author, &categories, &resolved, &duplicate); err != nil || author != copy.Author || !slices.Equal(categories, copy.Categories) || resolved != copy.ResolvedURL || !duplicate {
		t.Fatalf("metadata was lost or unnecessarily split: %s %v %s duplicate=%v err=%v", author, categories, resolved, duplicate, err)
	}
	var payload []byte
	if err := db.QueryRow(ctx, `SELECT payload FROM news_input_versions WHERE id=(SELECT version_id FROM news_input_heads WHERE source_news_id=$1)`, copy.ID).Scan(&payload); err != nil {
		t.Fatal(err)
	}
	var input mlinput.News
	if err := json.Unmarshal(payload, &input); err != nil || input.Author != copy.Author || !slices.Equal(input.Categories, copy.Categories) {
		t.Fatalf("metadata missing from ML version: %+v %v", input, err)
	}
	copy.ResolvedURL = "https://reprint.example/new-redirect"
	store.Put(copy)
	if err := store.Save(); err != nil {
		t.Fatal(err)
	}
	var versions int
	if err := db.QueryRow(ctx, `SELECT count(*) FROM news_input_versions WHERE source_news_id=$1`, copy.ID).Scan(&versions); err != nil || versions != 2 {
		t.Fatalf("redirect-only change created an ML version: %d %v", versions, err)
	}
	if err := db.QueryRow(ctx, `SELECT resolved_url FROM news WHERE id=$1`, copy.ID).Scan(&resolved); err != nil || resolved != copy.ResolvedURL {
		t.Fatal("redirect-only change not persisted", resolved, err)
	}
}
