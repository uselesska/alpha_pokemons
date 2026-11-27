import pytest

from ml.eval.gold_benchmark_v02.semantic_recall import review_suggestion


@pytest.mark.parametrize(
    ("quote", "modality", "workers", "region", "expected"),
    [
        (
            "Госдума приняла закон о МРОТ 28 935 руб.",
            "occurred",
            "16-100",
            "Москва",
            True,
        ),
        (
            "Госдума не приняла закон о МРОТ 28 935 руб.",
            "occurred",
            "16-100",
            "Москва",
            False,
        ),
        (
            "Госдума приняла формулу расчёта МРОТ.",
            "occurred",
            "16-100",
            "Москва",
            False,
        ),
        (
            "Госдума приняла закон о МРОТ 28 935 руб.",
            "proposed",
            "16-100",
            "Москва",
            False,
        ),
        (
            "Госдума приняла закон о МРОТ 28 935 руб.",
            "occurred",
            "Менее 15",
            "Москва",
            False,
        ),
        ("Госдума приняла закон о МРОТ 28 935 руб.", "occurred", "16-100", "", False),
    ],
)
def test_minimum_wage_requires_adoption_amount_and_observed_employer(
    quote, modality, workers, region, expected
):
    result = review_suggestion(
        {
            "event_status": "ok",
            "event_type": "regulation",
            "event_modality": modality,
            "event_facts": [{"id": "event", "quote": quote}],
            "company_features": [
                {
                    "id": "staff",
                    "path": "raw.AMOUNT_WORKERS_FNS_GRADATION",
                    "value": workers,
                },
                {"id": "region", "path": "raw.REGION", "value": region},
            ],
        }
    )
    assert bool(result) is expected
    if expected:
        assert result["status"] == "review_required"
        assert result["feature_refs"] == ["staff", "region"]


@pytest.mark.parametrize(
    ("event_type", "active", "modality", "expected"),
    [
        ("key_rate", True, "forecast", True),
        ("key_rate", False, "forecast", False),
        ("key_rate", True, "opinion", False),
        ("currency", True, "forecast", False),
    ],
)
def test_credit_marker_routes_rate_but_does_not_imply_fx(
    event_type, active, modality, expected
):
    assert (
        bool(
            review_suggestion(
                {
                    "event_status": "ok",
                    "event_type": event_type,
                    "event_modality": modality,
                    "event_facts": [
                        {"id": "event", "quote": "Ключевая ставка может вырасти."}
                    ],
                    "company_features": [
                        {
                            "id": "loan",
                            "path": "raw.CL_PRODUCT_LOA_MARK",
                            "observed_active": active,
                        }
                    ],
                }
            )
        )
        is expected
    )
