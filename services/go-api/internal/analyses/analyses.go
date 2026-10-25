// Package analyses управляет административными предпросмотрами, которые не публикуются в ленту.
package analyses

import (
	"context"
	"crypto/rand"
	"encoding/json"
	"errors"
	"log/slog"
	"regexp"
	"strings"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/audit"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/news"
)

var (
	ErrInvalid  = errors.New("invalid analysis request")
	ErrNotFound = errors.New("analysis not found")
)

var companyIDPattern = regexp.MustCompile(`^U_[0-9]+$`)

type Input struct {
	CompanyID   string     `json:"company_id"`
	Role        string     `json:"role"`
	Link        string     `json:"link,omitempty"`
	Title       string     `json:"title,omitempty"`
	Text        string     `json:"text,omitempty"`
	SourceURL   string     `json:"source_url,omitempty"`
	PublishedAt *time.Time `json:"published_at,omitempty"`
}

type Failure struct {
	Code    string `json:"code"`
	Message string `json:"message"`
}

type Result struct {
	Outcome     string          `json:"outcome"`
	Explanation string          `json:"explanation"`
	Insight     json.RawMessage `json:"insight"`
}

type Job struct {
	ID          string            `json:"analysis_id"`
	CompanyID   string            `json:"company_id"`
	Role        string            `json:"role"`
	RequestedBy string            `json:"requested_by"`
	Status      string            `json:"status"`
	CreatedAt   time.Time         `json:"created_at"`
	StartedAt   *time.Time        `json:"started_at"`
	FinishedAt  *time.Time        `json:"finished_at"`
	Result      *Result           `json:"result"`
	Error       *Failure          `json:"error"`
	Input       Input             `json:"-"`
	Profile     companies.Profile `json:"-"`
}

type Repository interface {
	Create(context.Context, Job) error
	Get(context.Context, string) (Job, error)
	Claim(context.Context, time.Duration) (Job, error)
	Finish(context.Context, string, *Result, *Failure) error
	FailExpired(context.Context) error
}

type Article = news.Article

type AIRequest struct {
	RequestID string            `json:"request_id"`
	UserID    string            `json:"user_id"`
	CompanyID string            `json:"company_id"`
	Role      string            `json:"role"`
	Profile   companies.Profile `json:"profile"`
	News      Article           `json:"news"`
}

type Analyzer interface {
	Analyze(context.Context, AIRequest) (Result, error)
}
type Fetcher interface {
	Fetch(context.Context, string) (Article, error)
}

type Service struct {
	Repo      Repository
	Companies companies.Store
	Fetcher   Fetcher
	AI        Analyzer
	Timeout   time.Duration
	Audit     *audit.Log // вызов py-ai в журнал аудита; nil — не пишется
}

func (s *Service) Create(ctx context.Context, userID string, in Input) (Job, error) {
	in.CompanyID, in.Role = strings.TrimSpace(in.CompanyID), strings.TrimSpace(in.Role)
	in.Link, in.Title, in.Text = strings.TrimSpace(in.Link), strings.TrimSpace(in.Title), strings.TrimSpace(in.Text)
	if !companyIDPattern.MatchString(in.CompanyID) || !auth.ValidRole(in.Role) ||
		(in.Link == "") == (in.Text == "") || len(in.Text) > 60_000 || len(in.Title) > 500 ||
		(in.Text != "" && in.Title == "") || (in.Link != "" && in.Title != "") {
		return Job{}, ErrInvalid
	}
	if in.Link != "" && news.ValidateURL(in.Link) != nil {
		return Job{}, ErrInvalid
	}
	if in.SourceURL != "" && (in.Text == "" || news.ValidateURL(in.SourceURL) != nil) {
		return Job{}, ErrInvalid
	}
	p, err := s.Companies.Profile(ctx, in.CompanyID)
	if err != nil {
		return Job{}, err
	}
	j := Job{ID: "an_" + rand.Text(), CompanyID: in.CompanyID, Role: in.Role, RequestedBy: userID,
		Status: "queued", CreatedAt: time.Now().UTC(), Input: in, Profile: p}
	if err := s.Repo.Create(ctx, j); err != nil {
		return Job{}, err
	}
	return j, nil
}

func (s *Service) Get(ctx context.Context, id string) (Job, error) { return s.Repo.Get(ctx, id) }

// Run запускает один обработчик. SKIP LOCKED позволяет нескольким экземплярам API не брать одну задачу.
// Автоматических повторов AI нет: после обрыва нельзя незаметно потратить бюджет второй раз.
func (s *Service) Run(ctx context.Context) {
	ticker := time.NewTicker(time.Second)
	defer ticker.Stop()
	for {
		if ctx.Err() != nil {
			return
		}
		if err := s.ProcessNext(ctx); err != nil && ctx.Err() == nil {
			slog.Error("analysis worker", "err", err)
		}
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
		}
	}
}

func (s *Service) ProcessNext(ctx context.Context) error {
	if err := s.Repo.FailExpired(ctx); err != nil {
		return err
	}
	j, err := s.Repo.Claim(ctx, s.Timeout+30*time.Second)
	if errors.Is(err, ErrNotFound) {
		return nil
	}
	if err != nil {
		return err
	}
	workCtx, cancel := context.WithTimeout(ctx, s.Timeout)
	defer cancel()
	article := Article{Title: j.Input.Title, Text: j.Input.Text, Link: j.Input.SourceURL, PublishedAt: j.Input.PublishedAt}
	var result Result
	if j.Input.Link != "" {
		article, err = s.Fetcher.Fetch(workCtx, j.Input.Link)
	}
	aiCalled := err == nil
	aiStarted := time.Now()
	if aiCalled {
		result, err = s.AI.Analyze(workCtx, AIRequest{RequestID: j.ID, UserID: j.RequestedBy,
			CompanyID: j.CompanyID, Role: j.Role, Profile: j.Profile, News: article})
	}
	if workCtx.Err() != nil {
		err = workCtx.Err()
	}
	var failure *Failure
	if err != nil {
		failure = &Failure{Code: "analysis_failed", Message: "не удалось выполнить анализ"}
		var public interface{ PublicFailure() (string, string) }
		if errors.As(err, &public) {
			failure.Code, failure.Message = public.PublicFailure()
		}
		if workCtx.Err() != nil {
			failure = &Failure{Code: "analysis_timeout", Message: "анализ прерван или превысил время ожидания"}
		}
		slog.Warn("analysis failed", "analysis_id", j.ID, "code", failure.Code)
	}
	if aiCalled {
		e := audit.Event{Kind: audit.KindAICall, RequestID: j.ID, UserID: j.RequestedBy, CompanyID: j.CompanyID,
			AccessRole: auth.Admin, Action: "POST /agent/insight", Target: j.ID, Status: audit.StatusOK,
			Duration: time.Since(aiStarted), Details: map[string]any{"role": j.Role, "outcome": result.Outcome}}
		if failure != nil {
			e.Status, e.Details = audit.StatusError, map[string]any{"role": j.Role, "code": failure.Code}
		}
		s.Audit.Record(e)
	}
	// Даже при штатном shutdown фиксируем итог до закрытия пула БД.
	finishCtx, stop := context.WithTimeout(context.WithoutCancel(ctx), 5*time.Second)
	defer stop()
	if failure != nil {
		return s.Repo.Finish(finishCtx, j.ID, nil, failure)
	}
	return s.Repo.Finish(finishCtx, j.ID, &result, nil)
}
