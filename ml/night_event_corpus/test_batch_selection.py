import json
from unittest.mock import Mock

import pytest

from .batch import Batch


def test_prod_batch_checks_exact_versions_before_enqueuing(tmp_path, monkeypatch):
    rows = [
        {"id": 1, "source_news_id": "source_a", "input_hash": "hash-a"},
        {"id": 5, "source_news_id": "source_b", "input_hash": "hash-b"},
    ]
    path = tmp_path / "selection.json"
    path.write_text(
        json.dumps({"database": "radar", "news_version_ids": [1, 5], "inputs": rows}),
        encoding="utf-8",
    )
    monkeypatch.setenv("NIGHT_TARGET_DATABASE", "radar")
    monkeypatch.setenv("NIGHT_INPUT_SELECTION_FILE", str(path))
    store = Mock()
    store.selected_publications.return_value = rows
    batch = Batch(store, "pipeline", "test-batch", tmp_path, 30)
    assert batch.ids == [1, 5]
    store.freeze_batch.assert_not_called()
    store.register_batch.assert_called_once_with("test-batch", "pipeline", [1, 5])
    store.enqueue_batch.assert_called_once_with("pipeline", [1, 5])

    store.reset_mock()
    store.selected_publications.return_value = [
        rows[0], {**rows[1], "input_hash": "different"}
    ]
    with pytest.raises(ValueError, match="batch_inputs_changed"):
        Batch(store, "pipeline", "test-batch", tmp_path, 30)
    store.enqueue_batch.assert_not_called()
