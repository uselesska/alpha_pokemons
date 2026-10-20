package seed

import (
	"slices"
	"testing"
)

func TestCleanText(t *testing.T) {
	cases := []struct {
		in, want string
		ok       bool
		issue    string
	}{
		{"  г. Москва ", "г. Москва", true, ""},
		{"Мск   \"Юг\"\t", "Мск \"Юг\"", true, ""},
		{"a\u00a0b", "a b", true, ""},
		{"a\x00b", "a b", true, ""},
		{"", "", false, ""},
		{"   ", "", false, ""},
		{"NaN", "", false, "placeholder"},
		{"ИНН не определён", "", false, "placeholder"},
		{"Не определено", "", false, "placeholder"},
		{"н/д", "", false, "placeholder"},
		{"bad\xffbyte", "bad\uFFFDbyte", true, "invalid_utf8"},
	}
	for _, c := range cases {
		got, ok, issue := cleanText(c.in)
		if got != c.want || ok != c.ok || issue != c.issue {
			t.Errorf("cleanText(%q) = %q, %v, %q; want %q, %v, %q", c.in, got, ok, issue, c.want, c.ok, c.issue)
		}
	}
}

func TestParseNumber(t *testing.T) {
	ok := map[string]float64{
		"136493.0":     136493,
		"16157000.0":   16157000,
		"1 234,5":      1234.5,
		"1\u00a0234,5": 1234.5,
		"1,234.5":      1234.5,
		"1.234,5":      1234.5,
		"1234,56":      1234.56,
		"1.2E7":        12e6,
		"-5":           -5,
	}
	for in, want := range ok {
		got, err := parseNumber(in)
		if err != nil || got != want {
			t.Errorf("parseNumber(%q) = %v, %v; want %v", in, got, err, want)
		}
	}
	for _, in := range []string{"", "abc", "NaN", "inf", "-Inf", "0x10", "1e400", "12р"} {
		if got, err := parseNumber(in); err == nil {
			t.Errorf("parseNumber(%q) = %v, want error", in, got)
		}
	}
}

func TestParseFlag(t *testing.T) {
	for in, want := range map[string]bool{"1.0": true, "1": true, "0.0": false, "0": false, "1,0": true,
		"true": true, "Да": true, "нет": false, "FALSE": false} {
		got, ok := parseFlag(in)
		if !ok || got != want {
			t.Errorf("parseFlag(%q) = %v, %v; want %v", in, got, ok, want)
		}
	}
	for _, in := range []string{"2", "0.5", "maybe", ""} {
		if _, ok := parseFlag(in); ok {
			t.Errorf("parseFlag(%q) ok, want invalid", in)
		}
	}
}

func TestParseOKVED(t *testing.T) {
	cases := []struct {
		in    string
		want  okved
		issue string
	}{
		{"46.90", okved{"46.90", "46", "46.9", "46.90"}, ""},
		{"41.2", okved{"41.2", "41", "41.2", ""}, ""},
		{"68.20.2", okved{"68.20.2", "68", "68.2", "68.20"}, ""},
		{"62.01.12", okved{"62.01.12", "62", "62.0", "62.01"}, ""},
		{"69", okved{"69", "69", "", ""}, ""},
		{" 46,90 ", okved{"46.90", "46", "46.9", "46.90"}, ""},
		{"1.11", okved{"01.11", "01", "01.1", "01.11"}, "leading_zero_restored"},
	}
	for _, c := range cases {
		got, ok, issue := parseOKVED(c.in)
		if !ok || got != c.want || issue != c.issue {
			t.Errorf("parseOKVED(%q) = %+v, %v, %q; want %+v, %q", c.in, got, ok, issue, c.want, c.issue)
		}
	}
	for _, in := range []string{"abc", "123", "46.4.1", "46.901", "46..90"} {
		if got, ok, _ := parseOKVED(in); ok {
			t.Errorf("parseOKVED(%q) = %+v, want invalid", in, got)
		}
	}
}

func TestParseCountries(t *testing.T) {
	got, issue := parseCountries("ОАЭ, ИНДИЯ,  КИТАЙ")
	if want := []string{"ОАЭ", "ИНДИЯ", "КИТАЙ"}; !slices.Equal(got, want) || issue != "" {
		t.Errorf("got %v %q, want %v", got, issue, want)
	}
	got, issue = parseCountries("китай; Китай,,")
	if want := []string{"КИТАЙ"}; !slices.Equal(got, want) || issue != "duplicate_country" {
		t.Errorf("got %v %q, want %v duplicate_country", got, issue, want)
	}
	if got, _ := parseCountries(""); got == nil || len(got) != 0 {
		t.Errorf("пустой список должен быть не-nil и пустым: %#v", got)
	}
}

func TestSplitLine(t *testing.T) {
	cases := []struct {
		in     string
		want   []string
		closed bool
	}{
		{`a;b;c`, []string{"a", "b", "c"}, true},
		{`a;;c;`, []string{"a", "", "c", ""}, true},
		{`F_1;"Мск ""Юг""";МОСКОВСКИЙ`, []string{"F_1", `Мск "Юг"`, "МОСКОВСКИЙ"}, true},
		{`"x; y";z`, []string{"x; y", "z"}, true},
		{`F_1;Мск "Юг";Z`, []string{"F_1", `Мск "Юг"`, "Z"}, true},
		{`"abc"x;y`, []string{"abcx", "y"}, true},
		{`a;"не закрыта;b`, []string{"a"}, false},
	}
	for _, c := range cases {
		got, closed := splitLine(c.in, ';', nil)
		if closed != c.closed || (closed && !slices.Equal(got, c.want)) {
			t.Errorf("splitLine(%q) = %q, %v; want %q, %v", c.in, got, closed, c.want, c.closed)
		}
	}
}

func TestSniffDelimiter(t *testing.T) {
	for in, want := range map[string]byte{
		"A;B;C\n1,5;2;3":   ';',
		"A,B,C\n1;2;3":     ',',
		"A\tB\tC":          '\t',
		`"A;B",C,D`:        ',',
		"SINGLE_COLUMN\n1": ';',
	} {
		if got := sniffDelimiter([]byte(in)); got != want {
			t.Errorf("sniffDelimiter(%q) = %q, want %q", in, got, want)
		}
	}
}
