package audit

import (
	"context"
	"errors"
	"sync"
	"testing"
	"time"
)

type memSink struct {
	mu      sync.Mutex
	batches [][]Event
	block   chan struct{} // не nil — запись ждёт, пока канал не закроют
	err     error
}

func (m *memSink) Write(_ context.Context, events []Event) error {
	if m.block != nil {
		<-m.block
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	m.batches = append(m.batches, append([]Event(nil), events...))
	return m.err
}

func (m *memSink) total() int {
	m.mu.Lock()
	defer m.mu.Unlock()
	n := 0
	for _, b := range m.batches {
		n += len(b)
	}
	return n
}

func TestLogFlushesOnClose(t *testing.T) {
	sink := &memSink{}
	l := Start(sink, 10)
	for i := range 5 {
		l.Record(Event{Kind: KindHTTPRequest, Action: "GET /feed", Status: StatusOK, HTTPStatus: 200 + i})
	}
	if err := l.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	if sink.total() != 5 || l.Dropped() != 0 || sink.batches[0][0].At.IsZero() {
		t.Fatalf("записано %d, потеряно %d", sink.total(), l.Dropped())
	}
	// Запрос, переживший остановку сервера, не роняет процесс.
	l.Record(Event{Kind: KindHTTPRequest})
	if err := l.Close(context.Background()); err != nil || l.Dropped() != 1 {
		t.Fatalf("после Close: %v dropped=%d", err, l.Dropped())
	}
}

// БД тормозит — запросы не ждут: лишнее теряется и считается, а не блокирует Record.
func TestLogNeverBlocksCaller(t *testing.T) {
	sink := &memSink{block: make(chan struct{})}
	l := start(sink, 3, 1)
	done := make(chan struct{})
	go func() {
		for range 50 {
			l.Record(Event{Kind: KindHTTPRequest})
		}
		close(done)
	}()
	select {
	case <-done:
	case <-time.After(2 * time.Second):
		t.Fatal("Record заблокировался на медленной БД")
	}
	close(sink.block)
	if err := l.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	if l.Dropped() == 0 || int64(sink.total())+l.Dropped() != 50 {
		t.Fatalf("записано %d, потеряно %d", sink.total(), l.Dropped())
	}
}

func TestLogCountsFailedWrites(t *testing.T) {
	sink := &memSink{err: errors.New("db down")}
	l := Start(sink, 10)
	l.Record(Event{Kind: KindAICall})
	l.Record(Event{Kind: KindAICall})
	if err := l.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	if l.Dropped() != 2 {
		t.Fatalf("потеряно %d", l.Dropped())
	}
	var nilLog *Log
	nilLog.Record(Event{})
	if nilLog.Dropped() != 0 || nilLog.Close(context.Background()) != nil {
		t.Fatal("nil-журнал")
	}
}

func TestStatusOf(t *testing.T) {
	for code, want := range map[int]string{200: StatusOK, 202: StatusOK, 304: StatusOK, 400: StatusError, 401: StatusDenied,
		403: StatusDenied, 404: StatusError, 429: StatusDenied, 500: StatusError} {
		if got := StatusOf(code); got != want {
			t.Errorf("%d: %s", code, got)
		}
	}
}
