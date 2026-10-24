"""Read restored Windows references without changing immutable artifact bytes."""

from pathlib import Path

from .corpus import ROOT


def raw_response_path(reference: str, *, root: Path = ROOT) -> Path:
    root = root.resolve()
    path = (root / reference.replace("\\", "/")).resolve()
    if not path.is_relative_to(root / "ml/.scratch"):
        raise ValueError("raw response outside local artifact directory")
    return path
