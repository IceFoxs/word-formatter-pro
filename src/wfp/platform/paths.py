"""Shared output path helpers (never overwrite existing output files)."""

from __future__ import annotations

from pathlib import Path
from typing import Union


def unique_output_path(directory: Union[str, Path], stem: str, extension: str = ".docx") -> Path:
    """Return a non-existing path in *directory*: ``stem.docx``, ``stem_1.docx``, ..."""
    folder = Path(directory)
    candidate = folder / f"{stem}{extension}"
    index = 1
    while candidate.exists():
        candidate = folder / f"{stem}_{index}{extension}"
        index += 1
    return candidate
