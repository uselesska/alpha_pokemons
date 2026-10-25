"""Explain where a saved full-text run stopped, without re-running inference."""


def diagnose(trace):
    output = trace.get("output", {}).get("outcome", "insufficient_data")
    decisions = trace.get("decisions", [])
    analyses = trace.get("analyses", [])
    result = {
        "outcome": output,
        "stage": "event_extraction",
        "reason_codes": [],
        "missing_evidence": [],
    }
    if output == "candidate":
        result["stage"] = "accepted_for_review"
    elif analyses:
        latest = analyses[-1]
        if latest.get("findings"):
            result["stage"] = "gate"
            result["reason_codes"] = [f["code"] for f in latest["findings"]]
        elif latest.get("critic"):
            result["stage"] = "critic"
            result["reason_codes"] = [
                f["code"] for f in latest["critic"].get("findings", [])
            ] or [latest["critic"]["decision"]]
        else:
            result["stage"] = "analyst"
            result["reason_codes"] = [latest["draft"]["outcome"]]
    elif decisions:
        latest = decisions[-1]
        if latest.get("error"):
            result["stage"] = "validator"
            result["reason_codes"] = [latest["error"]]
        else:
            decision = latest.get("result", {})
            result["stage"] = "semantic_matching"
            result["reason_codes"] = [decision.get("decision", "unresolved")]
            result["missing_evidence"] = decision.get("missing_evidence", [])
    else:
        result["reason_codes"] = [
            event["status"] for event in trace.get("events", [])
        ] or ["no_validated_event"]
    result["reason_codes"] = list(dict.fromkeys(result["reason_codes"]))
    return result
