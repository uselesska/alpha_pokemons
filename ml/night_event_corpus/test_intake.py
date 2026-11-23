import csv
import json
import subprocess
import sys
from pathlib import Path

FIELDS = (
    "id",
    "source_id",
    "url",
    "title",
    "body",
    "published_at",
    "date_guessed",
    "text_origin",
)


def test_cli_routes_full_text_and_preserves_input(tmp_path):
    source = tmp_path / "news.csv"
    row = {
        "id": "test_0123456789ab",
        "source_id": "test",
        "url": "https://example.org/news",
        "title": "Сообщение",
        "body": "Подробности решения опубликованы ведомством. " * 9,
        "published_at": "2026-11-24T00:00:00+03:00",
        "date_guessed": "false",
        "text_origin": "article",
    }
    signal = dict(row, title="ЦБ повысил ключевую ставку")
    with source.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, FIELDS)
        writer.writeheader()
        writer.writerows(
            [
                signal,
                dict(row, date_guessed="missing"),
                dict(row, text_origin="feed_summary"),
                dict(row, body=" "),
                row,
                signal,
            ]
        )

    original = source.read_bytes()
    command = [sys.executable, "-m", "ml.night_event_corpus", str(source)]
    first = subprocess.check_output(command)
    assert first == subprocess.check_output(command)
    assert source.read_bytes() == original
    report = json.loads(first)
    assert report["schema_version"] == "night-corpus-intake/1"
    assert report["counts"] == {
        "invalid": 1,
        "quality_hold": 2,
        "extract": 2,
        "light_screen": 1,
    }
    records = report["records"]
    assert records[1]["record"] == 2
    assert records[1]["reasons"] == ["invalid_date_guessed"]
    assert records[2]["reasons"] == ["text_origin_not_full"]
    assert records[3]["reasons"] == ["prepared_body_too_short"]
    assert records[4]["reasons"] == ["no_fast_signal"]
    assert records[0]["source_version"] == records[5]["source_version"]
    assert records[0]["source_version"] != records[4]["source_version"]
    assert "Подробности решения" not in first.decode("utf-8")


def test_invalid_header_exits_without_partial_report(tmp_path):
    source = Path(tmp_path) / "news.csv"
    source.write_text("title,body\nHello,World\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "ml.night_event_corpus", str(source)],
        capture_output=True,
        check=False,
    )
    assert result.returncode == 2
    assert result.stdout == b""
    assert b"invalid_csv_header" in result.stderr


def test_fast_screen_requires_an_event_signal_in_context(tmp_path):
    source = tmp_path / "news.csv"
    filler = "Ведомство опубликовало материал на своём сайте. " * 7
    cases = [
        ("Инфляция: что это такое", filler, "light_screen"),
        ("Когда вырастет инфляция?", filler, "light_screen"),
        ("«Когда вырастет инфляция?»", filler, "light_screen"),
        (
            "Обновлён обзор",
            "«Когда вырастет инфляция на 3%?» " + filler,
            "light_screen",
        ),
        (
            "Сообщение",
            "Инфляция упоминалась ранее. Продажи выросли на 5%. " + filler,
            "light_screen",
        ),
        ("Россия возобновила поставки дизеля", filler, "extract"),
        ("МЭР повысило прогноз инфляции", filler, "extract"),
        ("Отозвана лицензия на банковские операции", filler, "extract"),
        ("Обновлён обзор", "Цены на нефть выросли на 3%. " + filler, "extract"),
        ("Обновлён обзор", "Инфляция выросла на 2 п. п. " + filler, "extract"),
        (
            "Обновлён обзор",
            "Цены на нефть выросли в 2026 году. " + filler,
            "light_screen",
        ),
        (
            "Обновлён обзор",
            filler * 10 + "Цены на нефть выросли на 3%.",
            "light_screen",
        ),
        ("Обзор. Цены на нефть. Продажи выросли.", filler, "light_screen"),
    ]
    with source.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, FIELDS)
        writer.writeheader()
        for number, (title, body, _) in enumerate(cases, 1):
            writer.writerow(
                {
                    "id": f"test_{number:012x}",
                    "source_id": "test",
                    "url": "https://example.org/news",
                    "title": title,
                    "body": body,
                    "published_at": "2026-11-24T00:00:00+03:00",
                    "date_guessed": "false",
                    "text_origin": "article",
                }
            )

    command = [sys.executable, "-m", "ml.night_event_corpus", str(source)]
    report = json.loads(subprocess.check_output(command))
    assert [row["route"] for row in report["records"]] == [
        route for _, _, route in cases
    ]
    assert report["routing_version"] == "night-corpus-routing/2"
