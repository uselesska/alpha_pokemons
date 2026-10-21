// Package scheduler обходит источники новостей по расписанию: у каждого источника свой интервал,
// одновременно — не больше Concurrency лент, сбой сети повторяется с бэкоффом в том же обходе,
// а источник, который падает обход за обходом, откладывается всё дальше. Состояние обхода
// (последний успешный, следующий, ETag) хранится в БД и переживает перезапуск.
package scheduler

import (
	"context"
	"errors"
	"log/slog"
	"math/rand/v2"
	"sync"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
)

// State — состояние обхода источника.
type State struct {
	SourceID            string
	LastAttemptAt       *time.Time
	LastSuccessAt       *time.Time // последний обход без ошибки, в том числе 304 Not Modified
	NextRunAt           *time.Time // nil — обойти сразу
	ConsecutiveFailures int
	LastError           string
	LastHTTPStatus      int // 0 — до ответа не дошло
	Validators          sources.Validators
}

// Store хранит состояние обхода (Postgres — storage.News).
type Store interface {
	// SyncSources записывает источники из конфига (исчезнувшие помечает выключенными)
	// и возвращает сохранённое состояние каждого.
	SyncSources(ctx context.Context, all []sources.Source) (map[string]State, error)
	// SaveState сохраняет итог обхода; stats — что дала лента (нули, если обход не удался или 304).
	SaveState(ctx context.Context, s State, stats ingest.Stats) error
}

type Fetcher interface {
	Fetch(ctx context.Context, src sources.Source, v sources.Validators) (sources.Response, error)
}

type Sink interface {
	Save(ctx context.Context, src sources.Source, feed sources.Feed, fetchedAt time.Time) (ingest.Stats, error)
}

// Retry — повторы загрузки в одном обходе: обрыв сети или 5xx часто проходят за секунды.
type Retry struct {
	Attempts int           // попыток, включая первую
	Base     time.Duration // пауза перед второй попыткой, дальше удваивается
	Max      time.Duration // потолок паузы, в том числе для Retry-After
}

var DefaultRetry = Retry{Attempts: 3, Base: 2 * time.Second, Max: 30 * time.Second}

// Значения по умолчанию.
const (
	DefaultConcurrency = 4
	DefaultTick        = 15 * time.Second
	// DefaultMaxBackoff — дальше не откладываем даже источник, который падает сутками:
	// раз в 6 часов проверить, не ожил ли он, дёшево.
	DefaultMaxBackoff = 6 * time.Hour
)

// Scheduler обходит источники. Поля задаются до Run и дальше не меняются.
type Scheduler struct {
	Sources     []sources.Source // выключенные (Enabled=false) только синхронизируются с БД
	Store       Store
	Fetcher     Fetcher
	Sink        Sink
	Concurrency int
	Retry       Retry
	MaxBackoff  time.Duration
	Tick        time.Duration    // как часто проверять, кому пора
	Now         func() time.Time // для тестов

	mu      sync.Mutex
	states  map[string]State
	running map[string]bool
}

// Run обходит источники по расписанию, пока ctx не отменят; начатые обходы дожидается.
func (s *Scheduler) Run(ctx context.Context) error {
	if err := s.init(ctx); err != nil {
		return err
	}
	tick := s.Tick
	if tick <= 0 {
		tick = DefaultTick
	}
	ticker := time.NewTicker(tick)
	defer ticker.Stop()
	sem := make(chan struct{}, s.concurrency())
	var wg sync.WaitGroup
	defer wg.Wait()
	for {
		for _, src := range s.due(s.now()) {
			wg.Add(1)
			go func() {
				defer wg.Done()
				select {
				case sem <- struct{}{}:
				case <-ctx.Done():
					s.release(src.ID)
					return
				}
				defer func() { <-sem }()
				s.crawl(ctx, src)
			}()
		}
		select {
		case <-ctx.Done():
			return nil
		case <-ticker.C:
		}
	}
}

// RunOnce обходит все включённые источники один раз, не глядя на расписание, и возвращает итог
// каждого: ingest -once, скрипты снапшота. Ошибка — только если не удалось ни одного.
func (s *Scheduler) RunOnce(ctx context.Context) (map[string]Result, error) {
	if err := s.init(ctx); err != nil {
		return nil, err
	}
	var (
		wg      sync.WaitGroup
		mu      sync.Mutex
		results = map[string]Result{}
		sem     = make(chan struct{}, s.concurrency())
	)
	for _, src := range s.Sources {
		if !src.Enabled || !s.claim(src.ID) {
			continue
		}
		wg.Add(1)
		go func() {
			defer wg.Done()
			sem <- struct{}{}
			defer func() { <-sem }()
			r := s.crawl(ctx, src)
			mu.Lock()
			results[src.ID] = r
			mu.Unlock()
		}()
	}
	wg.Wait()
	for _, r := range results {
		if r.Err == nil {
			return results, nil
		}
	}
	if err := ctx.Err(); err != nil {
		return results, err
	}
	return results, errors.New("ни один источник не удалось обойти")
}

// Result — итог одного обхода источника.
type Result struct {
	Stats       ingest.Stats
	NotModified bool
	Err         error
}

func (s *Scheduler) init(ctx context.Context) error {
	states, err := s.Store.SyncSources(ctx, s.Sources)
	if err != nil {
		return err
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	s.states, s.running = map[string]State{}, map[string]bool{}
	for _, src := range s.Sources {
		st := states[src.ID]
		st.SourceID = src.ID
		s.states[src.ID] = st
	}
	return nil
}

// due — включённые источники, которым пора, и которые не обходятся прямо сейчас; помечает их занятыми.
func (s *Scheduler) due(now time.Time) []sources.Source {
	s.mu.Lock()
	defer s.mu.Unlock()
	var out []sources.Source
	for _, src := range s.Sources {
		st := s.states[src.ID]
		if !src.Enabled || s.running[src.ID] || (st.NextRunAt != nil && st.NextRunAt.After(now)) {
			continue
		}
		s.running[src.ID] = true
		out = append(out, src)
	}
	return out
}

func (s *Scheduler) claim(id string) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.running[id] {
		return false
	}
	s.running[id] = true
	return true
}

func (s *Scheduler) release(id string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	delete(s.running, id)
}

// crawl — один обход источника: загрузка с повторами, сохранение, новое состояние.
func (s *Scheduler) crawl(ctx context.Context, src sources.Source) Result {
	defer s.release(src.ID)
	s.mu.Lock()
	st := s.states[src.ID]
	s.mu.Unlock()

	started := s.now()
	resp, err := s.fetch(ctx, src, st.Validators)
	var stats ingest.Stats
	if err == nil && !resp.NotModified {
		stats, err = s.Sink.Save(ctx, src, resp.Feed, started)
	}
	if err != nil && ctx.Err() != nil {
		// Остановка сервиса — не сбой источника: состояние не трогаем, после старта обход повторится.
		return Result{Err: ctx.Err()}
	}

	finished := s.now()
	st.LastAttemptAt = &started
	st.LastHTTPStatus = resp.Status
	var next time.Time
	if err == nil {
		st.LastSuccessAt = &finished
		st.ConsecutiveFailures, st.LastError = 0, ""
		// ETag запоминаем только после сохранения: иначе следующий обход получил бы 304
		// и записи, которые не удалось сохранить, потерялись бы.
		st.Validators = resp.Validators
		next = finished.Add(src.Interval)
		slog.Info("источник обойдён", "source", src.ID, "not_modified", resp.NotModified, "items", stats.Items,
			"new", stats.New, "duplicates", stats.Duplicates, "known", stats.Known, "rejected", stats.Rejected)
	} else {
		st.ConsecutiveFailures++
		st.LastError = truncate(err.Error(), 500)
		if status := sources.StatusOf(err); status != 0 {
			st.LastHTTPStatus = status
		}
		next = finished.Add(s.backoff(src.Interval, st.ConsecutiveFailures))
		slog.Warn("источник не обойдён", "source", src.ID, "failures", st.ConsecutiveFailures,
			"next_run_at", next.Format(time.RFC3339), "err", err)
	}
	st.NextRunAt = &next

	s.mu.Lock()
	s.states[src.ID] = st
	s.mu.Unlock()
	// Итог фиксируем, даже если сервис уже останавливают.
	saveCtx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 5*time.Second)
	defer cancel()
	if saveErr := s.Store.SaveState(saveCtx, st, stats); saveErr != nil {
		slog.Error("состояние источника не сохранено", "source", src.ID, "err", saveErr)
	}
	return Result{Stats: stats, NotModified: resp.NotModified, Err: err}
}

// fetch загружает ленту, повторяя временные сбои с экспоненциальной паузой и разбросом.
func (s *Scheduler) fetch(ctx context.Context, src sources.Source, v sources.Validators) (sources.Response, error) {
	r := s.Retry
	if r.Attempts <= 0 {
		r = DefaultRetry
	}
	for attempt := 1; ; attempt++ {
		resp, err := s.Fetcher.Fetch(ctx, src, v)
		if err == nil || attempt >= r.Attempts || !sources.Retryable(err) || ctx.Err() != nil {
			return resp, err
		}
		wait := r.delay(attempt, sources.RetryAfterOf(err))
		slog.Warn("повтор загрузки ленты", "source", src.ID, "attempt", attempt+1, "wait", wait.String(), "err", err)
		timer := time.NewTimer(wait)
		select {
		case <-ctx.Done():
			timer.Stop()
			return resp, ctx.Err()
		case <-timer.C:
		}
	}
}

// delay — пауза перед попыткой attempt+1: Base·2^(attempt−1) со случайным разбросом ±25%,
// не больше Max; Retry-After от сервера важнее, но тоже не больше Max.
func (r Retry) delay(attempt int, retryAfter time.Duration) time.Duration {
	if retryAfter > 0 {
		return min(retryAfter, r.Max)
	}
	d := r.Base << (attempt - 1)
	if d <= 0 || d > r.Max {
		d = r.Max
	}
	jitter := time.Duration(rand.Int64N(int64(d)/2+1)) - d/4
	return max(d+jitter, 0)
}

// backoff — когда снова пробовать источник после failures неудачных обходов подряд:
// interval·2^(failures−1), не больше MaxBackoff и не меньше обычного интервала.
func (s *Scheduler) backoff(interval time.Duration, failures int) time.Duration {
	limit := s.MaxBackoff
	if limit <= 0 {
		limit = DefaultMaxBackoff
	}
	d := interval
	for i := 1; i < failures && d < limit; i++ {
		d *= 2
	}
	return max(min(d, limit), interval)
}

func (s *Scheduler) concurrency() int {
	if s.Concurrency > 0 {
		return s.Concurrency
	}
	return DefaultConcurrency
}

func (s *Scheduler) now() time.Time {
	if s.Now != nil {
		return s.Now().UTC()
	}
	return time.Now().UTC()
}

func truncate(s string, n int) string {
	r := []rune(s)
	if len(r) <= n {
		return s
	}
	return string(r[:n]) + "…"
}
