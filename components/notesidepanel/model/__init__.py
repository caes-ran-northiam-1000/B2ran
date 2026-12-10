"""List-model package with Qt-heavy classes loaded only when requested."""
from __future__ import annotations

from .snippet import build_snippet, clean_markdown, count_checklist

_LAZY = {
    "OTHER_LABEL": "grouping", "PINNED_LABEL": "grouping", "header_for": "grouping",
    "note_date": "grouping", "section_for": "grouping", "section_label": "grouping",
    "NoteListModel": "note_list_model",
    "NoteFilterProxyModel": "proxy_model", "NoteFilters": "proxy_model",
}

__all__ = [
    "OTHER_LABEL", "PINNED_LABEL", "header_for", "note_date", "section_for", "section_label",
    "NoteListModel", "NoteFilterProxyModel", "NoteFilters",
    "build_snippet", "clean_markdown", "count_checklist",
]


def __getattr__(name: str):
    module = _LAZY.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from importlib import import_module
    return getattr(import_module(f".{module}", __name__), name)
