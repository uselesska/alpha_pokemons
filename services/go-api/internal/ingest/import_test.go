package ingest

import (
	"context"
	"errors"
	"path/filepath"
	"testing"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/snapshot"
)

// Закоммиченный data/news-snapshot читается, его id совпадают с источником и ссылкой (на них опирается
// eval-разметка), и он загружается без потерь — иначе резерв подвёл бы ровно тогда, когда нужен.
func TestCommittedSnapshot(t *testing.T) {
	m, news, err := snapshot.Read(filepath.Join("..", "..", "..", "..", "data", "news-snapshot"))
	if errors.Is(err, snapshot.ErrNoSnapshot) {
		t.Skip("снапшот ещё не выгружен: bash scripts/snapshot-news.sh")
	}
	if err != nil {
		t.Fatal(err)
	}
	seen := map[string]bool{}
	for _, n := range news {
		if n.ID != NewsID(n.SourceID, n.URL) || seen[n.ID] {
			t.Fatalf("id %s не от источника и ссылки или повторяется", n.ID)
		}
		seen[n.ID] = true
	}
	repo := &MemoryRepo{}
	st, err := NewPipeline(repo).ImportSnapshot(context.Background(), m, news, m.GeneratedAt)
	if err != nil || st.New != len(news) || st.Rejected != 0 || len(repo.Enqueued) != st.New-st.Duplicates {
		t.Fatalf("загрузка: %+v %v", st, err)
	}
}

func TestImportSnapshotRejectsForeignIDs(t *testing.T) {
	at := time.Date(2026, 10, 21, 9, 0, 0, 0, time.UTC)
	m := snapshot.Manifest{Sources: []snapshot.Source{{ID: "cbr_press", Kind: "regulator"}, {ID: "rbc", Kind: "media"}}}
	url := "https://www.cbr.ru/press/pr/?file=1"
	news := []snapshot.News{
		{ID: NewsID("cbr_press", url), SourceID: "cbr_press", URL: url, Title: "Ставка сохранена", PublishedAt: at},
		{ID: NewsID("cbr_press", url), SourceID: "rbc", URL: "https://www.rbc.ru/1", Title: "Чужой id", PublishedAt: at},
	}
	repo := &MemoryRepo{}
	st, err := NewPipeline(repo).ImportSnapshot(context.Background(), m, news, at)
	if err != nil || st.New != 1 || st.Rejected != 1 || repo.Records[0].Priority != PriorityRegulator {
		t.Fatalf("%+v %v %+v", st, err, repo.Records)
	}
}
