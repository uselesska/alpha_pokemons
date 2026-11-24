import json

from ml.night_event_corpus.event_matching.__main__ import main
from ml.night_event_corpus.event_matching.test_matching import event


def test_frozen_offline_report_and_a_second_increment(tmp_path, monkeypatch):
    snapshot = tmp_path / "snapshot.json"
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    monkeypatch.delenv("DATABASE_URL", raising=False)
    snapshot.write_text(json.dumps([event("a"), event("b")]), encoding="utf-8")
    assert main(["report", "--input", str(snapshot), "--output", str(first)]) == 0
    snapshot.write_text(
        json.dumps([event("a"), event("b"), event("c")]), encoding="utf-8"
    )
    assert (
        main(
            [
                "report",
                "--input",
                str(snapshot),
                "--previous",
                str(first),
                "--output",
                str(second),
            ]
        )
        == 0
    )
    before, after = (
        json.loads(path.read_text(encoding="utf-8")) for path in (first, second)
    )
    assert before["decisions"][0] in after["decisions"]
    assert len(after["groups"][0]["members"]) == 3
    assert main(["report", "--input", str(snapshot), "--live"]) == 2
