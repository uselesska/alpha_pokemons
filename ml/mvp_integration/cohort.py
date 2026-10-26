"""The 115 observed company profiles; no invented names or exposures."""

import json
from pathlib import Path

COMPANIES = tuple(
    p["company_id"]
    for p in map(
        json.loads,
        (
            Path(__file__).resolve().parents[1]
            / "company_profiles_v1/results/company_profiles.jsonl"
        )
        .read_text()
        .splitlines(),
    )
)
ROLES = ("ceo", "cfo", "treasurer", "owner", "chief_accountant")
ALIASES = {
    ("U_19717", "cfo"): "mvp_cfo",
    ("U_19717", "ceo"): "mvp_retail_ceo",
    ("U_19717", "treasurer"): "mvp_treasurer",
    ("U_102920", "cfo"): "mvp_other",
    ("U_102920", "treasurer"): "mvp_other_treasurer",
    ("U_107248", "ceo"): "mvp_industry_ceo",
}


def login_for(company, role):
    return ALIASES.get((company, role), "mvp_" + company[2:] + "_" + role)


def accounts():
    return [
        (login_for(company, role), company, role)
        for company in COMPANIES
        for role in ROLES
    ] + [("mvp_reviewer", None, None)]
