package seed

import (
	"bufio"
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"slices"
	"strings"
	"unicode/utf8"

	"golang.org/x/text/encoding/charmap"
)

var utf8BOM = []byte{0xEF, 0xBB, 0xBF}

// table читает CSV кейса построчно: одна физическая строка — одна запись. Многострочных полей в данных нет,
// зато незакрытая кавычка при таком чтении портит только свою строку, а не весь остаток файла.
// Кодировка (UTF-8 или Windows-1251 после пересохранения в Excel) и разделитель определяются по началу файла,
// колонки — по заголовку, порядок колонок не важен.
type table struct {
	f      *os.File
	br     *bufio.Reader
	sep    byte
	col    map[string]int // колонка → индекс в записи
	width  int
	line   int
	st     *FileStats
	fields []string
}

// row — текущая запись с доступом к полям по имени колонки.
type row struct {
	t    *table
	rec  []string
	line int
	raw  string
}

func openTable(path string, st *FileStats, required, optional []string) (*table, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	t := &table{f: f, st: st}
	if err := t.init(required, optional); err != nil {
		f.Close()
		return nil, fmt.Errorf("%s: %w", st.File, err)
	}
	return t, nil
}

func (t *table) Close() error { return t.f.Close() }

func (t *table) init(required, optional []string) error {
	br := bufio.NewReaderSize(t.f, 1<<20)
	head, err := br.Peek(64 << 10)
	if err != nil && !errors.Is(err, io.EOF) && !errors.Is(err, bufio.ErrBufferFull) {
		return err
	}
	if bytes.HasPrefix(head, utf8BOM) {
		_, _ = br.Discard(len(utf8BOM))
		head = head[len(utf8BOM):]
	}
	t.st.Encoding = "utf-8"
	t.br = br
	if !utf8.Valid(completeLines(head)) {
		t.st.Encoding = "windows-1251"
		t.br = bufio.NewReaderSize(charmap.Windows1251.NewDecoder().Reader(br), 1<<20)
	}
	t.sep = sniffDelimiter(head)
	t.st.Delimiter = string(t.sep)

	header, ok, err := t.readLine()
	if err != nil {
		return err
	}
	if !ok {
		return errors.New("файл пуст")
	}
	cells, _ := splitLine(header, t.sep, nil)
	t.col = make(map[string]int, len(cells))
	for i, c := range cells {
		name := strings.ToUpper(strings.TrimSpace(strings.TrimPrefix(c, string(utf8BOM))))
		if _, dup := t.col[name]; dup || name == "" {
			continue
		}
		t.col[name] = i
	}
	t.width = len(cells)

	var missing []string
	for _, c := range required {
		if _, ok := t.col[c]; !ok {
			missing = append(missing, c)
		}
	}
	if len(missing) > 0 {
		return fmt.Errorf("в заголовке нет обязательных колонок %s (разделитель %q)", strings.Join(missing, ", "), t.sep)
	}
	for _, c := range optional {
		if _, ok := t.col[c]; !ok {
			t.st.MissingColumns = append(t.st.MissingColumns, c)
		}
	}
	known := append(slices.Clone(required), optional...)
	for name := range t.col {
		if !slices.Contains(known, name) {
			t.st.ExtraColumns = append(t.st.ExtraColumns, name)
		}
	}
	slices.Sort(t.st.ExtraColumns)
	return nil
}

// next возвращает следующую запись; ok=false — файл кончился. Строки, которые не делятся на поля
// (незакрытая кавычка, не то число полей), сразу уходят в отбраковку.
func (t *table) next() (r row, ok bool, err error) {
	for {
		line, ok, err := t.readLine()
		if err != nil || !ok {
			return row{}, false, err
		}
		if strings.TrimSpace(line) == "" {
			continue
		}
		t.st.RowsRead++
		fields, closed := splitLine(line, t.sep, t.fields)
		t.fields = fields
		if !closed {
			t.st.reject(t.line, "unclosed_quote", line)
			continue
		}
		// Хвостовой разделитель («a;b;c;») даёт лишние пустые поля — их прощаем.
		for len(fields) > t.width && fields[len(fields)-1] == "" {
			fields = fields[:len(fields)-1]
		}
		if len(fields) != t.width {
			t.st.reject(t.line, fmt.Sprintf("field_count_%d_of_%d", len(fields), t.width), line)
			continue
		}
		return row{t: t, rec: fields, line: t.line, raw: line}, true, nil
	}
}

func (t *table) readLine() (string, bool, error) {
	s, err := t.br.ReadString('\n')
	if err != nil && !errors.Is(err, io.EOF) {
		return "", false, err
	}
	if s == "" && err != nil {
		return "", false, nil
	}
	t.line++
	return strings.TrimRight(s, "\r\n"), true, nil
}

// has — есть ли колонка в файле.
func (r row) has(col string) bool {
	_, ok := r.t.col[col]
	return ok
}

// get — сырое значение колонки; "" — колонки нет.
func (r row) get(col string) string {
	if i, ok := r.t.col[col]; ok {
		return r.rec[i]
	}
	return ""
}

// text — очищенная строка или nil (NULL). Пустые значения и заглушки считаются в отчёте.
func (r row) text(col string) any {
	if !r.has(col) {
		return nil
	}
	s, ok, issue := cleanText(r.get(col))
	if issue != "" {
		r.t.st.issue(col, issue)
	}
	if !ok {
		r.t.st.Empty[col]++
		return nil
	}
	return s
}

// flag — bool или nil. Непонятное значение становится NULL и попадает в отчёт.
func (r row) flag(col string) any {
	s, _ := r.text(col).(string)
	if s == "" {
		return nil
	}
	v, ok := parseFlag(s)
	if !ok {
		r.t.st.issue(col, "invalid_flag")
		return nil
	}
	return v
}

// money — неотрицательная сумма в рублях (float64) или nil.
func (r row) money(col string) any {
	s, _ := r.text(col).(string)
	if s == "" {
		return nil
	}
	v, err := parseNumber(s)
	switch {
	case err != nil:
		r.t.st.issue(col, "invalid_number")
		return nil
	case v < 0:
		r.t.st.issue(col, "negative")
		return nil
	case v > maxMoney:
		r.t.st.issue(col, "out_of_range")
		return nil
	}
	return v
}

// count — неотрицательное целое (int64) или nil.
func (r row) count(col string) any {
	s, _ := r.text(col).(string)
	if s == "" {
		return nil
	}
	v, err := parseNumber(s)
	switch {
	case err != nil || v != float64(int64(v)):
		r.t.st.issue(col, "invalid_integer")
		return nil
	case v < 0:
		r.t.st.issue(col, "negative")
		return nil
	}
	return int64(v)
}

// splitLine режет строку по разделителю с учётом кавычек (`""` внутри кавычек — сама кавычка).
// Кавычки посреди поля без кавычек берутся как есть: `Мск "Юг"`. closed=false — кавычка не закрыта.
func splitLine(line string, sep byte, dst []string) (fields []string, closed bool) {
	fields = dst[:0]
	var b strings.Builder
	for i := 0; ; {
		if i < len(line) && line[i] == '"' {
			b.Reset()
			i++
			for {
				j := strings.IndexByte(line[i:], '"')
				if j < 0 {
					return fields, false
				}
				b.WriteString(line[i : i+j])
				i += j + 1
				if i < len(line) && line[i] == '"' {
					b.WriteByte('"')
					i++
					continue
				}
				break
			}
			// После закрывающей кавычки до разделителя — мусор вида `"abc"x`; не теряем его.
			k := strings.IndexByte(line[i:], sep)
			if k < 0 {
				b.WriteString(line[i:])
				return append(fields, b.String()), true
			}
			b.WriteString(line[i : i+k])
			fields = append(fields, b.String())
			i += k + 1
			continue
		}
		k := strings.IndexByte(line[i:], sep)
		if k < 0 {
			return append(fields, line[i:]), true
		}
		fields = append(fields, line[i:i+k])
		i += k + 1
	}
}

// sniffDelimiter выбирает разделитель по первой строке: тот из «;», «,», «\t», которого больше вне кавычек.
func sniffDelimiter(head []byte) byte {
	if i := bytes.IndexByte(head, '\n'); i >= 0 {
		head = head[:i]
	}
	counts := map[byte]int{}
	inQuotes := false
	for _, c := range head {
		switch {
		case c == '"':
			inQuotes = !inQuotes
		case !inQuotes && (c == ';' || c == ',' || c == '\t'):
			counts[c]++
		}
	}
	best := byte(';')
	for _, c := range []byte{',', '\t'} {
		if counts[c] > counts[best] {
			best = c
		}
	}
	return best
}

// completeLines обрезает буфер до последнего перевода строки, чтобы не проверять UTF-8 на разрезанном символе.
func completeLines(b []byte) []byte {
	if i := bytes.LastIndexByte(b, '\n'); i >= 0 {
		return b[:i]
	}
	return b
}
