package normalize

import (
	"cmp"
	"regexp"
	"strconv"
	"strings"
	"time"
)

// dateLayouts — форматы, которые встречаются в RSS/Atom русских и зарубежных изданий. Буквенные пояса
// (MSK, GMT+3) заранее переведены в числовое смещение, поэтому layout с MST здесь нет.
var dateLayouts = []string{
	time.RFC1123Z,                    // Mon, 02 Jan 2006 15:04:05 -0700 — RSS 2.0
	"Mon, 2 Jan 2006 15:04:05 -0700", // день без ведущего нуля
	"Mon, 02 Jan 2006 15:04 -0700",   // без секунд
	"Mon, 2 Jan 2006 15:04 -0700",    //
	"02 Jan 2006 15:04:05 -0700",     // без дня недели
	"2 Jan 2006 15:04:05 -0700",      //
	time.RFC3339Nano,                 // Atom, dc:date
	"2006-01-02T15:04:05-0700",       // смещение без двоеточия
	"2006-01-02 15:04:05 -0700",      //
}

// localLayouts — дата без часового пояса: у русских изданий это московское время.
var localLayouts = []string{"2006-01-02T15:04:05", "2006-01-02 15:04:05", "2006-01-02T15:04", "2006-01-02"}

var moscow = time.FixedZone("MSK", 3*60*60)

// zoneOffsets — буквенные пояса. Без системной tzdata Go молча читает незнакомое сокращение как UTC,
// поэтому переводим известные сами, а с неизвестными дату не принимаем.
var zoneOffsets = map[string]string{
	"UT": "+0000", "UTC": "+0000", "GMT": "+0000", "Z": "+0000",
	"MSK": "+0300", "MSD": "+0400", "CET": "+0100", "CEST": "+0200",
	"EST": "-0500", "EDT": "-0400", "PST": "-0800", "PDT": "-0700",
}

// gmtOffset — «GMT+3», «UTC-05:30». Go такой пояс понимает, но момент времени не сдвигает — переводим сами.
var gmtOffset = regexp.MustCompile(`^(?:GMT|UTC)([+-])([0-9]{1,2})(?::?([0-9]{2}))?$`)

// ParseDate разбирает дату из ленты. ok=false — даты нет или формат не узнали.
func ParseDate(s string) (time.Time, bool) {
	s = numericZone(strings.Join(strings.Fields(s), " "))
	if s == "" {
		return time.Time{}, false
	}
	for _, layout := range dateLayouts {
		if t, err := time.Parse(layout, s); err == nil {
			return t.UTC(), true
		}
	}
	for _, layout := range localLayouts {
		if t, err := time.ParseInLocation(layout, s, moscow); err == nil {
			return t.UTC(), true
		}
	}
	return time.Time{}, false
}

// numericZone заменяет буквенный пояс в конце строки на смещение ±hhmm.
func numericZone(s string) string {
	i := strings.LastIndexByte(s, ' ')
	if i < 0 {
		return s
	}
	head, zone := s[:i], strings.ToUpper(s[i+1:])
	if offset, ok := zoneOffsets[zone]; ok {
		return head + " " + offset
	}
	if m := gmtOffset.FindStringSubmatch(zone); m != nil {
		hours, _ := strconv.Atoi(m[2])
		return head + " " + m[1] + strconv.Itoa(100 + hours)[1:] + cmp.Or(m[3], "00")
	}
	return s
}
