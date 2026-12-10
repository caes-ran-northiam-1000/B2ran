"""NoteSidePanel: a modular, portable note list widget for PySide6."""
from __future__ import annotations

from typing import TYPE_CHECKING

from .core.enums import ActionId, DateMode, Density, ScopeKind, SortMode, SyncState
from .core.note_item import NoteItem
from .core.options import PanelOptions
from .core.protocols import NoteProvider, Scope

if TYPE_CHECKING:  # pragma: no cover
    from .widgets.note_side_panel import NoteSidePanel

__version__ = "0.1.0"

__all__ = [
    "NoteSidePanel", "NoteItem", "PanelOptions", "NoteProvider", "Scope",
    "ActionId", "DateMode", "Density", "ScopeKind", "SortMode", "SyncState",
    "__version__",
]


def __getattr__(name: str):
    if name == "NoteSidePanel":
        from .widgets.note_side_panel import NoteSidePanel
        return NoteSidePanel
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
