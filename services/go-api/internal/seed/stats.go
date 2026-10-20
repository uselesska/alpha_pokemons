package seed

import (
	"fmt"
	"io"
	"maps"
	"slices"
	"strings"
	"unicode/utf8"
)

// maxRejectSamples — сколько отбракованных строк на файл сохраняем в data_load_rejects; счётчики — без ограничений.
// maxRejectRaw — сколько байт строки сохраняем.
const (
	maxRejectSamples = 1000
	maxRejectRaw     = 4096
)

// FileStats — отчёт по одному CSV. Каждая прочитанная строка попадает ровно в одну корзину:
// RowsRead = RowsLoaded + сумма Rejected + сумма Excluded.
type FileStats struct {
	File           string         `json:"file"`
	SHA256         string         `json:"sha256"`
	Encoding       string         `json:"encoding"`
	Delimiter      string         `json:"delimiter"`
	MissingColumns []string       `json:"missing_columns,omitempty"`
	ExtraColumns   []string       `json:"extra_columns,omitempty"`
	RowsRead       int            `json:"rows_read"`
	RowsLoaded     int            `json:"rows_loaded"`
	Rejected       map[string]int `json:"rejected"` // причина → строк; строка не загружена, образец в data_load_rejects
	Excluded       map[string]int `json:"excluded"` // причина → строк; не грузим осознанно (платежи себе, повторы)
	Issues         map[string]int `json:"issues"`   // «КОЛОНКА: что не так» → строк; строка загружена, значение исправлено или NULL
	Empty          map[string]int `json:"empty"`    // колонка → строк, где значения нет (пусто или заглушка вроде «nan»)

	samples []Reject
}

// Reject — отбракованная строка для data_load_rejects.
type Reject struct {
	Line   int
	Reason string
	Raw    string
}

func newStats(file string) *FileStats {
	return &FileStats{
		File:     file,
		Rejected: map[string]int{},
		Excluded: map[string]int{},
		Issues:   map[string]int{},
		Empty:    map[string]int{},
	}
}

func (s *FileStats) reject(line int, reason, raw string) {
	s.Rejected[reason]++
	if len(s.samples) < maxRejectSamples {
		// Строка кривая по определению: в text Postgres не должно попасть ни битого UTF-8, ни NUL.
		raw = strings.ReplaceAll(strings.ToValidUTF8(raw, string(utf8.RuneError)), "\x00", "")
		if len(raw) > maxRejectRaw {
			raw = strings.ToValidUTF8(raw[:maxRejectRaw], "")
		}
		s.samples = append(s.samples, Reject{Line: line, Reason: reason, Raw: raw})
	}
}

func (s *FileStats) exclude(reason string, n int) {
	if n > 0 {
		s.Excluded[reason] += n
	}
}

func (s *FileStats) issue(column, what string) { s.Issues[column+": "+what]++ }

func (s *FileStats) rejectedTotal() int { return sum(s.Rejected) }

func (s *FileStats) excludedTotal() int { return sum(s.Excluded) }

// Samples — образцы отбракованных строк (не больше maxRejectSamples).
func (s *FileStats) Samples() []Reject { return s.samples }

func sum(m map[string]int) int {
	n := 0
	for _, v := range m {
		n += v
	}
	return n
}

// Print пишет человекочитаемый отчёт по файлу.
func (s *FileStats) Print(w io.Writer) {
	fmt.Fprintf(w, "  %s (%s, разделитель %q)\n", s.File, s.Encoding, s.Delimiter)
	fmt.Fprintf(w, "    прочитано %d, загружено %d, отбраковано %d, исключено %d\n",
		s.RowsRead, s.RowsLoaded, s.rejectedTotal(), s.excludedTotal())
	if len(s.MissingColumns) > 0 {
		fmt.Fprintf(w, "    нет колонок (будут NULL): %s\n", strings.Join(s.MissingColumns, ", "))
	}
	if len(s.ExtraColumns) > 0 {
		fmt.Fprintf(w, "    лишние колонки (пропущены): %s\n", strings.Join(s.ExtraColumns, ", "))
	}
	printCounts(w, "отбраковка", s.Rejected)
	printCounts(w, "исключено", s.Excluded)
	printCounts(w, "замечания к значениям (строка загружена)", s.Issues)
	printCounts(w, "пустые значения", s.Empty)
}

func printCounts(w io.Writer, title string, m map[string]int) {
	if len(m) == 0 {
		return
	}
	keys := slices.SortedFunc(maps.Keys(m), func(a, b string) int {
		if m[a] != m[b] {
			return m[b] - m[a]
		}
		return strings.Compare(a, b)
	})
	fmt.Fprintf(w, "    %s:\n", title)
	for _, k := range keys {
		fmt.Fprintf(w, "      %-48s %d\n", k, m[k])
	}
}
