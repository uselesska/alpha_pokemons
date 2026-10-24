// Package feedback — оценки карточек пользователями «полезно / нет» (критерий 8 кейса): по ним считаются
// метрики качества персонализации и контента. Одна оценка на пользователя и карточку, повторная заменяет её.
package feedback

import (
	"context"
	"errors"
	"fmt"
	"slices"
	"strings"
	"sync"
	"time"
	"unicode/utf8"
)

// ErrNotFound — пользователь эту карточку не оценивал.
var ErrNotFound = errors.New("feedback not found")

const (
	Useful    = "useful"
	NotUseful = "not_useful"
)

// Reasons — справочник причин «не полезно» (FeedbackReason в OpenAPI, CHECK в 0008_feedback).
var Reasons = []string{"not_relevant", "inaccurate", "obvious", "no_action", "other"}

// MaxCommentLen — предел комментария в символах.
const MaxCommentLen = 1000

// Input — тело PUT /insights/{insight_id}/feedback.
type Input struct {
	Rating  string   `json:"rating"`
	Reasons []string `json:"reasons"`
	Comment *string  `json:"comment"`
}

// Normalize проверяет оценку по контракту (FeedbackInput в contracts/openapi/public-api.yaml) и приводит её
// к виду для хранения: причины — не nil, комментарий без пробелов по краям, пустой — nil.
// Текст ошибки — что исправить, для ответа 400.
func (in Input) Normalize() (Input, error) {
	if in.Rating != Useful && in.Rating != NotUseful {
		return in, errors.New("rating — useful или not_useful")
	}
	if in.Rating == Useful && len(in.Reasons) > 0 {
		return in, errors.New("reasons — только при rating = not_useful")
	}
	for i, r := range in.Reasons {
		if !slices.Contains(Reasons, r) {
			return in, errors.New("reasons — из " + strings.Join(Reasons, ", "))
		}
		if slices.Contains(in.Reasons[:i], r) {
			return in, errors.New("reasons повторяются")
		}
	}
	if in.Reasons == nil {
		in.Reasons = []string{}
	}
	if in.Comment != nil {
		c := strings.TrimSpace(*in.Comment)
		switch {
		case utf8.RuneCountInString(c) > MaxCommentLen:
			return in, fmt.Errorf("comment — не длиннее %d символов", MaxCommentLen)
		case c == "":
			in.Comment = nil
		default:
			in.Comment = &c
		}
	}
	return in, nil
}

// Feedback — сохранённая оценка (схема Feedback в OpenAPI).
type Feedback struct {
	InsightID string    `json:"insight_id"`
	Rating    string    `json:"rating"`
	Reasons   []string  `json:"reasons"`
	Comment   *string   `json:"comment"`
	CreatedAt time.Time `json:"created_at"`
	UpdatedAt time.Time `json:"updated_at"`
}

// Target — кто оценивает какую карточку. Компания, роль, trace_id и источник карточки сохраняются вместе
// с оценкой для метрик и наружу не отдаются.
type Target struct {
	UserID     string
	InsightID  string
	CompanyID  string
	Role       string
	TraceID    string // trace_id карточки на момент оценки; "" — нет
	DataSource string // insights.TraceFromAgent | insights.TraceFromFixture
}

// Store — где лежат оценки: Postgres (storage.Feedback) или память (Memory).
type Store interface {
	Get(ctx context.Context, userID, insightID string) (Feedback, error)
	// Put сохраняет нормализованную оценку (Input.Normalize) и возвращает её такой, как она записана.
	Put(ctx context.Context, t Target, in Input) (Feedback, error)
	// Delete снимает оценку; её отсутствие — не ошибка.
	Delete(ctx context.Context, userID, insightID string) error
}

// Memory — оценки в памяти процесса для режима вёрстки AUTH_DEMO_TOKENS=true: демо-пользователей нет
// в таблице users, а Postgres-хранилище ссылается на неё. После перезапуска оценки пропадают.
type Memory struct {
	mu    sync.Mutex
	items map[[2]string]Feedback
}

var _ Store = (*Memory)(nil)

func (m *Memory) Get(_ context.Context, userID, insightID string) (Feedback, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	f, ok := m.items[[2]string{userID, insightID}]
	if !ok {
		return Feedback{}, ErrNotFound
	}
	return f, nil
}

func (m *Memory) Put(_ context.Context, t Target, in Input) (Feedback, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.items == nil {
		m.items = map[[2]string]Feedback{}
	}
	key := [2]string{t.UserID, t.InsightID}
	now := time.Now().UTC()
	f := Feedback{InsightID: t.InsightID, Rating: in.Rating, Reasons: slices.Clone(in.Reasons), Comment: in.Comment,
		CreatedAt: now, UpdatedAt: now}
	if old, ok := m.items[key]; ok {
		f.CreatedAt = old.CreatedAt
	}
	m.items[key] = f
	return f, nil
}

func (m *Memory) Delete(_ context.Context, userID, insightID string) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	delete(m.items, [2]string{userID, insightID})
	return nil
}
