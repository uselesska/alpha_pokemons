package aiclient

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime"
	"net/http"
	"net/url"
	"os"
	"strings"
	"time"

	"github.com/santhosh-tekuri/jsonschema/v6"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/chat"
)

// Chat — клиент POST /agent/chat (contracts/internal-api/ai-api.yaml): поток SSE от py-ai. Каждое событие
// проверяется по contracts/schemas/agent-event.schema.json, порядок событий и ссылки ответа — в chat.Service.
type Chat struct {
	url    string
	http   *http.Client
	schema *jsonschema.Schema
}

var _ chat.Asker = (*Chat)(nil)

// Ограничения потока: одно событие — до 512 КиБ (ответ с источниками), событий — до 1000.
const (
	maxEventBytes = 512 << 10
	maxEvents     = 1000
)

// NewChat — клиент чата. eventSchemaFile ссылается на insightSchemaFile ($ref insight.schema.json#/…),
// поэтому обе схемы регистрируются рядом, как лежат в contracts/schemas.
func NewChat(baseURL, insightSchemaFile, eventSchemaFile string) (*Chat, error) {
	u, err := url.Parse(baseURL)
	if err != nil || u.Host == "" || u.User != nil || u.RawQuery != "" || u.Fragment != "" || (u.Scheme != "http" && u.Scheme != "https") {
		return nil, fmt.Errorf("invalid AI_SERVICE_URL")
	}
	schema, err := compileEventSchema(insightSchemaFile, eventSchemaFile)
	if err != nil {
		return nil, err
	}
	transport := http.DefaultTransport.(*http.Transport).Clone()
	transport.Proxy = nil
	transport.ResponseHeaderTimeout = 30 * time.Second // заголовки py-ai шлёт сразу, дальше — поток
	return &Chat{url: strings.TrimRight(baseURL, "/") + "/agent/chat", schema: schema,
		http: &http.Client{Transport: transport, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}, nil
}

// compileEventSchema — схема события агента с разрешёнными ссылками на insight.schema.json.
func compileEventSchema(insightSchemaFile, eventSchemaFile string) (*jsonschema.Schema, error) {
	const base = "https://radar.local/schemas/"
	c := jsonschema.NewCompiler()
	c.AssertFormat()
	for name, path := range map[string]string{"insight.schema.json": insightSchemaFile, "agent-event.schema.json": eventSchemaFile} {
		raw, err := os.ReadFile(path)
		if err != nil {
			return nil, err
		}
		doc, err := jsonschema.UnmarshalJSON(bytes.NewReader(raw))
		if err != nil {
			return nil, fmt.Errorf("%s: %w", path, err)
		}
		if err := c.AddResource(base+name, doc); err != nil {
			return nil, err
		}
	}
	return c.Compile(base + "agent-event.schema.json")
}

func (c *Chat) Ask(ctx context.Context, req chat.Request, emit func(chat.Event) error) error {
	body, err := json.Marshal(req)
	if err != nil {
		return err
	}
	httpReq, err := http.NewRequestWithContext(ctx, http.MethodPost, c.url, bytes.NewReader(body))
	if err != nil {
		return err
	}
	httpReq.Header.Set("Content-Type", "application/json")
	httpReq.Header.Set("Accept", "text/event-stream")
	httpReq.Header.Set("X-Request-Id", req.RequestID)
	resp, err := c.http.Do(httpReq)
	if err != nil {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		return Error{"ai_unavailable", "AI-сервис недоступен"}
	}
	defer resp.Body.Close()
	switch {
	case resp.StatusCode == http.StatusNotFound || resp.StatusCode == http.StatusNotImplemented:
		return Error{"ai_not_implemented", "чат по карточке в AI-сервисе ещё не подключён"}
	case resp.StatusCode == http.StatusServiceUnavailable:
		return Error{"ai_unavailable", "AI-сервис недоступен или исчерпан дневной бюджет LLM"}
	case resp.StatusCode != http.StatusOK:
		return Error{"ai_unavailable", "AI-сервис не смог ответить"}
	}
	if mt, _, err := mime.ParseMediaType(resp.Header.Get("Content-Type")); err != nil || mt != "text/event-stream" {
		return invalidResponse()
	}
	return c.relay(ctx, resp.Body, emit)
}

// relay читает поток SSE до события done.
func (c *Chat) relay(ctx context.Context, r io.Reader, emit func(chat.Event) error) error {
	events := 0
	err := readSSE(r, func(name string, data []byte) error {
		if events++; events > maxEvents {
			return invalidResponse()
		}
		var head struct {
			Type string `json:"type"`
		}
		if json.Unmarshal(data, &head) != nil || (name != "" && name != "message" && name != head.Type) {
			return invalidResponse()
		}
		inst, err := jsonschema.UnmarshalJSON(bytes.NewReader(data))
		if err != nil || c.schema.Validate(inst) != nil || head.Type == chat.EventRunStarted {
			return invalidResponse() // run_started шлёт go-api, не py-ai
		}
		if err := emit(chat.Event{Type: head.Type, Data: append(json.RawMessage(nil), data...)}); err != nil {
			return err
		}
		if head.Type == chat.EventDone {
			return errStreamDone
		}
		return nil
	})
	switch {
	case errors.Is(err, errStreamDone):
		return nil
	case err != nil:
		return err
	case ctx.Err() != nil:
		return ctx.Err()
	}
	return Error{"ai_unavailable", "AI-сервис оборвал ответ"}
}

var errStreamDone = errors.New("stream done")

// readSSE — разбор text/event-stream: поля event и data (несколько строк data склеиваются через \n),
// комментарии «:» и id/retry пропускаются, пустая строка завершает событие.
func readSSE(r io.Reader, dispatch func(name string, data []byte) error) error {
	sc := bufio.NewScanner(r)
	sc.Buffer(make([]byte, 64<<10), maxEventBytes)
	var name string
	var data bytes.Buffer
	hasData := false
	for sc.Scan() {
		line := strings.TrimSuffix(sc.Text(), "\r")
		if line == "" {
			if hasData {
				if err := dispatch(name, data.Bytes()); err != nil {
					return err
				}
			}
			name, hasData = "", false
			data.Reset()
			continue
		}
		if strings.HasPrefix(line, ":") {
			continue
		}
		field, value, _ := strings.Cut(line, ":")
		value = strings.TrimPrefix(value, " ")
		switch field {
		case "event":
			name = value
		case "data":
			if hasData {
				data.WriteByte('\n')
			}
			data.WriteString(value)
			hasData = true
			if data.Len() > maxEventBytes {
				return invalidResponse()
			}
		}
	}
	if err := sc.Err(); err != nil {
		if errors.Is(err, bufio.ErrTooLong) {
			return invalidResponse()
		}
		return err
	}
	return nil
}
