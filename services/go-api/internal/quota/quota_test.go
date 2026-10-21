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
	var f InFlight
	release, err := f.Acquire("usr_a")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := f.Acquire("usr_a"); !errors.Is(err, ErrBusy) {
		t.Fatalf("второй прогон того же пользователя: %v", err)
	}
	other, err := f.Acquire("usr_b")
	if err != nil {
		t.Fatal(err)
	}
	other()
	release()
	release() // повторный release безопасен
	again, err := f.Acquire("usr_a")
	if err != nil {
		t.Fatal(err)
	}
	again()
	if release, err := (*InFlight)(nil).Acquire("x"); err != nil {
		t.Fatal(err)
	} else {
		release()
	}
}
