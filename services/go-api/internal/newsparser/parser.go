package newsparser

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"net/url"
	"strings"
	"sync"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/normalize"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/sources"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/news"
)

type FeedFetcher interface {
	Fetch(context.Context, sources.Source, sources.Validators) (sources.Response, error)
}
type ArticleFetcher interface {
	Fetch(context.Context, string) (news.Article, error)
}

type Options struct {
	Since, Until                      time.Time
	RetentionSince                    time.Time
	Workers, Retries, MaxPages, Limit int
	RequestDelay                      time.Duration
	IncludeUndated                    bool
	Storage                           string
}

type SourceReport struct {
	ID                     string     `json:"source_id"`
	Pages                  int        `json:"pages"`
	Seen                   int        `json:"seen"`
	InWindow               int        `json:"in_window"`
	Added                  int        `json:"added"`
	Updated                int        `json:"updated"`
	Known                  int        `json:"known"`
	ArticleErrors          int        `json:"article_errors"`
	Undated                int        `json:"undated"`
	OutOfWindow            int        `json:"out_of_window"`
	Invalid                int        `json:"invalid"`
	OldestSeen             *time.Time `json:"oldest_seen,omitempty"`
	HistoryBoundaryReached bool       `json:"history_boundary_reached"`
	PageLimitReached       bool       `json:"page_limit_reached"`
	ItemLimitReached       bool       `json:"item_limit_reached"`
	Error                  string     `json:"error,omitempty"`
}

type Report struct {
	Storage        string         `json:"storage"`
	Rows           int            `json:"rows"`
	Saved          bool           `json:"saved"`
	RetentionSince time.Time      `json:"retention_since,omitzero"`
	ExpiredRemoved int            `json:"expired_removed"`
	Since          time.Time      `json:"since"`
	Until          time.Time      `json:"until"`
	Sources        []SourceReport `json:"sources"`
	CSVRows        int            `json:"csv_rows"`
	MLRows         int            `json:"ml_rows"`
	MLSkipped      int            `json:"ml_skipped"`
	CSVSaved       bool           `json:"csv_saved"`
}

type Repository interface {
	Lookup(sourceID, link, guid string) (Record, bool)
	Put(Record) string
	Records() []Record
	PruneBefore(time.Time) int
	Save() error
	Close() error
}

type Runner struct {
	Store    Repository
	Feeds    FeedFetcher
	Articles ArticleFetcher
	Options  Options
	mu       sync.Mutex
	gates    map[string]*hostGate
}

type hostGate struct {
	mu   sync.Mutex
	last time.Time
}

// Period means a rolling interval backwards from a single fixed end instant, not calendar days.
func Period(value string) (time.Duration, error) {
	switch value {
	case "day":
		return 24 * time.Hour, nil
	case "week":
		return 7 * 24 * time.Hour, nil
	}
	if strings.HasSuffix(value, "d") {
		value = strings.TrimSuffix(value, "d") + "h"
		d, err := time.ParseDuration(value)
		if err == nil && d > 0 && d <= (time.Duration(1<<63-1)/24) {
			return d * 24, nil
		}
		return 0, errors.New("period must be day, week, Nd or a positive duration")
	}
	d, err := time.ParseDuration(value)
	if err != nil || d <= 0 {
		return 0, errors.New("period must be day, week, Nd or a positive duration")
	}
	return d, nil
}

func (r *Runner) Run(ctx context.Context, srcs []sources.Source) (Report, error) {
	opts := r.Options
	if opts.Since.IsZero() || !opts.Since.Before(opts.Until) || opts.Retries < 0 || opts.Retries > 5 || opts.MaxPages < 0 || opts.Limit < 0 || opts.RequestDelay < 0 {
		return Report{}, errors.New("invalid parser options")
	}
	workers := opts.Workers
	if workers <= 0 {
		workers = 4
	}
	r.gates = map[string]*hostGate{}
	if opts.Storage == "" {
		opts.Storage = "csv"
	}
	report := Report{Storage: opts.Storage, Since: opts.Since.UTC(), Until: opts.Until.UTC(), Sources: make([]SourceReport, len(srcs))}
	if !opts.RetentionSince.IsZero() {
		report.RetentionSince = opts.RetentionSince.UTC()
		report.ExpiredRemoved = r.Store.PruneBefore(opts.RetentionSince)
	}
	tasks := make(chan int)
	var wg sync.WaitGroup
	for i := 0; i < min(workers, len(srcs)); i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := range tasks {
				report.Sources[i] = r.runSource(ctx, srcs[i])
			}
		}()
	}
	for i := range srcs {
		tasks <- i
	}
	close(tasks)
	wg.Wait()
	// Keep successful work even if one source failed or the run was interrupted.
	if err := r.Store.Save(); err != nil {
		return report, err
	}
	report.Saved = true
	report.Rows = len(r.Store.Records())
	if opts.Storage == "csv" {
		report.CSVSaved = true
		report.CSVRows = report.Rows
	}
	var failures []error
	for _, src := range report.Sources {
		if src.Error != "" {
			failures = append(failures, fmt.Errorf("%s: %s", src.ID, src.Error))
		}
	}
	if ctx.Err() != nil {
		failures = append(failures, ctx.Err())
	}
	return report, errors.Join(failures...)
}

func (r *Runner) wait(ctx context.Context, rawURL string) error {
	u, err := url.Parse(rawURL)
	if err != nil {
		return err
	}
	r.mu.Lock()
	g := r.gates[u.Hostname()]
	if g == nil {
		g = &hostGate{}
		r.gates[u.Hostname()] = g
	}
	r.mu.Unlock()
	g.mu.Lock()
	defer g.mu.Unlock()
	if err := pause(ctx, time.Until(g.last.Add(r.Options.RequestDelay))); err != nil {
		return err
	}
	g.last = time.Now()
	return ctx.Err()
}

func pause(ctx context.Context, delay time.Duration) error {
	if delay <= 0 {
		return ctx.Err()
	}
	t := time.NewTimer(delay)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-t.C:
		return nil
	}
}

func (r *Runner) feed(ctx context.Context, src sources.Source) (sources.Response, error) {
	var resp sources.Response
	var err error
	for attempt := 0; attempt <= r.Options.Retries; attempt++ {
		if err = r.wait(ctx, src.URL); err != nil {
			return resp, err
		}
		resp, err = r.Feeds.Fetch(ctx, src, sources.Validators{})
		if err == nil || !sources.Retryable(err) || attempt == r.Options.Retries {
			return resp, err
		}
		delay := max(time.Duration(1<<attempt)*200*time.Millisecond, sources.RetryAfterOf(err))
		if delay > 30*time.Second {
			return resp, err
		}
		if err = pause(ctx, delay); err != nil {
			return resp, err
		}
	}
	return resp, err
}

func (r *Runner) article(ctx context.Context, link string) (news.Article, error) {
	var article news.Article
	var err error
	for attempt := 0; attempt <= r.Options.Retries; attempt++ {
		if err = r.wait(ctx, link); err != nil {
			return article, err
		}
		article, err = r.Articles.Fetch(ctx, link)
		if !news.Retryable(err) || ctx.Err() != nil || attempt == r.Options.Retries {
			return article, err
		}
		if err = pause(ctx, time.Duration(1<<attempt)*200*time.Millisecond); err != nil {
			return article, err
		}
	}
	return article, err
}

func (r *Runner) runSource(ctx context.Context, src sources.Source) SourceReport {
	report := SourceReport{ID: src.ID}
	if !src.Enabled {
		return report
	}
	page := src
	visited := map[string]bool{}
	attempted := 0
	seen := map[string]bool{}
	for {
		if ctx.Err() != nil {
			report.Error = ctx.Err().Error()
			return report
		}
		if visited[page.URL] {
			report.Error = "pagination cycle"
			return report
		}
		visited[page.URL] = true
		resp, err := r.feed(ctx, page)
		if err != nil {
			report.Error = err.Error()
			return report
		}
		report.Pages++
		base, _ := url.Parse(page.URL)
		if site, err := url.Parse(resp.Feed.Link); err == nil && site.IsAbs() {
			base = site
		}
		for _, item := range resp.Feed.Items {
			if ctx.Err() != nil {
				report.Error = ctx.Err().Error()
				return report
			}
			report.Seen++
			n, err := normalize.Item(src.ID, base, item, r.Options.Until)
			if err != nil {
				report.Invalid++
				slog.Warn("invalid feed record skipped", "source", src.ID, "item", report.Seen, "reason", err)
				continue
			}
			// A valid future date must be excluded, never turned into a fresh guessed date.
			if at, ok := normalize.ParseDate(item.Published); ok {
				n.PublishedAt, n.DateGuessed = at.UTC(), false
			}
			if !n.DateGuessed {
				if report.OldestSeen == nil || n.PublishedAt.Before(*report.OldestSeen) {
					at := n.PublishedAt
					report.OldestSeen = &at
				}
				if !n.PublishedAt.After(r.Options.Since) {
					report.HistoryBoundaryReached = true
				}
				if n.PublishedAt.Before(r.Options.RetentionSince) || n.PublishedAt.Before(r.Options.Since) || n.PublishedAt.After(r.Options.Until) {
					report.OutOfWindow++
					continue
				}
			}
			if seen[n.URL] {
				report.Known++
				continue
			}
			seen[n.URL] = true
			old, known := r.Store.Lookup(src.ID, n.URL, n.GUID)
			sameFeedMetadata := old.Title == n.Title && (n.DateGuessed || old.PublishedAt.Equal(n.PublishedAt))
			// Periodically re-read the article even when the feed did not announce the correction.
			if known && old.TextOrigin == "article" && sameFeedMetadata && time.Since(old.FetchedAt) < time.Hour {
				report.Known++
				continue
			}
			if r.Options.Limit > 0 && attempted >= r.Options.Limit {
				report.ItemLimitReached = true
				return report
			}
			attempted++
			rec := Record{ID: ingest.NewsID(src.ID, n.URL), SourceID: src.ID, SourceName: src.Name, Publisher: src.Publisher, URL: n.URL, GUID: n.GUID,
				Title: n.Title, Body: n.Text, Author: n.Author, Lang: n.Lang, Categories: n.Categories, PublishedAt: n.PublishedAt, DateGuessed: n.DateGuessed, FetchedAt: time.Now().UTC()}
			switch {
			case normalize.HTMLToText(item.Content) != "":
				rec.TextOrigin = "feed_content"
			case n.Text != "":
				rec.TextOrigin = "feed_summary"
			default:
				rec.TextOrigin = "title_only"
			}
			article, fetchErr := r.article(ctx, n.URL)
			if fetchErr != nil {
				rec.FetchError = fetchErr.Error()
				report.ArticleErrors++
			} else {
				rec.Body, rec.TextOrigin = article.Text, "article"
				if strings.TrimSpace(item.Title) == "" && article.Title != "" {
					rec.Title = article.Title
				}
				if article.Author != "" {
					rec.Author = article.Author
				}
				if resolved, err := normalize.CanonicalURL(nil, article.Link); err == nil {
					rec.ResolvedURL = resolved
				}
				if rec.DateGuessed && article.PublishedAt != nil {
					rec.PublishedAt = article.PublishedAt.UTC()
					rec.DateGuessed = false
				}
			}
			if rec.DateGuessed && !r.Options.IncludeUndated {
				report.Undated++
				continue
			}
			if rec.PublishedAt.Before(r.Options.RetentionSince) || rec.PublishedAt.Before(r.Options.Since) || rec.PublishedAt.After(r.Options.Until) {
				report.OutOfWindow++
				continue
			}
			rec.Lang = normalize.DetectLang(rec.Title + " " + rec.Body)
			if rec.Lang == "" {
				rec.Lang = src.Lang
			}
			if err := rec.FullTextInput().Validate(); err != nil {
				report.Invalid++
				slog.Warn("invalid publication skipped", "source", src.ID, "item", report.Seen, "reason", err)
				continue
			}
			report.InWindow++
			rec.ContentHash = hashBody(rec.Body)
			switch r.Store.Put(rec) {
			case "added":
				report.Added++
			case "updated":
				report.Updated++
			default:
				report.Known++
			}
		}
		if resp.Feed.Next == "" {
			return report
		}
		if r.Options.MaxPages > 0 && report.Pages >= r.Options.MaxPages {
			report.PageLimitReached = true
			return report
		}
		pageBase, _ := url.Parse(page.URL)
		next, err := normalize.CanonicalURL(pageBase, resp.Feed.Next)
		if err != nil {
			report.Error = "invalid next page"
			return report
		}
		original, _ := url.Parse(src.URL)
		nextURL, _ := url.Parse(next)
		if !strings.EqualFold(original.Host, nextURL.Host) {
			report.Error = "cross-host feed pagination is not allowed"
			return report
		}
		page.URL = next
	}
}
