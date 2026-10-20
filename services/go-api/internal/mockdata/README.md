# mockdata — моки /feed и /insights

Фабрика ответов по `contracts/openapi/public-api.yaml` из фикстур `contracts/fixtures`: фронт работает по контракту, пока агент в py-ai не готов. Реализует тот же интерфейс `insights.Store`, что потом реализует хранилище в Postgres, — хендлеры при переключении не меняются.

Что фабрика делает поверх фикстур: фильтр по компании из токена, пересчёт силы влияния под роль (`roleWeights`), фильтр риск / возможность, сортировка, пагинация курсором, сценарии `X-Mock-Scenario` для состояний экрана. Включается `API_MOCKS=true`; как пользоваться — в [contracts/fixtures/README.md](../../../../contracts/fixtures/README.md).
