// Package audit — журнал обращений: HTTP-запросы к API и вызовы py-ai (таблица audit_events, 0007_audit).
// Вызовы инструментов агента и LLM пишет в ту же таблицу py-ai — там, где они происходят.
//
// Запись асинхронная: Record кладёт событие в буфер и сразу возвращается, фоновый писатель сбрасывает
// буфер пачками. Ответ пользователю не ждёт БД, а сбой БД не роняет запрос. Буфер переполнен — событие
// теряется и считается в Dropped: журнал не должен останавливать сервис. В журнал не попадают тела
// запросов, пароли, токены и тексты вопросов — только факт обращения, цель, итог и расход.
package audit

import (
	"context"
	"log/slog"
	"sync"
	"sync/atomic"
	"time"
)

// Виды событий go-api; tool_call и llm_call пишет py-ai.
const (
	KindHTTPRequest = "http_request"
	KindAICall      = "ai_call"
)

// Итог обращения.
const (
	StatusOK     = "ok"
	StatusError  = "error"
	StatusDenied = "denied" // отказ по правам или лимиту: 401, 403, 429
)

// Event — запись журнала.
type Event struct {
	At               time.Time
	Kind             string
	RequestID        string
	TraceID          string
	UserID           string
	CompanyID        string
	AccessRole       string
	Action           string // «GET /feed», «POST /agent/chat»
	Target           string // insight_id, analysis_id
	Status           string
	HTTPStatus       int
	Duration         time.Duration
	Model            string
	PromptTokens     *int64
	CompletionTokens *int64
	CostRUB          *float64
	Details          map[string]any
}

// Sink сохраняет пачку событий (Postgres — storage.Audit).
type Sink interface {
	Write(ctx context.Context, events []Event) error
}

// Log — асинхронный журнал. nil-журнал ничего не пишет: удобно в тестах и без БД.
type Log struct {
	sink     Sink
	ch       chan Event
	dropped  atomic.Int64
	batch    int
	interval time.Duration
	done     chan struct{}
	mu       sync.RWMutex // Record не пишет в закрытый канал: обработчик может пережить Shutdown
	closed   bool
}

// Размеры по умолчанию: тысяча событий в буфере переживает секундный сбой БД при демо-нагрузке.
const (
	DefaultBuffer   = 1024
	defaultBatch    = 100
	defaultInterval = time.Second
)

// Start запускает фонового писателя. Close дописывает буфер и останавливает его.
func Start(sink Sink, buffer int) *Log { return start(sink, buffer, defaultBatch) }

func start(sink Sink, buffer, batch int) *Log {
	if buffer <= 0 {
		buffer = DefaultBuffer
	}
	l := &Log{sink: sink, ch: make(chan Event, buffer), batch: batch, interval: defaultInterval, done: make(chan struct{})}
	go l.run()
	return l
}

// Record кладёт событие в буфер, не дожидаясь записи.
func (l *Log) Record(e Event) {
	if l == nil {
		return
	}
	if e.At.IsZero() {
		e.At = time.Now().UTC()
	}
	l.mu.RLock()
	defer l.mu.RUnlock()
	if l.closed {
		l.dropped.Add(1)
		return
	}
	select {
	case l.ch <- e:
	default:
		if n := l.dropped.Add(1); n == 1 || n%100 == 0 {
			slog.Warn("журнал аудита переполнен, события теряются", "dropped", n)
		}
	}
}

// Dropped — сколько событий потеряно из-за переполнения буфера.
func (l *Log) Dropped() int64 {
	if l == nil {
		return 0
	}
	return l.dropped.Load()
}

// Close перестаёт принимать события и ждёт, пока буфер запишется, не дольше ctx.
// Record после Close не пишет событие, а считает его потерянным.
func (l *Log) Close(ctx context.Context) error {
	if l == nil {
		return nil
	}
	l.mu.Lock()
	if !l.closed {
		l.closed = true
		close(l.ch)
	}
	l.mu.Unlock()
	select {
	case <-l.done:
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}

func (l *Log) run() {
	defer close(l.done)
	ticker := time.NewTicker(l.interval)
	defer ticker.Stop()
	buf := make([]Event, 0, l.batch)
	flush := func() {
		if len(buf) == 0 {
			return
		}
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		if err := l.sink.Write(ctx, buf); err != nil {
			l.dropped.Add(int64(len(buf)))
			slog.Error("журнал аудита не записан", "events", len(buf), "err", err)
		}
		cancel()
		buf = buf[:0]
	}
	for {
		select {
		case e, ok := <-l.ch:
			if !ok {
				flush()
				return
			}
			buf = append(buf, e)
			if len(buf) >= l.batch {
				flush()
			}
		case <-ticker.C:
			flush()
		}
	}
}

// StatusOf — итог по HTTP-коду ответа.
func StatusOf(code int) string {
	switch {
	case code == 401 || code == 403 || code == 429:
		return StatusDenied
	case code >= 400:
		return StatusError
	}
	return StatusOK
}
