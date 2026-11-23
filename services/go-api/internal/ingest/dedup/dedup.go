// Package dedup склеивает перепечатки одного материала из разных источников в кластер события.
//
// Дубль не выбрасывается: в карточке показываем все источники, а в скоре штрафуем повторы (novelty).
// Совпадением считаем тот же канонический URL или simhash текста ближе порога в окне по времени.
// Simhash ловит перепечатки и правки в пару слов; пересказ своими словами — задача эмбеддингов в py-ai.
package dedup

import (
	"hash/fnv"
	"math/bits"
	"strings"
	"time"
	"unicode"
)

// Fingerprint — 64-битный simhash: у близких текстов различается мало бит.
type Fingerprint uint64

// Distance — число различающихся бит (расстояние Хэмминга).
func Distance(a, b Fingerprint) int { return bits.OnesCount64(uint64(a ^ b)) }

// shingle — признак simhash: пара соседних слов. Одиночные слова слишком общие (у всех новостей про ставку
// одинаковый словарь), длинные шинглы делают хэш хрупким к правке одного слова.
const shingle = 2

// Simhash — отпечаток текста: регистр, ё/е, пунктуация и разметка на него не влияют.
func Simhash(text string) Fingerprint {
	words := Tokens(text)
	if len(words) == 0 {
		return 0
	}
	var weights [64]int
	add := func(feature string) {
		h := fnv.New64a()
		_, _ = h.Write([]byte(feature))
		sum := h.Sum64()
		for i := range weights {
			if sum&(1<<i) != 0 {
				weights[i]++
			} else {
				weights[i]--
			}
		}
	}
	if len(words) < shingle {
		add(words[0])
	}
	for i := 0; i+shingle <= len(words); i++ {
		add(strings.Join(words[i:i+shingle], " "))
	}
	var fp Fingerprint
	for i, w := range weights {
		if w > 0 {
			fp |= 1 << i
		}
	}
	return fp
}

// Tokens — слова текста в нижнем регистре, ё → е. Числа остаются словами: «14%» и «16%» — разные новости.
func Tokens(text string) []string {
	text = strings.ReplaceAll(strings.ToLower(text), "ё", "е")
	return strings.FieldsFunc(text, func(r rune) bool { return !unicode.IsLetter(r) && !unicode.IsDigit(r) })
}

// Doc — то, что нужно дедупу от нормализованной новости.
type Doc struct {
	URL         string
	Text        string // заголовок + текст
	PublishedAt time.Time
}

// Match — куда попала новость.
type Match struct {
	Cluster   int
	Duplicate bool // кластер уже был: это перепечатка
	SameURL   bool // та же ссылка уже в индексе — это не перепечатка, а та же новость
	Distance  int  // до ближайшего члена кластера; 0 для совпадения по URL
}

// Index — кластеры событий в памяти: линейный проход по окну. Для сотен и тысяч новостей в сутки этого
// хватает; на больших объёмах — бакеты по 16-битным кускам отпечатка (тот же порог, поиск по совпадению куска).
//
// Номера кластеров выдаёт либо сам индекс (Add), либо хранилище (Lookup → сохранить → Put): так ингест
// после перезапуска продолжает те же кластеры, что лежат в БД. Индекс не потокобезопасен.
type Index struct {
	Threshold int           // максимум различающихся бит для дубля
	Window    time.Duration // перепечатка выходит в пределах окна; тот же шаблон через месяц — новое событие
	byURL     map[string]int
	docs      []entry
	clusters  int
}

type entry struct {
	url     string
	fp      Fingerprint
	at      time.Time
	cluster int
}

// Значения по умолчанию подобраны на сохранённых лентах (dedup_test.go): перепечатка с другим заголовком —
// 6 бит, без последнего абзаца — 12, тот же шаблон про следующее заседание ЦБ — 14, разные события — от 23.
const (
	DefaultThreshold = 12
	DefaultWindow    = 72 * time.Hour
)

func NewIndex() *Index {
	return &Index{Threshold: DefaultThreshold, Window: DefaultWindow, byURL: map[string]int{}}
}

// Add кладёт новость в индекс и возвращает её кластер; новому событию индекс сам выдаёт следующий номер.
func (ix *Index) Add(d Doc) Match {
	m := ix.Lookup(d)
	if m.SameURL {
		return m
	}
	if !m.Duplicate {
		ix.clusters++
		m.Cluster = ix.clusters
	}
	ix.Put(d, m.Cluster)
	return m
}

// Lookup ищет кластер новости, ничего не записывая. Duplicate=false — новое событие (Cluster=0): номер
// выдаёт хранилище, а вызывающий сообщает его индексу через Put.
func (ix *Index) Lookup(d Doc) Match {
	if c, ok := ix.byURL[d.URL]; ok && d.URL != "" {
		return Match{Cluster: c, Duplicate: true, SameURL: true}
	}
	if len(Tokens(d.Text)) < minTokens {
		return Match{}
	}
	fp := Simhash(d.Text)
	best, bestDist := -1, ix.Threshold+1
	for _, e := range ix.docs {
		if absDuration(d.PublishedAt.Sub(e.at)) > ix.Window {
			continue
		}
		if dist := Distance(fp, e.fp); dist < bestDist {
			best, bestDist = e.cluster, dist
		}
	}
	if best < 0 {
		return Match{}
	}
	return Match{Cluster: best, Duplicate: true, Distance: bestDist}
}

// Put запоминает новость в кластере cluster.
func (ix *Index) Put(d Doc, cluster int) {
	ix.PutFingerprint(d.URL, Simhash(d.Text), d.PublishedAt, cluster)
}

// PutFingerprint — Put для новости из хранилища: отпечаток уже посчитан и сохранён рядом с ней.
func (ix *Index) PutFingerprint(url string, fp Fingerprint, publishedAt time.Time, cluster int) {
	if _, exists := ix.byURL[url]; exists {
		for i := range ix.docs {
			if ix.docs[i].url == url {
				ix.docs[i] = entry{url: url, fp: fp, at: publishedAt, cluster: cluster}
				ix.byURL[url] = cluster
				return
			}
		}
	}
	ix.docs = append(ix.docs, entry{url: url, fp: fp, at: publishedAt, cluster: cluster})
	if url != "" {
		ix.byURL[url] = cluster
	}
	ix.clusters = max(ix.clusters, cluster) // Add после Put не выдаст уже занятый номер
}

// Prune забывает новости, опубликованные раньше before: со свежими они уже не склеятся, а индекс
// долгоживущего процесса не растёт бесконечно. Ту же ссылку повторно не сохранит хранилище.
func (ix *Index) Prune(before time.Time) {
	kept := ix.docs[:0]
	for _, e := range ix.docs {
		if !e.at.Before(before) {
			kept = append(kept, e)
		} else if e.url != "" && ix.byURL[e.url] == e.cluster {
			delete(ix.byURL, e.url)
		}
	}
	clear(ix.docs[len(kept):])
	ix.docs = kept
}

// Len — сколько новостей в индексе.
func (ix *Index) Len() int { return len(ix.docs) }

// minTokens — у совсем коротких текстов (только заголовок) simhash шумный: склеиваем их только по URL.
const minTokens = 12

func absDuration(d time.Duration) time.Duration {
	if d < 0 {
		return -d
	}
	return d
}
