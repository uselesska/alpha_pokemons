package seed

import (
	"reflect"
)

// Колонки CSV из кейса (docs/case/case.md, Приложение 1). Обязательные — без них файл не грузим;
// остальные при отсутствии становятся NULL и попадают в отчёт.
var (
	companyRequired = []string{"SYNTHETIC_U"}
	companyOptional = []string{
		"ORG_TYPE", "OKFS_NAME", "COMPANY_AGE_YEARS_GRADATION", "ECO_MARK_LABEL", "MAINOKVED_CODE", "MAINOKVED_NAME",
		"NEGATIVEMARK", "AMOUNT_WORKERS_FNS_GRADATION", "AMOUNT_WORKERS_SPARK_GRADATION", "CL_TYPE",
		"CL_PRODUCT_RKO_MARK", "CL_PRODUCT_GAR_MARK", "CL_PRODUCT_LOA_MARK", "CL_PRODUCT_LEA_MARK",
		"CL_PRODUCT_DEP_MARK", "CL_PRODUCT_ZPP_MARK", "FTS_FLAG", "FTS_COUNTRY_NAME", "FACTORING_MARK",
		"REVENUE_COMPANY", "GROUP_ID", "CITY", "REGION",
	}
	linkRequired    = []string{"SYNTHETIC_F", "SYNTHETIC_U"}
	linkOptional    = []string{"CITY_NAME", "RC_NAME"}
	paymentRequired = []string{"BENEFICIARY", "PAYER", "PAY_AMT"}
	paymentOptional = []string{"PAY_CNT"}
)

// Колонки таблиц в порядке значений, которые возвращают парсеры (для COPY).
var (
	companyColumns = []string{
		"synthetic_u", "org_type", "okfs_name", "company_age_years_gradation", "eco_mark_label",
		"mainokved_code", "mainokved_name", "okved_class", "okved_subclass", "okved_group",
		"negativemark", "amount_workers_fns_gradation", "amount_workers_spark_gradation", "cl_type",
		"cl_product_rko_mark", "cl_product_gar_mark", "cl_product_loa_mark", "cl_product_lea_mark",
		"cl_product_dep_mark", "cl_product_zpp_mark", "fts_flag", "fts_countries", "factoring_mark",
		"revenue_company", "group_id", "city", "region",
	}
	linkColumns    = []string{"synthetic_f", "synthetic_u", "city_name", "rc_name"}
	paymentColumns = []string{"payer", "beneficiary", "pay_amt", "pay_cnt"}
)

// parseCompanies читает юрлица целиком: повторы SYNTHETIC_U видны только после чтения всего файла.
// Повторы с одинаковыми атрибутами схлопываются в одну строку, с разными — отбраковываются все:
// какая из версий правильная, по данным не понять (так ведёт себя U_428697, см. data/raw/README.md).
func parseCompanies(path string, st *FileStats) ([][]any, error) {
	t, err := openTable(path, st, companyRequired, companyOptional)
	if err != nil {
		return nil, err
	}
	defer t.Close()

	type entry struct {
		values []any
		line   int
		raw    string
	}
	byID := map[string][]entry{}
	var order []string
	for {
		r, ok, err := t.next()
		if err != nil {
			return nil, err
		}
		if !ok {
			break
		}
		id, ok := cleanID(r.get("SYNTHETIC_U"), companyIDRe)
		if !ok {
			st.reject(r.line, missingOr(id, "invalid_id"), r.raw)
			continue
		}
		values := companyValues(r, id)
		if _, seen := byID[id]; !seen {
			order = append(order, id)
		}
		byID[id] = append(byID[id], entry{values: values, line: r.line, raw: r.raw})
	}

	rows := make([][]any, 0, len(order))
	for _, id := range order {
		es := byID[id]
		identical := true
		for _, e := range es[1:] {
			identical = identical && reflect.DeepEqual(e.values, es[0].values)
		}
		switch {
		case len(es) == 1:
			rows = append(rows, es[0].values)
		case identical:
			rows = append(rows, es[0].values)
			st.exclude("duplicate_id_identical", len(es)-1)
		default:
			for _, e := range es {
				st.reject(e.line, "duplicate_id_conflict", e.raw)
			}
		}
	}
	st.RowsLoaded = len(rows)
	return rows, nil
}

func companyValues(r row, id string) []any {
	var code, class, subclass, group any
	if s, _ := r.text("MAINOKVED_CODE").(string); s != "" {
		o, ok, issue := parseOKVED(s)
		if issue != "" {
			r.t.st.issue("MAINOKVED_CODE", issue)
		}
		if ok {
			code, class = o.code, o.class
			subclass, group = nullIfEmpty(o.subclass), nullIfEmpty(o.group)
		}
	}

	countries, issue := parseCountries(r.get("FTS_COUNTRY_NAME"))
	if issue != "" {
		r.t.st.issue("FTS_COUNTRY_NAME", issue)
	}
	if len(countries) == 0 && r.has("FTS_COUNTRY_NAME") {
		r.t.st.Empty["FTS_COUNTRY_NAME"]++
	}
	fts := r.flag("FTS_FLAG")
	// Флаг и список стран противоречат друг другу — ничего не правим (неясно, что верно), только отмечаем.
	switch {
	case fts == false && len(countries) > 0:
		r.t.st.issue("FTS_FLAG", "countries_without_flag")
	case fts == true && len(countries) == 0:
		r.t.st.issue("FTS_COUNTRY_NAME", "flag_without_countries")
	}

	return []any{
		id, r.text("ORG_TYPE"), r.text("OKFS_NAME"), r.text("COMPANY_AGE_YEARS_GRADATION"), r.text("ECO_MARK_LABEL"),
		code, r.text("MAINOKVED_NAME"), class, subclass, group,
		r.flag("NEGATIVEMARK"), r.text("AMOUNT_WORKERS_FNS_GRADATION"), r.text("AMOUNT_WORKERS_SPARK_GRADATION"),
		r.text("CL_TYPE"),
		r.flag("CL_PRODUCT_RKO_MARK"), r.flag("CL_PRODUCT_GAR_MARK"), r.flag("CL_PRODUCT_LOA_MARK"),
		r.flag("CL_PRODUCT_LEA_MARK"), r.flag("CL_PRODUCT_DEP_MARK"), r.flag("CL_PRODUCT_ZPP_MARK"),
		fts, countries, r.flag("FACTORING_MARK"),
		r.money("REVENUE_COMPANY"), r.text("GROUP_ID"), r.text("CITY"), r.text("REGION"),
	}
}

// parseLinks читает связи физлиц с компаниями; повторы пары «физлицо — компания» схлопываются.
func parseLinks(path string, st *FileStats) ([][]any, error) {
	t, err := openTable(path, st, linkRequired, linkOptional)
	if err != nil {
		return nil, err
	}
	defer t.Close()

	seen := map[[2]string]bool{}
	var rows [][]any
	for {
		r, ok, err := t.next()
		if err != nil {
			return nil, err
		}
		if !ok {
			break
		}
		person, ok := cleanID(r.get("SYNTHETIC_F"), personIDRe)
		if !ok {
			st.reject(r.line, missingOr(person, "invalid_person_id"), r.raw)
			continue
		}
		company, ok := cleanID(r.get("SYNTHETIC_U"), companyIDRe)
		if !ok {
			st.reject(r.line, missingOr(company, "invalid_company_id"), r.raw)
			continue
		}
		key := [2]string{person, company}
		if seen[key] {
			st.exclude("duplicate_pair", 1)
			continue
		}
		seen[key] = true
		rows = append(rows, []any{person, company, r.text("CITY_NAME"), r.text("RC_NAME")})
	}
	st.RowsLoaded = len(rows)
	return rows, nil
}

// paymentReader отдаёт платежи по одному — 1,4 млн строк не держим в памяти, а сразу льём в COPY.
// Повторы пар суммируются уже в БД (см. load.go), платежи самой себе исключаются здесь.
type paymentReader struct {
	t  *table
	st *FileStats
	n  int // строк отдано в COPY
}

func openPayments(path string, st *FileStats) (*paymentReader, error) {
	t, err := openTable(path, st, paymentRequired, paymentOptional)
	if err != nil {
		return nil, err
	}
	return &paymentReader{t: t, st: st}, nil
}

func (p *paymentReader) Close() error { return p.t.Close() }

// Next — следующий платёж [payer, beneficiary, pay_amt, pay_cnt] или nil в конце файла.
func (p *paymentReader) Next() ([]any, error) {
	for {
		r, ok, err := p.t.next()
		if err != nil || !ok {
			return nil, err
		}
		payer, ok := cleanID(r.get("PAYER"), companyIDRe)
		if !ok {
			p.st.reject(r.line, missingOr(payer, "invalid_payer"), r.raw)
			continue
		}
		beneficiary, ok := cleanID(r.get("BENEFICIARY"), companyIDRe)
		if !ok {
			p.st.reject(r.line, missingOr(beneficiary, "invalid_beneficiary"), r.raw)
			continue
		}
		raw, _, _ := cleanText(r.get("PAY_AMT"))
		amount, err := parseNumber(raw)
		switch {
		case raw == "":
			p.st.reject(r.line, "missing_amount", r.raw)
			continue
		case err != nil:
			p.st.reject(r.line, "invalid_amount", r.raw)
			continue
		case amount < 0:
			p.st.reject(r.line, "negative_amount", r.raw)
			continue
		case amount > maxMoney:
			p.st.reject(r.line, "amount_out_of_range", r.raw)
			continue
		}
		if payer == beneficiary {
			p.st.exclude("self_payment", 1)
			continue
		}
		p.n++
		return []any{payer, beneficiary, amount, r.count("PAY_CNT")}, nil
	}
}

func missingOr(id, reason string) string {
	if id == "" {
		return "missing_id"
	}
	return reason
}

func nullIfEmpty(s string) any {
	if s == "" {
		return nil
	}
	return s
}
