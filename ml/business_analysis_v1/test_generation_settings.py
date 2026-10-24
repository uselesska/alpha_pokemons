import json
from pathlib import Path

import pytest

from .contracts import parse_context
from .engine import request, run


def test_explicit_generation_settings_reach_requests_and_saved_trace():
    saved = json.loads(
        (Path(__file__).parent / "fixtures/demo-1-trace.json").read_text()
    )
    context = parse_context(saved["context"])
    bodies = []

    def complete(body):
        bodies.append(body)
        return saved["analysis" if len(bodies) == 1 else "critic"]["response"]

    trace = run(
        context,
        complete,
        model="z-ai/glm-5.3-flash",
        generation_settings={"max_tokens": None, "reasoning_effort": "high"},
    )
    assert bodies and all(
        "max_tokens" not in b and b["reasoning_effort"] == "high" for b in bodies
    )
    assert trace["analysis"]["request"] == bodies[0]
    assert request("analysis", context)["max_tokens"] == 4000


@pytest.mark.parametrize(
    "settings",
    [
        {"max_tokens": 0},
        {"max_tokens": True},
        {"reasoning_effort": "medium"},
        {"temperature": 1},
    ],
)
def test_unverified_generation_settings_fail_before_inference(settings):
    saved = json.loads(
        (Path(__file__).parent / "fixtures/demo-1-trace.json").read_text()
    )
    with pytest.raises(ValueError):
        request(
            "analysis",
            parse_context(saved["context"]),
            model="z-ai/glm-5.3-flash",
            generation_settings=settings,
        )
