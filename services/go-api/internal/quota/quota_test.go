package quota

import (
	"context"
	"errors"
	"testing"
	"time"
)

type usageFunc func(userID string, since time.Time) (int64, error)

func (f usageFunc) TokensUsed(_ context.Context, userID string, since time.Time) (int64, error) {
	return f(userID, since)
}

func TestDayStartIsMoscowMidnight(t *testing.T) {
	for in, want := range map[string]string{
		"2026-10-21T20:59:59Z": "2026-10-20T21:00:00Z", // 23:59:59 МСК
		"2026-10-21T21:00:00Z": "2026-10-21T21:00:00Z", // 00:00 МСК следующего дня
		"2026-10-21T00:30:00Z": "2026-10-20T21:00:00Z", // 03:30 МСК
	} {
		at, _ := time.Parse(time.RFC3339, in)
		if got := DayStart(at).Format(time.RFC3339); got != want {
			t.Errorf("%s: %s, ждали %s", in, got, want)
		}
	}
}

func TestLimiter(t *testing.T) {
	now := time.Date(2026, 10, 21, 12, 0, 0, 0, time.UTC)
	var used int64
	var since time.Time
	l := &Limiter{Limit: 1000, Now: func() time.Time { return now }, Usage: usageFunc(func(user string, s time.Time) (int64, error) {
		if user != "usr_cfo" {
			t.Errorf("user %s", user)
		}
		since = s
		return used, nil
	})}

	used = 400
	st, err := l.Check(context.Background(), "usr_cfo")
	if err != nil || !st.Limited || st.Remaining != 600 || *st.MaxTokens() != 600 || !since.Equal(DayStart(now)) ||
		!st.ResetAt.Equal(time.Date(2026, 10, 21, 21, 0, 0, 0, time.UTC)) {
		t.Fatalf("%+v %v since=%s", st, err, since)
	}
	used = 1200 // мягкий лимит: последний прогон мог его превысить
	_, err = l.Check(context.Background(), "usr_cfo")
	var exceeded *ExceededError
	if !errors.Is(err, ErrExceeded) || !errors.As(err, &exceeded) || !exceeded.ResetAt.Equal(st.ResetAt) {
		t.Fatalf("исчерпан: %v", err)
	}

	for _, unlimited := range []*Limiter{nil, {Limit: 0}} {
		st, err := unlimited.Check(context.Background(), "usr_cfo")
		if err != nil || st.Limited || st.MaxTokens() != nil {
			t.Fatalf("без лимита: %+v %v", st, err)
		}
	}
	failing := &Limiter{Limit: 10, Usage: usageFunc(func(string, time.Time) (int64, error) { return 0, errors.New("db down") })}
	if _, err := failing.Check(context.Background(), "u"); err == nil || errors.Is(err, ErrExceeded) {
		t.Fatalf("ошибка БД — не исчерпанный лимит: %v", err)
	}
}

func TestInFlight(t *testing.T) {
	f := InFlight{MaxPerUser: 2}
	release, err := f.Acquire("usr_a", "laptop1")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := f.Acquire("usr_a", "laptop1"); !errors.Is(err, ErrBusy) {
		t.Fatalf("второй вопрос из той же сессии: %v", err)
	}
	// Тот же аккаунт с другого ноутбука — параллельно.
	second, err := f.Acquire("usr_a", "laptop2")
	if err != nil {
		t.Fatalf("другая сессия того же пользователя: %v", err)
	}
	if _, err := f.Acquire("usr_a", "laptop3"); !errors.Is(err, ErrUserBusy) {
		t.Fatalf("третья сессия сверх MaxPerUser: %v", err)
	}
	// Потолок — на пользователя, другие не страдают.
	other, err := f.Acquire("usr_b", "laptop3")
	if err != nil {
		t.Fatal(err)
	}
	other()
	release()
	release() // повторный release безопасен и не освобождает чужой слот
	if _, err := f.Acquire("usr_a", "laptop2"); !errors.Is(err, ErrBusy) {
		t.Fatalf("сессия laptop2 ещё занята: %v", err)
	}
	third, err := f.Acquire("usr_a", "laptop3")
	if err != nil {
		t.Fatalf("после release слот пользователя освободился: %v", err)
	}
	second()
	third()
	if len(f.busy) != 0 || len(f.perUser) != 0 {
		t.Fatalf("утечка слотов: %v %v", f.busy, f.perUser)
	}

	// Демо-токены без сессий — по-прежнему один вопрос на пользователя.
	var demo InFlight
	r, err := demo.Acquire("demo:U_1:cfo", "")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := demo.Acquire("demo:U_1:cfo", ""); !errors.Is(err, ErrBusy) {
		t.Fatalf("демо-токен: %v", err)
	}
	r()

	if release, err := (*InFlight)(nil).Acquire("x", "s"); err != nil {
		t.Fatal(err)
	} else {
		release()
	}
}

func TestInFlightDefaultLimit(t *testing.T) {
	var f InFlight
	for i := range DefaultMaxPerUser {
		if _, err := f.Acquire("u", string(rune('a'+i))); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := f.Acquire("u", "z"); !errors.Is(err, ErrUserBusy) {
		t.Fatalf("сверх DefaultMaxPerUser: %v", err)
	}
}
