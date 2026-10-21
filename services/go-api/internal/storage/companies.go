package storage

import (
	"context"
	"encoding/json"
	"errors"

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
