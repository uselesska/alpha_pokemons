"""Format/4: mechanisms name affected OKVED sectors and machine-checkable conditions.

Format/3 mechanisms pointed at profile field names (`derived.payments`), which say
nothing about which companies are exposed. The existing Semantic then saw a theme,
not an observed exposure, and answered thematic_needs_evidence. Here the model names
the sectors the mechanism acts on; `exposure.bind` matches companies by registered
OKVED code and by observed payment shares, outside the model.

Conditions that compare two quantities from the source are checked by the server.
In the 24 November pilot a mechanism required "forecast above the current rate"
while the cited forecast was 12.5-13.5% against a current 14%; such a mechanism is
now rejected before it reaches Semantic.
"""

import re
from typing import Literal

from pydantic import Field

from ..contracts import AffectedSector, Strict
from . import guided
from .grounding import GroundingError

VERSION = "event-impact-light/4"
VALIDATION_VERSION = "light-grounding/4"
# Format/5: same proposal schema; the input adds the anonymous portfolio composition.
VERSION5 = "event-impact-light/5"
VALIDATION_VERSION5 = "light-grounding/5"
SYSTEM = (
    guided.SYSTEM
    + """
Format/4 adds two required parts to every mechanism.
affected_sectors: OKVED-2 codes whose demand, prices, costs, revenue, supply,
liquidity or regulation this mechanism changes, with direction and a one-line basis.
Use a two-digit division, or a finer group/class (e.g. 01.11, 52.10) only when the
source or the hop names that activity. Include buyers or suppliers of the affected
activity only when a hop explains the link. Codes are validated against OKVED-2.
Companies are matched later by code, outside this response: by registered activity
and by observed payment shares with customers/suppliers in that division. Prefer
sectors whose companies a bank client profile can actually show. Do not name companies.
checks: whenever a condition compares two quantities that both appear in the supplied
facts, add {condition_code, left:{evidence_ref,value}, op, right:{evidence_ref,value}}.
value must be a number written in that fact; for a range use the bound the condition
means. op is lt, le, gt, ge or eq. The server evaluates every check; a false check
rejects the mechanism, so do not keep a condition the facts already contradict.
"""
)


SYSTEM5 = (
    SYSTEM
    + """
Format/5: event.portfolio lists the registered activity classes of the bank's
clients and the divisions where clients have material customer or supplier payments
(codes, names and counts only). First derive mechanisms from the facts alone. Then,
for each mechanism, check whether it reaches any listed activity directly, or as a
buyer or supplier of the affected activity; if it does, name that exact code in
affected_sectors with the hop that explains it. Wholesale and trade classes (46.xx,
45.xx, 47.xx) are reached through the goods they trade. Do not add a mechanism or a
code only to match the list; a mechanism that reaches no listed activity is still
valid, and an empty response is valid.
"""
)


class Operand(Strict):
    evidence_ref: str
    value: float


class Check(Strict):
    condition_code: str = Field(min_length=1, max_length=80)
    left: Operand
    op: Literal["lt", "le", "gt", "ge", "eq"]
    right: Operand


class Proposal(guided.Proposal):
    affected_sectors: list[AffectedSector] = Field(min_length=1, max_length=5)
    checks: list[Check] = Field(max_length=3)


Response = guided.Response
NUMBER = re.compile(r"\d+(?:[  ]\d{3})*(?:[.,]\d+)?")
OPS = {
    "lt": lambda a, b: a < b,
    "le": lambda a, b: a <= b,
    "gt": lambda a, b: a > b,
    "ge": lambda a, b: a >= b,
    "eq": lambda a, b: a == b,
}


def numbers(text):
    return {
        float(match.replace(" ", "").replace(" ", "").replace(",", "."))
        for match in NUMBER.findall(text)
    }


def evaluate(check, catalog, condition_codes):
    """Verify both numbers in the cited facts, then the comparison itself.

    The condition code is a label: in the first live run the model wrote codes such
    as CHK1 that matched no condition, and rejecting the whole mechanism for the
    label discarded checks that were true. A check is evaluated regardless.
    """
    del condition_codes
    for operand in (check.left, check.right):
        ref = catalog.get(operand.evidence_ref)
        if ref is None:
            raise GroundingError("check_reference_missing")
        if operand.value not in numbers(ref.quote):
            raise GroundingError("check_value_not_in_source")
    if not OPS[check.op](check.left.value, check.right.value):
        raise GroundingError("source_contradicts_condition:" + check.condition_code)


def checked(raw, catalog):
    proposal = Proposal.model_validate(raw)
    codes = {
        c.code
        for c in proposal.applicability_conditions + proposal.realization_conditions
    }
    for check in proposal.checks:
        evaluate(check, catalog, codes)
    base = proposal.model_dump(exclude={"affected_sectors", "checks"})
    data, modality = guided.checked(base, catalog)
    data["affected_sectors"] = [s.model_dump() for s in proposal.affected_sectors]
    return data, modality


def response_format(request):
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "impact_light_v5"
            if request["prompt_version"] == VERSION5
            else "impact_light_v4",
            "strict": True,
            "schema": request["response_schema"],
        },
    }
