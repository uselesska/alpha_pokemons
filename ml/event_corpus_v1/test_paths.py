from pathlib import Path

import pytest

from .paths import raw_response_path


@pytest.mark.parametrize(
    "reference", ["ml/.scratch/run/attempt-1.json", r"ml\.scratch\run\attempt-1.json"]
)
def test_restored_response_can_be_read_without_rewriting_windows_reference(
    tmp_path, reference
):
    target = tmp_path / "ml/.scratch/run/attempt-1.json"
    target.parent.mkdir(parents=True)
    target.write_text('{"response":"saved"}')
    assert (
        raw_response_path(reference, root=tmp_path).read_text()
        == '{"response":"saved"}'
    )


@pytest.mark.parametrize(
    "reference",
    [
        "../outside.json",
        r"ml\.scratch\..\..\outside.json",
        "data/input.json",
        r"C:\folder\attempt.json",
    ],
)
def test_restored_response_cannot_escape_artifact_boundary(tmp_path, reference):
    with pytest.raises(ValueError, match="outside local artifact"):
        raw_response_path(reference, root=tmp_path)


def test_restored_response_rejects_symlink_escape(tmp_path):
    target = tmp_path / "ml/.scratch/link"
    target.parent.mkdir(parents=True)
    target.symlink_to(Path("/private/tmp"), target_is_directory=True)
    with pytest.raises(ValueError, match="outside local artifact"):
        raw_response_path("ml/.scratch/link/attempt.json", root=tmp_path)
