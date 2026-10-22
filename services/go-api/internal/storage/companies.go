package storage

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"regexp"
	"strings"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
)

type Companies struct{ DB *pgxpool.Pool }

var _ companies.Store = Companies{}

func (s Companies) Profile(ctx context.Context, companyID string) (companies.Profile, error) {
	// Один снимок для реквизитов и графа: параллельная загрузка CSV не смешает версии данных.
	tx, err := s.DB.BeginTx(ctx, pgx.TxOptions{IsoLevel: pgx.RepeatableRead, AccessMode: pgx.ReadOnly})
	if err != nil {
		return companies.Profile{}, err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))
	p := companies.Profile{CompanyID: companyID, DataSource: "dataset"}
	err = tx.QueryRow(ctx, `SELECT mainokved_code, mainokved_name, revenue_company::text,
		amount_workers_fns_gradation, amount_workers_spark_gradation, city, region,
		cl_product_rko_mark, cl_product_gar_mark, cl_product_loa_mark, cl_product_lea_mark,
		cl_product_dep_mark, cl_product_zpp_mark, factoring_mark, fts_flag, fts_countries, c.group_id,
		CASE WHEN c.group_id IS NOT NULL THEN (SELECT count(*) FROM companies g WHERE g.group_id = c.group_id) END,
		(SELECT finished_at FROM data_load_runs WHERE status = 'success' ORDER BY id DESC LIMIT 1)
		FROM companies c WHERE synthetic_u = $1`, companyID).Scan(
		&p.Industry.OKVEDCode, &p.Industry.OKVEDName, &p.Scale.AnnualRevenueRUB,
		&p.Scale.EmployeesFNS, &p.Scale.EmployeesSPARK, &p.Location.City, &p.Location.Region,
		&p.BankProducts.RKO, &p.BankProducts.Guarantees, &p.BankProducts.Loans, &p.BankProducts.Leasing,
		&p.BankProducts.Deposits, &p.BankProducts.Payroll, &p.BankProducts.Factoring,
		&p.ForeignTrade.HasCustomsData, &p.ForeignTrade.Countries, &p.Group.ID, &p.Group.KnownCompaniesCount, &p.DataUpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return companies.Profile{}, companies.ErrNotFound
	}
	if err != nil {
		return companies.Profile{}, err
	}
	if p.DataUpdatedAt != nil {
		updated := p.DataUpdatedAt.UTC()
		p.DataUpdatedAt = &updated
	}
	rows, err := tx.Query(ctx, paymentExposureSQL, companyID)
	if err != nil {
		return companies.Profile{}, err
	}
	defer rows.Close()
	for rows.Next() {
		var direction string
		var e companies.PaymentExposure
		var industries []byte
		if err := rows.Scan(&direction, &e.CounterpartiesCount, &e.KnownIndustryCount, &e.TotalAmountRUB, &e.KnownIndustryPaymentShare, &industries); err != nil {
			return companies.Profile{}, err
		}
		if err := json.Unmarshal(industries, &e.TopIndustries); err != nil {
			return companies.Profile{}, err
		}
		if direction == "outgoing" {
			p.Counterparties.Outgoing = e
		} else {
			p.Counterparties.Incoming = e
		}
	}
	if err := rows.Err(); err != nil {
		return companies.Profile{}, err
	}
	if err := tx.Commit(ctx); err != nil {
		return companies.Profile{}, err
	}
	p.Complete()
	return p, nil
}

// Доли считаются от всех платежей направления, включая контрагентов без ОКВЭД.
// Числа рублей остаются decimal-строками; float используется только для долей.
const paymentExposureSQL = `
WITH edges AS (
    SELECT 'outgoing' AS direction, beneficiary AS counterparty, pay_amt FROM payments WHERE payer = $1
    UNION ALL
    SELECT 'incoming', payer, pay_amt FROM payments WHERE beneficiary = $1
), annotated AS (
    SELECT e.*, c.okved_class FROM edges e LEFT JOIN companies c ON c.synthetic_u = e.counterparty
), totals AS (
    SELECT d.direction, count(a.counterparty) AS counterparties_count,
        count(a.okved_class) AS known_count, coalesce(sum(a.pay_amt), 0) AS total,
        coalesce(sum(a.pay_amt) FILTER (WHERE a.okved_class IS NOT NULL), 0) AS known_amount
    FROM (VALUES ('outgoing'), ('incoming')) d(direction)
    LEFT JOIN annotated a ON a.direction = d.direction GROUP BY d.direction
), ranked AS (
    SELECT direction, okved_class, sum(pay_amt) AS amount,
        row_number() OVER (PARTITION BY direction ORDER BY sum(pay_amt) DESC, okved_class) AS rank
    FROM annotated WHERE okved_class IS NOT NULL GROUP BY direction, okved_class
)
SELECT t.direction, t.counterparties_count, t.known_count, t.total::text,
    (t.known_amount / nullif(t.total, 0))::float8,
    coalesce((SELECT jsonb_agg(jsonb_build_object('okved_class', r.okved_class,
        'amount_rub', r.amount::text, 'payment_share', (r.amount / t.total)::float8)
        ORDER BY r.amount DESC, r.okved_class)
        FROM ranked r WHERE r.direction = t.direction AND r.rank <= 5 AND t.total > 0), '[]'::jsonb)
FROM totals t`

var _ companies.Directory = Companies{}

// Search — поиск компании для администратора: по id или коду ОКВЭД — с начала, по словам — в названии
// отрасли, регионе и городе. Крупные компании — первыми: сортировка по выручке, неизвестная выручка в конце.
func (s Companies) Search(ctx context.Context, q companies.SearchQuery) (companies.SearchPage, error) {
	page := companies.SearchPage{Items: []companies.Summary{}}
	q, kind, err := q.Normalize()
	if err != nil {
		return page, err
	}
	after, err := decodeCompanyCursor(q.Cursor)
	if err != nil {
		return page, err
	}
	tx, err := s.DB.BeginTx(ctx, pgx.TxOptions{IsoLevel: pgx.RepeatableRead, AccessMode: pgx.ReadOnly})
	if err != nil {
		return page, err
	}
	defer tx.Rollback(context.WithoutCancel(ctx))
	args := []any{kind, q.Query, "%" + likeEscape(q.Query) + "%", q.LargeOnly}
	if err := tx.QueryRow(ctx, `SELECT count(*) FROM companies WHERE `+companySearchFilter, args...).Scan(&page.Total); err != nil {
		return page, err
	}
	rows, err := tx.Query(ctx, `SELECT synthetic_u, mainokved_code, mainokved_name, region, city, revenue_company::text, group_id,
			coalesce(revenue_company, -1)::text
		FROM companies WHERE `+companySearchFilter+`
			AND ($5::text IS NULL OR coalesce(revenue_company, -1) < $5::numeric
				OR (coalesce(revenue_company, -1) = $5::numeric AND synthetic_u > $6))
		ORDER BY coalesce(revenue_company, -1) DESC, synthetic_u
		LIMIT $7`, append(args, after.revenue(), after.id(), q.Limit+1)...)
	if err != nil {
		return page, err
	}
	defer rows.Close()
	var last companyCursor
	for rows.Next() {
		var c companies.Summary
		var key string
		if err := rows.Scan(&c.CompanyID, &c.Industry.OKVEDCode, &c.Industry.OKVEDName, &c.Location.Region, &c.Location.City,
			&c.AnnualRevenueRUB, &c.GroupID, &key); err != nil {
			return page, err
		}
		if len(page.Items) == q.Limit {
			next := encodeCompanyCursor(last)
			page.NextCursor = &next
			break
		}
		c.DataSource, c.LargeBusiness = "dataset", companies.LargeBusiness(c.AnnualRevenueRUB)
		page.Items = append(page.Items, c)
		last = companyCursor{Revenue: key, ID: c.CompanyID}
	}
	rows.Close()
	if err := rows.Err(); err != nil {
		return page, err
	}
	return page, tx.Commit(ctx)
}

// companySearchFilter — $1 вид запроса, $2 запрос, $3 шаблон ILIKE, $4 только крупные.
const companySearchFilter = `(CASE $1::text
		WHEN 'id' THEN starts_with(synthetic_u, $2::text)
		WHEN 'okved' THEN coalesce(starts_with(mainokved_code, $2::text), false)
		WHEN 'text' THEN coalesce(mainokved_name ILIKE $3::text, false) OR coalesce(region ILIKE $3::text, false)
			OR coalesce(city ILIKE $3::text, false)
		ELSE true END)
	AND (NOT $4::boolean OR revenue_company > 15000000000)`

// likeEscape — запрос пользователя как текст, а не шаблон: «100%» ищет «100%».
func likeEscape(s string) string {
	return strings.NewReplacer(`\`, `\`, `%`, `\%`, `_`, `\_`).Replace(s)
}

// companyCursor — последняя компания страницы: ключ сортировки (выручка, -1 если неизвестна) и id.
type companyCursor struct {
	Revenue string `json:"r"`
	ID      string `json:"i"`
}

const companyCursorPrefix = "c1:"

var revenueKeyRe = regexp.MustCompile(`^-?[0-9]+(\.[0-9]+)?$`)

func encodeCompanyCursor(c companyCursor) string {
	raw, _ := json.Marshal(c) // две строки: ошибки не бывает
	return base64.RawURLEncoding.EncodeToString(append([]byte(companyCursorPrefix), raw...))
}

func decodeCompanyCursor(s string) (*companyCursor, error) {
	if s == "" {
		return nil, nil
	}
	raw, err := base64.RawURLEncoding.DecodeString(s)
	if err != nil {
		return nil, companies.ErrBadCursor
	}
	body, ok := strings.CutPrefix(string(raw), companyCursorPrefix)
	var c companyCursor
	if !ok || json.Unmarshal([]byte(body), &c) != nil || !revenueKeyRe.MatchString(c.Revenue) || c.ID == "" {
		return nil, companies.ErrBadCursor
	}
	return &c, nil
}

func (c *companyCursor) revenue() *string {
	if c == nil {
		return nil
	}
	return &c.Revenue
}

func (c *companyCursor) id() string {
	if c == nil {
		return ""
	}
	return c.ID
}
