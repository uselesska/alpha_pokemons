package mockdata

import "context"

// Сценарии для вёрстки состояний экрана: заголовок X-Mock-Scenario или параметр ?mock_scenario=.
const (
	ScenarioEmpty = "empty" // пустая лента, карточки не находятся
	ScenarioError = "error" // 500 с problem+json
	ScenarioSlow  = "slow"  // ответ с задержкой — для скелетонов загрузки
)

// Scenarios — все известные сценарии.
var Scenarios = []string{ScenarioEmpty, ScenarioError, ScenarioSlow}

type scenarioKey struct{}

// WithScenario кладёт сценарий в контекст запроса.
func WithScenario(ctx context.Context, s string) context.Context {
	return context.WithValue(ctx, scenarioKey{}, s)
}

func scenario(ctx context.Context) string {
	s, _ := ctx.Value(scenarioKey{}).(string)
	return s
}
