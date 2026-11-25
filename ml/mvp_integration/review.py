"""Prepare a concrete review package for an existing worker candidate.

This command cannot approve or publish a card. DATABASE_URL includes the
development schema's search_path; no credentials appear in generated files.
"""

import argparse
import json
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from ml.fulltext_recommendations.contracts import Input
from ml.mvp_integration.feed_ranking import ranking_for
from ml.mvp_integration.presentation import present
from ml.mvp_integration.processor import frozen_profile
from ml.mvp_integration.smoke import OUTPUT, ROOT
from ml.semantic_feed_v1.semantic import fingerprint


def load_candidate(conn, candidate_id):
    row = conn.execute(
        """SELECT c.payload,j.id AS job_id,j.company_id,j.role,j.pipeline_version,
        j.news_input_version_id,j.company_profile_version_id,p.schema_version AS profile_schema_version,
        n.payload AS news,p.payload AS company_profile FROM insight_candidates c
        JOIN recommendation_jobs j ON j.id=c.job_id
        JOIN news_input_versions n ON n.id=j.news_input_version_id
        JOIN company_profile_versions p ON p.id=j.company_profile_version_id WHERE c.id=%s""",
        (candidate_id,),
    ).fetchone()
    if row is None:
        raise ValueError("candidate_not_found")
    candidate = row.pop("payload")
    row["company_profile"] = frozen_profile(row["company_profile"])
    return candidate, Input.model_validate(
        {"schema_version": "recommendation-input/1", **row}
    )


def prepare(conn, candidate_id, *, output_dir, source_version=None):
    candidate, item = load_candidate(conn, candidate_id)
    created = conn.execute(
        "SELECT created_at,verification_status FROM insight_candidates WHERE id=%s",
        (candidate_id,),
    ).fetchone()
    output = Path(output_dir)
    ratings = {
        "impact": {"direction": "mixed", "level": "low", "score": 0.0},
        "relevance_score": 0.0,
        "ranking": ranking_for(candidate, item),
        "consequence_level": "low",
        "confidence": "low",
    }
    card = present(candidate, item, ratings=ratings, created_at=created["created_at"])
    import jsonschema

    schema = json.loads((ROOT / "contracts/schemas/insight.schema.json").read_text())
    jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker()
    ).validate(card)
    output.mkdir(parents=True, exist_ok=True)
    review = {
        "schema_version": "ml-human-review/1",
        "candidate_id": candidate_id,
        "candidate_hash": fingerprint(candidate),
        "card_hash": fingerprint(card),
        "human_approved": False,
        "reviewer": None,
        "reviewed_at": None,
        "ratings": ratings,
        "rating_policy": "Conservative editorial demo labels; scores are uncalibrated and are not probabilities.",
    }
    (output / "review.pending.private.json").write_text(
        json.dumps(review, ensure_ascii=False, indent=2)
    )
    (output / "insight.preview.private.json").write_text(
        json.dumps(card, ensure_ascii=False, indent=2)
    )
    lines = [
        "# Карточка на проверку — не опубликована",
        "",
        card["headline"],
        "",
        f"Компания: {item.company_id}. Роль: {item.role}. Версия источника в PostgreSQL: {item.news_input_version_id}.",
        "",
        "Оценки для демонстрации: низкая уверенность; оценки влияния и релевантности — нулевые, некалиброванные. Они требуют согласования.",
        "",
    ]
    sections = [
        ("Что произошло", card["event"]["facts"]),
        ("Почему применимо и механизм", card["why_it_matters"]),
        ("Риски", card["risks"]),
        ("Возможности", card["opportunities"]),
        ("Вопросы для роли " + item.role, card["actions"]),
        ("Историческая позиция банка", card["bank_view"]),
    ]
    for title, claims in sections:
        lines.extend(["## " + title, ""])
        for claim in claims:
            lines.extend(
                [claim["text"], "", "Источники: " + ", ".join(claim["source_ids"]), ""]
            )
    lines.extend(
        [
            "## Ограничения",
            "",
            *["- " + gap for gap in card["data_gaps"]],
            "",
            "## Первоисточник",
            "",
            item.news.url,
            "",
        ]
    )
    (output / "REVIEW_CARD.md").write_text("\n".join(lines))
    return {
        "card_schema_valid": True,
        "candidate_id": candidate_id,
        "company_id": item.company_id,
        "role": item.role,
        "news_id": item.news.id,
        "pipeline_version": item.pipeline_version,
        "source_version": source_version,
        "postgres_news_version_id": item.news_input_version_id,
        "candidate_hash": fingerprint(candidate),
        "card_hash": fingerprint(card),
        "topic": candidate["ml_payload"]["event"]["event_type"],
        "verification_status": created["verification_status"],
        "human_approved": False,
        "output_dir": str(output),
        "review": str(output / "REVIEW_CARD.md"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-id", type=int, default=1)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    directory = args.output_dir or OUTPUT / "reviews" / str(args.candidate_id)
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        result = prepare(conn, args.candidate_id, output_dir=directory)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
