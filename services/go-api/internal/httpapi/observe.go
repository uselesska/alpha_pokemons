package httpapi

import (
	"context"
	"crypto/rand"
	"net/http"
	"time"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/audit"
	"github.com/uselesska/alpha_q_colds/services/go-api/internal/auth"
)

// requestInfo — что о запросе узнают внутренние обработчики: пользователь (из authenticated) и код ошибки
// (из writeProblem). observe кладёт его в контекст и пишет в журнал аудита после ответа.
type requestInfo struct {
	id      string
	viewer  *auth.Viewer
	problem string
}

type requestInfoKey struct{}

func infoFrom(ctx context.Context) *requestInfo {
	info, _ := ctx.Value(requestInfoKey{}).(*requestInfo)
	return info
}

// requestID — X-Request-Id текущего запроса; его же получает py-ai и пишет в трассу.
func requestID(r *http.Request) string {
	if info := infoFrom(r.Context()); info != nil {
		return info.id
	}
	return "req_" + rand.Text()
}

// observe выдаёт запросу X-Request-Id и после ответа пишет его в журнал аудита: кто, какой маршрут, чем
// закончилось и сколько заняло. /health (docker healthcheck раз в 10 с) и CORS-preflight не пишутся.
// Id генерирует сервер: клиентскому X-Request-Id не доверяем, он не должен склеивать чужие записи.
func (d Deps) observe(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		info := &requestInfo{id: "req_" + rand.Text()}
		w.Header().Set("X-Request-Id", info.id)
		rec := &statusRecorder{ResponseWriter: w, info: info}
		started := time.Now()
		req := r.WithContext(context.WithValue(r.Context(), requestInfoKey{}, info))
		next.ServeHTTP(rec, req)
		if req.URL.Path == "/health" || r.Method == http.MethodOptions || d.Audit == nil {
			return
		}
		status := rec.status
		if status == 0 {
			status = http.StatusOK
		}
		e := audit.Event{
			At: started.UTC(), Kind: audit.KindHTTPRequest, RequestID: info.id, Action: route(req),
			Status: audit.StatusOf(status), HTTPStatus: status, Duration: time.Since(started),
		}
		for _, param := range []string{"insight_id", "analysis_id", "company_id", "document_id"} {
			if v := req.PathValue(param); v != "" {
				e.Target = v
			}
		}
		if v := info.viewer; v != nil {
			e.UserID, e.CompanyID, e.AccessRole = v.UserID, v.CompanyID, v.AccessRole
		}
		if info.problem != "" {
			e.Details = map[string]any{"code": info.problem}
		}
		d.Audit.Record(e)
	})
}

// route — шаблон маршрута («GET /insights/{insight_id}»), а не путь: в журнале не плодятся тысячи вариантов.
// Неизвестный маршрут — метод и «unmatched», чтобы сканирование путей было видно, но не раздувало журнал.
func route(r *http.Request) string {
	if r.Pattern != "" {
		return r.Pattern
	}
	return r.Method + " unmatched"
}

// statusRecorder запоминает код ответа. Unwrap нужен http.ResponseController: поток /ask сбрасывает
// события через Flush исходного ResponseWriter.
type statusRecorder struct {
	http.ResponseWriter
	info   *requestInfo
	status int
}

func (s *statusRecorder) WriteHeader(code int) {
	if s.status == 0 {
		s.status = code
	}
	s.ResponseWriter.WriteHeader(code)
}

func (s *statusRecorder) Write(b []byte) (int, error) {
	if s.status == 0 {
		s.status = http.StatusOK
	}
	return s.ResponseWriter.Write(b)
}

func (s *statusRecorder) Unwrap() http.ResponseWriter { return s.ResponseWriter }

// noteProblem — writeProblem сообщает журналу машиночитаемый код ошибки.
func noteProblem(w http.ResponseWriter, code string) {
	if s, ok := w.(*statusRecorder); ok {
		s.info.problem = code
	}
}
