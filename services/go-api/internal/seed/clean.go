package seed

import (
	"errors"
	"math"
	"regexp"
	"strconv"
	"strings"
	"unicode"
	"unicode/utf8"
)

// maxMoney — верхняя граница numeric(20, 2) с запасом; больше — явно битое значение.
const maxMoney = 1e17

var (
	companyIDRe = regexp.MustCompile(`^U_[0-9]+$`)
	personIDRe  = regexp.MustCompile(`^F_[0-9]+$`)
	okvedRe     = regexp.MustCompile(`^([0-9]{1,2})(?:\.([0-9]{1,2}))?(?:\.([0-9]{1,2}))?$`)

	errNotNumber = errors.New("not a number")
)

// nullTokens — заглушки, которые в выгрузках означают «значения нет» (сравниваем в нижнем регистре).
var nullTokens = map[string]bool{
	"nan": true, "null": true, "none": true, "nil": true, "n/a": true, "#n/a": true,
	"-": true, "—": true, "–": true, "?": true,
	"н/д": true, "нет данных": true, "не указано": true,
	"не определено": true, "не определен": true, "не определён": true,
	"инн не определен": true, "инн не определён": true,
}

// cleanText нормализует строку: битый UTF-8 и управляющие символы убирает, пробелы схлопывает.
// ok=false — значения нет (пусто или заглушка); issue — что пришлось поправить ("" — ничего).
func cleanText(raw string) (s string, ok bool, issue string) {
	if !utf8.ValidString(raw) {
		raw = strings.ToValidUTF8(raw, string(utf8.RuneError))
		issue = "invalid_utf8"
	}
	s = strings.Join(strings.FieldsFunc(raw, func(r rune) bool {
		return unicode.IsSpace(r) || unicode.IsControl(r)
	}), " ")
	if s == "" {
		return "", false, issue
	}
	if nullTokens[strings.ToLower(s)] {
		return "", false, "placeholder"
	}
	return s, true, issue
}

// parseNumber разбирает число в любом из видов, что встречаются в выгрузках:
// «1234.5», «1234,5», «1 234,5», «1,234.5», «1.234,5», «1.2E7».
func parseNumber(s string) (float64, error) {
	s = strings.Map(func(r rune) rune {
		if unicode.IsSpace(r) || r == '\'' || r == '_' {
			return -1
		}
		return r
	}, s)
	if comma, dot := strings.LastIndexByte(s, ','), strings.LastIndexByte(s, '.'); comma >= 0 {
		if dot > comma {
			s = strings.ReplaceAll(s, ",", "") // запятая — разделитель тысяч
		} else {
			s = strings.ReplaceAll(strings.ReplaceAll(s, ".", ""), ",", ".") // запятая — десятичная
		}
	}
	if s == "" || strings.ContainsAny(s, "xXpP") { // ParseFloat понимает hex-числа — в данных их быть не может
		return 0, errNotNumber
	}
	f, err := strconv.ParseFloat(s, 64)
	if err != nil || math.IsNaN(f) || math.IsInf(f, 0) {
		return 0, errNotNumber
	}
	return f, nil
}

// parseFlag понимает 0/1 в любом виде («1.0», «1»), true/false и да/нет.
func parseFlag(s string) (v, ok bool) {
	switch strings.ToLower(s) {
	case "true", "t", "yes", "y", "да", "д":
		return true, true
	case "false", "f", "no", "n", "нет", "н":
		return false, true
	}
	f, err := parseNumber(s)
	switch {
	case err != nil:
		return false, false
	case f == 1:
		return true, true
	case f == 0:
		return false, true
	}
	return false, false
}

// cleanID приводит идентификатор к виду «U_123» / «F_123»; ok=false — формат не тот.
func cleanID(raw string, re *regexp.Regexp) (string, bool) {
	s := strings.ToUpper(strings.TrimSpace(raw))
	return s, re.MatchString(s)
}

// okved — код ОКВЭД и его уровни. Коды в данных разной глубины: «46», «46.4», «46.90», «68.20.2».
type okved struct {
	code     string // нормализованный код
	class    string // «46»
	subclass string // «46.9»; "" — код короче
	group    string // «46.90»; "" — код короче
}

// parseOKVED нормализует код ОКВЭД. Однозначный класс — артефакт выгрузки через float («1.11» вместо «01.11»):
// классы ОКВЭД всегда двузначные, ноль восстанавливаем и отмечаем в issue.
func parseOKVED(raw string) (o okved, ok bool, issue string) {
	s := strings.TrimSuffix(strings.NewReplacer(",", ".", " ", "").Replace(strings.TrimSpace(raw)), ".")
	m := okvedRe.FindStringSubmatch(s)
	if m == nil || (len(m[2]) == 1 && m[3] != "") { // «46.4.1» — такой глубины в ОКВЭД нет
		return okved{}, false, "invalid"
	}
	o.class = m[1]
	if len(o.class) == 1 {
		o.class = "0" + o.class
		issue = "leading_zero_restored"
	}
	o.code = o.class
	if m[2] != "" {
		o.code += "." + m[2]
		o.subclass = o.class + "." + m[2][:1]
		if len(m[2]) == 2 {
			o.group = o.class + "." + m[2]
		}
	}
	if m[3] != "" {
		o.code += "." + m[3]
	}
	return o, true, issue
}

// parseCountries разбивает список стран ФТС («ОАЭ, ИНДИЯ, КИТАЙ») в массив без пустых и повторов.
// Всегда возвращает не-nil срез: колонка fts_countries NOT NULL.
func parseCountries(raw string) (out []string, issue string) {
	out = []string{}
	seen := map[string]bool{}
	for _, part := range strings.FieldsFunc(raw, func(r rune) bool { return r == ',' || r == ';' || r == '|' }) {
		s, ok, _ := cleanText(part)
		if !ok {
			continue
		}
		s = strings.ToUpper(s)
		if seen[s] {
			issue = "duplicate_country"
			continue
		}
		seen[s] = true
		out = append(out, s)
	}
	return out, issue
}
