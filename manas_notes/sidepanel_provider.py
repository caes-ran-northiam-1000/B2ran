"""Bridge B2ran's local note store to the reusable NoteSidePanel package."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Sequence

from components.notesidepanel.core.enums import ScopeKind
from components.notesidepanel.core.note_item import NoteItem
from components.notesidepanel.core.protocols import Scope
from .models import Note
from .store import LocalStore


def _date(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return datetime.now().astimezone()


class B2ranNoteProvider:
    """NoteSidePanel provider backed by the app's existing per-note JSON store."""

    def __init__(self, store: LocalStore):
        self.store = store

    @staticmethod
    def _item(note: Note) -> NoteItem:
        return NoteItem(
            id=note.id, title=note.title, body=note.content,
            created=_date(note.created_at), modified=_date(note.updated_at),
            pinned=note.pinned, locked="locked" in note.tags,
            archived=note.archived, trashed=note.trashed,
            tags=tuple(note.tags),
            extra={"revision": note.revision, "comments": note.comments},
        )

    def list_notes(self, scope: Scope) -> Sequence[NoteItem]:
        notes = self.store.list_notes(include_trashed=True)
        if scope.kind is ScopeKind.TRASH:
            notes = [note for note in notes if note.trashed]
        elif scope.kind is ScopeKind.ARCHIVE:
            notes = [note for note in notes if note.archived and not note.trashed]
        elif scope.kind is ScopeKind.PINNED:
            notes = [note for note in notes if note.pinned and not note.archived and not note.trashed]
        else:
            notes = [note for note in notes if not note.archived and not note.trashed]
        return [self._item(note) for note in notes]

    def get_note(self, note_id: str) -> NoteItem | None:
        try:
            return self._item(self.store.get(note_id))
        except Exception:
            return None

    def create_note(self, scope: Scope) -> NoteItem:
        note = self.store.create("Untitled", "")
        if scope.kind is ScopeKind.PINNED:
            note.pinned = True
        elif scope.kind is ScopeKind.TAG and scope.value:
            note.tags = [scope.value]
        elif scope.kind is ScopeKind.ARCHIVE:
            note.archived = True
        return self._item(self.store.save(note))

    def _update_flags(self, note_id: str, **changes) -> NoteItem:
        note = self.store.get(note_id)
        for key, value in changes.items():
            setattr(note, key, value)
        return self._item(self.store.save(note))

    def update_note(self, item: NoteItem) -> NoteItem:
        note = self.store.get(item.id)
        note.title, note.content = item.title, item.body
        note.pinned, note.archived, note.trashed = item.pinned, item.archived, item.trashed
        note.tags = list(item.tags)
        return self._item(self.store.save(note))

    def rename_note(self, note_id: str, title: str) -> NoteItem:
        note = self.store.get(note_id)
        note.title = title.strip() or "Untitled"
        return self._item(self.store.save(note))

    def set_pinned(self, note_id: str, pinned: bool) -> NoteItem:
        return self._update_flags(note_id, pinned=pinned)

    def set_locked(self, note_id: str, locked: bool) -> NoteItem:
        note = self.store.get(note_id)
        note.tags = [tag for tag in note.tags if tag != "locked"]
        if locked:
            note.tags.append("locked")
        return self._item(self.store.save(note))

    def move_to_notebook(self, note_ids: Sequence[str], notebook_id: str | None) -> None:
        # B2ran does not currently have notebook storage; expose this as a tag move.
        for note_id in note_ids:
            note = self.store.get(note_id)
            note.tags = [tag for tag in note.tags if not tag.startswith("notebook:")]
            if notebook_id:
                note.tags.append("notebook:" + notebook_id)
            self.store.save(note)

    def duplicate_note(self, note_id: str) -> NoteItem:
        source = self.store.get(note_id)
        clone = self.store.create((source.title or "Untitled") + " copy", source.content)
        clone.tags = list(source.tags)
        clone.pinned = False
        clone.archived = clone.trashed = False
        return self._item(self.store.save(clone))

    def trash_notes(self, note_ids: Sequence[str]) -> None:
        for note_id in note_ids:
            self._update_flags(note_id, trashed=True)

    def restore_notes(self, note_ids: Sequence[str]) -> None:
        for note_id in note_ids:
            self._update_flags(note_id, trashed=False)

    def purge_notes(self, note_ids: Sequence[str]) -> None:
        for note_id in note_ids:
            self.store.delete(note_id)

    def reorder(self, ordered_ids: Sequence[str]) -> None:
        # The app sorts by pin and title/updated time; manual order is unsupported.
        return None
