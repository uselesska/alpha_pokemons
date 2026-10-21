package scheduler

import (
	"context"
	"errors"
	"fmt"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
)

type memStore struct {
	mu     sync.Mutex
	states map[string]State
	saves  []State
	stats  []ingest.Stats
}

func (m *memStore) SyncSources(_ context.Context, all []sources.Source) (map[string]State, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	out := map[string]State{}
	for _, s := range all {
		out[s.ID] = m.states[s.ID]
	}
	return out, nil
}

func (m *memStore) SaveState(_ context.Context, s State, stats ingest.Stats) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.states == nil {
		m.states = map[string]State{}
	}
	m.states[s.SourceID] = s
	m.saves = append(m.saves, s)
	m.stats = append(m.stats, stats)
	return nil
}

func (m *memStore) last(t *testing.T) (State, ingest.Stats) {
	t.Helper()
	m.mu.Lock()
	defer m.mu.Unlock()
	if len(m.saves) == 0 {
		t.Fatal("состояние не сохранено")
	}
	return m.saves[len(m.saves)-1], m.stats[len(m.stats)-1]
}

type fetchFunc func(ctx context.Context, src sources.Source, v sources.Validators) (sources.Response, error)

func (f fetchFunc) Fetch(ctx context.Context, src sources.Source, v sources.Validators) (sources.Response, error) {
	return f(ctx, src, v)
}

type sinkFunc func(src sources.Source, feed sources.Feed) (ingest.Stats, error)

func (f sinkFunc) Save(_ context.Context, src sources.Source, feed sources.Feed, _ time.Time) (ingest.Stats, error) {
	return f(src, feed)
}

var okSink = sinkFunc(func(_ sources.Source, feed sources.Feed) (ingest.Stats, error) {
	return ingest.Stats{Items: len(feed.Items), New: len(feed.Items)}, nil
})

func feedOf(n int, etag string) sources.Response {
	resp := sources.Response{Status: 200, Validators: sources.Validators{ETag: etag}}
	for i := range n {
		resp.Feed.Items = append(resp.Feed.Items, sources.Item{Title: fmt.Sprint(i)})
	}
	return resp
}

var t0 = time.Date(2026, 10, 21, 9, 0, 0, 0, time.UTC)

func newScheduler(store *memStore, f Fetcher, sink Sink, srcs ...sources.Source) *Scheduler {
	return &Scheduler{
		Sources: srcs, Store: store, Fetcher: f, Sink: sink,
		Retry: Retry{Attempts: 3, Base: time.Millisecond, Max: 5 * time.Millisecond},
		Now:   func() time.Time { return t0 },
	}
}

func source(id string) sources.Source {
	return sources.Source{ID: id, URL: "https://" + id + ".example/rss", Interval: 15 * time.Minute, Enabled: true}
}

func TestRetriesTransientErrors(t *testing.T) {
	var calls atomic.Int32
	f := fetchFunc(func(context.Context, sources.Source, sources.Validators) (sources.Response, error) {
		if calls.Add(1) < 3 {
			return sources.Response{Status: 503}, &sources.HTTPError{Status: 503}
		}
		return feedOf(2, `"e1"`), nil
	})
	store := &memStore{}
	s := newScheduler(store, f, okSink, source("a"))
	res, err := s.RunOnce(context.Background())
	if err != nil || calls.Load() != 3 || res["a"].Err != nil || res["a"].Stats.New != 2 {
		t.Fatalf("calls=%d res=%+v err=%v", calls.Load(), res, err)
	}
	st, stats := store.last(t)
	if st.ConsecutiveFailures != 0 || st.LastSuccessAt == nil || st.LastError != "" || st.Validators.ETag != `"e1"` ||
		stats.New != 2 || !st.NextRunAt.Equal(t0.Add(15*time.Minute)) || st.LastHTTPStatus != 200 {
		t.Fatalf("state: %+v stats: %+v", st, stats)
	}
}

func TestFailingSourceBacksOff(t *testing.T) {
	var calls atomic.Int32
	f := fetchFunc(func(context.Context, sources.Source, sources.Validators) (sources.Response, error) {
		calls.Add(1)
		return sources.Response{Status: 404}, &sources.HTTPError{Status: 404}
	})
	store := &memStore{}
	s := newScheduler(store, f, okSink, source("a"))
	s.MaxBackoff = time.Hour
	want := []time.Duration{15 * time.Minute, 30 * time.Minute, time.Hour, time.Hour}
	for i, d := range want {
		if _, err := s.RunOnce(context.Background()); err == nil {
			t.Fatal("ошибки нет")
		}
		st, stats := store.last(t)
		if st.ConsecutiveFailures != i+1 || !st.NextRunAt.Equal(t0.Add(d)) || st.LastHTTPStatus != 404 ||
			st.LastError != "http 404" || st.LastSuccessAt != nil || stats != (ingest.Stats{}) {
			t.Fatalf("обход %d: %+v", i+1, st)
		}
	}
	// 404 не повторяется в том же обходе.
	if calls.Load() != int32(len(want)) {
		t.Fatalf("calls=%d", calls.Load())
	}
}

func TestNotModifiedAndValidators(t *testing.T) {
	var seen []sources.Validators
	var saves atomic.Int32
	f := fetchFunc(func(_ context.Context, _ sources.Source, v sources.Validators) (sources.Response, error) {
		seen = append(seen, v)
		if v.ETag == `"e1"` {
			return sources.Response{Status: 304, NotModified: true, Validators: v}, nil
		}
		return feedOf(1, `"e1"`), nil
	})
	sink := sinkFunc(func(src sources.Source, feed sources.Feed) (ingest.Stats, error) {
		saves.Add(1)
		return okSink(src, feed)
	})
	store := &memStore{}
	s := newScheduler(store, f, sink, source("a"))
	for range 2 {
		if _, err := s.RunOnce(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	st, stats := store.last(t)
	if len(seen) != 2 || seen[0].ETag != "" || seen[1].ETag != `"e1"` || saves.Load() != 1 ||
		st.Validators.ETag != `"e1"` || st.LastSuccessAt == nil || stats != (ingest.Stats{}) {
		t.Fatalf("seen=%+v saves=%d state=%+v", seen, saves.Load(), st)
	}
}

// Не сохранилось — ETag не запоминаем: иначе следующий обход получит 304 и записи потеряются.
func TestSaveErrorKeepsValidators(t *testing.T) {
	f := fetchFunc(func(context.Context, sources.Source, sources.Validators) (sources.Response, error) {
		return feedOf(1, `"new"`), nil
	})
	sink := sinkFunc(func(sources.Source, sources.Feed) (ingest.Stats, error) {
		return ingest.Stats{}, errors.New("db down")
	})
	store := &memStore{states: map[string]State{"a": {Validators: sources.Validators{ETag: `"old"`}}}}
	if _, err := newScheduler(store, f, sink, source("a")).RunOnce(context.Background()); err == nil {
		t.Fatal("ошибки нет")
	}
	st, _ := store.last(t)
	if st.Validators.ETag != `"old"` || st.ConsecutiveFailures != 1 || st.LastError != "db down" {
		t.Fatalf("%+v", st)
	}
}

// Расписание: выключенный источник и источник, которому ещё рано, не обходятся; обойдённый ждёт интервал.
func TestRunFollowsSchedule(t *testing.T) {
	var mu sync.Mutex
	crawled := map[string]int{}
	f := fetchFunc(func(_ context.Context, src sources.Source, _ sources.Validators) (sources.Response, error) {
		mu.Lock()
		crawled[src.ID]++
		mu.Unlock()
		return feedOf(1, ""), nil
	})
	later := t0.Add(time.Minute)
	store := &memStore{states: map[string]State{"later": {NextRunAt: &later}}}
	off := source("off")
	off.Enabled = false
	s := newScheduler(store, f, okSink, source("now"), source("later"), off)
	s.Tick = time.Millisecond
	var clock atomic.Int64
	clock.Store(t0.UnixNano())
	s.Now = func() time.Time { return time.Unix(0, clock.Load()) }

	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error)
	go func() { done <- s.Run(ctx) }()
	waitFor(t, func() bool { mu.Lock(); defer mu.Unlock(); return crawled["now"] == 1 })
	time.Sleep(20 * time.Millisecond) // десятки тиков: «now» не обходится повторно до интервала
	clock.Store(t0.Add(2 * time.Minute).UnixNano())
	waitFor(t, func() bool { mu.Lock(); defer mu.Unlock(); return crawled["later"] == 1 })
	cancel()
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	if crawled["now"] != 1 || crawled["off"] != 0 {
		t.Fatalf("%v", crawled)
	}
}

func TestConcurrencyLimit(t *testing.T) {
	var inFlight, peak atomic.Int32
	f := fetchFunc(func(context.Context, sources.Source, sources.Validators) (sources.Response, error) {
		n := inFlight.Add(1)
		for {
			p := peak.Load()
			if n <= p || peak.CompareAndSwap(p, n) {
				break
			}
		}
		time.Sleep(10 * time.Millisecond)
		inFlight.Add(-1)
		return feedOf(1, ""), nil
	})
	var srcs []sources.Source
	for i := range 6 {
		srcs = append(srcs, source(fmt.Sprintf("s%d", i)))
	}
	s := newScheduler(&memStore{}, f, okSink, srcs...)
	s.Concurrency = 2
	res, err := s.RunOnce(context.Background())
	if err != nil || len(res) != 6 || peak.Load() != 2 {
		t.Fatalf("results=%d peak=%d err=%v", len(res), peak.Load(), err)
	}
}

// Остановка сервиса посреди обхода — не сбой источника: состояние не меняется.
func TestShutdownIsNotFailure(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	f := fetchFunc(func(ctx context.Context, _ sources.Source, _ sources.Validators) (sources.Response, error) {
		cancel()
		<-ctx.Done()
		return sources.Response{}, ctx.Err()
	})
	store := &memStore{}
	if _, err := newScheduler(store, f, okSink, source("a")).RunOnce(ctx); !errors.Is(err, context.Canceled) {
		t.Fatalf("err=%v", err)
	}
	if len(store.saves) != 0 {
		t.Fatalf("сохранено состояние: %+v", store.saves)
	}
}

func TestRetryDelay(t *testing.T) {
	r := Retry{Attempts: 5, Base: 2 * time.Second, Max: 30 * time.Second}
	for attempt, base := range map[int]time.Duration{1: 2 * time.Second, 2: 4 * time.Second, 3: 8 * time.Second, 5: 30 * time.Second} {
		for range 50 {
			if d := r.delay(attempt, 0); d < base*3/4 || d > base*5/4 {
				t.Fatalf("attempt %d: %s вне %s±25%%", attempt, d, base)
			}
		}
	}
	if d := r.delay(1, 10*time.Second); d != 10*time.Second {
		t.Fatalf("Retry-After: %s", d)
	}
	if d := r.delay(1, time.Hour); d != 30*time.Second {
		t.Fatalf("Retry-After выше потолка: %s", d)
	}
}

func waitFor(t *testing.T, cond func() bool) {
	t.Helper()
	deadline := time.Now().Add(5 * time.Second)
	for !cond() {
		if time.Now().After(deadline) {
			t.Fatal("не дождались")
		}
		time.Sleep(time.Millisecond)
	}
}
