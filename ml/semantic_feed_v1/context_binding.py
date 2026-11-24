"""Server-owned Semantic envelope fields; economic validation stays unchanged."""

import json

from .semantic import SCHEMA_VERSION, fingerprint
from .semantic_validation_v2 import validate_result_v2

VERSION = "semantic-context-binding/1"


def bind_missing_fields(raw, context):
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("semantic_object_required")  # noqa: TRY004 - assessment handles validation ValueError
    owned = {
        "schema_version": SCHEMA_VERSION,
        "company_id": context["company_id"],
        "reviewer_status": "ai_assisted_pending_review",
        "independent_human": False,
    }
    missing = {k: v for k, v in owned.items() if k not in data}
    if not missing:
        return raw, {}
    # Never complete an unbound or contradictory answer. The remaining IDs must
    # independently agree with the exact request; downstream checks every ref.
    if any(
        data.get(k) != context[k] for k in ("pair_id", "event_id", "event_modality")
    ):
        raise ValueError("semantic_identity_binding_mismatch")
    if any(k in data and data[k] != v for k, v in owned.items()):
        raise ValueError("semantic_envelope_conflict")
    return json.dumps({**data, **missing}, ensure_ascii=False), missing


def validate_bound_result(raw, context):
    normalized, added = bind_missing_fields(raw, context)
    validation = validate_result_v2(normalized, context)
    if added:
        validation["identity_binding"] = {
            "version": VERSION,
            "added_fields": added,
            "raw_fingerprint": fingerprint(raw),
            "normalized_fingerprint": fingerprint(normalized),
            "context_fingerprint": fingerprint(context),
        }
        validation["provenance"]["raw_fingerprint"] = fingerprint(raw)
    # Complete legacy responses return the exact previous validation object,
    # including its code hash, so existing verified artifacts keep replaying.
    return validation
