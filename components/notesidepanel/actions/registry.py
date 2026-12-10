from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Sequence

from ..core.enums import ActionId, ScopeKind
from ..core.note_item import NoteItem
from ..core.options import PanelOptions

_MAC = sys.platform == "darwin"
# Qt maps Ctrl to Cmd on macOS, so "Ctrl+Backspace" is Cmd+Backspace there.
_DELETE_KEYS: tuple[str, ...] = ("Ctrl+Backspace", "Delete", "Backspace") if _MAC else ("Delete",)

# Scopes where "New note" makes sense (the provider decides what that means).
_NO_CREATE = frozenset({ScopeKind.TRASH, ScopeKind.ARCHIVE})


@dataclass(frozen=True, slots=True)
class ActionSpec:
    """Static description of one panel action. Pure data, no Qt widgets."""

    id: ActionId
    label: str
    icon: str | None = None                 # a name from theme.icons
    group: int = 0                          # menu separators appear between groups
    shortcuts: tuple[str, ...] = ()         # portable key sequences, first one is displayed
    multi_label: str | None = None          # "{n}" template used when several notes are selected
    single_only: bool = False               # hidden unless exactly one note is selected
    danger: bool = False                    # drawn with a red icon
    in_normal: bool = True                  # offered in every scope except Trash
    in_trash: bool = False                  # offered in the Trash scope
    toggle_attr: str | None = None          # NoteItem flag this action flips ("pinned", ...)
    alt_label: str | None = None            # label once every selected note has the flag
    alt_icon: str | None = None


SPECS: tuple[ActionSpec, ...] = (
    ActionSpec(ActionId.OPEN_NEW_WINDOW, "Open in New Window", group=0, single_only=True),

    ActionSpec(ActionId.RESTORE, "Restore", "restore", group=0,
               in_normal=False, in_trash=True, multi_label="Restore {n} Notes"),

    ActionSpec(ActionId.PIN, "Pin", "pin", group=1, shortcuts=("Ctrl+Shift+P",),
               toggle_attr="pinned", alt_label="Unpin"),
    ActionSpec(ActionId.RENAME, "Rename", group=1, shortcuts=("F2",), single_only=True),
    ActionSpec(ActionId.DUPLICATE, "Duplicate", group=1, multi_label="Duplicate {n} Notes"),

    ActionSpec(ActionId.MOVE, "Move to…", "folder", group=2, multi_label="Move {n} Notes to…"),
    ActionSpec(ActionId.TAG, "Add Tags…", "tag", group=2),
    ActionSpec(ActionId.LOCK, "Lock", group=2, toggle_attr="locked", alt_label="Unlock"),

    ActionSpec(ActionId.EXPORT, "Export…", "export", group=3, in_trash=True,
               multi_label="Export {n} Notes…"),
    ActionSpec(ActionId.COPY_LINK, "Copy Link", group=3, single_only=True),
    ActionSpec(ActionId.COPY_TEXT, "Copy as Text", group=3, in_trash=True),
    ActionSpec(ActionId.SHARE, "Share…", group=3, single_only=True),

    ActionSpec(ActionId.ARCHIVE, "Archive", "archive", group=4,
               toggle_attr="archived", alt_label="Unarchive", alt_icon="restore"),

    # In the Trash scope the Delete key is routed to DELETE_FOREVER by panel.perform().
    ActionSpec(ActionId.DELETE, "Move to Trash", "trash", group=5, shortcuts=_DELETE_KEYS,
               danger=True, multi_label="Move {n} Notes to Trash"),
    ActionSpec(ActionId.DELETE_FOREVER, "Delete Permanently…", "trash", group=5,
               danger=True, in_normal=False, in_trash=True,
               multi_label="Delete {n} Notes Permanently…"),
)

_BY_ID: dict[ActionId, ActionSpec] = {s.id: s for s in SPECS}


def spec_for(action: ActionId) -> ActionSpec | None:
    return _BY_ID.get(action)


def default_shortcuts() -> dict[ActionId, tuple[str, ...]]:
    return {s.id: s.shortcuts for s in SPECS if s.shortcuts}


def can_create_in(scope_kind: ScopeKind) -> bool:
    return scope_kind not in _NO_CREATE


def available_specs(options: PanelOptions, scope_kind: ScopeKind, count: int) -> list[ActionSpec]:
    """Specs to offer for `count` selected notes, in menu order (stable within a group)."""
    in_trash = scope_kind is ScopeKind.TRASH
    out: list[ActionSpec] = []
    for spec in SPECS:
        if not options.allows(spec.id):
            continue
        if not (spec.in_trash if in_trash else spec.in_normal):
            continue
        if spec.single_only and count != 1:
            continue
        out.append(spec)
    out.sort(key=lambda s: s.group)
    return out


def _flipped(spec: ActionSpec, notes: Sequence[NoteItem]) -> bool:
    return bool(spec.toggle_attr) and bool(notes) and all(
        getattr(n, spec.toggle_attr) for n in notes)


def label_for(spec: ActionSpec, notes: Sequence[NoteItem]) -> str:
    """Menu text for the current selection ("Unpin", "Move 3 Notes to Trash", ...)."""
    n = len(notes)
    base = spec.alt_label if (_flipped(spec, notes) and spec.alt_label) else spec.label
    if n > 1:
        if spec.toggle_attr:
            return f"{base} {n} Notes"
        if spec.multi_label:
            return spec.multi_label.format(n=n)
    return base


def icon_for(spec: ActionSpec, notes: Sequence[NoteItem]) -> str | None:
    if _flipped(spec, notes) and spec.alt_icon:
        return spec.alt_icon
    return spec.icon
