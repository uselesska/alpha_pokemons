package companies

import (
	"context"
	"errors"
	"regexp"
	"strings"
	"unicode/utf8"
)

// Directory — поиск компании для администратора: выбрать, для кого проверить новость (GET /admin/companies).
// Postgres — storage.Companies, моки — демо-компании из фикстур.
type Directory interface {
	Search(ctx context.Context, q SearchQuery) (SearchPage, error)
}

// LargeBusinessRevenueRUB — крупный бизнес по кейсу: выручка больше 15 млрд ₽ в год.
const LargeBusinessRevenueRUB = 15_000_000_000

// Пределы запроса.
const (
	DefaultSearchLimit = 20
	MaxSearchLimit     = 100
	MaxQueryChars      = 100
)

var ErrBadCursor = errors.New("bad cursor")

// SearchQuery — что ищет администратор.
type SearchQuery struct {
	Query     string // id, код ОКВЭД или слово из отрасли, региона, города; пусто — все
	LargeOnly bool   // только выручка > 15 млрд ₽
	Limit     int
	Cursor    string
}

// SearchPage — ответ GET /admin/companies (AdminCompanyPage в contracts/openapi/public-api.yaml).
type SearchPage struct {
	Items      []Summary `json:"items"`
	Total      int       `json:"total"`
	NextCursor *string   `json:"next_cursor"`
}

// Summary — строка списка: достаточно, чтобы отличить компании друг от друга без названий (данные обезличены).
type Summary struct {
	CompanyID        string   `json:"company_id"`
	DataSource       string   `json:"data_source"` // dataset | demo_fixture
	Industry         Industry `json:"industry"`
	Location         Location `json:"location"`
	AnnualRevenueRUB *string  `json:"annual_revenue_rub"`
	LargeBusiness    *bool    `json:"large_business"` // nil — выручка неизвестна
	GroupID          *string  `json:"group_id"`
}

// Вид запроса определяет, по чему искать.
const (
	QueryAll   = "all"
	QueryID    = "id"    // U_123 — id целиком или начало
	QueryOKVED = "okved" // 24, 24.1, 24.10 — код ОКВЭД целиком или начало
	QueryText  = "text"  // слово из отрасли, региона или города
)

var (
	idQueryRe    = regexp.MustCompile(`^[Uu]_[0-9]*$`)
	okvedQueryRe = regexp.MustCompile(`^[0-9]{1,2}(\.[0-9]{0,2})*$`)
)

// Normalize проверяет запрос и определяет его вид. Неверный запрос — ErrBadQuery.
func (q SearchQuery) Normalize() (SearchQuery, string, error) {
	q.Query = strings.Join(strings.Fields(q.Query), " ")
	if !utf8.ValidString(q.Query) || utf8.RuneCountInString(q.Query) > MaxQueryChars {
		return q, "", ErrBadQuery
	}
	if q.Limit == 0 {
		q.Limit = DefaultSearchLimit
	}
	if q.Limit < 1 || q.Limit > MaxSearchLimit {
		return q, "", ErrBadQuery
	}
	switch {
	case q.Query == "":
		return q, QueryAll, nil
	case idQueryRe.MatchString(q.Query):
		q.Query = "U_" + q.Query[2:]
		return q, QueryID, nil
	case okvedQueryRe.MatchString(q.Query):
		return q, QueryOKVED, nil
	}
	return q, QueryText, nil
}

var ErrBadQuery = errors.New("bad search query")

// LargeBusiness — крупный ли бизнес по выручке-строке (decimal из Postgres); nil — выручка неизвестна.
func LargeBusiness(revenue *string) *bool {
	if revenue == nil {
		return nil
	}
	// Сравниваем строки, а не float: numeric(20,2) не теряет точность по дороге.
	whole, frac, _ := strings.Cut(*revenue, ".")
	whole = strings.TrimLeft(whole, "0")
	const threshold = "15000000000"
	large := len(whole) > len(threshold) || (len(whole) == len(threshold) &&
		(whole > threshold || whole == threshold && strings.Trim(frac, "0") != ""))
	return &large
}

// Matches — подходит ли компания под запрос (для моков; Postgres ищет тем же правилам в SQL).
func (s Summary) Matches(kind, query string, largeOnly bool) bool {
	if largeOnly && (s.LargeBusiness == nil || !*s.LargeBusiness) {
		return false
	}
	switch kind {
	case QueryID:
		return strings.HasPrefix(s.CompanyID, query)
	case QueryOKVED:
		return s.Industry.OKVEDCode != nil && strings.HasPrefix(*s.Industry.OKVEDCode, query)
	case QueryText:
		q := strings.ToLower(query)
		for _, field := range []*string{s.Industry.OKVEDName, s.Location.Region, s.Location.City} {
			if field != nil && strings.Contains(strings.ToLower(*field), q) {
				return true
			}
		}
		return false
	}
	return true
}
