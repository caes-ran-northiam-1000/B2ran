"""Small helpers; the Qt debouncer is imported lazily."""
from __future__ import annotations

from .dates import format_absolute, format_note_date, to_local
from .text import (
    contains_all, elide, first_line, fold, matches, normalize_whitespace,
    strip_accents, tokenize,
)

__all__ = [
    "Debouncer", "format_absolute", "format_note_date", "to_local",
    "contains_all", "elide", "first_line", "fold", "matches",
    "normalize_whitespace", "strip_accents", "tokenize",
]


def __getattr__(name: str):
    if name == "Debouncer":
        from .debounce import Debouncer
        return Debouncer
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
