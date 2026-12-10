from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Iterable, Sequence

from ..core.enums import ScopeKind, SyncState
from ..core.note_item import NoteItem
from ..core.protocols import Scope

RECENT_LIMIT = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


def in_scope(note: NoteItem, scope: Scope) -> bool:
    """Scope rules shared by the adapters (and handy for your own provider)."""
    kind = scope.kind
    if kind is ScopeKind.TRASH:
        return note.trashed
    if note.trashed:
        return False
    if kind is ScopeKind.ARCHIVE:
        return note.archived
    if note.archived:
        return False
    if kind is ScopeKind.PINNED:
        return note.pinned
    if kind is ScopeKind.NOTEBOOK:
        return note.notebook_id == scope.value
    if kind is ScopeKind.TAG:
        wanted = (scope.value or "").casefold()
        return any(t.casefold() == wanted for t in note.tags)
    return True                     # ALL, RECENT (trimmed by the provider)


def new_note_for_scope(scope: Scope, sort_order: int = 0) -> NoteItem:
    """A blank note that belongs in `scope` (right notebook, tag or pin state)."""
    return NoteItem.new(
        notebook_id=scope.value if scope.kind is ScopeKind.NOTEBOOK else None,
        tags=(scope.value,) if scope.kind is ScopeKind.TAG and scope.value else (),
        pinned=scope.kind is ScopeKind.PINNED,
        sort_order=sort_order,
    )


class MemoryProvider:
    """In-memory NoteProvider for demos, tests and prototypes. Thread-safe.

    `sort_order` is owned by the provider: new notes go first, duplicates sit right
    after their source, and `reorder()` refills the slots the given ids occupy
    (so reordering a filtered subset leaves every other note where it was).
    """

    def __init__(self, notes: Iterable[NoteItem] = ()) -> None:
        self._lock = threading.RLock()
        self._notes: dict[str, NoteItem] = {}
        for note in notes:
            self.add(note)

    # ---- seeding and inspection ---------------------------------------
    def add(self, note: NoteItem) -> NoteItem:
        """Insert a note at the end of the manual order, keeping everything else as given."""
        with self._lock:
            last = max((n.sort_order for n in self._notes.values()), default=-1)
            stored = note.with_changes(sort_order=last + 1)
            self._notes[stored.id] = stored
            return stored

    def count(self) -> int:
        with self._lock:
            return len(self._notes)

    __len__ = count

    def clear(self) -> None:
        with self._lock:
            self._notes.clear()

    def _require(self, note_id: str) -> NoteItem:
        try:
            return self._notes[note_id]
        except KeyError:
            raise KeyError(f"unknown note id: {note_id}") from None

    # ---- NoteProvider -------------------------------------------------
    def list_notes(self, scope: Scope) -> list[NoteItem]:
        with self._lock:
            hits = [n for n in self._notes.values() if in_scope(n, scope)]
        if scope.kind is ScopeKind.RECENT:
            hits = sorted(hits, key=lambda n: n.modified, reverse=True)[:RECENT_LIMIT]
        return sorted(hits, key=lambda n: (n.sort_order, n.id))

    def get_note(self, note_id: str) -> NoteItem | None:
        with self._lock:
            return self._notes.get(note_id)

    def create_note(self, scope: Scope) -> NoteItem:
        with self._lock:
            top = min((n.sort_order for n in self._notes.values()), default=1) - 1
            note = new_note_for_scope(scope, top)
            self._notes[note.id] = note
            return note

    def update_note(self, note: NoteItem) -> NoteItem:
        with self._lock:
            old = self._require(note.id)
            changes: dict = {"created": old.created, "sort_order": old.sort_order}
            if (note.title, note.body, note.tags) != (old.title, old.body, old.tags):
                changes["modified"] = _now()
            stored = note.with_changes(**changes)
            self._notes[note.id] = stored
            return stored

    def rename_note(self, note_id: str, title: str) -> NoteItem:
        with self._lock:
            stored = self._require(note_id).with_changes(title=title.strip(), modified=_now())
            self._notes[note_id] = stored
            return stored

    def _set(self, note_id: str, **changes) -> NoteItem:
        with self._lock:
            stored = self._require(note_id).with_changes(**changes)
            self._notes[note_id] = stored
            return stored

    def set_pinned(self, note_id: str, pinned: bool) -> NoteItem:
        return self._set(note_id, pinned=pinned)

    def set_locked(self, note_id: str, locked: bool) -> NoteItem:
        return self._set(note_id, locked=locked)

    def move_to_notebook(self, note_ids: Sequence[str], notebook_id: str | None) -> None:
        with self._lock:
            for note_id in note_ids:
                if note_id in self._notes:
                    self._notes[note_id] = self._notes[note_id].with_changes(notebook_id=notebook_id)

    def duplicate_note(self, note_id: str) -> NoteItem:
        with self._lock:
            src = self._require(note_id)
            for nid, n in list(self._notes.items()):
                if n.sort_order > src.sort_order:
                    self._notes[nid] = n.with_changes(sort_order=n.sort_order + 1)
            now = _now()
            copy = src.with_changes(
                id=uuid.uuid4().hex, title=f"{src.title or src.display_title} copy",
                created=now, modified=now, pinned=False, trashed=False, archived=False,
                sync_state=SyncState.LOCAL, sort_order=src.sort_order + 1, extra=dict(src.extra))
            self._notes[copy.id] = copy
            return copy

    def trash_notes(self, note_ids: Sequence[str]) -> None:
        with self._lock:
            for note_id in note_ids:
                if note_id in self._notes:
                    self._notes[note_id] = self._notes[note_id].with_changes(trashed=True)

    def restore_notes(self, note_ids: Sequence[str]) -> None:
        with self._lock:
            for note_id in note_ids:
                if note_id in self._notes:
                    self._notes[note_id] = self._notes[note_id].with_changes(trashed=False)

    def purge_notes(self, note_ids: Sequence[str]) -> None:
        with self._lock:
            for note_id in note_ids:
                self._notes.pop(note_id, None)

    def reorder(self, ordered_ids: Sequence[str]) -> None:
        with self._lock:
            ids = [i for i in dict.fromkeys(ordered_ids) if i in self._notes]
            slots = sorted(self._notes[i].sort_order for i in ids)
            for note_id, slot in zip(ids, slots):
                self._notes[note_id] = self._notes[note_id].with_changes(sort_order=slot)


def demo_notes() -> list[NoteItem]:
    """A varied set of notes: pinned, locked, checklist, attachments, tags, conflict, archived, trashed."""
    now = _now()

    def ago(**kw) -> datetime:
        return now - timedelta(**kw)

    return [
        NoteItem.new("Welcome to NoteSidePanel",
                     "# Welcome\n\nThis is a **demo** note. Try searching, sorting and pinning.\n\n"
                     "- Right-click for actions\n- Press Space for a quick look",
                     pinned=True, tags=("guide",), modified=ago(minutes=5), created=ago(days=30)),
        NoteItem.new("Project ideas", "A reading tracker, a tiny budget app, a markdown blog.",
                     pinned=True, color="#E8A317", icon="💡", tags=("work",),
                     modified=ago(hours=2), created=ago(days=20)),
        NoteItem.new("Groceries", "- [x] Eggs\n- [x] Rice\n- [ ] Tomatoes\n- [ ] Coffee\n- [ ] Lentils",
                     checklist_done=2, checklist_total=5, tags=("home",),
                     modified=ago(hours=3), created=ago(days=1)),
        NoteItem.new("Meeting notes: Q4 planning",
                     "## Agenda\n\n1. Roadmap\n2. Hiring\n3. Budget\n\nAction items go here.",
                     tags=("work",), modified=ago(hours=26), created=ago(days=3)),
        NoteItem.new("Trip to Pokhara", "Lakeside, Sarangkot sunrise, paragliding if the weather holds.",
                     has_attachments=True, tags=("travel",), notebook_id="personal",
                     modified=ago(days=4), created=ago(days=15)),
        NoteItem.new("Bank details", "Hidden while locked.", locked=True,
                     modified=ago(days=9), created=ago(days=60)),
        NoteItem.new("", "Call the plumber about the kitchen tap.\nAsk about the water heater too.",
                     sync_state=SyncState.PENDING, modified=ago(days=2), created=ago(days=2)),
        NoteItem.new("Recipe: dal bhat", "Lentils, rice, seasonal vegetables and a good pickle.",
                     tags=("home", "recipes"), notebook_id="personal",
                     modified=ago(days=12), created=ago(days=40)),
        NoteItem.new("Draft: blog post", "Two versions of this exist after the last sync.",
                     sync_state=SyncState.CONFLICT, tags=("work",),
                     modified=ago(days=6), created=ago(days=8)),
        NoteItem.new("Old plans", "Kept for reference.", archived=True,
                     modified=ago(days=90), created=ago(days=120)),
        NoteItem.new("Scratch", "Scrap paper.", trashed=True,
                     modified=ago(days=1), created=ago(days=1)),
    ]
