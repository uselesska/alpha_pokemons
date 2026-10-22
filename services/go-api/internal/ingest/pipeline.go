// Package ingest — конвейер сбора новостей: запись ленты → нормализация → дедуп → сохранение → очередь
// обогащения py-ai. Обход лент по расписанию — в ingest/scheduler, хранилище — в internal/storage.
package ingest

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"log/slog"
	"net/url"
	"slices"
	"sync"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/dedup"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/normalize"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
)

// Stats — итог разбора одной ленты.
type Stats struct {
	Items      int // записей в ленте
	Rejected   int // нормализация отбросила: нет ни заголовка, ни текста или нет ссылки
	Known      int // уже были сохранены раньше
	New        int // сохранены сейчас
	Duplicates int // из новых — перепечатки уже известного события
}

// Record — новость, готовая к сохранению.
type Record struct {
	ID       string // NewsID: стабилен между машинами и пересборками БД
	News     normalize.News
	Simhash  dedup.Fingerprint
	Cluster  int // 0 — новое событие: хранилище создаёт кластер и ставит новость в очередь обогащения
	Distance int // для перепечатки — бит до ближайшей новости кластера
	Priority int // приоритет в очереди обогащения
}

// Stored — то, что нужно индексу дедупа от уже сохранённой новости.
type Stored struct {
	URL         string
	Simhash     dedup.Fingerprint
	PublishedAt time.Time
	Cluster     int
}

// Repository — хранилище новостей (Postgres — storage.News, в памяти — MemoryRepo).
type Repository interface {
	// KnownURLs — какие из ссылок уже сохранены.
	KnownURLs(ctx context.Context, urls []string) (map[string]bool, error)
	// Recent — новости, опубликованные не раньше since: ими прогревается индекс дедупа.
	Recent(ctx context.Context, since time.Time) ([]Stored, error)
	// Insert сохраняет новость атомарно с кластером и задачей обогащения. inserted=false — ссылка уже
	// сохранена (параллельный обход): ничего не изменилось.
	Insert(ctx context.Context, r Record) (cluster int, inserted bool, err error)
}

// Приоритеты очереди обогащения: решения регулятора размечаются раньше новостей СМИ.
const (
	PriorityMedia     = 0
	PriorityRegulator = 10
)

// retain — сколько держать новости в индексе дедупа: окно перепечатки плюс запас на ленты, которые
// отдают записи с опозданием.
const retain = dedup.DefaultWindow + 24*time.Hour

// Pipeline сохраняет записи лент. Безопасен для параллельных обходов: разбор лент идёт параллельно,
// а дедуп и запись — по очереди, чтобы одно событие из двух лент попало в один кластер.
type Pipeline struct {
	Repo  Repository
	mu    sync.Mutex
	index *dedup.Index
}

func NewPipeline(repo Repository) *Pipeline {
	return &Pipeline{Repo: repo, index: dedup.NewIndex()}
}

// Warm загружает в индекс дедупа новости последних дней: после перезапуска перепечатка склеится
// с кластером, созданным до него.
func (p *Pipeline) Warm(ctx context.Context, now time.Time) error {
	recent, err := p.Repo.Recent(ctx, now.Add(-retain))
	if err != nil {
		return fmt.Errorf("прогрев дедупа: %w", err)
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	for _, s := range recent {
		p.index.PutFingerprint(s.URL, s.Simhash, s.PublishedAt, s.Cluster)
	}
	return nil
}

// Save нормализует записи ленты и сохраняет новые. Ошибка хранилища прерывает разбор: уже сохранённые
// записи остаются (каждая — своей транзакцией), остальные подберёт следующий обход.
func (p *Pipeline) Save(ctx context.Context, src sources.Source, feed sources.Feed, fetchedAt time.Time) (Stats, error) {
	st := Stats{Items: len(feed.Items)}
	base := baseURL(src, feed)
	var batch []normalize.News
	for _, it := range feed.Items {
		n, err := normalize.Item(src.ID, base, it, fetchedAt)
		if err != nil {
			st.Rejected++
			slog.Debug("запись ленты отброшена", "source", src.ID, "title", it.Title, "err", err)
			continue
		}
		batch = append(batch, n)
	}
	saved, err := p.SaveNews(ctx, src, batch, fetchedAt)
	saved.Items, saved.Rejected = st.Items, st.Rejected
	return saved, err
}

// SaveNews сохраняет уже нормализованные новости источника: дедуп, кластеры, очередь обогащения.
// Через него же загружается резервный снапшот. В Stats заполнены Known, New и Duplicates.
func (p *Pipeline) SaveNews(ctx context.Context, src sources.Source, batch []normalize.News, now time.Time) (Stats, error) {
	var st Stats
	if len(batch) == 0 {
		return st, nil
	}
	batch = slices.Clone(batch)
	urls := make([]string, len(batch))
	for i, n := range batch {
		urls[i] = n.URL
	}
	known, err := p.Repo.KnownURLs(ctx, urls)
	if err != nil {
		return st, err
	}
	// Старые записи первыми: первая новость кластера — самая ранняя, её и размечает py-ai.
	slices.SortStableFunc(batch, func(a, b normalize.News) int { return a.PublishedAt.Compare(b.PublishedAt) })

	priority := PriorityMedia
	if src.Kind == sources.KindRegulator {
		priority = PriorityRegulator
	}

	p.mu.Lock()
	defer p.mu.Unlock()
	p.index.Prune(now.Add(-retain))
	for _, n := range batch {
		if known[n.URL] {
			st.Known++
			continue
		}
		doc := dedup.Doc{URL: n.URL, Text: n.Title + "\n" + n.Text, PublishedAt: n.PublishedAt}
		m := p.index.Lookup(doc)
		if m.SameURL { // та же ссылка в этой же ленте или в соседней, сохранённая между проверками
			st.Known++
			continue
		}
		rec := Record{ID: NewsID(src.ID, n.URL), News: n, Simhash: dedup.Simhash(doc.Text), Priority: priority}
		if m.Duplicate {
			rec.Cluster, rec.Distance = m.Cluster, m.Distance
		}
		cluster, inserted, err := p.Repo.Insert(ctx, rec)
		if err != nil {
			return st, fmt.Errorf("новость %s: %w", n.URL, err)
		}
		if !inserted {
			st.Known++
			continue
		}
		p.index.PutFingerprint(n.URL, rec.Simhash, n.PublishedAt, cluster)
		st.New++
		if m.Duplicate {
			st.Duplicates++
		}
	}
	return st, nil
}

// NewsID — id новости: источник и первые 12 hex sha256 канонической ссылки. Не зависит от порядка вставки,
// поэтому разметка eval-набора и снапшот новостей ссылаются на одни и те же id на любой машине.
// В карточке инсайта новость — источник news:<id>.
func NewsID(sourceID, canonicalURL string) string {
	sum := sha256.Sum256([]byte(canonicalURL))
	return sourceID + "_" + hex.EncodeToString(sum[:6])
}

// baseURL — от чего разрешать относительные ссылки: сайт из ленты, иначе адрес самой ленты.
func baseURL(src sources.Source, feed sources.Feed) *url.URL {
	if u, err := url.Parse(feed.Link); err == nil && u.IsAbs() && u.Host != "" {
		return u
	}
	u, _ := url.Parse(src.URL)
	return u
}

// MemoryRepo — хранилище в памяти: для ingest -dry-run и тестов конвейера.
type MemoryRepo struct {
	mu       sync.Mutex
	Records  []Record // сохранённые новости; Cluster проставлен
	Enqueued []string // id новостей, поставленных на обогащение
	clusters int
}

var _ Repository = (*MemoryRepo)(nil)

func (m *MemoryRepo) KnownURLs(_ context.Context, urls []string) (map[string]bool, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	known := map[string]bool{}
	for _, r := range m.Records {
		if slices.Contains(urls, r.News.URL) {
			known[r.News.URL] = true
		}
	}
	return known, nil
}

func (m *MemoryRepo) Recent(_ context.Context, since time.Time) ([]Stored, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	var out []Stored
	for _, r := range m.Records {
		if !r.News.PublishedAt.Before(since) {
			out = append(out, Stored{URL: r.News.URL, Simhash: r.Simhash, PublishedAt: r.News.PublishedAt, Cluster: r.Cluster})
		}
	}
	return out, nil
}

func (m *MemoryRepo) Insert(_ context.Context, r Record) (int, bool, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	for _, prev := range m.Records {
		if prev.News.URL == r.News.URL || prev.ID == r.ID {
			return 0, false, nil
		}
	}
	if r.Cluster == 0 {
		m.clusters++
		r.Cluster = m.clusters
		m.Enqueued = append(m.Enqueued, r.ID)
	} else if r.Cluster > m.clusters {
		return 0, false, errors.New("нет такого кластера")
	}
	m.Records = append(m.Records, r)
	return r.Cluster, true, nil
}
