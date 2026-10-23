# ML-03.3: технические исправления, live evaluation заблокирован

2026-10-24, Europe/Moscow. Ветка ml-03-3-live-evaluation от
790f1b23fe53201eaee5232b04e07ca3872e8d07. Исходный untracked ml/runtime_v1/
сохранён. Backend, Front, production-БД и company_profiles results не менялись.

## Изменения

- engine.py: run(context, complete) вызывает Critic только при пустом verify(context, draft).
  Все существующие Finding(code, path, detail) являются ошибками, severity/warnings
  в текущем контракте нет. При ошибках critic=null, semantic_review=null,
  checks.semantic=skipped_deterministic_errors, verification_status=revise,
  published=false. analysis-trace/1 сохранён, nullable поля — изменение локального
  контракта, внешние потребители должны учитывать null. При невалидном Draft
  остаётся ValidationError; Critic не вызывается. При успешном Gate два вызова.
- live_smoke.py: smoke_client(*, transport=None) создаёт стандартный HTTPX Client
  с timeout=90, follow_redirects=False, проверкой TLS и env proxy. MockTransport
  можно передать явно. Удалён устаревший executable smoke с исключением неизвестной
  цены, старым сценарием quality-03 и возможностью отправить Critic после Gate.
  main() останавливается с monetary_control_unverified до ключа/ledger/сети.
  Новый платный runner намеренно не реализован до снятия денежного блокера.
- test_research.py: regression на остановку после Gate, остановку после schema
  error, mock transport, env proxy и fail-closed CLI. README описывает новый контракт.

## Неплатный preflight

В ограниченном процессе три GET завершились ConnectError. С разрешённым доступом
через стандартный proxy health/key/model вернули HTTP200; затем повторный GET
health/key/team/model также HTTP200. Всего 10 попыток metadata/health GET,
никаких POST/inference. Секреты и team ID не записаны.

Последняя проверка 2026-10-24 00:16:38 Москвы:

| Источник | Поля |
| --- | --- |
| /key/info | spend=0.4542124910934, max_budget=500, budget_duration=1d, currency=null |
| reset | 2026-10-24T00:00:00Z, то есть 03:00 Москвы |
| /team/info собственной связанной команды | spend=23706.05608942685, max_budget=null, budget_duration=null, currency=null |
| /model/info для google/gemma-4-26b-a4b-it | input_cost_per_token=null, output_cost_per_token=null, currency=null |

Успешная первая проверка дала тот же spend ключа. Team spend не является
подтверждённым дневным расходом в RUB; область общего дневного cap не установлена.
Валюта и тариф не подтверждены. Нельзя вычислить остаток RUB или гарантировать
остаток строго выше 70 RUB при параллельных расходах команды. Число 500 не
доказывает валюту. Поэтому требование задания остановить платные вызовы выполнено.
Сырые безопасные результаты: ml/.scratch/ml-quality-research/ml033/preflight.json.

## Фактические результаты и бюджет

Новых физических inference attempts: 0. Общий ledger прочитан без изменений:
одна историческая Analyst попытка, status=http_error, usage=null, cost_rub=null.
Исторически 1/100, арифметический остаток 99; по ML-03.3 потолок 100 отменён.
Старый Ledger пока сохраняет count ceiling и распределение пулов: это НЕ новая
денежная политика. Менять его следует вместе с проверенным денежным адаптером,
не выдавая boolean monetary_control_verified за финансовую защиту.
Новые расходы inference отсутствуют; стоимость прежней попытки неизвестна.

Live Analyst/Critic не запускались, отправленных промптов, raw/parsed responses,
Analysis Draft, токенов и качественных оценок для ML-03.3 нет. Промпты не менялись:
целевая модель google/gemma-4-26b-a4b-it, версия business-analysis/1.
Тестовые ответы — handwritten stubs, HTTP тест использует MockTransport;
это не реальные ответы модели. Старые replay-артефакты не перезаписывались.

Подготовленный ранее сценарий (не отправлен): новость
vedomosti_economics_4804ef9ce083 «Заботкин: сокращение дефицита бюджета поможет
снизить ключевую ставку», forecast; U_102920, CFO, кредитный флаг
raw.CL_PRODUCT_LOA_MARK=1.0. Сумма/ставка/сроки долга неизвестны; baseline event
не является live extraction или gold-разметкой. Новая выборка из пяти случаев и
сравнение качества не выполнялись из-за preflight block, выводов о качестве нет.

## Проверки

Первый regression test_gate_stops_before_critic упал на втором complete():
AssertionError: Critic must not run after blocking findings. После исправления:

```powershell
ml/.scratch/venv/Scripts/python.exe -m pytest --import-mode=importlib ml/business_analysis_v1 ml/news_events_v1 ml/company_event_matching_v1 -q
# 94 passed in 37.13s
git diff --check
# success; только предупреждения нормализации CRLF/LF
ml/.scratch/venv/Scripts/python.exe -m ml.business_analysis_v1.live_smoke
# exit 1: monetary_control_unverified: currency, tariff and shared RUB balance required
```

Первый прогон только business_analysis_v1: 26 passed (до добавления ещё двух
проверок). Неудачная попытка запустить scratch script как dotted module получила
ModuleNotFoundError до сети; исправлено запуском runpy.run_path. Проверен поиск
callers run/verify и потребителей critic/semantic_review внутри ml; production
контракты не менялись. Новых серверов, push, PR или merge нет.

## Что требуется решить совместно с ChatGPT

1. Где получить официальное подтверждение валюты и тарифа именно этого Gateway?
2. Как обеспечить общий дневной RUB cap и резервирование расхода с другими
   участниками: серверный cap либо общий координатор? Проверка GET сама по себе
   не устраняет гонку. Рекомендуется серверное ограничение и свежая статистика.
3. После снятия блокера заменить count ceiling денежной защитой в Ledger,
   сохранив историческую попытку, или ввести транзакционные monetary reservations?
4. Достаточен ли title-only forecast для первого smoke, если допустимым исходом
   будет отказ из-за недостатка данных? Рекомендуется сохранить этот контроль,
   затем добавить позитивные пары из реальных признаков.
5. Согласовать nullable critic/semantic_review с будущими локальными потребителями;
   нужен ли отдельный trace schema version при появлении внешнего потребителя?

Не проверены реальные Analyst/Critic и устойчивость денежного контроля; платные
эксперименты остаются заблокированы. Нельзя заявлять качество модели по stubs.


## ????????? ???????????? ? ??????? ??????

???????????? ???????? ??????? ????? 70 ? ??? ????????, ??????? ?????????? Gateway.
??? ???????? ?????????? ????????????? RUB. ?? ?????????? key info ???????
500 - 0.4542124910934 = 499.5457875089066 ?????? Gateway. ??? ??????? ?????,
?? ?????????? ????? ????????? ??????? ???????. ???????????? ???????????? ????
? ????????????? RUB ?????? ?? ???????? ?????????? ???????? ????????.
???????? ??? ???????: ??????????? ??????? ????????? Gemma-??????? ??? ????????
input/max_tokens ? ?? ???????? ??????? ?????? ?????????? cap. CLI ?????? ????????
monetary_control_unverified: tariff and shared gateway-unit budget required.
????????? ?????? ? ?????? ????; ?????? ???? ????? ??????????? ????? ? ????????
Gateway ? scope ???????. ????? LLM/metadata ??????? ????? ????????? ?? ????????.
