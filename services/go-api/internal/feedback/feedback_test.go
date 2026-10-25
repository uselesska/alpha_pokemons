package feedback

import (
	"context"
	"errors"
	"slices"
	"strings"
	"testing"
)

func TestNormalize(t *testing.T) {
	ptr := func(s string) *string { return &s }
	for name, tc := range map[string]struct {
		in      Input
		ok      bool
		comment *string
	}{
		"полезно": {Input{Rating: Useful}, true, nil},
		"не полезно с причинами":   {Input{Rating: NotUseful, Reasons: []string{"inaccurate", "other"}}, true, nil},
		"комментарий обрезается":   {Input{Rating: Useful, Comment: ptr("  ок \n")}, true, ptr("ок")},
		"пустой комментарий — nil": {Input{Rating: NotUseful, Comment: ptr(" \t ")}, true, nil},
		"1000 символов":            {Input{Rating: NotUseful, Comment: ptr(strings.Repeat("ж", 1000))}, true, ptr(strings.Repeat("ж", 1000))},
		"1001 символ":              {Input{Rating: NotUseful, Comment: ptr(strings.Repeat("ж", 1001))}, false, nil},
		"нет оценки":               {Input{}, false, nil},
		"причины у полезной":       {Input{Rating: Useful, Reasons: []string{"other"}}, false, nil},
		"неизвестная причина":      {Input{Rating: NotUseful, Reasons: []string{"boring"}}, false, nil},
		"причина дважды":           {Input{Rating: NotUseful, Reasons: []string{"obvious", "obvious"}}, false, nil},
		"пустой список у полезной": {Input{Rating: Useful, Reasons: []string{}}, true, nil},
	} {
		t.Run(name, func(t *testing.T) {
			got, err := tc.in.Normalize()
			if (err == nil) != tc.ok {
				t.Fatalf("err = %v, ждали ok=%v", err, tc.ok)
			}
			if !tc.ok {
				return
			}
			if got.Reasons == nil {
				t.Fatal("reasons = nil: в БД колонка NOT NULL")
			}
			if (got.Comment == nil) != (tc.comment == nil) || got.Comment != nil && *got.Comment != *tc.comment {
				t.Fatalf("comment = %v", got.Comment)
			}
		})
	}
}

func TestMemory(t *testing.T) {
	ctx := context.Background()
	var m Memory
	if _, err := m.Get(ctx, "u1", "ins_a"); !errors.Is(err, ErrNotFound) {
		t.Fatalf("пустое хранилище: %v", err)
	}
	target := Target{UserID: "u1", InsightID: "ins_a"}
	first, _ := m.Put(ctx, target, Input{Rating: Useful, Reasons: []string{}})
	reasons := []string{"other"}
	second, _ := m.Put(ctx, target, Input{Rating: NotUseful, Reasons: reasons})
	reasons[0] = "changed" // хранилище держит свою копию
	got, err := m.Get(ctx, "u1", "ins_a")
	if err != nil || got.Rating != NotUseful || !slices.Equal(got.Reasons, []string{"other"}) || !got.CreatedAt.Equal(first.CreatedAt) ||
		!got.UpdatedAt.Equal(second.UpdatedAt) {
		t.Fatalf("после замены: %+v %v", got, err)
	}
	if _, err := m.Get(ctx, "u2", "ins_a"); !errors.Is(err, ErrNotFound) {
		t.Fatal("оценка видна другому пользователю")
	}
	if err := m.Delete(ctx, "u1", "ins_a"); err != nil {
		t.Fatal(err)
	}
	if _, err := m.Get(ctx, "u1", "ins_a"); !errors.Is(err, ErrNotFound) {
		t.Fatal("оценка не снята")
	}
	if err := m.Delete(ctx, "u1", "ins_a"); err != nil {
		t.Fatalf("повторное снятие: %v", err)
	}
}
