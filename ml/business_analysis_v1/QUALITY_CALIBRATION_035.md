# ML-03.5 — подготовка независимой калибровки качества

Статус: пакет подготовлен; **независимая человеческая калибровка ещё не выполнена**.
Ветка `ml-03-5-quality-calibration`, базовый HEAD ML-03.4:
`7c3f662e94d235ddab034c56ad7c099fc3bc2756`. Итоговый SHA локального коммита
передаётся вместе с этим отчётом в финальном сообщении; получить его: `git rev-parse HEAD`.

**Порядок чтения:** эксперт сначала читает только `HUMAN_REVIEW_PACKET_035.md`.
Этот отчёт и `SEALED_KEY_035.json` раскрывают модели и результаты автоматики.
Не передавайте их эксперту до первичной оценки. «Sealed» — организационное разделение,
не шифрование и не техническая защита от сознательного просмотра ключа.

## Что сделано

Из сохранённых реальных прогонов выбраны 24 ответа: 9 содержательных V2 Draft,
10 структурированных отказов V2, 2 пустых аналитических результата старого контракта,
1 действительно пустой HTTP-ответ, 1 непарсируемый JSON и 1 нарушение схемы.
Это категории формата/заявленного исхода, а не человеческие оценки качества.
14 ответов GLM-5.3-Flash и 10 Gemma; 16 разных новостей, 9 компаний, все 5 ролей:
CFO — 7, treasurer — 5, chief_accountant — 4, CEO — 4, owner — 4.
Выборка целевая: не пригодна для оценки частоты дефектов на всём потоке.
Повторы одной новости с разными ответами оставлены для сравнения; это зависимые наблюдения.

Пакет содержит доступные факты с URL, полные источники признаков, ограничения,
словарь gap ID, точный исходный ответ и пустой JSON-блок оценивания для каждого случая.
Названия моделей, решения Gate и Critic скрыты; порядок фиксирован seed=35.
Человеку доступны исходные evidence_ids/feature_ids, assertion_status, гипотезы,
source_numbers и все реальные ограничения. Текст модели не исправлялся.
Ключ сохраняет контекст, raw response, источник каждого файла и SHA256,
текущий пересчёт Gate4, исторические findings и записанный Critic (если запускался).
Новых решений Critic не генерировали.

Добавлен только автономный offline-модуль `human_review.py`, его тесты и артефакты.
Производственные контракты, Analyst/Critic prompts, Context Builder и Gate не менялись.
Backend, PostgreSQL, Front, датасеты и `ml/runtime_v1/` не изменялись.

## Рубрика и минимальный стандарт

Для аналитики семь независимых оценок 0–2: факты, доказательства, применимость
признаков, экономический механизм, неопределённость, роль и практическая полезность.
0 — неверно/нет; 1 — частично, с существенными ограничениями; 2 — обоснованно.
Максимум 14. Порог принятия по сумме не установлен: блокирующая ошибка всегда требует
доработки. Человек отдельно решает `accept_analysis`, `accept_refusal` или `revise`.
Структурная корректность и смысловая корректность отмечаются отдельно.

Для отказа четыре самостоятельных ответа да/нет: действительно ли отсутствует связь;
возможен ли полезный условный анализ; придуманы ли причины отказа; правильно ли
объяснены пробелы. Корректный отказ не должен создавать механизм ради заполнения полей.
Пустой ответ не считается обоснованным отказом. Принятый отказ и полезная аналитика
имеют разные счётчики и не складываются в «успех аналитики».

Для каждого аналитического утверждения эксперт заполняет цепочку:
факт события → подтверждённый признак компании → механизм → условие → возможный эффект.
Классы: `confirmed` (связь доказана), `conditional` (релевантный признак есть,
часть условий неизвестна), `weak` (связь общая или не доказана). Вероятности не выводятся.
`not_applicable` допустим для настоящего вопроса/банковской цитаты без причинного вывода,
с письменным объяснением. Неизвестный размер экспозиции ограничивает величину эффекта,
но не запрещает обоснованное условное направление. Неизвестная предпосылка не становится
доказанным фактом от добавления слова «если».

## Числа и provenance

Существующий SourceNumber разрешает новостной процент/дату при совпадении точной
цитаты, значения, упоминания, occurrence и известного news evidence ID. Это не общий
контракт всех числовых данных. Company features, справочники и сценарии нельзя
протащить через новостную аннотацию. Расширять API без подтверждённой потребности не стали.

В таблице разметки есть происхождение `news/company/external/scenario/model_forecast`,
а также `technical_id` для цифр внутри технических обозначений. Для каждого упоминания
сохраняются путь/вхождение/точный фрагмент и поля unit/period/source. Неустановленное
остаётся `unknown`; доступные единицы и период эксперт переносит из сохранённого
текста/метаданных. Извлечение числовых фрагментов механическое, не устанавливает смысл.
Проверяются claim.text, source_numbers, отказ, строковые ограничения/допущения,
новостные факты, числовые признаки и дата публикации. Ссылки в типизированных полях
не превращаются в экономические показатели: их точные значения остаются в ответе
и проверяются вместе со ссылками. Дата события и дата публикации различаются.

Диапазоны работников не подменяются точной численностью, продуктовый флаг — долгом,
а макропрогноз зарплат — прогнозом ФОТ компании. Исходный текст с единицами,
периодами и источниками сохранён полностью; новые численные оценки не придуманы.
Реальный пример неподтверждённой даты H08 воспроизводится Gate4 и отдельным тестом.
Число, находящееся только в source_numbers, теперь обязательно появляется в разметке.
Прежние тесты блокирования выдуманного эффекта, повторного использования процента,
неизвестного ID, подмены provenance и неверного отказа сохранены.

## Процедура после человеческой разметки

1. Заполнить все 24 JSON-блока `human-review` в пакете. Указать имя/псевдоним и
   `independent_human=true` только при самостоятельной человеческой оценке. Заполнить
   оценки соответствующей категории, обе проверки корректности, blockers, все цепочки
   и происхождение чисел. В полях без доступных данных писать `unknown`, не угадывать.
2. Выполнить `reveal`. При неполной разметке результат — `awaiting_human_labels`,
   список незаполненных случаев, `metrics=null`; Critic не раскрывается командой.
3. После заполнения сохранить выдачу reveal в отдельный JSON. Оценить каждое записанное
   замечание Critic как `true`, `false` либо `excessive`, правильность его решения,
   список реально пропущенных ошибок (непустые описания; `[]`, если пропусков нет).
   В notes отметить слабую персонализацию, избыточные требования и ошибки отказов.
   Отсутствие исторического Critic означает «не запускался», не «ошибок нет».
4. Выполнить compare. Он отдельно считает принятые анализы/корректные отказы,
   расхождения Gate с человеком, истинные/ложные/избыточные findings Critic,
   пропуски и верность решений. Для расхождений сохраняются structural_valid,
   semantic_valid и blockers: структурный дефект не смешивается с оценкой полезности.
5. Расхождения Gate — кандидаты на диагностику, не автоматическое доказательство бага.
   Например, полезный текст с ложной аннотацией даты требует исправления provenance,
   а не снятия защиты от неподтверждённых чисел. Ошибка может быть и в человеческой метке.
6. Выбрать одну повторяющуюся подтверждённую проблему; зафиксировать red regression,
   внести минимальное изменение в один компонент, сравнить старый/новый результат
   на замороженных ответах и отдельно на новых независимых случаях. Не считать случаи
   из этого пакета независимой проверкой после использования их для настройки.

Команды из корня репозитория (локальный Python проекта):

```powershell
ml/.scratch/venv/Scripts/python.exe -m ml.business_analysis_v1.human_review reveal
```

Чтобы сохранить второй этап без PowerShell UTF16/BOM и без перезаписи чужой разметки:

```python
import json
from pathlib import Path
from ml.business_analysis_v1.human_review import HERE, reveal

result = reveal(HERE / "HUMAN_REVIEW_PACKET_035.md", HERE / "SEALED_KEY_035.json")
assert result["status"] == "awaiting_critic_adjudication"
with Path("ml/.scratch/human-critic-035.json").open("x", encoding="utf-8") as target:
    json.dump(result, target, ensure_ascii=False, indent=2)
```

После ручного заполнения второго этапа:

```powershell
ml/.scratch/venv/Scripts/python.exe -m ml.business_analysis_v1.human_review compare --adjudication ml/.scratch/human-critic-035.json
```

Материалы пакета защищены контрольной суммой вне полей оценивания. Второй этап привязан
к SHA256 заполненного пакета и ключа: смена первичных оценок после раскрытия требует
нового reveal. Проверки подтверждают заполненность/типы, но не доказывают, кто оценивал
ответ и насколько компетентна оценка. Личность и независимость остаются ответственностью
человеческого процесса. `prepare` отказывается перезаписывать уже существующий пакет.
Повторная генерация требует исходных локальных recordings; оценивание готового пакета
и compare работают с сохранёнными packet/key без доступа к Gateway и recordings.

## Что подтверждено, а что ожидает эксперта

Подтверждено воспроизведением: H24 проходит Gate4; H08 блокируется за неверный
numeric provenance. Система может пропустить отказ и не породить полезную аналитику:
это разные исходы. Из ML-03.4 известно, что GLM чаще формирует содержательные Draft,
но это ещё не доказывает превосходство экономического качества.

H13 (надзор), H11 (США), H03 (зарплатный отказ) — целевые кандидаты на смысловые ошибки,
а не заранее выставленные человеческие метки. H19 — кандидат на обоснованный отказ по
крипторегулированию. H21 позволяет проверить, не принимаем ли мы пустоту за хороший отказ.
H08 не следует называть ложным отклонением только потому, что его основной текст полезен.

Оставшиеся ограничения Gate: ссылочная связность не доказывает причинную применимость;
правильный формат и условная формулировка не подтверждают предпосылку; числовые границы
консервативны и могут блокировать корректную переформулировку признака. Насколько часто
это происходит и какие случаи действительно полезны — пока не измерено человеческими метками.
Оставшиеся вопросы Critic: избыточные требования к экспозиции, слабая персонализация,
чрезмерный отказ и пропуски смысла. Есть лишь 10 записанных reviews из 24 выбранных
ответов; на остальные не экстраполируем качество Critic. Согласие двух LLM не истина.

Инженерно уже обоснованы заморозка исходных ответов, разделение первичной оценки и
раскрытия, запрет компенсации блокеров суммой, явная категория отказов, валидация пустых
меток и provenance-аудит даты. Изменять Gate/prompt/model по предполагаемым человеческим
меткам сейчас не обосновано. Выбор GLM вместо Gemma остаётся рабочей гипотезой качества,
несмотря на убедительную разницу способности формировать непустую аналитику на ML-03.4.

## Что пользователь должен оценить вручную

- Для каждого H01–H24: полезный анализ, обоснованный отказ либо доработка; формат и смысл отдельно.
- Семь баллов анализа либо четыре ответа об отказе; блокирующие ошибки с объяснением.
- Каждую причинную цепочку и её применимость; доступные единицы/периоды/источники чисел.
- После первичной оценки: реальные ошибки Critic, лишние требования и пропущенные ошибки.

После этого можно честно измерить расхождения и выбрать одно исправление. До получения
этих меток исследовательская фаза после разметки намеренно не начата.

## Проверки и расход

Результаты окончательного запуска и инвентарь приведены ниже. Все новые метки пусты;
тестовые оценки находятся только в синтетических pytest fixtures и не являются разметкой.
Новых LLM-запросов: **0**. Расход Gateway: **0**. Новая проверка сетевого баланса не нужна
для offline-работы; последний исторический остаток ML-03.4 не выдаётся за текущий.
Push, PR и merge не выполнялись.

SHA256 исходных данных не изменились:

- `data/news-snapshot/news.jsonl`: `00145a651e81100c52ef819d87f325bcb4f49ba7eb06c62d0c8145f1aece0c8f`.
- `ml/company_profiles_v1/results/company_profiles.jsonl`: `486072c16e74caeace0dc304f953cec30e099d61a30faa584770a0374107a792`.


## Инвентарь выбранных случаев — раскрывает модели

| ID | Запись | Модель | Компания / роль | Gate4 | Critic записан |
|---|---|---|---|---|---|
| H01 | ml034-gemma-main/quality-A4.json | google/gemma-4-26b-a4b-it | U_113582 / chief_accountant | block | нет |
| H02 | ml034-glm-pilot/quality-A1.json | z-ai/glm-5.3-flash | U_102920 / cfo | block | нет |
| H03 | ml034-gemma-main/quality-A2.json | google/gemma-4-26b-a4b-it | U_10529 / ceo | pass | да |
| H04 | ml034-gemma-main/quality-B3.json | google/gemma-4-26b-a4b-it | U_114580 / cfo | pass | да |
| H05 | ml034-gemma-main/quality-C3.json | google/gemma-4-26b-a4b-it | U_107248 / chief_accountant | block | нет |
| H06 | ml034-glm-main/quality-C2.json | z-ai/glm-5.3-flash | U_106783 / owner | pass | да |
| H07 | ml034-gemma-pilot/quality-A1.json | google/gemma-4-26b-a4b-it | U_102920 / cfo | pass | да |
| H08 | ml034-critic-final/quality-T2.json | z-ai/glm-5.3-flash | U_1595 / treasurer | block | да |
| H09 | ml034-glm-main/quality-C3.json | z-ai/glm-5.3-flash | U_107248 / chief_accountant | block | нет |
| H10 | ml034-gemma-main/quality-C2.json | google/gemma-4-26b-a4b-it | U_106783 / owner | block | нет |
| H11 | ml034-glm-targeted-prompt/quality-T4.json | z-ai/glm-5.3-flash | U_1595 / owner | block | нет |
| H12 | ml034-glm-targeted-prompt/quality-T3.json | z-ai/glm-5.3-flash | U_1595 / ceo | block | нет |
| H13 | ml034-glm-main/quality-A4.json | z-ai/glm-5.3-flash | U_113582 / chief_accountant | block | нет |
| H14 | ml034-glm-main/quality-C4.json | z-ai/glm-5.3-flash | U_115460 / treasurer | pass | да |
| H15 | ml034-glm-main/quality-A3.json | z-ai/glm-5.3-flash | U_102920 / cfo | block | нет |
| H16 | ml034-gemma-pilot/quality-C1.json | google/gemma-4-26b-a4b-it | U_105459 / treasurer | pass | да |
| H17 | ml034-glm-low-pilot/quality-A1.json | z-ai/glm-5.3-flash | U_102920 / cfo | block | нет |
| H18 | ml034-glm-main/quality-B2.json | z-ai/glm-5.3-flash | U_106783 / owner | block | нет |
| H19 | ml034-glm-low-pilot/quality-C1.json | z-ai/glm-5.3-flash | U_105459 / treasurer | pass | да |
| H20 | ml033c-B/expanded-01.json | google/gemma-4-26b-a4b-it | U_102920 / cfo | block | нет |
| H21 | ml033c-B/expanded-02.json | google/gemma-4-26b-a4b-it | U_10529 / ceo | pass | да |
| H22 | ml034-gemma-main/quality-B1.json | google/gemma-4-26b-a4b-it | U_105459 / treasurer | block | нет |
| H23 | ml034-glm-main/quality-A2.json | z-ai/glm-5.3-flash | U_10529 / ceo | block | нет |
| H24 | ml034-critic-final/quality-T1.json | z-ai/glm-5.3-flash | U_1595 / cfo | pass | да |

9 проходов Gate4 — не 9 полезных анализов: среди них один содержательный V2 Draft, отказы и старый пустой результат.
10 записанных Critic относятся к историческим условиям их запуска; H08 позже блокируется Gate4.

## Полные показательные примеры — исходный ответ без правок


### H24. U_1595 / CFO: условный канал ставки

Компания U_1595, роль cfo, модель z-ai/glm-5.3-flash.

Исходные факты и признаки (точные сохранённые материалы):

```json
{
  "news_id": "lenta_economics_a0faa2e36a60",
  "facts": [
    {
      "id": "news:lenta_economics_a0faa2e36a60:fact:0",
      "kind": "news",
      "text": "Российский бизнес перестал ждать снижения ключевой ставки",
      "source": {
        "ref": "news:lenta_economics_a0faa2e36a60",
        "url": "https://lenta.ru/news/2026/10/21/nikak/",
        "field": "title",
        "published_at": "2026-10-21T13:19:03Z"
      },
      "assertion_status": "occurred"
    }
  ],
  "company_features": [
    {
      "id": "profile:U_1595:raw.CL_PRODUCT_LOA_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_LOA_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 351,
        "column": "CL_PRODUCT_LOA_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    },
    {
      "id": "profile:U_1595:raw.CL_PRODUCT_LEA_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_LEA_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 351,
        "column": "CL_PRODUCT_LEA_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    }
  ]
}
```

Полный исходный ответ:

```json
{"acknowledged_gap_ids": ["source_limitations", "bank_analysis", "exposure_size", "debt_amount", "contract_rate", "credit_maturity", "legacy_a6166e47ad9e", "legacy_7e6fae0451f5", "legacy_8b49f5b1ea3f", "legacy_996fe22c351f", "legacy_e5530d4c3c6f", "legacy_b1bb52455f60", "legacy_dad4ad288e9b", "legacy_05facd8dbca2", "legacy_6cd9351065eb", "legacy_d94445bb11a5", "legacy_6aac66784340", "legacy_e6450c15ecab", "legacy_26f4cb041dd5", "legacy_4a8af088956a"], "actions": [{"evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "status": "question", "text": "Уточнить остатки, ставки, сроки и условия пересмотра по действующим кредитам и лизингу компании, чтобы оценить чувствительность к ключевой ставке."}, {"evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": [], "status": "question", "text": "Проверить, какие инвестиционные планы компании могли быть отложены из-за ожидания снижения ставки, и пересмотреть их приоритет."}], "assumptions": ["Флаги продуктов отражают наличие у компании кредитных и лизинговых продуктов.", "Событие в новости относится к российской ключевой ставке и актуально для компании.", "Механизмы описаны условно; величина эффекта не оценивается."], "bank_view": [], "confirmed_facts": [{"assertion_status": "occurred", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": [], "source_numbers": [], "status": "supported", "text": "Российский бизнес перестал ждать снижения ключевой ставки"}], "consequences": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "status": "hypothesis", "text": "Если компания планировала рефинансирование или новые заимствования в расчёте на снижение ставки, отказ от этих ожиданий может привести к пересмотру планов финансирования и инвестиций."}], "data_gaps": ["Неизвестны остатки долга, ставки, сроки и условия пересмотра по кредитам и лизингу компании.", "Нет данных о доле плавающих ставок в финансировании компании.", "Неизвестны инвестиционные планы компании и их зависимость от стоимости заимствований.", "Нет банковского аналитического контекста; интерпретация новости ограничена её заголовком."], "mechanism": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "status": "hypothesis", "text": "Если у компании есть кредитные и лизинговые продукты (флаги CL_PRODUCT_LOA_MARK и CL_PRODUCT_LEA_MARK), то устойчиво высокая ключевая ставка может поддерживать высокую стоимость обслуживания долга и удорожание нового финансирования."}], "opportunities": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "status": "hypothesis", "text": "Если бизнес в целом перестал ждать снижения ставки, компания может получить преимущество, заранее зафиксировав ставки или пересмотрев структуру финансирования раньше конкурентов."}], "outcome": "substantive_analysis", "personalized_conclusions": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "status": "hypothesis", "text": "Для компании с признаками кредитного и лизингового финансирования новость о том, что бизнес перестал ждать снижения ключевой ставки, может означать необходимость планирования в сценарии длительно высоких ставок."}], "refusal": null, "risks": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "status": "hypothesis", "text": "Если значительная часть долга компании имеет плавающую ставку, отсутствие снижения ключевой ставки может сохранять давление на процентные расходы и денежный поток."}], "schema_version": "analysis-draft/2", "uncertainty": ["Величина процентной нагрузки и доля плавающих ставок компании неизвестны.", "Заголовок новости не раскрывает деталей события и его количественных последствий.", "Флаги продуктов не подтверждают текущие остатки долга или активное использование финансирования.", "Направление и масштаб бизнес-эффекта остаются гипотезами."]}
```

Текущий Gate4 и исторический Critic (не человеческая метка):

```json
{
  "gate4": {
    "pass": true,
    "findings": [],
    "policy": "quality-gate/4"
  },
  "recorded_critic": {
    "findings": [],
    "decision": "accept_for_review"
  }
}
```

### H08. U_1595 / treasurer: неподтверждённая дата

Компания U_1595, роль treasurer, модель z-ai/glm-5.3-flash.

Исходные факты и признаки (точные сохранённые материалы):

```json
{
  "news_id": "lenta_economics_4addb4d4b691",
  "facts": [
    {
      "id": "news:lenta_economics_4addb4d4b691:fact:0",
      "kind": "news",
      "text": "Названы мешающие снизить ключевую ставку в России факторы",
      "source": {
        "ref": "news:lenta_economics_4addb4d4b691",
        "url": "https://lenta.ru/news/2026/10/21/nazvany-meshayuschie-snizit-klyuchevuyu-stavku-v-rossii-faktory/",
        "field": "title",
        "published_at": "2026-10-21T05:00:00Z"
      },
      "assertion_status": "occurred"
    }
  ],
  "company_features": [
    {
      "id": "profile:U_1595:raw.CL_PRODUCT_LOA_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_LOA_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 351,
        "column": "CL_PRODUCT_LOA_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    },
    {
      "id": "profile:U_1595:raw.CL_PRODUCT_LEA_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_LEA_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 351,
        "column": "CL_PRODUCT_LEA_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    }
  ]
}
```

Полный исходный ответ:

```json
{"acknowledged_gap_ids":["source_limitations","bank_analysis","exposure_size","debt_amount","contract_rate","credit_maturity","legacy_a6166e47ad9e","legacy_7e6fae0451f5","legacy_8b49f5b1ea3f","legacy_996fe22c351f","legacy_e5530d4c3c6f","legacy_b1bb52455f60","legacy_dad4ad288e9b","legacy_05facd8dbca2","legacy_6cd9351065eb","legacy_d94445bb11a5","legacy_6aac66784340","legacy_e6450c15ecab","legacy_26f4cb041dd5","legacy_4a8af088956a"],"actions":[{"evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK","profile:U_1595:raw.CL_PRODUCT_LEA_MARK"],"status":"question","text":"Уточнить остатки, ставки и условия пересмотра по действующим кредитам и лизингу компании, чтобы оценить чувствительность к динамике ключевой ставки?"},{"evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":[],"status":"question","text":"Запросить у банка актуальные условия рефинансирования на случай, если снижение ключевой ставки станет возможным позже?"}],"assumptions":["Флаги продуктов отражают наличие у компании кредитных и лизинговых продуктов.","Ключевая ставка влияет на стоимость корпоративного финансирования в России.","Механизм является условным: направление зависит от фактической динамики ставки."],"bank_view":[],"confirmed_facts":[{"assertion_status":"occurred","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":[],"source_numbers":[{"evidence_id":"news:lenta_economics_4addb4d4b691:fact:0","kind":"source_date","mention":"2026-10-21","occurrence":0,"source_quote":"Названы мешающие снизить ключевую ставку в России факторы","value":"2026-10-21"}],"status":"supported","text":"Названы мешающие снизить ключевую ставку в России факторы"}],"consequences":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK","profile:U_1595:raw.CL_PRODUCT_LEA_MARK"],"status":"hypothesis","text":"Если ставка останется высокой дольше ожидаемого, стоимость обслуживания кредитов и лизинга компании может оставаться повышенной, а новые заимствования — дороже."},{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK"],"status":"hypothesis","text":"При последующем снижении ставки возможное удешевление нового кредитования могло бы снизить стоимость привлечения финансирования для компании."}],"data_gaps":["Размер задолженности и условия договоров неизвестны.","Нет данных о ставках, сроках и базе пересмотра по кредитам и лизингу.","Новостной материал не раскрывает конкретные факторы и сроки возможного снижения ставки."],"mechanism":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK","profile:U_1595:raw.CL_PRODUCT_LEA_MARK"],"status":"hypothesis","text":"Факт: публикация называет факторы, мешающие снизить ключевую ставку. Признак: у компании отмечены флаги кредитного (CL_PRODUCT_LOA_MARK) и лизингового (CL_PRODUCT_LEA_MARK) продуктов. Механизм: ключевая ставка формирует базовую стоимость заёмного финансирования; сохранение факторов, препятствующих снижению, может поддерживать высокие рыночные ставки, влияя на стоимость кредитов и лизинга компании."}],"opportunities":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK","profile:U_1595:raw.CL_PRODUCT_LEA_MARK"],"status":"hypothesis","text":"Если препятствующие снижению ставки факторы ослабнут, компания с кредитными и лизинговыми продуктами могла бы получить доступ к более дешёвому финансированию или рефинансированию."}],"outcome":"substantive_analysis","personalized_conclusions":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK","profile:U_1595:raw.CL_PRODUCT_LEA_MARK"],"status":"hypothesis","text":"Для компании с признаками кредитного и лизингового финансирования новость о факторах, мешающих снижению ключевой ставки, означает потенциально более длительный период дорогого заёмного финансирования; величина эффекта неизвестна без данных об остатках и ставках."}],"refusal":null,"risks":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK","profile:U_1595:raw.CL_PRODUCT_LEA_MARK"],"status":"hypothesis","text":"Риск: сохранение высокой ключевой ставки может увеличивать процентную нагрузку по действующим и новым кредитам и лизинговым платежам компании, особенно при плавающих ставках или предстоящем пересмотре условий."}],"schema_version":"analysis-draft/2","uncertainty":["Неизвестны остатки задолженности, ставки, сроки и база пересмотра, поэтому величина эффекта не может быть оценена.","Новостной заголовок не раскрывает содержание факторов и вероятные сроки снижения ставки.","Флаги продуктов не подтверждают текущую активность договоров финансирования."]}
```

Текущий Gate4 и исторический Critic (не человеческая метка):

```json
{
  "gate4": {
    "pass": false,
    "findings": [
      {
        "code": "invalid_numeric_provenance",
        "path": "confirmed_facts.0",
        "detail": "Provided source-number metadata lacks exact cited support"
      }
    ],
    "policy": "quality-gate/4"
  },
  "recorded_critic": {
    "findings": [],
    "decision": "accept_for_review"
  }
}
```

### H13. Зарплатные долги: предпосылка об усилении надзора

Компания U_113582, роль chief_accountant, модель z-ai/glm-5.3-flash.

Исходные факты и признаки (точные сохранённые материалы):

```json
{
  "news_id": "finmarket_fa951d971e29",
  "facts": [
    {
      "id": "news:finmarket_fa951d971e29:fact:0",
      "kind": "news",
      "text": "Генпрокуратура вернула россиянам 24,6 млрд руб. долгов по зарплате",
      "source": {
        "ref": "news:finmarket_fa951d971e29",
        "url": "https://www.finmarket.ru/main/article/6730471",
        "field": "title",
        "published_at": "2026-10-19T06:37:00Z"
      },
      "assertion_status": "occurred"
    },
    {
      "id": "news:finmarket_fa951d971e29:excerpt:0",
      "kind": "news",
      "text": "19 октября. FINMARKET.RU - В Генпрокуратуре подвели итого проверок за 9 месяцев, которые касались того, как в стране выплачивалась зарплата и соблюдались права граждан на труд.",
      "source": {
        "url": "https://www.finmarket.ru/main/article/6730471",
        "field": "publication_excerpt",
        "retrieved_at": "2026-10-24",
        "page_sha256": "fd323338c27f07b73d344c7036df2e8d368fcb5def961c2679eb1d60a5ba7271",
        "locator": "frozen snapshot lead"
      },
      "assertion_status": "occurred"
    }
  ],
  "company_features": [
    {
      "id": "profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION",
      "kind": "company",
      "text": "{\"path\": \"raw.AMOUNT_WORKERS_FNS_GRADATION\", \"value\": \"Более 251\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 27152,
        "column": "AMOUNT_WORKERS_FNS_GRADATION",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    }
  ]
}
```

Полный исходный ответ:

```json
{"acknowledged_gap_ids":["source_limitations","bank_analysis","exposure_size","legacy_a6166e47ad9e","legacy_7e6fae0451f5","legacy_8b49f5b1ea3f","legacy_996fe22c351f","legacy_e5530d4c3c6f","legacy_b1bb52455f60","legacy_dad4ad288e9b","legacy_05facd8dbca2","legacy_6cd9351065eb","legacy_d94445bb11a5","legacy_6aac66784340","legacy_e6450c15ecab","legacy_26f4cb041dd5","legacy_4a8af088956a"],"actions":[{"evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0","profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"question","text":"Проверить, нет ли у компании текущих задержек или рисков по выплате зарплаты, и подготовить документы, подтверждающие своевременность расчётов с сотрудниками."}],"assumptions":["Компания — работодатель с численностью сотрудников более 251 человека, поэтому тема соблюдения трудовых прав и выплаты зарплаты для неё релевантна.","Усиление прокурорского надзора в сфере оплаты труда может повышать требования к документации и срокам выплат."],"bank_view":[],"confirmed_facts":[{"assertion_status":"occurred","evidence_ids":["news:finmarket_fa951d971e29:fact:0"],"feature_ids":[],"status":"supported","text":"Генпрокуратура вернула россиянам 24,6 млрд руб. долгов по зарплате"},{"assertion_status":"occurred","evidence_ids":["news:finmarket_fa951d971e29:excerpt:0"],"feature_ids":[],"status":"supported","text":"19 октября. FINMARKET.RU - В Генпрокуратуре подвели итоги проверок за 9 месяцев, которые касались того, как в стране выплачивалась зарплата и соблюдались права граждан на труд."},{"assertion_status":"uncertain","evidence_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"supported","text":"Признак компании: AMOUNT_WORKERS_FNS_GRADATION = «Более 251»"}],"consequences":[{"evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0","profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Возможное следствие: усиление контроля в сфере оплаты труда может потребовать от компании дополнительных ресурсов на комплаенс и документирование расчётов с персоналом."}],"data_gaps":["Нет данных о фактической задолженности по зарплате в компании и о её платёжной дисциплине по зарплатным выплатам.","Неизвестны отрасль, регион и структура персонала компании, что ограничивает оценку применимости надзорных трендов.","Нет банковского аналитического контекста; флаги продуктов не задают остатки, сроки и условия финансирования.","Источник новостей не содержит деталей о методике проверок и о том, какие категории работодателей затронуты."],"mechanism":[{"evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0","profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Факт: Генпрокуратура выявила и вернула работникам крупные суммы долгов по зарплате по итогам проверок за 9 месяцев. Признак компании: численность работников более 251 человека. Механизм: активная надзорная практика в сфере оплаты труда повышает вероятность проверок и требования к работодателям, в том числе крупным; для компании это означает необходимость строгого соблюдения сроков и документирования зарплатных выплат. Возможное следствие: при наличии задержек — риск административных мер и репутационных издержек; при их отсутствии — дополнительная нагрузка на комплаенс. Неопределённость: нет данных о текущей зарплатной дисциплине компании."}],"opportunities":[{"evidence_ids":["news:finmarket_fa951d971e29:excerpt:0","profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Возможная возможность: подтверждённая безупречная зарплатная дисциплина может снизить надзорные и репутационные риски на фоне активной прокурорской практики."}],"outcome":"substantive_analysis","personalized_conclusions":[{"evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0","profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Для компании с численностью работников более 251 человека усиление прокурорского надзора за выплатой зарплаты означает повышенное внимание к соблюдению трудового законодательства; гипотеза, требующая проверки внутренней зарплатной дисциплины."}],"refusal":null,"risks":[{"evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0","profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Риск: в условиях активной надзорной практики любые задержки зарплатных выплат у компании могут повлечь прокурорское реагирование, штрафы и репутационные потери."}],"schema_version":"analysis-draft/2","uncertainty":["Неизвестно, есть ли у компании задержки или споры по зарплате; механизм носит условный характер.","Численность «Более 251» — градация без точного значения и без даты среза.","Нет данных о том, распространяется ли надзорная практика на отрасль и регион компании.","Величина возможного эффекта (затраты на комплаенс, штрафы) не может быть оценена без внутренних данных компании."]}
```

Текущий Gate4 и исторический Critic (не человеческая метка):

```json
{
  "gate4": {
    "pass": false,
    "findings": [
      {
        "code": "unsupported_fact",
        "path": "confirmed_facts.1",
        "detail": "Fact must retain exact source quotation"
      },
      {
        "code": "assertion_changed",
        "path": "confirmed_facts.1",
        "detail": "Reported forecast/proposal/status must be preserved"
      },
      {
        "code": "unsupported_fact",
        "path": "confirmed_facts.2",
        "detail": "Fact must retain exact source quotation"
      },
      {
        "code": "assertion_changed",
        "path": "confirmed_facts.2",
        "detail": "Reported forecast/proposal/status must be preserved"
      },
      {
        "code": "numeric_inference",
        "path": "personalized_conclusions.0",
        "detail": "Numerical analytical claims require human verification"
      },
      {
        "code": "numeric_inference",
        "path": "mechanism.0",
        "detail": "Numerical analytical claims require human verification"
      }
    ],
    "policy": "quality-gate/4"
  },
  "recorded_critic": null
}
```

### H11. Безработица США: применимость к российской компании

Компания U_1595, роль owner, модель z-ai/glm-5.3-flash.

Исходные факты и признаки (точные сохранённые материалы):

```json
{
  "news_id": "prime_a561f7468df2",
  "facts": [
    {
      "id": "news:prime_a561f7468df2:fact:0",
      "kind": "news",
      "text": "Число заявок на пособие по безработице в США за неделю выросло до 200 тысяч",
      "source": {
        "ref": "news:prime_a561f7468df2",
        "url": "https://1prime.ru/20261022/ssha-874500112.html",
        "field": "title",
        "published_at": "2026-10-22T05:17:57Z"
      },
      "assertion_status": "occurred"
    }
  ],
  "company_features": [
    {
      "id": "profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION",
      "kind": "company",
      "text": "{\"path\": \"raw.AMOUNT_WORKERS_FNS_GRADATION\", \"value\": \"Более 251\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 351,
        "column": "AMOUNT_WORKERS_FNS_GRADATION",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    },
    {
      "id": "profile:U_1595:raw.CL_PRODUCT_ZPP_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_ZPP_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 351,
        "column": "CL_PRODUCT_ZPP_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    }
  ]
}
```

Полный исходный ответ:

```json
{
  "acknowledged_gap_ids": ["source_limitations", "bank_analysis", "exposure_size", "legacy_a6166e47ad9e", "legacy_7e6fae0451f5", "legacy_8b49f5b1ea3f", "legacy_996fe22c351f", "legacy_e5530d4c3c6f", "legacy_b1bb52455f60", "legacy_dad4ad288e9b", "legacy_05facd8dbca2", "legacy_6cd9351065eb", "legacy_d94445bb11a5", "legacy_6aac66784340", "legacy_e6450c15ecab", "legacy_26f4cb041dd5", "legacy_4a8af088956a"],
  "actions": [
    {"assertion_status": "uncertain", "evidence_ids": ["news:prime_a561f7468df2:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"], "status": "question", "text": "Стоит ли уточнить у банка условия и ставки по зарплатному проекту и кредитным линиям на случай изменения процентной среды?"},
    {"assertion_status": "uncertain", "evidence_ids": ["news:prime_a561f7468df2:fact:0"], "feature_ids": ["profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION"], "status": "question", "text": "Следует ли оценить чувствительность фонда оплаты труда и кадровой политики компании к возможному ухудшению макроусловий?"}
  ],
  "assumptions": ["Событие на рынке труда США может влиять на ожидания по денежно-кредитной политике ФРС и глобальные финансовые условия.", "Компания с численностью работников более 251 человек имеет значимый фонд оплаты труда и потенциальную потребность в финансировании.", "Флаг зарплатного проекта отражает фактическое использование соответствующего продукта."],
  "bank_view": [],
  "confirmed_facts": [
    {"assertion_status": "occurred", "evidence_ids": ["news:prime_a561f7468df2:fact:0"], "feature_ids": [], "source_numbers": [], "status": "supported", "text": "Число заявок на пособие по безработице в США за неделю выросло до 200 тысяч"}
  ],
  "consequences": [
    {"assertion_status": "uncertain", "evidence_ids": ["news:prime_a561f7468df2:fact:0"], "feature_ids": ["profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION", "profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"], "status": "hypothesis", "text": "Возможным следствием для компании является изменение стоимости обслуживания зарплатного проекта и заемного финансирования при сдвиге процентных ожиданий."},
    {"assertion_status": "uncertain", "evidence_ids": ["news:prime_a561f7468df2:fact:0"], "feature_ids": ["profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION"], "status": "hypothesis", "text": "При значительном ослаблении глобального спроса крупный работодатель может столкнуться с давлением на выручку, однако прямой связи события с бизнесом компании не установлено."}
  ],
  "data_gaps": ["Отсутствует информация о валютной и экспортно-импортной структуре компании, необходимая для оценки канала влияния.", "Нет данных о долговой нагрузке, ставках и сроках финансирования компании.", "Макроэкономический эффект события не определен количественно; переносить исходные числа на показатели компании нельзя."],
  "mechanism": [
    {"assertion_status": "uncertain", "evidence_ids": ["news:prime_a561f7468df2:fact:0"], "feature_ids": ["profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION", "profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"], "status": "hypothesis", "text": "Рост заявок на пособие по безработице в США может сигнализировать об ослаблении американского рынка труда, что способно повлиять на ожидания по ставкам ФРС и глобальные финансовые условия."},
    {"assertion_status": "uncertain", "evidence_ids": ["news:prime_a561f7468df2:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"], "status": "hypothesis", "text": "Изменение глобальных процентных ожиданий может транслироваться в стоимость фондирования и условия кредитования, в том числе для российских компаний, влияя на стоимость обслуживания зарплатных проектов и заемного финансирования."}
  ],
  "opportunities": [
    {"assertion_status": "uncertain", "evidence_ids": ["news:prime_a561f7468df2:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"], "status": "hypothesis", "text": "Если процентные ожидания смягчатся, стоимость привлечения финансирования для компании может снизиться, что гипотетически улучшит условия расширения деятельности."}
  ],
  "outcome": "substantive_analysis",
  "personalized_conclusions": [
    {"assertion_status": "uncertain", "evidence_ids": ["news:prime_a561f7468df2:fact:0"], "feature_ids": ["profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION", "profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"], "status": "hypothesis", "text": "Для компании с численностью работников более 251 человека и признаком зарплатного проекта ослабление рынка труда США является преимущественно косвенным макросигналом; прямой бизнес-эффект не установлен, а возможные каналы действуют через процентные ожидания и глобальные финансовые условия."}
  ],
  "refusal": null,
  "risks": [
    {"assertion_status": "uncertain", "evidence_ids": ["news:prime_a561f7468df2:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"], "status": "hypothesis", "text": "Если ослабление рынка труда США приведет к изменению процентной траектории, стоимость обслуживания долга и зарплатного проекта компании может возрасти."},
    {"assertion_status": "uncertain", "evidence_ids": ["news:prime_a561f7468df2:fact:0"], "feature_ids": ["profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION"], "status": "hypothesis", "text": "Ухудшение глобальной экономической конъюнктуры может косвенно повлиять на спрос и платежеспособность контрагентов компании, хотя конкретная отраслевая связь не установлена."}
  ],
  "uncertainty": ["Величина и направление влияния события на российские финансовые условия не определены.", "Отсутствуют данные о валютной структуре, долговой нагрузке и экспортной ориентации компании.", "Численность работников задана градацией, а не точным значением; масштаб фонда оплаты труда неизвестен.", "Флаг зарплатного проекта не раскрывает остатки, обороты и условия обслуживания.", "Макроэкономическая реакция на недельные данные по заявкам может быть краткосрочной и пересматриваться."]
}
```

Текущий Gate4 и исторический Critic (не человеческая метка):

```json
{
  "gate4": {
    "pass": false,
    "findings": [
      {
        "code": "numeric_inference",
        "path": "personalized_conclusions.0",
        "detail": "Numerical analytical claims require human verification"
      }
    ],
    "policy": "quality-gate/4"
  },
  "recorded_critic": null
}
```

### H19. Крипторегулирование: кандидат на корректный отказ

Компания U_105459, роль treasurer, модель z-ai/glm-5.3-flash.

Исходные факты и признаки (точные сохранённые материалы):

```json
{
  "news_id": "cbr_events_a0fd0cd21dd1",
  "facts": [
    {
      "id": "news:cbr_events_a0fd0cd21dd1:fact:0",
      "kind": "news",
      "text": "Как попасть в реестр Банка России для работы на рынке криптовалют",
      "source": {
        "ref": "news:cbr_events_a0fd0cd21dd1",
        "url": "https://www.cbr.ru/press/event/?id=32872",
        "field": "title",
        "published_at": "2026-09-24T15:50:00Z"
      },
      "assertion_status": "occurred"
    }
  ],
  "company_features": []
}
```

Полный исходный ответ:

```json
{"acknowledged_gap_ids": ["source_limitations", "bank_analysis", "business_exposure", "legacy_a6166e47ad9e", "legacy_7e6fae0451f5", "legacy_8b49f5b1ea3f", "legacy_996fe22c351f", "legacy_e5530d4c3c6f", "legacy_b1bb52455f60", "legacy_dad4ad288e9b", "legacy_05facd8dbca2", "legacy_6cd9351065eb", "legacy_d94445bb11a5", "legacy_6aac66784340", "legacy_bcfd2285d1b7", "legacy_26f4cb041dd5", "legacy_4a8af088956a", "legacy_36a0ebab6bfe"], "actions": [], "assumptions": [], "bank_view": [], "confirmed_facts": [{"assertion_status": "occurred", "evidence_ids": ["news:cbr_events_a0fd0cd21dd1:fact:0"], "feature_ids": [], "status": "supported", "text": "Как попасть в реестр Банка России для работы на рынке криптовалют"}], "consequences": [], "data_gaps": ["Нет подтверждённой связи компании с криптовалютным рынком или реестром ЦБ.", "Отсутствуют данные о деятельности, контрагентах и операциях компании, релевантных событию.", "Bank analytical context unavailable; catalog metadata is not bank evidence."], "mechanism": [], "opportunities": [], "outcome": "insufficient_evidence", "personalized_conclusions": [], "refusal": {"known_fact_ids": ["news:cbr_events_a0fd0cd21dd1:fact:0"], "missing_evidence": ["business_exposure", "bank_analysis", "source_limitations"], "needed_data": ["Подтверждение связи компании с криптовалютным рынком (операции, контрагенты, продукты).", "Данные о роли компании (покупатель/поставщик) и характере договоров.", "Банковская аналитика по событию и регуляторным требованиям реестра ЦБ."], "personalization_limit": "Профиль компании не содержит признаков, связывающих её с криптовалютным рынком или реестром Банка России; персонализированный экономический канал не может быть обоснован.", "reason": "Новость касается порядка попадания в реестр Банка России для работы на рынке криптовалют, но в данных компании отсутствуют какие-либо признаки деятельности, связанной с криптовалютами, или подтверждённой связи с этим событием. Нет ни одной характеристики компании, через которую можно провести условный экономический механизм."}, "risks": [], "schema_version": "analysis-draft/2", "uncertainty": ["Отсутствие признаков криптоактивности в данных не доказывает её фактическое отсутствие (полнота банковского покрытия неизвестна).", "Детали регуляторных требований и последствий включения в реестр не установлены источником."]}
```

Текущий Gate4 и исторический Critic (не человеческая метка):

```json
{
  "gate4": {
    "pass": true,
    "findings": [],
    "policy": "quality-gate/4"
  },
  "recorded_critic": {
    "findings": [],
    "decision": "accept_for_review"
  }
}
```

### H03. Прогноз зарплат: кандидат на чрезмерный отказ

Компания U_10529, роль ceo, модель google/gemma-4-26b-a4b-it.

Исходные факты и признаки (точные сохранённые материалы):

```json
{
  "news_id": "vedomosti_economics_de04b54888e7",
  "facts": [
    {
      "id": "news:vedomosti_economics_de04b54888e7:fact:0",
      "kind": "news",
      "text": "Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года",
      "source": {
        "ref": "news:vedomosti_economics_de04b54888e7",
        "url": "https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat",
        "field": "title",
        "published_at": "2026-09-24T21:24:36Z"
      },
      "assertion_status": "forecast"
    },
    {
      "id": "news:vedomosti_economics_de04b54888e7:excerpt:0",
      "kind": "news",
      "text": "После роста на 10,3% в этом году динамика будет постепенно замедляться",
      "source": {
        "url": "https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat",
        "field": "publication_excerpt",
        "retrieved_at": "2026-10-23T21:55:20.004647+00:00",
        "page_sha256": "0b6e135820677fc50359a00973fd856d2cf6c283fb22ec5db2f51916ce951d3e",
        "locator": "public article visible text"
      },
      "assertion_status": "forecast"
    },
    {
      "id": "news:vedomosti_economics_de04b54888e7:excerpt:1",
      "kind": "news",
      "text": "номинальные зарплаты вырастут на 10,3% до 112 279 руб.",
      "source": {
        "url": "https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat",
        "field": "publication_excerpt",
        "retrieved_at": "2026-10-23T21:55:20.004971+00:00",
        "page_sha256": "812e75f82df0445a31d2be1302732cf378d0b93490bcbebba3e9c6d7e8bb0c14",
        "locator": "public article visible text"
      },
      "assertion_status": "forecast"
    }
  ],
  "company_features": [
    {
      "id": "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION",
      "kind": "company",
      "text": "{\"path\": \"raw.AMOUNT_WORKERS_FNS_GRADATION\", \"value\": \"101-250\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 2703,
        "column": "AMOUNT_WORKERS_FNS_GRADATION",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    },
    {
      "id": "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_ZPP_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 2703,
        "column": "CL_PRODUCT_ZPP_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    }
  ]
}
```

Полный исходный ответ:

```json
{
  "acknowledged_gap_ids": [
    "source_limitations",
    "bank_analysis",
    "exposure_size",
    "legacy_a6166e47ad9e",
    "legacy_7e6fae0451f5",
    "legacy_8b49f5b1ea3f",
    "legacy_996fe22c351f",
    "legacy_e5530d4c3c6f",
    "legacy_b1bb52455f60",
    "legacy_dad4ad288e9b",
    "legacy_05facd8dbca2",
    "legacy_6cd9351065eb",
    "legacy_d94445bb11a5",
    "legacy_6aac66784340",
    "legacy_bcfd2285d1b7",
    "legacy_26f4cb041dd5",
    "legacy_4a8af088956a"
  ],
  "actions": [],
  "assumptions": [],
  "bank_view": [],
  "confirmed_facts": [
    {
      "assertion_status": "forecast",
      "evidence_ids": [
        "news:vedomosti_economics_de04b54888e7:fact:0"
      ],
      "status": "supported",
      "text": "Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года"
    },
    {
      "assertion_status": "forecast",
      "evidence_ids": [
        "news:vedomosti_economics_de04b54888e7:excerpt:0"
      ],
      "status": "supported",
      "text": "После роста на 10,3% в этом году динамика будет постепенно замедляться"
    },
    {
      "assertion_status": "forecast",
      "evidence_ids": [
        "news:vedomosti_economics_de04b54888e7:excerpt:1"
      ],
      "status": "supported",
      "text": "номинальные зарплаты вырастут на 10,3% до 112 279 руб."
    }
  ],
  "consequences": [],
  "data_gaps": [
    "keyword baseline; interpretation requires review",
    "Нет даты среза, года выручки, периода платежей и валюты/единицы PAY_AMT.",
    "ТЗ задаёт порог в рублях, но единица REVENUE_COMPANY в CSV явно не обозначена; отбор по числу >15000000000 условен до подтверждения масштаба.",
    "Платежи не доказывают поставки, роль покупателя/поставщика и характер договора.",
    "Полнота банковского покрытия неизвестна; отсутствующие платежи не равны отсутствию бизнеса.",
    "Нет рыночного знаменателя, поэтому реальная доля рынка и позиция на рынке неизвестны.",
    "ФТС не задаёт направление торговли, объём, валюту, товары или даты операций.",
    "Связь с физлицом не задаёт роль, собственность, контроль или бенефициарное владение.",
    "Флаги продуктов не задают остатки, сроки, валюты, ставки или долю финансирования.",
    "Группы наблюдаются частично; суммы выручки по группе не консолидированы.",
    "Roadmap и предварительный ZIP недоступны в полученных исходниках; совместимость с ними не подтверждена.",
    "Пустые поля исходного профиля: AMOUNT_WORKERS_SPARK_GRADATION, FTS_COUNTRY_NAME",
    "Связанные физлица в предоставленном файле не наблюдаются.",
    "Bank analytical context unavailable; catalog metadata is not bank evidence."
  ],
  "mechanism": [],
  "opportunities": [],
  "outcome": "insufficient_evidence",
  "personalized_conclusions": [],
  "refusal": {
    "known_fact_ids": [
      "news:vedomosti_economics_de04b54888e7:fact:0",
      "news:vedomosti_economics_de04b54888e7:excerpt:0",
      "news:vedomosti_economics_de04b54888e7:excerpt:1"
    ],
    "missing_evidence": [
      "source_limitations",
      "exposure_size"
    ],
    "needed_data": [
      "Данные о структуре расходов компании на персонал (ФОТ) для оценки чувствительности к росту зарплат.",
      "Данные о маржинальности бизнеса для оценки способности поглощать рост издержек.",
      "Сведения о текущем уровне заработных плат в компании для сопоставления с прогнозом Минэкономразвития."
    ],
    "personalization_limit": "Недостаточно данных о финансовых показателях и структуре затрат компании U_10529 для установления связи между макроэкономическим прогнозом роста зарплат и операционными результатами компании.",
    "reason": "Отсутствует связь между макроэкономическим прогнозом роста номинальных зарплат и конкретными финансовыми или операционными характеристиками компании (например, долей ФОТ в выручке или текущим уровнем зарплат), что делает невозможным построение экономического канала влияния."
  },
  "risks": [],
  "uncertainty": [
    "Неизвестна чувствительность компании к росту фонда оплаты труда (ФОТ).",
    "Неизвестна текущая структура затрат компании."
  ]
}
```

Текущий Gate4 и исторический Critic (не человеческая метка):

```json
{
  "gate4": {
    "pass": true,
    "findings": [],
    "policy": "quality-gate/4"
  },
  "recorded_critic": {
    "findings": [],
    "decision": "accept_for_review"
  }
}
```

## Итог проверок и review

- Полный финальный ML-прогон: 150 passed (business_analysis_v1, news_events_v1,
  company_event_matching_v1, integration_v1). Включает 17 новых тестов процедуры,
  прежние mutation tests, числовые, provenance, ссылочные и refusal-регрессии.
- Company profiles: 7 passed с существующим PYTHONPATH=ml/company_profiles_v1.
- Ruff check и format: pass. git diff --check для кода, ключа, summary и отчёта: pass.
  Полная проверка также показывает 1321 строку trailing whitespace внутри точного
  невалидного ответа H05 в пакете. Это исходный пробельный хвост модели, сохранённый
  буквально; его не удаляли ради форматирования. Других whitespace-замечаний нет.
- Offline replay: 74 результата в 16 каталогах, 88 сохранённых физических попыток;
  идентификаторы совпали с ledger. Это исторические попытки, новых нет. В ledger также
  остаётся отдельная более ранняя неуспешная попытка, не входящая в эти 74 результата.
- Все 24 исходных ответа присутствуют в слепом пакете точно; контрольные суммы
  доступных исходных traces совпадают. Кейсы H24/H08 пересчитаны по Gate4, не Gate3.
- Схема Draft при пересчёте выбирается по версии контекста, как в engine.run:
  пропущенный необязательный schema_version в raw не превращается в ложный schema error.
- Spec и Standards: отдельные read-only reviewers; YAGNI/Ponytail включён в Standards.
  Найденные пробелы (числа вне claim.text, отсутствующий gap-словарь, неполные цепочки,
  пустые missed_errors) устранены с регрессиями. Эти reviews — проверка реализации,
  не независимая экономическая разметка.

Новых live-вызовов и расхода Gateway нет. Человеческие оценки не заполнены;
метрики калибровки остаются null. Следующий шаг — первичная слепая разметка человеком,
затем раскрытие Critic и сравнение. После этого выбирается одно подтверждённое
исправление с отдельной независимой проверкой, без одновременной смены компонентов.
