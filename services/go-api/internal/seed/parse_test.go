package seed

import (
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"golang.org/x/text/encoding/charmap"
)

const companiesHeader = "SYNTHETIC_U;ORG_TYPE;OKFS_NAME;COMPANY_AGE_YEARS_GRADATION;ECO_MARK_LABEL;MAINOKVED_CODE;" +
	"MAINOKVED_NAME;NEGATIVEMARK;AMOUNT_WORKERS_FNS_GRADATION;AMOUNT_WORKERS_SPARK_GRADATION;CL_TYPE;" +
	"CL_PRODUCT_RKO_MARK;CL_PRODUCT_GAR_MARK;CL_PRODUCT_LOA_MARK;CL_PRODUCT_LEA_MARK;CL_PRODUCT_DEP_MARK;" +
	"CL_PRODUCT_ZPP_MARK;FTS_FLAG;FTS_COUNTRY_NAME;FACTORING_MARK;REVENUE_COMPANY;GROUP_ID;CITY;REGION"

// company собирает строку юрлица; поля, которые важны тесту, переопределяются через kv.
func company(id string, kv ...string) string {
	v := map[string]string{
		"SYNTHETIC_U": id, "ORG_TYPE": "КОММ_ОРГ", "OKFS_NAME": "ЧАСТНАЯ СОБСТВЕННОСТЬ",
		"COMPANY_AGE_YEARS_GRADATION": "16-25", "ECO_MARK_LABEL": "Оптимизация", "MAINOKVED_CODE": "46.90",
		"MAINOKVED_NAME": "Торговля оптовая неспециализированная", "NEGATIVEMARK": "0.0",
		"AMOUNT_WORKERS_FNS_GRADATION": "16-100", "CL_TYPE": "CLIENT", "CL_PRODUCT_RKO_MARK": "1.0",
		"CL_PRODUCT_GAR_MARK": "0.0", "CL_PRODUCT_LOA_MARK": "1.0", "CL_PRODUCT_LEA_MARK": "0.0",
		"CL_PRODUCT_DEP_MARK": "0.0", "CL_PRODUCT_ZPP_MARK": "1.0", "FTS_FLAG": "1.0",
		"FTS_COUNTRY_NAME": "ОАЭ, КИТАЙ", "FACTORING_MARK": "0.0", "REVENUE_COMPANY": "1331906317.0",
		"GROUP_ID": "group_1_sb", "CITY": "г. Курган", "REGION": "Курганская область",
	}
	for i := 0; i+1 < len(kv); i += 2 {
		v[kv[i]] = kv[i+1]
	}
	cols := strings.Split(companiesHeader, ";")
	out := make([]string, len(cols))
	for i, c := range cols {
		out[i] = v[c]
	}
	return strings.Join(out, ";")
}

func writeFile(t *testing.T, dir, name string, lines ...string) string {
	t.Helper()
	path := filepath.Join(dir, name)
	if err := os.WriteFile(path, []byte(strings.Join(lines, "\n")+"\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	return path
}

// accounted проверяет, что каждая прочитанная строка попала ровно в одну корзину отчёта.
func accounted(t *testing.T, st *FileStats) {
	t.Helper()
	if got := st.RowsLoaded + st.rejectedTotal() + st.excludedTotal(); got != st.RowsRead {
		t.Errorf("%s: прочитано %d, а загружено+отбраковано+исключено = %d", st.File, st.RowsRead, got)
	}
}

func byID(rows [][]any) map[string][]any {
	m := map[string][]any{}
	for _, r := range rows {
		m[r[0].(string)] = r
	}
	return m
}

func col(name string) int { return slices.Index(companyColumns, name) }

func TestParseCompaniesMessy(t *testing.T) {
	dir := t.TempDir()
	path := writeFile(t, dir, CompaniesFile,
		"\ufeff"+companiesHeader+";EXTRA",
		company("U_1")+";x",
		company("u_2", "REVENUE_COMPANY", "1 234,50", "ECO_MARK_LABEL", "nan", "CL_PRODUCT_LOA_MARK", "да",
			"MAINOKVED_CODE", "1.11", "FTS_FLAG", "0.0", "FTS_COUNTRY_NAME", `"китай; Китай"`)+";",
		company("U_3", "REVENUE_COMPANY", "-5", "NEGATIVEMARK", "2", "MAINOKVED_CODE", "abc", "FTS_COUNTRY_NAME", "")+";",
		company("U_4")+";", company("U_4")+";", // одинаковые повторы — схлопываем
		company("U_5", "CITY", "г. Омск")+";", company("U_5", "CITY", "г. Томск")+";", // разные — отбраковываем оба
		company("BAD")+";",
		company("")+";",
		"U_6;обрезанная строка",
		`U_7;"незакрытая кавычка;`+strings.Repeat(";", 22),
		"",
		company("U_8", "CITY", `Мск "Юг"`)+";",
	)
	st := newStats(CompaniesFile)
	rows, err := parseCompanies(path, st)
	if err != nil {
		t.Fatal(err)
	}
	accounted(t, st)
	got := byID(rows)

	if want := []string{"U_1", "U_2", "U_3", "U_4", "U_8"}; !slices.Equal(sortedKeys(got), want) {
		t.Fatalf("загружены %v, want %v", sortedKeys(got), want)
	}
	if st.RowsRead != 12 {
		t.Errorf("RowsRead = %d, want 12 (пустая строка не считается)", st.RowsRead)
	}
	wantRejected := map[string]int{"duplicate_id_conflict": 2, "invalid_id": 1, "missing_id": 1,
		"field_count_2_of_25": 1, "unclosed_quote": 1}
	for k, v := range wantRejected {
		if st.Rejected[k] != v {
			t.Errorf("Rejected[%s] = %d, want %d (все: %v)", k, st.Rejected[k], v, st.Rejected)
		}
	}
	if st.Excluded["duplicate_id_identical"] != 1 {
		t.Errorf("Excluded = %v", st.Excluded)
	}
	if !slices.Equal(st.ExtraColumns, []string{"EXTRA"}) {
		t.Errorf("ExtraColumns = %v", st.ExtraColumns)
	}

	u2 := got["U_2"]
	if u2[col("revenue_company")] != 1234.5 || u2[col("eco_mark_label")] != nil || u2[col("cl_product_loa_mark")] != true {
		t.Errorf("U_2 очищен неверно: %v", u2)
	}
	if u2[col("mainokved_code")] != "01.11" || u2[col("okved_group")] != "01.11" {
		t.Errorf("U_2 ОКВЭД: %v / %v", u2[col("mainokved_code")], u2[col("okved_group")])
	}
	if c := u2[col("fts_countries")].([]string); !slices.Equal(c, []string{"КИТАЙ"}) {
		t.Errorf("U_2 страны: %v", c)
	}
	u3 := got["U_3"]
	if u3[col("revenue_company")] != nil || u3[col("negativemark")] != nil || u3[col("mainokved_code")] != nil {
		t.Errorf("U_3: кривые значения должны стать NULL: %v", u3)
	}
	if c := u3[col("fts_countries")].([]string); c == nil || len(c) != 0 {
		t.Errorf("U_3: пустые страны должны быть пустым массивом, не NULL: %#v", c)
	}
	if got["U_8"][col("city")] != `Мск "Юг"` {
		t.Errorf("U_8 city = %v", got["U_8"][col("city")])
	}
	for _, issue := range []string{"ECO_MARK_LABEL: placeholder", "MAINOKVED_CODE: leading_zero_restored",
		"MAINOKVED_CODE: invalid", "REVENUE_COMPANY: negative", "NEGATIVEMARK: invalid_flag",
		"FTS_COUNTRY_NAME: duplicate_country", "FTS_FLAG: countries_without_flag",
		"FTS_COUNTRY_NAME: flag_without_countries"} {
		if st.Issues[issue] == 0 {
			t.Errorf("нет замечания %q в %v", issue, st.Issues)
		}
	}
	if len(st.Samples()) != st.rejectedTotal() {
		t.Errorf("образцов %d, отбраковано %d", len(st.Samples()), st.rejectedTotal())
	}
}

func TestParseCompaniesWindows1251AndComma(t *testing.T) {
	dir := t.TempDir()
	csv := strings.ReplaceAll(companiesHeader, ";", ",") + "\r\n" +
		strings.ReplaceAll(company("U_1", "REVENUE_COMPANY", "100", "FTS_COUNTRY_NAME", "КИТАЙ"), ";", ",") + "\r\n"
	enc, err := charmap.Windows1251.NewEncoder().String(csv)
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(dir, CompaniesFile)
	if err := os.WriteFile(path, []byte(enc), 0o644); err != nil {
		t.Fatal(err)
	}
	st := newStats(CompaniesFile)
	rows, err := parseCompanies(path, st)
	if err != nil {
		t.Fatal(err)
	}
	if st.Encoding != "windows-1251" || st.Delimiter != "," || len(rows) != 1 {
		t.Fatalf("encoding=%s delimiter=%q rows=%d", st.Encoding, st.Delimiter, len(rows))
	}
	if r := rows[0]; r[col("region")] != "Курганская область" || r[col("revenue_company")] != 100.0 {
		t.Errorf("строка декодирована неверно: %v", r)
	}
}

func TestParseCompaniesMissingColumns(t *testing.T) {
	dir := t.TempDir()
	path := writeFile(t, dir, CompaniesFile, "SYNTHETIC_U;REVENUE_COMPANY", "U_1;100")
	st := newStats(CompaniesFile)
	rows, err := parseCompanies(path, st)
	if err != nil {
		t.Fatal(err)
	}
	if len(rows) != 1 || len(rows[0]) != len(companyColumns) || len(st.MissingColumns) != len(companyOptional)-1 {
		t.Fatalf("rows=%v missing=%v", rows, st.MissingColumns)
	}

	path = writeFile(t, dir, "wrong.csv", "PAYER;BENEFICIARY", "U_1;U_2")
	if _, err := parseCompanies(path, newStats("wrong.csv")); err == nil || !strings.Contains(err.Error(), "SYNTHETIC_U") {
		t.Errorf("файл без SYNTHETIC_U должен отвергаться целиком, err = %v", err)
	}
}

func TestParseLinks(t *testing.T) {
	dir := t.TempDir()
	path := writeFile(t, dir, LinksFile,
		"SYNTHETIC_F;CITY_NAME;RC_NAME;SYNTHETIC_U",
		`F_1;"Мск ""Юг""";МОСКОВСКИЙ;U_1`,
		"F_1;Москва;МОСКОВСКИЙ;U_1", // повтор пары
		"F_2;Не определено;ИНН не определён;U_1",
		"F_3;;;U_X",
		"X_4;Омск;СИБИРСКИЙ;U_2",
	)
	st := newStats(LinksFile)
	rows, err := parseLinks(path, st)
	if err != nil {
		t.Fatal(err)
	}
	accounted(t, st)
	if len(rows) != 2 || st.Excluded["duplicate_pair"] != 1 || st.Rejected["invalid_company_id"] != 1 ||
		st.Rejected["invalid_person_id"] != 1 {
		t.Fatalf("rows=%v rejected=%v excluded=%v", rows, st.Rejected, st.Excluded)
	}
	if rows[0][2] != `Мск "Юг"` || rows[1][2] != nil || rows[1][3] != nil {
		t.Errorf("rows = %v", rows)
	}
}

func TestPaymentReader(t *testing.T) {
	dir := t.TempDir()
	path := writeFile(t, dir, PaymentsFile,
		"BENEFICIARY;PAYER;PAY_AMT;PAY_CNT",
		"U_1;U_2;16157000.0;981",
		"U_1;U_1;100.0;1",   // самой себе
		"U_1;U_3;;5",        // нет суммы
		"U_1;U_3;abc;5",     // кривая сумма
		"U_1;U_3;-100;5",    // отрицательная
		"U_1;U_3;1 000,5;x", // сумма по-русски, кривое число платежей
		"U_1;BAD;100;1",
	)
	st := newStats(PaymentsFile)
	pr, err := openPayments(path, st)
	if err != nil {
		t.Fatal(err)
	}
	defer pr.Close()
	var rows [][]any
	for {
		r, err := pr.Next()
		if err != nil {
			t.Fatal(err)
		}
		if r == nil {
			break
		}
		rows = append(rows, slices.Clone(r))
	}
	st.RowsLoaded = pr.n
	accounted(t, st)
	if len(rows) != 2 {
		t.Fatalf("rows = %v, rejected = %v", rows, st.Rejected)
	}
	if r := rows[0]; r[0] != "U_2" || r[1] != "U_1" || r[2] != 16157000.0 || r[3] != int64(981) {
		t.Errorf("первая строка: %v (порядок колонок payer, beneficiary)", r)
	}
	if r := rows[1]; r[2] != 1000.5 || r[3] != nil {
		t.Errorf("вторая строка: %v", r)
	}
	want := map[string]int{"missing_amount": 1, "invalid_amount": 1, "negative_amount": 1, "invalid_payer": 1}
	for k, v := range want {
		if st.Rejected[k] != v {
			t.Errorf("Rejected[%s] = %d, want %d", k, st.Rejected[k], v)
		}
	}
	if st.Excluded["self_payment"] != 1 || st.Issues["PAY_CNT: invalid_integer"] != 1 {
		t.Errorf("excluded=%v issues=%v", st.Excluded, st.Issues)
	}
}

func TestFind(t *testing.T) {
	dir := t.TempDir()
	if _, err := Find(dir, "auto"); !errors.Is(err, ErrNoData) {
		t.Fatalf("пустая папка: err = %v, want ErrNoData", err)
	}
	for _, sub := range []string{"raw", "synthetic"} {
		if err := os.MkdirAll(filepath.Join(dir, sub), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	for _, f := range datasetFiles {
		writeFile(t, filepath.Join(dir, "synthetic"), f, "X")
	}
	writeFile(t, filepath.Join(dir, "raw"), CompaniesFile, "X") // неполный набор raw
	if ds, err := Find(dir, "auto"); err != nil || ds.Name != "synthetic" {
		t.Fatalf("неполный raw → synthetic: %v, %v", ds, err)
	}
	if _, err := Find(dir, "raw"); !errors.Is(err, ErrNoData) {
		t.Fatalf("явный raw без файлов: err = %v", err)
	}
	for _, f := range datasetFiles[1:] {
		writeFile(t, filepath.Join(dir, "raw"), f, "X")
	}
	if ds, err := Find(dir, "auto"); err != nil || ds.Name != "raw" {
		t.Fatalf("полный raw приоритетнее: %v, %v", ds, err)
	}
	if _, err := Find(dir, "prod"); err == nil {
		t.Fatal("неизвестный набор должен давать ошибку")
	}
}

func sortedKeys(m map[string][]any) []string {
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	slices.Sort(keys)
	return keys
}
