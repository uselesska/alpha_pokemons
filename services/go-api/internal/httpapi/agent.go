package httpapi

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"math"
	"net/http"
	"strconv"
	"sync"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/chat"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/insights"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/quota"
)

// getInsightTrace — GET /insights/{insight_id}/trace: как получен вывод карточки.
func (d Deps) getInsightTrace(w http.ResponseWriter, r *http.Request) {
	v := mustViewer(r)
	role, ok := roleParam(w, r, v)
	if !ok {
		return
	}
	id := r.PathValue("insight_id")
	if !insightIDRe.MatchString(id) {
		writeProblem(w, http.StatusBadRequest, "invalid_parameter", "insight_id: вида ins_...")
		return
	}
	t, err := d.Traces.Trace(r.Context(), v.CompanyID, role, id)
	switch {
	case errors.Is(err, insights.ErrNotFound):
		writeProblem(w, http.StatusNotFound, "insight_not_found", "карточки "+id+" нет у вашей компании")
	case err != nil:
		internalError(w, r, err)
	default:
		writeJSON(w, http.StatusOK, t)
	}
}

// sseKeepAlive — комментарий в потоке, пока агент думает: прокси и балансировщики не рвут «молчащее» соединение.
var sseKeepAlive = 15 * time.Second

// askInsight — POST /insights/{insight_id}/ask: вопрос по карточке, ответ — поток SSE шагов агента.
func (d Deps) askInsight(w http.ResponseWriter, r *http.Request) {
	v := mustViewer(r)
	role, ok := roleParam(w, r, v)
	if !ok {
		return
	}
	id := r.PathValue("insight_id")
	if !insightIDRe.MatchString(id) {
		writeProblem(w, http.StatusBadRequest, "invalid_parameter", "insight_id: вида ins_...")
		return
	}
	question, ok := decodeQuestion(w, r)
	if !ok {
		return
	}
	run, err := d.Chat.Start(r.Context(), v, role, id, question, requestID(r))
	var exceeded *quota.ExceededError
	switch {
	case errors.Is(err, chat.ErrInvalidQuestion):
		writeProblem(w, http.StatusBadRequest, "invalid_request", "question: от 1 до 1000 символов")
		return
	case errors.Is(err, insights.ErrNotFound):
		writeProblem(w, http.StatusNotFound, "insight_not_found", "карточки "+id+" нет у вашей компании")
		return
	case errors.Is(err, quota.ErrBusy):
		writeProblem(w, http.StatusTooManyRequests, "ask_in_progress", "дождитесь ответа на предыдущий вопрос")
		return
	case errors.Is(err, quota.ErrUserBusy):
		writeProblem(w, http.StatusTooManyRequests, "ask_in_progress",
			"под этим пользователем уже идут вопросы с других устройств; дождитесь ответа на одном из них")
		return
	case errors.As(err, &exceeded):
		quotaExceeded(w, exceeded)
		return
	case err != nil:
		internalError(w, r, err)
		return
	}

	h := w.Header()
	h.Set("Content-Type", "text/event-stream")
	h.Set("X-Accel-Buffering", "no") // nginx перед API не копит поток
	w.WriteHeader(http.StatusOK)
	sse := &sseWriter{w: w, rc: http.NewResponseController(w)}
	sse.flush()

	stop := make(chan struct{})
	var wg sync.WaitGroup
	wg.Add(1)
	go func() {
		defer wg.Done()
		ticker := time.NewTicker(sseKeepAlive)
		defer ticker.Stop()
		for {
			select {
			case <-stop:
				return
			case <-ticker.C:
				sse.comment("ping")
			}
		}
	}()
	run.Stream(r.Context(), sse.event)
	close(stop)
	wg.Wait()
}

func decodeQuestion(w http.ResponseWriter, r *http.Request) (string, bool) {
	r.Body = http.MaxBytesReader(w, r.Body, 8<<10)
	var req struct {
		Question string `json:"question"`
	}
	dec := json.NewDecoder(r.Body)
	dec.DisallowUnknownFields()
	err := dec.Decode(&req)
	if err == nil {
		if err = dec.Decode(new(any)); err == io.EOF {
			err = nil
		} else if err == nil {
			err = errors.New("лишние данные после объекта")
		}
	}
	var sizeErr *http.MaxBytesError
	switch {
	case errors.As(err, &sizeErr):
		writeProblem(w, http.StatusRequestEntityTooLarge, "body_too_large", "тело запроса больше 8 КиБ")
		return "", false
	case err != nil:
		writeProblem(w, http.StatusBadRequest, "invalid_request", `ожидается JSON {"question": "..."}`)
		return "", false
	}
	return req.Question, true
}

// quotaExceeded — 429 с Retry-After до обновления лимита.
func quotaExceeded(w http.ResponseWriter, e *quota.ExceededError) {
	retry := max(int(math.Ceil(time.Until(e.ResetAt).Seconds())), 1)
	w.Header().Set("Retry-After", strconv.Itoa(retry))
	writeProblem(w, http.StatusTooManyRequests, "quota_exceeded",
		"дневной лимит токенов исчерпан; обновится в "+e.ResetAt.In(time.FixedZone("MSK", 3*60*60)).Format("15:04")+" МСК")
}

// sseWriter пишет события text/event-stream и сбрасывает их клиенту сразу; запись из потока ответа
// и keepalive не перемешиваются.
type sseWriter struct {
	mu  sync.Mutex
	w   http.ResponseWriter
	rc  *http.ResponseController
	seq int
	err error
}

func (s *sseWriter) event(ev chat.Event) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.err != nil {
		return s.err
	}
	// data — одна строка: JSON без переводов строк (json.Compact), как требует формат события.
	var data bytes.Buffer
	if err := json.Compact(&data, ev.Data); err != nil {
		return err
	}
	s.seq++
	var b bytes.Buffer
	b.WriteString("id: " + strconv.Itoa(s.seq) + "\nevent: " + ev.Type + "\ndata: ")
	b.Write(data.Bytes())
	b.WriteString("\n\n")
	if _, s.err = s.w.Write(b.Bytes()); s.err == nil {
		s.err = s.rc.Flush()
	}
	if s.err != nil {
		slog.Debug("клиент закрыл поток", "err", s.err)
	}
	return s.err
}

func (s *sseWriter) comment(text string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.err != nil {
		return
	}
	if _, s.err = io.WriteString(s.w, ": "+text+"\n\n"); s.err == nil {
		s.err = s.rc.Flush()
	}
}

func (s *sseWriter) flush() {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.err = s.rc.Flush()
}
