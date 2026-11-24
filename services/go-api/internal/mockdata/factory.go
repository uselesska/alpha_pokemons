// Package mockdata — фабрика моков ленты, инсайтов и профилей: ответы по contracts/openapi собираются
// из фикстур contracts/fixtures, чтобы фронт работал по контракту, пока агент не готов.
// Включается API_MOCKS=true; на сервере для жюри выключена.
//
// Фикстуры написаны для одной роли (финдиректор). Для других ролей фабрика пересчитывает силу влияния
// по типу события — лента перестраивается при смене роли так же, как будет в проде (w_role в ранжировании).
package mockdata

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/companies"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
)

// roleWeights — насколько тип события важен роли; нет в таблице — 1. Только для моков:
// в проде это w_role из ранжирования py-ai.
var roleWeights = map[string]map[string]float64{
	"owner":            {"key_rate": 0.8, "labour_market": 0.9, "consumer_demand": 1.2, "industry_demand": 1.25, "macro_growth": 1.3},
	"ceo":              {"key_rate": 0.85, "labour_market": 1.1, "consumer_demand": 1.15, "industry_demand": 1.2, "macro_growth": 1.1},
	"cfo":              {},
	"chief_accountant": {"key_rate": 0.7, "labour_market": 1.2, "consumer_demand": 0.7, "industry_demand": 0.7, "macro_growth": 0.6},
	"treasurer":        {"key_rate": 1.15, "labour_market": 0.6, "consumer_demand": 0.7, "industry_demand": 0.8, "macro_growth": 0.9},
}

func roleWeight(role, eventType string) float64 {
	if w, ok := roleWeights[role][eventType]; ok {
		return w
	}
	return 1
}

// Factory отдаёт ленту, карточки и профили компаний из фикстур.
type Factory struct {
	cards     []*fixture
	byID      map[string]*fixture
	companies []string
	profiles  map[string]json.RawMessage
}

type fixture struct {
	file        string
	doc         object
	id          string
	companyID   string
	role        string
	eventType   string
	publishedAt time.Time
	impact      insights.Impact
}

// Load читает dir/insights/*.json и dir/companies/*.json. Схему целиком здесь не проверяем — это делают контракт-тесты
// (go test ./internal/httpapi и pytest в py-ai); здесь — только то, без чего фабрика не работает.
func Load(dir string) (*Factory, error) {
	paths, err := filepath.Glob(filepath.Join(dir, "insights", "*.json"))
	if err != nil {
		return nil, err
	}
	if len(paths) == 0 {
		return nil, fmt.Errorf("нет фикстур в %s (MOCK_FIXTURES_DIR)", filepath.Join(dir, "insights"))
	}
	slices.Sort(paths)
	f := &Factory{byID: map[string]*fixture{}, profiles: map[string]json.RawMessage{}}
	for _, path := range paths {
		fx, err := readFixture(path)
		if err != nil {
			return nil, fmt.Errorf("%s: %w", filepath.Base(path), err)
		}
		if prev, dup := f.byID[fx.id]; dup {
			return nil, fmt.Errorf("%s: id %s уже есть в %s", fx.file, fx.id, prev.file)
		}
		f.cards = append(f.cards, fx)
		f.byID[fx.id] = fx
		if !slices.Contains(f.companies, fx.companyID) {
			f.companies = append(f.companies, fx.companyID)
		}
	}
	profilePaths, err := filepath.Glob(filepath.Join(dir, "companies", "*.json"))
	if err != nil {
		return nil, err
	}
	for _, path := range profilePaths {
		raw, err := os.ReadFile(path)
		if err != nil {
			return nil, err
		}
		var p companies.Profile
		if err := json.Unmarshal(raw, &p); err != nil {
			return nil, fmt.Errorf("%s: %w", path, err)
		}
		if !f.HasCompany(p.CompanyID) || p.DataSource != "demo_fixture" {
			return nil, fmt.Errorf("%s: ожидается профиль демо-компании с data_source=demo_fixture", path)
		}
		if _, exists := f.profiles[p.CompanyID]; exists {
			return nil, fmt.Errorf("повтор профиля %s", p.CompanyID)
		}
		f.profiles[p.CompanyID] = raw
	}
	return f, nil
}

func (f *Factory) Profile(ctx context.Context, companyID string) (companies.Profile, error) {
	raw, ok := f.profiles[companyID]
	if !ok || scenario(ctx) == ScenarioEmpty {
		return companies.Profile{}, companies.ErrNotFound
	}
	var p companies.Profile
	if err := json.Unmarshal(raw, &p); err != nil {
		return companies.Profile{}, err
	}
	p.Complete()
	return p, nil
}

func readFixture(path string) (*fixture, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	doc, err := parseObject(data)
	if err != nil {
		return nil, err
	}
	var head struct {
		ID        string          `json:"id"`
		CompanyID string          `json:"company_id"`
		Role      string          `json:"role"`
		Impact    insights.Impact `json:"impact"`
		Event     struct {
			EventType   string    `json:"event_type"`
			PublishedAt time.Time `json:"published_at"`
		} `json:"event"`
	}
	if err := json.Unmarshal(data, &head); err != nil {
		return nil, err
	}
	if head.ID == "" || head.CompanyID == "" || !auth.ValidRole(head.Role) {
		return nil, fmt.Errorf("нужны id, company_id и role из контракта (id=%q company_id=%q role=%q)",
			head.ID, head.CompanyID, head.Role)
	}
	return &fixture{
		file: filepath.Base(path), doc: doc, id: head.ID, companyID: head.CompanyID, role: head.Role,
		eventType: head.Event.EventType, publishedAt: head.Event.PublishedAt, impact: head.Impact,
	}, nil
}

// Len — сколько карточек загружено.
func (f *Factory) Len() int { return len(f.cards) }

// Companies — демо-компании в порядке фикстур.
func (f *Factory) Companies() []string { return slices.Clone(f.companies) }

// HasCompany — есть ли компания в фикстурах.
func (f *Factory) HasCompany(id string) bool { return slices.Contains(f.companies, id) }

// DefaultViewer — пользователь для запросов без токена: финдиректор первой компании.
func (f *Factory) DefaultViewer() auth.Viewer {
	return auth.Viewer{UserID: "demo:default", CompanyID: f.companies[0], Role: "cfo"}
}

func (f *Factory) Feed(ctx context.Context, q insights.FeedQuery) (insights.FeedPage, error) {
	page := insights.FeedPage{CompanyID: q.CompanyID, Role: q.Role, Items: []insights.Summary{}}
	offset, err := decodeCursor(q.Cursor)
	if err != nil {
		return page, err
	}
	if scenario(ctx) == ScenarioEmpty {
		return page, nil
	}

	var items []insights.Summary
	for _, fx := range f.cards {
		if fx.companyID != q.CompanyID {
			continue
		}
		raw, impact, err := fx.forRole(q.Role)
		if err != nil {
			return page, err
		}
		if !impact.MatchesFilter(q.Impact) {
			continue
		}
		s, err := insights.Summarize(raw)
		if err != nil {
			return page, fmt.Errorf("%s: %w", fx.file, err)
		}
		if q.BankView && !s.HasBankView() {
			continue
		}
		items = append(items, s)
	}
	slices.SortStableFunc(items, func(a, b insights.Summary) int {
		if a.Impact.Score != b.Impact.Score {
			return cmpDesc(a.Impact.Score, b.Impact.Score)
		}
		if !a.Event.PublishedAt.Equal(b.Event.PublishedAt) {
			return b.Event.PublishedAt.Compare(a.Event.PublishedAt)
		}
		return strings.Compare(a.ID, b.ID)
	})

	page.Total = len(items)
	start := min(offset, len(items))
	end := min(start+q.Limit, len(items))
	page.Items = append(page.Items, items[start:end]...)
	if end < len(items) {
		next := encodeCursor(end)
		page.NextCursor = &next
	}
	return page, nil
}

func (f *Factory) Insight(ctx context.Context, companyID, role, id string) (json.RawMessage, error) {
	fx, ok := f.byID[id]
	if !ok || fx.companyID != companyID || scenario(ctx) == ScenarioEmpty {
		return nil, insights.ErrNotFound
	}
	raw, _, err := fx.forRole(role)
	return raw, err
}

// forRole — карточка в интерпретации для роли: меняются role и impact.score, остальное — как в фикстуре.
func (fx *fixture) forRole(role string) (json.RawMessage, insights.Impact, error) {
	impact := fx.impact
	if role != fx.role {
		score := impact.Score * roleWeight(role, fx.eventType) / roleWeight(fx.role, fx.eventType)
		impact.Score = math.Round(min(max(score, 0), 1)*100) / 100
	}
	roleJSON, err := json.Marshal(role)
	if err != nil {
		return nil, impact, err
	}
	impactJSON, err := json.Marshal(impact)
	if err != nil {
		return nil, impact, err
	}
	raw, err := fx.doc.with(map[string]json.RawMessage{"role": roleJSON, "impact": impactJSON}).MarshalJSON()
	return raw, impact, err
}

func cmpDesc(a, b float64) int {
	if a > b {
		return -1
	}
	return 1
}

// Курсор — смещение в отсортированной ленте. Для фронта он непрозрачный: в проде станет keyset-курсором.
func encodeCursor(offset int) string {
	return base64.RawURLEncoding.EncodeToString([]byte("o:" + strconv.Itoa(offset)))
}

func decodeCursor(s string) (int, error) {
	if s == "" {
		return 0, nil
	}
	b, err := base64.RawURLEncoding.DecodeString(s)
	if err != nil {
		return 0, insights.ErrBadCursor
	}
	n, err := strconv.Atoi(strings.TrimPrefix(string(b), "o:"))
	if err != nil || n < 0 || !bytes.HasPrefix(b, []byte("o:")) {
		return 0, insights.ErrBadCursor
	}
	return n, nil
}

// object — JSON-объект с сохранённым порядком ключей: ответ мока читается так же, как фикстура.
type object struct {
	keys   []string
	values map[string]json.RawMessage
}

func parseObject(data []byte) (object, error) {
	dec := json.NewDecoder(bytes.NewReader(data))
	if tok, err := dec.Token(); err != nil || tok != json.Delim('{') {
		return object{}, errors.New("фикстура должна быть JSON-объектом")
	}
	o := object{values: map[string]json.RawMessage{}}
	for dec.More() {
		tok, err := dec.Token()
		if err != nil {
			return object{}, err
		}
		key := tok.(string)
		var v json.RawMessage
		if err := dec.Decode(&v); err != nil {
			return object{}, err
		}
		if _, dup := o.values[key]; !dup {
			o.keys = append(o.keys, key)
		}
		o.values[key] = v
	}
	return o, nil
}

// with — копия объекта с заменёнными значениями.
func (o object) with(patch map[string]json.RawMessage) object {
	values := make(map[string]json.RawMessage, len(o.values))
	for k, v := range o.values {
		values[k] = v
	}
	for k, v := range patch {
		values[k] = v
	}
	return object{keys: o.keys, values: values}
}

func (o object) MarshalJSON() ([]byte, error) {
	var b bytes.Buffer
	b.WriteByte('{')
	for i, k := range o.keys {
		if i > 0 {
			b.WriteByte(',')
		}
		key, err := json.Marshal(k)
		if err != nil {
			return nil, err
		}
		b.Write(key)
		b.WriteByte(':')
		b.Write(o.values[k])
	}
	b.WriteByte('}')
	return b.Bytes(), nil
}
