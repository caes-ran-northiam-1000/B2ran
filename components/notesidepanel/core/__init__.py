"""Core data and contracts.

Qt-specific item roles and MIME helpers are imported lazily so the data types
remain lightweight for storage adapters and command-line tooling.
"""
from __future__ import annotations

from .enums import ActionId, DateMode, Density, ScopeKind, SortMode, SyncState
from .note_item import NoteItem
from .options import PanelOptions
from .protocols import NoteProvider, Scope

_QT_EXPORTS = {
    "MIME_TYPE": "mime",
    "decode_note_ids": "mime",
    "encode_note_ids": "mime",
    "has_note_ids": "mime",
    "NoteRole": "roles",
}

__all__ = [
    "ActionId", "DateMode", "Density", "ScopeKind", "SortMode", "SyncState",
    "NoteItem", "PanelOptions", "NoteProvider", "Scope",
    "MIME_TYPE", "decode_note_ids", "encode_note_ids", "has_note_ids", "NoteRole",
]


def __getattr__(name: str):
    module = _QT_EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    if module == "mime":
        from . import mime
        return getattr(mime, name)
    from .roles import NoteRole
    return NoteRole
