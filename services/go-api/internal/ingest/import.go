package ingest

import (
	"context"
	"log/slog"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/normalize"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/snapshot"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
)

// ImportSnapshot загружает новости снапшота тем же путём, что и обход лент: дедуп, кластеры событий,
// очередь обогащения py-ai. Уже сохранённые ссылки пропускаются, поэтому повторный импорт ничего не дублирует.
// Новость, чей id не совпадает с источником и ссылкой, отбрасывается: снапшот правили руками,
// и eval-разметка по этому id указывала бы на другую новость.
func (p *Pipeline) ImportSnapshot(ctx context.Context, m snapshot.Manifest, news []snapshot.News, now time.Time) (Stats, error) {
	bySource := map[string][]normalize.News{}
	total := Stats{Items: len(news)}
	for _, n := range news {
		if NewsID(n.SourceID, n.URL) != n.ID {
			total.Rejected++
			slog.Warn("новость снапшота с чужим id пропущена", "id", n.ID, "url", n.URL)
			continue
		}
		bySource[n.SourceID] = append(bySource[n.SourceID], normalize.News{
			SourceID: n.SourceID, Title: n.Title, Text: n.Lead, URL: n.URL, PublishedAt: n.PublishedAt.UTC(),
			DateGuessed: n.DateGuessed, Lang: n.Lang, Categories: n.Categories,
		})
	}
	for _, s := range m.Sources { // в порядке манифеста: результат не зависит от обхода map
		st, err := p.SaveNews(ctx, SourceOf(s), bySource[s.ID], now)
		total.Known += st.Known
		total.New += st.New
		total.Duplicates += st.Duplicates
		if err != nil {
			return total, err
		}
	}
	return total, nil
}

// SourceOf — источник снапшота как источник ингеста (выключенный: его ленту не обходим).
func SourceOf(s snapshot.Source) sources.Source {
	return sources.Source{ID: s.ID, Name: s.Name, Publisher: s.Publisher, Kind: s.Kind, URL: s.URL, Lang: s.Lang}
}
