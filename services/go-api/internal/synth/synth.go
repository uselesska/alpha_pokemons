// Package synth генерирует синтетический набор в формате CSV организаторов (data/synthetic): чистый git clone
// проходит весь сценарий без данных организаторов, которых в git нет.
//
// Что внутри:
//   - демо-компании U_9000001…U_9000003 ровно с теми признаками и платежами, что в профилях-фикстурах
//     contracts/fixtures/companies (на них ссылаются карточки и тестовые учётки seed -demo-users);
//   - их контрагенты U_9100001…U_9100005 и контрагенты «вне справочника» (как 72% рёбер в данных организаторов);
//   - фон: 40 крупных компаний (выручка > 15 млрд ₽) и 360 малых и средних, граф платежей, связи физлиц.
//
// Фон собран по долям из данных организаторов (словари градаций, доли продуктов банка, отрасли и регионы
// крупного бизнеса, квантили выручки и платежей) — в коде только эти агрегаты, ни одной строки исходных CSV.
// Генерация детерминирована: тот же код даёт те же байты, тест сверяет закоммиченные файлы с генератором.
package synth

import (
	"bytes"
	"encoding/csv"
	"fmt"
	"math"
	"math/rand/v2"
	"os"
	"path/filepath"
	"slices"
	"strconv"
)

// Stats — что получилось.
type Stats struct {
	Companies int
	Large     int
	Payments  int
	Links     int
}

// Generate пишет df_Uid_data_hack.csv, df_Uid_payment_hack.csv и df_Fid_Uid_link_hack.csv в dir.
func Generate(dir string) (Stats, error) {
	files, st, err := Build()
	if err != nil {
		return st, err
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return st, err
	}
	for name, data := range files {
		if err := os.WriteFile(filepath.Join(dir, name), data, 0o644); err != nil {
			return st, err
		}
	}
	return st, nil
}

// Имена файлов — как у организаторов (seed.CompaniesFile и соседи).
const (
	CompaniesFile = "df_Uid_data_hack.csv"
	LinksFile     = "df_Fid_Uid_link_hack.csv"
	PaymentsFile  = "df_Uid_payment_hack.csv"
)

// randomSeed — зерно генератора. Поменяли — перегенерируйте data/synthetic: go run ./cmd/synth.
const randomSeed = 20261022

// Build собирает содержимое трёх файлов в памяти.
func Build() (map[string][]byte, Stats, error) {
	g := &generator{r: rand.New(rand.NewPCG(randomSeed, randomSeed>>1))}
	g.demo()
	g.background()
	g.payments()
	g.links()
	st := Stats{Companies: len(g.companies), Payments: len(g.pays), Links: len(g.linkRows)}
	for _, c := range g.companies {
		if c.revenue > largeRevenue {
			st.Large++
		}
	}
	files := map[string][]byte{}
	var err error
	if files[CompaniesFile], err = g.companiesCSV(); err != nil {
		return nil, st, err
	}
	if files[PaymentsFile], err = g.paymentsCSV(); err != nil {
		return nil, st, err
	}
	if files[LinksFile], err = g.linksCSV(); err != nil {
		return nil, st, err
	}
	return files, st, nil
}

const largeRevenue = 15_000_000_000

// flag — значение флага в CSV организаторов: 1.0, 0.0 или пусто (неизвестно).
type flag string

const (
	yes     flag = "1.0"
	no      flag = "0.0"
	unknown flag = ""
)

type company struct {
	id, okfs, age, eco, okvedCode, okvedName, workers, clType string
	negative, rko, gar, loa, lea, dep, zpp, fts, factoring    flag
	countries                                                 string
	revenue                                                   float64 // -1 — неизвестна
	group, city, region                                       string
	large                                                     bool
}

type payment struct {
	beneficiary, payer string
	amount             float64
	count              int
}

type generator struct {
	r         *rand.Rand
	companies []company
	pays      []payment
	linkRows  [][]string
	edges     map[[2]string]bool
}

// demo — компании из профилей-фикстур и их платежи. Меняете фикстуру профиля — меняйте и здесь:
// TestDemoProfilesMatchFixtures сверяет профили из Postgres с contracts/fixtures/companies.
func (g *generator) demo() {
	g.companies = append(g.companies,
		company{id: "U_9000001", okfs: "ЧАСТНАЯ СОБСТВЕННОСТЬ", age: "16-25", eco: "Оптимизация",
			okvedCode: "24.10", okvedName: "Производство чугуна, стали и ферросплавов", workers: "Более 251", clType: "CLIENT",
			negative: yes, rko: unknown, gar: unknown, loa: yes, lea: yes, dep: no, zpp: yes, fts: yes, factoring: no,
			countries: "КИТАЙ, ТУРЦИЯ", revenue: 25_000_000_000, city: "г. Екатеринбург", region: "Свердловская область"},
		company{id: "U_9000002", okfs: "ЧАСТНАЯ СОБСТВЕННОСТЬ", age: "8-15", eco: "Бизнес в новой реальности",
			okvedCode: "10.41", okvedName: "Производство масел и жиров", workers: "", clType: "CLIENT",
			negative: no, rko: unknown, gar: unknown, loa: no, lea: no, dep: yes, zpp: no, fts: yes, factoring: no,
			countries: "КИТАЙ, ИНДИЯ, ОАЭ", revenue: 20_000_000_000, city: "г. Краснодар", region: "Краснодарский край"},
		company{id: "U_9000003", okfs: "ЧАСТНАЯ СОБСТВЕННОСТЬ", age: "16-25", eco: "Оптимизация",
			okvedCode: "47.11", okvedName: "Торговля розничная преимущественно пищевыми продуктами", workers: "Более 251", clType: "CLIENT",
			negative: no, rko: unknown, gar: unknown, loa: unknown, lea: yes, dep: unknown, zpp: yes, fts: unknown, factoring: yes,
			revenue: 30_000_000_000, city: "г. Москва", region: "Москва"},
		// Покупатели металлурга: стройка (41) и оптовая торговля стройматериалами (46).
		company{id: "U_9100001", okfs: "ЧАСТНАЯ СОБСТВЕННОСТЬ", age: "8-15", eco: "Оптимизация", okvedCode: "41.20",
			okvedName: "Строительство жилых и нежилых зданий", workers: "101-250", clType: "CLIENT",
			negative: no, rko: yes, gar: yes, loa: yes, lea: no, dep: no, zpp: yes, fts: no, factoring: no,
			revenue: 4_800_000_000, city: "г. Екатеринбург", region: "Свердловская область"},
		company{id: "U_9100002", okfs: "ЧАСТНАЯ СОБСТВЕННОСТЬ", age: "16-25", eco: "Оптимизация", okvedCode: "46.73",
			okvedName: "Торговля оптовая лесоматериалами, строительными материалами и санитарно-техническим оборудованием",
			workers:   "16-100", clType: "PROSPECT", negative: no, rko: no, gar: no, loa: no, lea: no, dep: no, zpp: no, fts: no, factoring: no,
			revenue: 2_100_000_000, city: "г. Челябинск", region: "Челябинская область"},
		// Поставщики агроэкспортёра: сельхозпроизводители (01) и оптовик зерном (46).
		company{id: "U_9100003", okfs: "ЧАСТНАЯ СОБСТВЕННОСТЬ", age: "16-25", eco: "Оптимизация", okvedCode: "01.11",
			okvedName: "Выращивание зерновых (кроме риса), зернобобовых культур и семян масличных культур", workers: "101-250", clType: "CLIENT",
			negative: no, rko: yes, gar: no, loa: yes, lea: yes, dep: no, zpp: no, fts: no, factoring: no,
			revenue: 3_900_000_000, city: "г. Краснодар", region: "Краснодарский край"},
		company{id: "U_9100004", okfs: "ЧАСТНАЯ СОБСТВЕННОСТЬ", age: "8-15", eco: "Бизнес в новой реальности", okvedCode: "01.11",
			okvedName: "Выращивание зерновых (кроме риса), зернобобовых культур и семян масличных культур", workers: "16-100", clType: "PROSPECT",
			negative: no, rko: no, gar: no, loa: no, lea: no, dep: no, zpp: no, fts: no, factoring: no,
			revenue: 1_700_000_000, city: "г. Ростов-На-Дону", region: "Ростовская область"},
		company{id: "U_9100005", okfs: "ЧАСТНАЯ СОБСТВЕННОСТЬ", age: "4-7", eco: "Стремительный рост", okvedCode: "46.21",
			okvedName: "Торговля оптовая зерном, необработанным табаком, семенами и кормами для сельскохозяйственных животных",
			workers:   "16-100", clType: "CLIENT", negative: no, rko: yes, gar: no, loa: no, lea: no, dep: no, zpp: yes, fts: yes, factoring: no,
			countries: "ТУРЦИЯ", revenue: 6_300_000_000, city: "г. Краснодар", region: "Краснодарский край"},
	)
	// U_99… — контрагенты, которых нет в справочнике юрлиц: в профиле это «отрасль неизвестна».
	g.pays = append(g.pays,
		payment{beneficiary: "U_9000001", payer: "U_9100001", amount: 370_000_000, count: 46},
		payment{beneficiary: "U_9000001", payer: "U_9100002", amount: 230_000_000, count: 31},
		payment{beneficiary: "U_9000001", payer: "U_9900001", amount: 400_000_000, count: 12},
		payment{beneficiary: "U_9100003", payer: "U_9000002", amount: 1_600_000_000, count: 58},
		payment{beneficiary: "U_9100004", payer: "U_9000002", amount: 1_000_000_000, count: 37},
		payment{beneficiary: "U_9100005", payer: "U_9000002", amount: 1_000_000_000, count: 24},
		payment{beneficiary: "U_9900002", payer: "U_9000002", amount: 1_400_000_000, count: 9},
	)
	g.edges = map[[2]string]bool{}
	for _, p := range g.pays {
		g.edges[[2]string{p.payer, p.beneficiary}] = true
	}
}

// isDemo — платежи демо-компаний заданы явно: случайный граф их не трогает, иначе профиль разойдётся с фикстурой.
func isDemo(id string) bool { return id == "U_9000001" || id == "U_9000002" || id == "U_9000003" }

const (
	largeCount = 40
	smeCount   = 360
)

func (g *generator) background() {
	groups := 0
	for i := range largeCount + smeCount {
		large := i < largeCount
		c := company{id: "U_" + strconv.Itoa(8_000_001+i), large: large}
		place := pick(g.r, regionsAll)
		if large {
			place = pick(g.r, regionsLarge)
		}
		c.city, c.region = place.city, place.region
		cls := pick(g.r, okvedAll)
		if large {
			cls = pick(g.r, okvedLarge)
		}
		o := pick(g.r, okvedCatalog[cls])
		c.okvedCode, c.okvedName = o.code, o.name
		m := marginalsAll
		if large {
			m = marginalsLarge
		}
		c.okfs, c.age, c.eco, c.workers, c.clType = pick(g.r, m.okfs), pick(g.r, m.age), pick(g.r, m.eco), pick(g.r, m.workers), pick(g.r, m.clType)
		c.negative, c.rko, c.gar, c.loa = g.flag(m.negative), g.flag(m.rko), g.flag(m.gar), g.flag(m.loa)
		c.lea, c.dep, c.zpp, c.fts, c.factoring = g.flag(m.lea), g.flag(m.dep), g.flag(m.zpp), g.flag(m.fts), g.flag(m.factoring)
		if c.fts == yes {
			c.countries = g.countries()
		}
		switch {
		case large:
			// Лог-равномерно от 15,2 до 250 млрд ₽.
			c.revenue = math.Round(math.Exp(math.Log(15.2e9) + g.r.Float64()*(math.Log(250e9)-math.Log(15.2e9))))
		case g.r.Float64() < 0.02:
			c.revenue = -1 // выручка неизвестна, как у части компаний в данных
		default:
			c.revenue = math.Round(min(fromQuantiles(revenueQuantiles, g.r.Float64()), 14.9e9))
		}
		// Группы: крупные чаще в группах, а группа — это несколько компаний, иногда из разных регионов.
		if p := 0.15 + 0.35*b2f(large); g.r.Float64() < p {
			if groups > 0 && g.r.Float64() < 0.6 {
				c.group = "group_" + strconv.Itoa(9_000_000+1+g.r.IntN(groups)) + "_sb"
			} else {
				groups++
				c.group = "group_" + strconv.Itoa(9_000_000+groups) + "_sb"
			}
		}
		g.companies = append(g.companies, c)
	}
}

// payments — граф между фоновыми компаниями и контрагентами вне справочника (U_89…).
func (g *generator) payments() {
	var known []string
	revenue := map[string]float64{}
	for _, c := range g.companies {
		if !isDemo(c.id) {
			known = append(known, c.id)
		}
		revenue[c.id] = c.revenue
	}
	outside := func() string { return "U_" + strconv.Itoa(8_900_001+g.r.IntN(600)) }
	add := func(payer, beneficiary string, scale float64) {
		key := [2]string{payer, beneficiary}
		if payer == beneficiary || g.edges[key] || isDemo(payer) || isDemo(beneficiary) {
			return
		}
		amount := fromQuantiles(payAmountQuantiles, g.r.Float64()) * scale
		if rev := revenue[payer]; rev > 0 {
			amount = min(amount, rev*0.1) // компания не платит одному контрагенту больше 10% выручки
		}
		amount = max(math.Round(amount/1000)*1000, 1000) // в данных все суммы кратны тысяче
		count := max(int(math.Round(fromQuantiles(payCountQuantiles, g.r.Float64()))), 1)
		g.edges[key] = true
		g.pays = append(g.pays, payment{beneficiary: beneficiary, payer: payer, amount: amount, count: count})
	}
	for _, c := range g.companies {
		if isDemo(c.id) {
			continue
		}
		n, scale := g.r.IntN(5), 1.0
		if c.large {
			n, scale = 8+g.r.IntN(13), 40
		}
		for range n {
			// Только у 28% рёбер в данных оба конца есть в справочнике юрлиц.
			if g.r.Float64() < 0.35 {
				add(c.id, known[g.r.IntN(len(known))], scale)
			} else {
				add(c.id, outside(), scale)
			}
		}
		if c.large {
			for range 4 + g.r.IntN(8) {
				add(outside(), c.id, scale) // покупатели крупной компании вне справочника
			}
		}
	}
}

// links — физлица и компании: большинство связано с одной компанией, часть — с несколькими (аффилированность).
func (g *generator) links() {
	for i := range 220 {
		person := "F_" + strconv.Itoa(9_000_001+i)
		n := 1
		if u := g.r.Float64(); u < 0.05 {
			n = 3
		} else if u < 0.15 {
			n = 2
		}
		seen := map[string]bool{}
		for range n {
			c := g.companies[g.r.IntN(len(g.companies))]
			if seen[c.id] {
				continue
			}
			seen[c.id] = true
			city, rc := personPlace(c, g.r)
			g.linkRows = append(g.linkRows, []string{person, city, rc, c.id})
		}
	}
}

func personPlace(c company, r *rand.Rand) (city, rc string) {
	for _, p := range regionsAll {
		if p.value.region == c.region {
			city, rc = p.value.personCity, p.value.rc
			break
		}
	}
	if city == "Москва" && r.Float64() < 0.3 {
		city = pick(r, moscowDistricts) // в данных у физлиц встречаются районы Москвы: Мск "Юг"
	}
	return city, rc
}

func (g *generator) flag(p float64) flag {
	if g.r.Float64() < p {
		return yes
	}
	return no
}

func (g *generator) countries() string {
	n := 1 + g.r.IntN(3)
	var out []string
	for len(out) < n {
		c := pick(g.r, countriesLarge)
		if !slices.Contains(out, c) {
			out = append(out, c)
		}
	}
	return joinComma(out)
}

func (g *generator) companiesCSV() ([]byte, error) {
	rows := [][]string{{"SYNTHETIC_U", "ORG_TYPE", "OKFS_NAME", "COMPANY_AGE_YEARS_GRADATION", "ECO_MARK_LABEL", "MAINOKVED_CODE",
		"MAINOKVED_NAME", "NEGATIVEMARK", "AMOUNT_WORKERS_FNS_GRADATION", "AMOUNT_WORKERS_SPARK_GRADATION", "CL_TYPE",
		"CL_PRODUCT_RKO_MARK", "CL_PRODUCT_GAR_MARK", "CL_PRODUCT_LOA_MARK", "CL_PRODUCT_LEA_MARK", "CL_PRODUCT_DEP_MARK",
		"CL_PRODUCT_ZPP_MARK", "FTS_FLAG", "FTS_COUNTRY_NAME", "FACTORING_MARK", "REVENUE_COMPANY", "GROUP_ID", "CITY", "REGION"}}
	for _, c := range g.companies {
		rev := ""
		if c.revenue >= 0 {
			rev = strconv.FormatFloat(c.revenue, 'f', 1, 64)
		}
		rows = append(rows, []string{c.id, "КОММ_ОРГ", c.okfs, c.age, c.eco, c.okvedCode, c.okvedName, string(c.negative),
			c.workers, "", c.clType, string(c.rko), string(c.gar), string(c.loa), string(c.lea), string(c.dep), string(c.zpp),
			string(c.fts), c.countries, string(c.factoring), rev, c.group, c.city, c.region})
	}
	return writeCSV(rows)
}

func (g *generator) paymentsCSV() ([]byte, error) {
	rows := [][]string{{"BENEFICIARY", "PAYER", "PAY_AMT", "PAY_CNT"}}
	for _, p := range g.pays {
		rows = append(rows, []string{p.beneficiary, p.payer, strconv.FormatFloat(p.amount, 'f', 1, 64), strconv.Itoa(p.count)})
	}
	return writeCSV(rows)
}

func (g *generator) linksCSV() ([]byte, error) {
	return writeCSV(append([][]string{{"SYNTHETIC_F", "CITY_NAME", "RC_NAME", "SYNTHETIC_U"}}, g.linkRows...))
}

// writeCSV — формат организаторов: UTF-8 без BOM, «;», кавычки только где нужно и удваиваются, \n.
func writeCSV(rows [][]string) ([]byte, error) {
	var b bytes.Buffer
	w := csv.NewWriter(&b)
	w.Comma = ';'
	if err := w.WriteAll(rows); err != nil {
		return nil, fmt.Errorf("csv: %w", err)
	}
	return b.Bytes(), nil
}

func joinComma(s []string) string {
	out := ""
	for i, v := range s {
		if i > 0 {
			out += ", "
		}
		out += v
	}
	return out
}

func b2f(b bool) float64 {
	if b {
		return 1
	}
	return 0
}
