from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    from ..widgets.note_side_panel import NoteSidePanel

_MODULES = ("undo", "drag_drop", "thumbnails", "quick_look", "saved_searches", "inline_rename")
_NAMES = {
    "UndoController": "undo", "UndoableProvider": "undo",
    "DragDropController": "drag_drop", "NoteDropFilter": "drag_drop",
    "ThumbnailController": "thumbnails",
    "QuickLookController": "quick_look",
    "SavedSearch": "saved_searches", "SavedSearchController": "saved_searches",
    "default_smart_filters": "saved_searches",
    "InlineRenameController": "inline_rename",
}

__all__ = ["install_all", *_MODULES, *_NAMES]


def __getattr__(name: str):
    # Lazy: importing the package never imports a feature you don't use.
    if name in _MODULES:
        return importlib.import_module(f".{name}", __name__)
    module = _NAMES.get(name)
    if module is not None:
        return getattr(importlib.import_module(f".{module}", __name__), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def install_all(
    panel: "NoteSidePanel", *, undo: bool = True, drag_drop: bool = True,
    thumbnails: bool = False, quick_look: bool = True,
    saved_searches: bool = True, inline_rename: bool = True,
) -> dict[str, Any]:
    """Install the selected features and return their controllers by name.

    Undo needs a provider and is skipped without one. Install it before anything
    else, because it swaps the panel's provider for a recording wrapper.
    Thumbnails are off by default: they need `NoteItem.thumbnail_path`.
    """
    out: dict[str, Any] = {}
    if undo and panel.provider is not None:
        from . import undo as _m
        out["undo"] = _m.install(panel)
    if drag_drop:
        from . import drag_drop as _m
        out["drag_drop"] = _m.install(panel)
    if inline_rename:
        from . import inline_rename as _m
        out["inline_rename"] = _m.install(panel)
    if quick_look:
        from . import quick_look as _m
        out["quick_look"] = _m.install(panel)
    if saved_searches:
        from . import saved_searches as _m
        out["saved_searches"] = _m.install(panel)
    if thumbnails:
        from . import thumbnails as _m
        out["thumbnails"] = _m.install(panel)
    return out
