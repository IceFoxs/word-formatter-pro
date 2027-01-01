"""Shared output path helpers (never overwrite existing output files)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Union

_FORMATTED_SUFFIX = "_formatted"
_FORMATTED_SUFFIX_RE = re.compile(r"_formatted(?:_\d+)?$", re.IGNORECASE)


def unique_output_path(directory: Union[str, Path], stem: str, extension: str = ".docx") -> Path:
    """Return a non-existing path in *directory*: ``stem.docx``, ``stem_1.docx``, ..."""
    folder = Path(directory)
    candidate = folder / f"{stem}{extension}"
    index = 1
    while candidate.exists():
        candidate = folder / f"{stem}_{index}{extension}"
        index += 1
    return candidate


def formatted_output_stem(source_stem: str) -> str:
    """Build the output stem for *source_stem* without stacking ``_formatted``.

    Re-processing an already formatted file (``report_formatted.docx`` or
    ``report_formatted_1.docx``) yields ``report_formatted`` again; collisions
    are handled later by :func:`unique_output_path` (``report_formatted_1.docx``).
    """
    stem = source_stem
    while True:
        stripped = _FORMATTED_SUFFIX_RE.sub("", stem)
        if stripped == stem or not stripped:
            break
        stem = stripped
    return f"{stem}{_FORMATTED_SUFFIX}"
