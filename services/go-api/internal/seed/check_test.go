package seed

import (
	"bytes"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"golang.org/x/text/encoding/charmap"
)

// TestCheckDataset — весь загрузчик без БД (seed -dry-run): выбор набора, три файла с разными кодировками
// и разделителями, отчёт. Построчные правила очистки — в parse_test.go и clean_test.go.
func TestCheckDataset(t *testing.T) {
	data := t.TempDir()
	dir := filepath.Join(data, "synthetic")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	writeFile(t, dir, CompaniesFile,
		companiesHeader,
		company("U_1"),
		company("U_2", "REVENUE_COMPANY", "nan", "CL_PRODUCT_LOA_MARK", "да"),
		company("U_3", "MAINOKVED_CODE", "1.11"),
		company("BAD"),
	)
	// Связи с физлицами — после Excel: Windows-1251 и запятая вместо точки с запятой.
	links, err := charmap.Windows1251.NewEncoder().String(strings.Join([]string{
		"SYNTHETIC_F,CITY_NAME,RC_NAME,SYNTHETIC_U",
		"F_1,Курган,УРАЛЬСКИЙ,U_1",
		"F_2,Омск,СИБИРСКИЙ,U_2",
		"F_2,Омск,СИБИРСКИЙ,U_2",
	}, "\r\n") + "\r\n")
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, LinksFile), []byte(links), 0o644); err != nil {
		t.Fatal(err)
	}
	// Платежи — с BOM и колонками в другом порядке.
	writeFile(t, dir, PaymentsFile,
		"\ufeffPAYER;BENEFICIARY;PAY_CNT;PAY_AMT",
		"U_2;U_1;10;1500000.0",
		"U_1;U_1;1;100.0",
		`U_3;U_1;"5;100`,
	)

	ds, err := Find(data, "auto")
	if err != nil || ds.Name != "synthetic" {
		t.Fatalf("auto без raw → synthetic: %+v %v", ds, err)
	}
	res, err := Check(ds)
	if err != nil {
		t.Fatal(err)
	}
	if len(res.Files) != 3 {
		t.Fatalf("files: %d", len(res.Files))
	}
	byFile := map[string]*FileStats{}
	for _, st := range res.Files {
		accounted(t, st)
		byFile[st.File] = st
	}
	if st := byFile[CompaniesFile]; st.RowsLoaded != 3 || st.Rejected["invalid_id"] != 1 || st.Empty["REVENUE_COMPANY"] != 1 {
		t.Errorf("companies: loaded=%d rejected=%v empty=%v", st.RowsLoaded, st.Rejected, st.Empty)
	}
	if st := byFile[LinksFile]; st.Encoding != "windows-1251" || st.Delimiter != "," || st.RowsLoaded != 2 || st.Excluded["duplicate_pair"] != 1 {
		t.Errorf("links: %+v", st)
	}
	if st := byFile[PaymentsFile]; st.RowsLoaded != 1 || st.Excluded["self_payment"] != 1 || st.rejectedTotal() != 1 {
		t.Errorf("payments: loaded=%d rejected=%v excluded=%v", st.RowsLoaded, st.Rejected, st.Excluded)
	}

	var out bytes.Buffer
	res.Print(&out)
	for _, want := range []string{"без загрузки в БД", CompaniesFile, LinksFile, PaymentsFile} {
		if !strings.Contains(out.String(), want) {
			t.Errorf("в отчёте нет %q:\n%s", want, out.String())
		}
	}
}

func TestCheckRejectsFileWithoutKeyColumn(t *testing.T) {
	data := t.TempDir()
	dir := filepath.Join(data, "synthetic")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	writeFile(t, dir, CompaniesFile, companiesHeader, company("U_1"))
	writeFile(t, dir, LinksFile, "SYNTHETIC_F;CITY_NAME;RC_NAME;SYNTHETIC_U", "F_1;Курган;УРАЛЬСКИЙ;U_1")
	writeFile(t, dir, PaymentsFile, "BENEFICIARY;PAY_AMT;PAY_CNT", "U_1;100;1") // нет PAYER
	ds, err := Find(data, "synthetic")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := Check(ds); err == nil || !strings.Contains(err.Error(), "PAYER") {
		t.Fatalf("файл без ключевой колонки должен падать с её именем: %v", err)
	}
}
