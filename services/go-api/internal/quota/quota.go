// Package quota — лимиты на пользователя: дневной лимит токенов LLM (USER_DAILY_TOKEN_LIMIT) и число
// одновременных прогонов агента (один на сессию входа, не больше ASK_MAX_PARALLEL_PER_USER на пользователя). Расход берётся из трасс агента: каждый прогон по запросу пользователя py-ai
// пишет в agent_traces с user_id, поэтому в лимит попадают и вопросы по карточке, и проверки администратора.
//
// Лимит мягкий: проверяется перед запуском, а остаток передаётся агенту как budget.max_tokens — прогон,
// начатый при остатке, может немного его превысить. Сутки — по Москве: пользователи в одном часовом поясе
// с банком, лимит обновляется в полночь, а не в 03:00.
package quota

import (
	"context"
	"errors"
	"fmt"
	"sync"
	"time"
)

var (
	ErrExceeded = errors.New("daily token limit exceeded")
	ErrBusy     = errors.New("another agent run of this session is in progress")
	ErrUserBusy = errors.New("too many agent runs of this user are in progress")
)

// ExceededError — лимит исчерпан до ResetAt.
type ExceededError struct{ ResetAt time.Time }

func (e *ExceededError) Error() string {
	return fmt.Sprintf("%v until %s", ErrExceeded, e.ResetAt.Format(time.RFC3339))
}

func (e *ExceededError) Is(target error) bool { return target == ErrExceeded }

// Usage — сколько токенов пользователь потратил с момента since (Postgres — storage.TokenUsage).
type Usage interface {
	TokensUsed(ctx context.Context, userID string, since time.Time) (int64, error)
}

// Limiter проверяет дневной лимит. nil или Limit <= 0 — без лимита.
type Limiter struct {
	Limit int64
	Usage Usage
	Now   func() time.Time
}

// Status — состояние лимита пользователя на сейчас.
type Status struct {
	Limited   bool
	Limit     int64
	Used      int64
	Remaining int64
	ResetAt   time.Time
}

// Check — можно ли запускать агента. Лимит исчерпан — *ExceededError (errors.Is(err, ErrExceeded)).
func (l *Limiter) Check(ctx context.Context, userID string) (Status, error) {
	if l == nil || l.Limit <= 0 {
		return Status{}, nil
	}
	now := time.Now()
	if l.Now != nil {
		now = l.Now()
	}
	start := DayStart(now)
	used, err := l.Usage.TokensUsed(ctx, userID, start)
	if err != nil {
		return Status{}, err
	}
	st := Status{Limited: true, Limit: l.Limit, Used: used, Remaining: max(l.Limit-used, 0), ResetAt: start.Add(24 * time.Hour)}
	if st.Remaining == 0 {
		return st, &ExceededError{ResetAt: st.ResetAt}
	}
	return st, nil
}

// MaxTokens — бюджет прогона для агента: остаток лимита или nil, если лимита нет.
func (s Status) MaxTokens() *int64 {
	if !s.Limited {
		return nil
	}
	n := s.Remaining
	return &n
}

// moscow — UTC+3 без перехода на летнее время (с 2014 года); tzdata в образе не нужна.
var moscow = time.FixedZone("MSK", 3*60*60)

// DayStart — начало суток по Москве, в которые попадает t.
func DayStart(t time.Time) time.Time {
	local := t.In(moscow)
	return time.Date(local.Year(), local.Month(), local.Day(), 0, 0, 0, 0, moscow).UTC()
}

// DefaultMaxPerUser — сколько вопросов одного пользователя могут идти одновременно, если MaxPerUser не задан.
const DefaultMaxPerUser = 3

// InFlight ограничивает одновременные прогоны агента в этом экземпляре API. Один вход (сессия) — один прогон
// за раз: вопрос стоит рублей общего бюджета, а повторное нажатие кнопки не должно запускать второй прогон.
// Разные входы одного пользователя (несколько ноутбуков под одним аккаунтом) идут параллельно, но не больше
// MaxPerUser сразу: один аккаунт не забирает весь бюджет и шлюз LLM.
type InFlight struct {
	MaxPerUser int // <= 0 — DefaultMaxPerUser

	mu      sync.Mutex
	busy    map[string]bool // слот сессии: userID + "\x00" + sessionID
	perUser map[string]int
}

// Acquire занимает слот сессии; release освобождает его. Пустой sessionID (демо-токены без сессий) —
// одна сессия на пользователя. Сессия занята — ErrBusy, у пользователя уже MaxPerUser прогонов — ErrUserBusy.
// nil — без ограничения.
func (f *InFlight) Acquire(userID, sessionID string) (release func(), err error) {
	if f == nil {
		return func() {}, nil
	}
	limit := f.MaxPerUser
	if limit <= 0 {
		limit = DefaultMaxPerUser
	}
	key := userID + "\x00" + sessionID
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.busy[key] {
		return nil, ErrBusy
	}
	if f.perUser[userID] >= limit {
		return nil, ErrUserBusy
	}
	if f.busy == nil {
		f.busy, f.perUser = map[string]bool{}, map[string]int{}
	}
	f.busy[key] = true
	f.perUser[userID]++
	var once sync.Once
	return func() {
		once.Do(func() {
			f.mu.Lock()
			defer f.mu.Unlock()
			delete(f.busy, key)
			if f.perUser[userID]--; f.perUser[userID] <= 0 {
				delete(f.perUser, userID)
			}
		})
	}, nil
}
