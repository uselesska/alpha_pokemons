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
ADMIN = "mvp_admin"


def login_for(company, role):
    return "mvp_" + company[2:] + "_" + role


def accounts():
    return [
        (login_for(company, role), company, role)
        for company in COMPANIES
        for role in ROLES
    ] + [(ADMIN, None, None)]
