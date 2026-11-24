"""Versioned, authored candidate mechanisms. Not proven company effects."""

from dataclasses import asdict, dataclass

from .contracts import fingerprint

RULES_VERSION = "event-discovery-rules/1"


@dataclass(frozen=True)
class Rule:
    id: str
    channel: str
    entity: str
    actions: tuple[tuple[str, str], ...]
    mechanism: tuple[str, ...]
    target_features: tuple[str, ...]
    applicability: tuple[tuple[str, str], ...]
    realization: tuple[tuple[str, str], ...]
    exclusions: tuple[str, ...]


UP = r"(?:повыс[а-яё]*|повыш[а-яё]*|увелич[а-яё]*|вырос[а-яё]*|подорож[а-яё]*|raised|increased|rose)"
DOWN = r"(?:сниз[а-яё]*|сниж[а-яё]*|сократ[а-яё]*|упал[а-яё]*|подешев[а-яё]*|cut|decreased|fell)"
HOLD = r"(?:сохран[а-яё]*|остав[а-яё]*|удерж[а-яё]*|held|maintained)"
CHANGE = (("increase", UP), ("decrease", DOWN), ("unchanged", HOLD))
POLICY_RATE = r"(?:ключев[а-яё]*\s+ставк[а-яё]*|policy\s+rate)"
RATE_APPLY = (
    (
        "financing_jurisdiction",
        "Подтвердить применимость валюты и юрисдикции ставки к финансированию компании.",
    ),
)
RATE_REALIZE = (
    (
        "contract_repricing",
        "Установить, затронуты ли новые заимствования, рефинансирование или условия пересмотра действующих договоров.",
    ),
)

RULES = (
    Rule(
        "policy-rate-financing/1",
        "financing_conditions",
        POLICY_RATE,
        CHANGE,
        (
            "Изменение базовой процентной ставки",
            "Возможное изменение условий финансирования при применимых условиях договоров",
        ),
        ("raw.CL_PRODUCT_LOA_MARK", "raw.CL_PRODUCT_LEA_MARK", "raw.FACTORING_MARK"),
        RATE_APPLY,
        RATE_REALIZE,
        (
            "Фиксированные условия могут исключать немедленный пересмотр стоимости действующего договора.",
        ),
    ),
    Rule(
        "policy-rate-deposits/1",
        "deposit_conditions",
        POLICY_RATE,
        CHANGE,
        (
            "Изменение базовой процентной ставки",
            "Возможное изменение условий нового размещения или переоформления средств",
        ),
        ("raw.CL_PRODUCT_DEP_MARK",),
        (
            (
                "deposit_jurisdiction",
                "Подтвердить валюту и применимость ставки к размещению средств.",
            ),
        ),
        (
            (
                "deposit_renewal",
                "Проверить наличие средств к размещению, сроки и условия переоформления.",
            ),
        ),
        (
            "Ставка действующего размещения может быть зафиксирована до окончания срока.",
        ),
    ),
    Rule(
        "customs-duty/1",
        "foreign_trade_conditions",
        r"(?:(?:(?:импортн|экспортн|ввозн|вывозн|таможенн)[а-яё]*\s+)?пошлин[а-яё]*|tariffs?)",
        CHANGE[:2]
        + (
            (
                "restriction",
                r"(?:ввел[а-яё]*|ввод[а-яё]*|введ[а-яё]*|установ[а-яё]*|отмен[а-яё]*|introduced|abolished)",
            ),
        ),
        (
            "Изменение пошлины",
            "Возможное изменение условий операции с конкретным товаром",
        ),
        ("derived.fts.flag", "derived.fts.reported_countries", "raw.MAINOKVED_NAME"),
        (
            (
                "trade_scope",
                "Подтвердить товар, направление торговли и применимую юрисдикцию компании.",
            ),
        ),
        (
            (
                "trade_operation",
                "Установить затронутые операции, даты, условия договора и исключения.",
            ),
        ),
        ("Страна ФТС сама по себе не доказывает нужный товар, импорт или экспорт.",),
    ),
    Rule(
        "minimum-wage/1",
        "labour_cost_planning",
        r"(?:МРОТ|минимальн[а-яё]*\s+размер[а-яё]*\s+оплат[а-яё]*\s+труд[а-яё]*|minimum\s+wage)",
        CHANGE[:2] + (("change", r"(?:установ[а-яё]*|составит|составля[а-яё]*)"),),
        (
            "Изменение минимального уровня оплаты труда",
            "Необходимость проверить применимость требований к трудовым договорам",
        ),
        (
            "raw.AMOUNT_WORKERS_FNS_GRADATION",
            "raw.AMOUNT_WORKERS_SPARK_GRADATION",
            "raw.REGION",
        ),
        (
            (
                "employer_scope",
                "Подтвердить наличие работников и юрисдикцию применимой меры.",
            ),
        ),
        (
            (
                "affected_pay",
                "Установить, есть ли затронутые условия оплаты и с какой даты требуется изменение.",
            ),
        ),
        (
            "Наличие работников не доказывает низкие зарплаты или размер увеличения фонда оплаты труда.",
        ),
    ),
    Rule(
        "logistics-access/1",
        "logistics_continuity",
        r"(?:перевоз[а-яё]*|движени[а-яё]*|маршрут[а-яё]*|порт(?:а|у|ом|е|ы|ов|ам|ами|ах)?|аэропорт[а-яё]*|shipments?|route|port)",
        (
            (
                "restriction",
                r"(?:закры[а-яё]*|приостанов[а-яё]*|огранич[а-яё]*|прекра[а-яё]*|suspended|closed|restricted)",
            ),
            ("change", r"(?:возобнов[а-яё]*|откры[а-яё]*|resumed|reopened)"),
        ),
        (
            "Изменение доступности перевозок или инфраструктуры",
            "Возможное изменение сроков и условий затронутых операций",
        ),
        (
            "raw.MAINOKVED_NAME",
            "derived.fts",
            "derived.payments.outgoing.sector_exposures",
        ),
        (
            (
                "route_dependency",
                "Подтвердить использование затронутого маршрута, инфраструктуры или услуги.",
            ),
        ),
        (
            (
                "shipment_timing",
                "Установить сроки и параметры операций, доступность альтернатив.",
            ),
        ),
        (
            "Отрасль или страна в профиле не доказывает использование конкретного маршрута.",
        ),
    ),
    Rule(
        "resource-price/1",
        "resource_cost_conditions",
        r"(?:(?:цен[а-яё]*|стоимост[а-яё]*|тариф[а-яё]*)\s+(?:(?:на|за)\s+)?(?:нефт[а-яё]*|газ[а-яё]*|топлив[а-яё]*|электроэнерги[а-яё]*)|(?:oil|gas|fuel|electricity)\s+prices?)",
        CHANGE[:2],
        (
            "Изменение цены конкретного ресурса",
            "Возможное изменение условий затрат при подтверждённом использовании ресурса",
        ),
        ("raw.MAINOKVED_NAME", "derived.payments.outgoing.sector_exposures"),
        (
            (
                "resource_dependency",
                "Подтвердить использование именно этого ресурса и применимость рынка/сорта/территории.",
            ),
        ),
        (
            (
                "price_transfer",
                "Проверить договорное ценообразование, сроки переноса цены и существенность зависимости.",
            ),
        ),
        ("Платёж контрагенту отрасли не доказывает закупку конкретного ресурса.",),
    ),
    Rule(
        "license-revocation/1",
        "named_counterparty_continuity",
        r"(?:лицензи[а-яё]*|licen[cs]e)",
        (("restriction", r"(?:отозва[а-яё]*|аннулиров[а-яё]*|revoked)"),),
        (
            "Отзыв лицензии у указанной организации",
            "Необходимость проверить операции и подтверждённые связи с этой организацией",
        ),
        ("verified_named_counterparty_relation",),
        (
            (
                "named_relation",
                "Подтвердить связь компании именно с указанной организацией.",
            ),
        ),
        (
            (
                "affected_operations",
                "Установить затронутые операции и порядок их исполнения по проверенным источникам.",
            ),
        ),
        (
            "Общий банковский продукт или совпадение отрасли не доказывает связь с названной организацией.",
        ),
    ),
)
RULES_FINGERPRINT = fingerprint([asdict(rule) for rule in RULES])
