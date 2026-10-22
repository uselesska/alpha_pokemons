package mockdata

import (
	"cmp"
	"context"
	"encoding/json"
	"math/big"
	"slices"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
)

var _ companies.Directory = (*Factory)(nil)

// Search — поиск среди демо-компаний из фикстур по тем же правилам, что в Postgres (storage.Companies).
func (f *Factory) Search(ctx context.Context, q companies.SearchQuery) (companies.SearchPage, error) {
	page := companies.SearchPage{Items: []companies.Summary{}}
	q, kind, err := q.Normalize()
	if err != nil {
		return page, err
	}
	offset, err := decodeCursor(q.Cursor)
	if err != nil {
		return page, companies.ErrBadCursor
	}
	if scenario(ctx) == ScenarioEmpty {
		return page, nil
	}
	var all []companies.Summary
	for _, id := range f.companies {
		raw, ok := f.profiles[id]
		if !ok {
			continue
		}
		var p companies.Profile
		if err := json.Unmarshal(raw, &p); err != nil {
			return page, err
		}
		s := companies.Summary{CompanyID: p.CompanyID, DataSource: p.DataSource, Industry: p.Industry, Location: p.Location,
			AnnualRevenueRUB: p.Scale.AnnualRevenueRUB, LargeBusiness: companies.LargeBusiness(p.Scale.AnnualRevenueRUB), GroupID: p.Group.ID}
		if s.Matches(kind, q.Query, q.LargeOnly) {
			all = append(all, s)
		}
	}
	slices.SortFunc(all, func(a, b companies.Summary) int {
		if c := revenue(b).Cmp(revenue(a)); c != 0 {
			return c
		}
		return cmp.Compare(a.CompanyID, b.CompanyID)
	})
	page.Total = len(all)
	start := min(offset, len(all))
	end := min(start+q.Limit, len(all))
	page.Items = append(page.Items, all[start:end]...)
	if end < len(all) {
		next := encodeCursor(end)
		page.NextCursor = &next
	}
	return page, nil
}

// revenue — выручка для сортировки; неизвестная — -1, в конец списка, как в Postgres.
func revenue(s companies.Summary) *big.Rat {
	r := big.NewRat(-1, 1)
	if s.AnnualRevenueRUB != nil {
		r.SetString(*s.AnnualRevenueRUB)
	}
	return r
}
