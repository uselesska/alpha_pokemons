package aiclient

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"strings"
	"time"

	"github.com/santhosh-tekuri/jsonschema/v6"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/analyses"
)

type Error struct{ Code, Message string }

func (e Error) Error() string                   { return e.Code }
func (e Error) PublicFailure() (string, string) { return e.Code, e.Message }

type Client struct {
	url    string
	http   *http.Client
	schema *jsonschema.Schema
}

func New(baseURL, insightSchemaFile string) (*Client, error) {
	u, err := url.Parse(baseURL)
	if err != nil || u.Host == "" || u.User != nil || u.RawQuery != "" || u.Fragment != "" || (u.Scheme != "http" && u.Scheme != "https") {
		return nil, fmt.Errorf("invalid AI_SERVICE_URL")
	}
	raw, err := os.ReadFile(insightSchemaFile)
	if err != nil {
		return nil, err
	}
	doc, err := jsonschema.UnmarshalJSON(bytes.NewReader(raw))
	if err != nil {
		return nil, err
	}
	compiler := jsonschema.NewCompiler()
	compiler.AssertFormat()
	if err := compiler.AddResource("https://radar.local/insight.json", doc); err != nil {
		return nil, err
	}
	schema, err := compiler.Compile("https://radar.local/insight.json")
	if err != nil {
		return nil, err
	}
	transport := http.DefaultTransport.(*http.Transport).Clone()
	transport.Proxy = nil
	return &Client{url: strings.TrimRight(baseURL, "/") + "/agent/insight", schema: schema,
		http: &http.Client{Transport: transport, Timeout: 16 * time.Minute, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}, nil
}

func (c *Client) Analyze(ctx context.Context, in analyses.AIRequest) (analyses.Result, error) {
	body, err := json.Marshal(in)
	if err != nil {
		return analyses.Result{}, err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, c.url, bytes.NewReader(body))
	if err != nil {
		return analyses.Result{}, err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "application/json")
	req.Header.Set("X-Request-Id", in.RequestID)
	resp, err := c.http.Do(req)
	if err != nil {
		return analyses.Result{}, Error{"ai_unavailable", "AI-сервис недоступен"}
	}
	defer resp.Body.Close()
	if resp.StatusCode == 404 || resp.StatusCode == 501 {
		return analyses.Result{}, Error{"ai_not_implemented", "Python-обработчик анализа ещё не подключён"}
	}
	if resp.StatusCode == http.StatusServiceUnavailable || resp.StatusCode == http.StatusUnprocessableEntity || resp.StatusCode == http.StatusConflict {
		var failure struct {
			Detail string `json:"detail"`
		}
		if json.NewDecoder(io.LimitReader(resp.Body, 4096)).Decode(&failure) == nil {
			known := map[string]Error{
				"new_news_requires_budgeted_live_processing": {"analysis_budget_required", "Лимит новых запросов исчерпан. Сохранённые результаты доступны повторно."},
				"source_url_required":                        {"analysis_source_required", "Укажите ссылку на оригинальную публикацию вместе с текстом."},
				"frozen_company_profile_required":            {"analysis_profile_unavailable", "Для этой компании ещё не подготовлен профиль анализа."},
				"recommendation_processing_failed":           {"analysis_processing_failed", "Обработка завершилась технической ошибкой. Это не вывод о применимости новости."},
				"recommendation_still_processing":            {"analysis_processing_delayed", "Обработка продолжается. Результат появится в истории обработки; повторно отправлять новость не нужно."},
			}
			if public, ok := known[failure.Detail]; ok {
				return analyses.Result{}, public
			}
		}
	}
	if resp.StatusCode != 200 {
		return analyses.Result{}, Error{"ai_unavailable", "AI-сервис не смог выполнить анализ"}
	}
	raw, err := io.ReadAll(io.LimitReader(resp.Body, (1<<20)+1))
	if err != nil || len(raw) > 1<<20 {
		return analyses.Result{}, invalidResponse()
	}
	var result analyses.Result
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&result); err != nil {
		return analyses.Result{}, invalidResponse()
	}
	if err := dec.Decode(new(any)); err != io.EOF {
		return analyses.Result{}, invalidResponse()
	}
	if strings.TrimSpace(result.Explanation) == "" || len(result.Explanation) > 4000 {
		return analyses.Result{}, invalidResponse()
	}
	switch result.Outcome {
	case "not_relevant", "insufficient_data":
		if string(bytes.TrimSpace(result.Insight)) != "null" {
			return analyses.Result{}, invalidResponse()
		}
		result.Insight = nil
	case "relevant":
		if c.validateCard(result.Insight) != nil {
			return analyses.Result{}, invalidResponse()
		}
		var card struct {
			CompanyID string `json:"company_id"`
			Role      string `json:"role"`
		}
		if json.Unmarshal(result.Insight, &card) != nil || card.CompanyID != in.CompanyID || card.Role != in.Role {
			return analyses.Result{}, invalidResponse()
		}
	default:
		return analyses.Result{}, invalidResponse()
	}
	return result, nil
}

// validateCard — карточка по contracts/schemas/insight.schema.json и со ссылками, которые разрешаются внутри неё.
func (c *Client) validateCard(raw json.RawMessage) error {
	instance, err := jsonschema.UnmarshalJSON(bytes.NewReader(raw))
	if err != nil {
		return err
	}
	if err := c.schema.Validate(instance); err != nil {
		return err
	}
	return checkReferences(raw)
}

func invalidResponse() error {
	return Error{"ai_invalid_response", "AI-сервис вернул ответ, не соответствующий контракту"}
}
