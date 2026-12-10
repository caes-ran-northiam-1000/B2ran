from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence, runtime_checkable

from .enums import ScopeKind
from .note_item import NoteItem


@dataclass(frozen=True, slots=True)
class Scope:
    """What the list is currently showing."""

    kind: ScopeKind = ScopeKind.ALL
    value: str | None = None     # notebook id or tag name when relevant
    label: str = "All Notes"

    @classmethod
    def all(cls) -> "Scope":
        return cls(ScopeKind.ALL, None, "All Notes")

    @classmethod
    def trash(cls) -> "Scope":
        return cls(ScopeKind.TRASH, None, "Trash")


@runtime_checkable
class NoteProvider(Protocol):
    """Contract a host app implements to back the panel with real storage.

    The panel never imports storage code. It calls these methods and
    reflects the results. Every method may be implemented synchronously;
    hosts with slow storage can wrap them in their own worker layer.
    """

    def list_notes(self, scope: Scope) -> Sequence[NoteItem]: ...

    def get_note(self, note_id: str) -> NoteItem | None: ...

    def create_note(self, scope: Scope) -> NoteItem: ...

    def update_note(self, note: NoteItem) -> NoteItem: ...

    def rename_note(self, note_id: str, title: str) -> NoteItem: ...

    def set_pinned(self, note_id: str, pinned: bool) -> NoteItem: ...

    def set_locked(self, note_id: str, locked: bool) -> NoteItem: ...

    def move_to_notebook(self, note_ids: Sequence[str], notebook_id: str | None) -> None: ...

    def duplicate_note(self, note_id: str) -> NoteItem: ...

    def trash_notes(self, note_ids: Sequence[str]) -> None: ...

    def restore_notes(self, note_ids: Sequence[str]) -> None: ...

    def purge_notes(self, note_ids: Sequence[str]) -> None: ...

    def reorder(self, ordered_ids: Sequence[str]) -> None: ...
