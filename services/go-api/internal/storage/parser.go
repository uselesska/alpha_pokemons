package storage

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"slices"
	"sync"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/dedup"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/ingest/normalize"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/mlinput"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/newsparser"
)

// Parser persists full-text publications and their ML inputs in one transaction.
// A session lock excludes other full-text parsers across the entire read/crawl/save cycle.
type Parser struct {
	*newsparser.Store
	conn    *pgxpool.Conn
	ctx     context.Context
	mu      sync.Mutex
	changed map[string]bool
	cutoff  time.Time
	closed  bool
}

var _ newsparser.Repository = (*Parser)(nil)

func OpenParser(ctx context.Context, db *pgxpool.Pool, cutoff time.Time) (*Parser, error) {
	conn, err := db.Acquire(ctx)
	if err != nil {
		return nil, err
	}
	p := &Parser{conn: conn, ctx: ctx, changed: map[string]bool{}, cutoff: cutoff}
	var locked bool
	if err := conn.QueryRow(ctx, `SELECT pg_try_advisory_lock(736424,hashtext(current_schema()))`).Scan(&locked); err != nil {
		conn.Release()
		return nil, err
	}
	if !locked {
		conn.Release()
		return nil, errors.New("another PostgreSQL full-text parser is running")
	}
	rows, err := conn.Query(ctx, `SELECT n.id,n.source_id,s.name,s.publisher,n.url,coalesce(n.resolved_url,''),coalesce(n.guid,''),n.title,n.body,
 coalesce(n.author,''),coalesce(n.lang,''),n.categories,n.published_at,n.fetched_at,n.date_guessed,n.text_origin,coalesce(n.fetch_error,''),coalesce(n.content_hash,'')
 FROM news n JOIN ingest_sources s ON s.id=n.source_id WHERE n.published_at >= $1 ORDER BY n.published_at,n.id`, cutoff)
	if err != nil {
		_ = p.Close()
		return nil, err
	}
	var records []newsparser.Record
	for rows.Next() {
		var r newsparser.Record
		if err := rows.Scan(&r.ID, &r.SourceID, &r.SourceName, &r.Publisher, &r.URL, &r.ResolvedURL, &r.GUID, &r.Title, &r.Body, &r.Author, &r.Lang, &r.Categories, &r.PublishedAt, &r.FetchedAt, &r.DateGuessed, &r.TextOrigin, &r.FetchError, &r.ContentHash); err != nil {
			rows.Close()
			_ = p.Close()
			return nil, err
		}
		if r.ContentHash == "" {
			r.ContentHash = mlinput.Hash([]byte(r.Body))
		}
		records = append(records, r)
	}
	err = rows.Err()
	rows.Close()
	if err != nil {
		_ = p.Close()
		return nil, err
	}
	p.Store = newsparser.NewBuffer(records)
	return p, nil
}

// PostgreSQL keeps historical evidence. The active corpus is filtered at OpenParser;
// physical deletion needs an explicit policy for annotations, snapshots and insights.
func (p *Parser) PruneBefore(time.Time) int { return 0 }

func (p *Parser) Put(r newsparser.Record) string {
	p.mu.Lock()
	defer p.mu.Unlock()
	result := p.Store.Put(r)
	if result != "known" {
		actual, ok := p.Lookup(r.SourceID, r.URL, r.GUID)
		if !ok && r.ResolvedURL != "" {
			actual, ok = p.Lookup(r.SourceID, r.ResolvedURL, "")
		}
		if ok {
			p.changed[actual.ID] = true
		}
	}
	return result
}

func (p *Parser) Save() error {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.closed {
		return errors.New("PostgreSQL parser store is closed")
	}
	// Persist successful source results even after SIGINT, using a bounded cleanup context.
	ctx, cancel := context.WithTimeout(context.WithoutCancel(p.ctx), 30*time.Second)
	defer cancel()
	records := p.Records()
	slices.SortStableFunc(records, func(a, b newsparser.Record) int { return a.PublishedAt.Compare(b.PublishedAt) })
	raw := make([]json.RawMessage, len(records))
	for i, r := range records {
		records[i].ContentHash = mlinput.Hash([]byte(r.Body))
		value, err := r.FullTextInput().JSON()
		if err != nil {
			slog.Warn("invalid full-text input skipped", "id", r.ID, "error", err)
			continue
		}
		raw[i] = value
	}
	tx, err := p.conn.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))
	index := dedup.NewIndex()
	rows, err := tx.Query(ctx, `SELECT url,simhash,published_at,cluster_id FROM news WHERE published_at >= $1`, p.cutoff)
	if err != nil {
		return err
	}
	for rows.Next() {
		var link string
		var fp, cluster int64
		var at time.Time
		if err := rows.Scan(&link, &fp, &at, &cluster); err != nil {
			rows.Close()
			return err
		}
		index.PutFingerprint(link, dedup.Fingerprint(uint64(fp)), at, int(cluster))
	}
	err = rows.Err()
	rows.Close()
	if err != nil {
		return err
	}
	for i, r := range records {
		if raw[i] == nil {
			continue
		}
		if p.changed[r.ID] {
			if err := p.saveRecord(ctx, tx, index, r); err != nil {
				return fmt.Errorf("save news %s: %w", r.ID, err)
			}
		}
		// Repair a missing snapshot after a legacy ingest/import, without re-downloading articles.
		tag, err := tx.Exec(ctx, `INSERT INTO news_input_versions(news_id,source_news_id,schema_version,input_hash,payload)
   VALUES($1,$1,'news-fulltext/1',$2,$3) ON CONFLICT(source_news_id,schema_version,input_hash) DO NOTHING`, r.ID, mlinput.Hash(raw[i]), raw[i])
		if err != nil {
			return err
		}
		if p.changed[r.ID] && tag.RowsAffected() == 0 {
			// A correction may restore a previously observed text (A -> B -> A).
			_, err = tx.Exec(ctx, `UPDATE news_input_heads h SET version_id=v.id
				FROM news_input_versions v WHERE v.source_news_id=$1 AND v.input_hash=$2
				AND h.source_news_id=$1 AND h.version_id<>v.id`, r.ID, mlinput.Hash(raw[i]))
			if err != nil {
				return err
			}
		}
	}
	if err := tx.Commit(ctx); err != nil {
		return err
	}
	clear(p.changed)
	return nil
}

func (p *Parser) saveRecord(ctx context.Context, tx pgx.Tx, index *dedup.Index, r newsparser.Record) error {
	var id, link string
	var cluster int64
	err := tx.QueryRow(ctx, `SELECT id,url,cluster_id FROM news WHERE id=$1 OR url=$2 FOR UPDATE`, r.ID, r.URL).Scan(&id, &link, &cluster)
	fp := dedup.Simhash(r.Title + "\n" + r.Body)
	if errors.Is(err, pgx.ErrNoRows) {
		doc := dedup.Doc{URL: r.URL, Text: r.Title + "\n" + r.Body, PublishedAt: r.PublishedAt}
		match := index.Lookup(doc)
		rec := ingest.Record{ID: r.ID, News: normalize.News{SourceID: r.SourceID, GUID: r.GUID, Title: r.Title, Text: r.Body, URL: r.URL, PublishedAt: r.PublishedAt, DateGuessed: r.DateGuessed, Lang: r.Lang, Author: r.Author, Categories: r.Categories}, Simhash: fp}
		if match.Duplicate {
			rec.Cluster, rec.Distance = match.Cluster, match.Distance
		}
		// Reuse legacy clustering/queue transactions, including regulator priority.
		var kind string
		if err := tx.QueryRow(ctx, `SELECT kind FROM ingest_sources WHERE id=$1`, r.SourceID).Scan(&kind); err != nil {
			return err
		}
		if kind == "regulator" {
			rec.Priority = ingest.PriorityRegulator
		}
		c, inserted, err := insertNewsTx(ctx, tx, rec)
		if err != nil {
			return err
		}
		if !inserted {
			return errors.New("publication changed concurrently; retry the parser")
		}
		cluster = int64(c)
	} else if err != nil {
		return err
	} else if id != r.ID || link != r.URL {
		return errors.New("publication identity changed concurrently; retry the parser")
	}
	_, err = tx.Exec(ctx, `UPDATE news SET title=$2,body=$3,author=nullif($4,''),lang=nullif($5,''),categories=$6,published_at=$7,date_guessed=$8,
 fetched_at=$9,resolved_url=nullif($10,''),text_origin=$11,fetch_error=nullif($12,''),content_hash=$13,simhash=$14 WHERE id=$1`,
		r.ID, r.Title, r.Body, r.Author, r.Lang, nonNil(r.Categories), r.PublishedAt, r.DateGuessed, r.FetchedAt, r.ResolvedURL, r.TextOrigin, r.FetchError, r.ContentHash, int64(uint64(fp)))
	if err != nil {
		return err
	}
	_, err = tx.Exec(ctx, `UPDATE event_clusters SET first_published_at=(SELECT min(published_at) FROM news WHERE cluster_id=$1),
 last_published_at=(SELECT max(published_at) FROM news WHERE cluster_id=$1),updated_at=now() WHERE id=$1`, cluster)
	if err != nil {
		return err
	}
	index.PutFingerprint(r.URL, fp, r.PublishedAt, int(cluster))
	return nil
}

func (p *Parser) Close() error {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.closed {
		return nil
	}
	p.closed = true
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	var unlocked bool
	err := p.conn.QueryRow(ctx, `SELECT pg_advisory_unlock(736424,hashtext(current_schema()))`).Scan(&unlocked)
	if err != nil {
		_ = p.conn.Hijack().Close(ctx)
		return err
	}
	p.conn.Release()
	return nil
}
