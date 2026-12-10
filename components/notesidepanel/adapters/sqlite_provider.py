from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Sequence

from ..core.enums import ScopeKind, SyncState
from ..core.note_item import NoteItem
from ..core.protocols import Scope
from .memory_provider import RECENT_LIMIT, new_note_for_scope

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    modified REAL NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,
    locked INTEGER NOT NULL DEFAULT 0,
    archived INTEGER NOT NULL DEFAULT 0,
    trashed INTEGER NOT NULL DEFAULT 0,
    has_attachments INTEGER NOT NULL DEFAULT 0,
    checklist_done INTEGER NOT NULL DEFAULT 0,
    checklist_total INTEGER NOT NULL DEFAULT 0,
    sync_state TEXT NOT NULL DEFAULT 'LOCAL',
    notebook_id TEXT,
    color TEXT,
    icon TEXT,
    thumbnail_path TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0,
    extra TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_notes_state ON notes(trashed, archived, sort_order);
CREATE INDEX IF NOT EXISTS idx_notes_notebook ON notes(notebook_id);
CREATE TABLE IF NOT EXISTS note_tags (
    note_id TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    pos INTEGER NOT NULL,
    tag TEXT NOT NULL COLLATE NOCASE,
    PRIMARY KEY (note_id, pos)
);
CREATE INDEX IF NOT EXISTS idx_tags_tag ON note_tags(tag);
"""

_COLS = ("id", "title", "body", "created", "modified", "pinned", "locked", "archived", "trashed",
         "has_attachments", "checklist_done", "checklist_total", "sync_state", "notebook_id",
         "color", "icon", "thumbnail_path", "sort_order", "extra")
_INSERT = f"INSERT INTO notes ({', '.join(_COLS)}) VALUES ({', '.join('?' * len(_COLS))})"
_UPDATE = ("UPDATE notes SET title=?, body=?, modified=?, pinned=?, locked=?, archived=?, trashed=?, "
           "has_attachments=?, checklist_done=?, checklist_total=?, sync_state=?, notebook_id=?, "
           "color=?, icon=?, thumbnail_path=?, extra=? WHERE id=?")


def _dt(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, timezone.utc)


def _state(name: str) -> SyncState:
    try:
        return SyncState[name]
    except KeyError:
        return SyncState.LOCAL


def _extra(raw: str | None) -> dict:
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _values(n: NoteItem) -> tuple:
    return (n.id, n.title, n.body, n.created.timestamp(), n.modified.timestamp(),
            int(n.pinned), int(n.locked), int(n.archived), int(n.trashed),
            int(n.has_attachments), n.checklist_done, n.checklist_total, n.sync_state.name,
            n.notebook_id, n.color, n.icon, n.thumbnail_path, n.sort_order,
            json.dumps(n.extra, default=str))


def _to_note(row: sqlite3.Row, tags: tuple[str, ...]) -> NoteItem:
    return NoteItem(
        id=row["id"], title=row["title"], body=row["body"],
        created=_dt(row["created"]), modified=_dt(row["modified"]),
        pinned=bool(row["pinned"]), locked=bool(row["locked"]),
        archived=bool(row["archived"]), trashed=bool(row["trashed"]),
        has_attachments=bool(row["has_attachments"]),
        checklist_done=row["checklist_done"], checklist_total=row["checklist_total"],
        sync_state=_state(row["sync_state"]), tags=tags, notebook_id=row["notebook_id"],
        color=row["color"], icon=row["icon"], thumbnail_path=row["thumbnail_path"],
        sort_order=row["sort_order"], extra=_extra(row["extra"]),
    )


def _where(scope: Scope) -> tuple[str, list]:
    kind = scope.kind
    if kind is ScopeKind.TRASH:
        return "trashed = 1", []
    if kind is ScopeKind.ARCHIVE:
        return "trashed = 0 AND archived = 1", []
    live = "trashed = 0 AND archived = 0"
    if kind is ScopeKind.PINNED:
        return f"{live} AND pinned = 1", []
    if kind is ScopeKind.NOTEBOOK:
        if scope.value is None:
            return f"{live} AND notebook_id IS NULL", []
        return f"{live} AND notebook_id = ?", [scope.value]
    if kind is ScopeKind.TAG:
        return f"{live} AND id IN (SELECT note_id FROM note_tags WHERE tag = ?)", [scope.value or ""]
    return live, []


class SqliteProvider:
    """SQLite-backed NoteProvider using only the standard library.

    Thread-safe (one connection behind a lock). Tags live in their own table, so tag
    scopes are indexed; tag matching is case-insensitive for ASCII only.
    `list_notes` loads full bodies (the panel needs them for snippets and search), so
    for tens of thousands of long notes, write a provider that keeps bodies in a cache.
    Ordering and `reorder()` follow the same rules as `MemoryProvider`.
    Usable as a context manager.
    """

    def __init__(self, path: str | Path = ":memory:") -> None:
        memory = str(path) == ":memory:"
        if not memory:
            Path(path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(":memory:" if memory else str(Path(path).expanduser()),
                                   check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        if not memory:
            self._db.execute("PRAGMA journal_mode = WAL")
        self._migrate()

    def _migrate(self) -> None:
        with self._lock, self._db:
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(f"database schema v{version} is newer than this package (v{SCHEMA_VERSION})")
            if version < 1:
                self._db.executescript(_SCHEMA)
                self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def __enter__(self) -> "SqliteProvider":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ---- helpers ------------------------------------------------------
    def _tags_for(self, ids: Sequence[str]) -> dict[str, tuple[str, ...]]:
        out: dict[str, list[str]] = {}
        for start in range(0, len(ids), 500):
            chunk = list(ids[start:start + 500])
            marks = ",".join("?" * len(chunk))
            for row in self._db.execute(
                    f"SELECT note_id, tag FROM note_tags WHERE note_id IN ({marks}) ORDER BY note_id, pos", chunk):
                out.setdefault(row["note_id"], []).append(row["tag"])
        return {k: tuple(v) for k, v in out.items()}

    def _set_tags(self, note_id: str, tags: Iterable[str]) -> None:
        self._db.execute("DELETE FROM note_tags WHERE note_id = ?", (note_id,))
        seen: set[str] = set()
        rows: list[tuple[str, int, str]] = []
        for tag in tags:
            tag = tag.strip()
            if tag and tag.casefold() not in seen:
                seen.add(tag.casefold())
                rows.append((note_id, len(rows), tag))
        self._db.executemany("INSERT INTO note_tags (note_id, pos, tag) VALUES (?, ?, ?)", rows)

    def _get(self, note_id: str) -> NoteItem | None:
        row = self._db.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return None if row is None else _to_note(row, self._tags_for([note_id]).get(note_id, ()))

    def _require(self, note_id: str) -> NoteItem:
        note = self._get(note_id)
        if note is None:
            raise KeyError(f"unknown note id: {note_id}")
        return note

    def _update_one(self, sql: str, args: tuple, note_id: str) -> NoteItem:
        with self._lock, self._db:
            if self._db.execute(sql, args).rowcount == 0:
                raise KeyError(f"unknown note id: {note_id}")
            return self._require(note_id)

    # ---- seeding ------------------------------------------------------
    def add(self, note: NoteItem) -> NoteItem:
        """Insert a note at the end of the manual order (replaces an existing id)."""
        with self._lock, self._db:
            last = self._db.execute("SELECT COALESCE(MAX(sort_order), -1) FROM notes").fetchone()[0]
            stored = note.with_changes(sort_order=last + 1)
            self._db.execute("DELETE FROM notes WHERE id = ?", (stored.id,))
            self._db.execute(_INSERT, _values(stored))
            self._set_tags(stored.id, stored.tags)
            return stored

    def add_many(self, notes: Iterable[NoteItem]) -> None:
        for note in notes:
            self.add(note)

    # ---- NoteProvider -------------------------------------------------
    def list_notes(self, scope: Scope) -> list[NoteItem]:
        where, args = _where(scope)
        sql = f"SELECT * FROM notes WHERE {where} ORDER BY sort_order, id"
        if scope.kind is ScopeKind.RECENT:
            sql = (f"SELECT * FROM (SELECT * FROM notes WHERE {where} ORDER BY modified DESC "
                   f"LIMIT {RECENT_LIMIT}) ORDER BY sort_order, id")
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
            tags = self._tags_for([r["id"] for r in rows])
        return [_to_note(r, tags.get(r["id"], ())) for r in rows]

    def get_note(self, note_id: str) -> NoteItem | None:
        with self._lock:
            return self._get(note_id)

    def create_note(self, scope: Scope) -> NoteItem:
        with self._lock, self._db:
            top = self._db.execute("SELECT COALESCE(MIN(sort_order), 1) - 1 FROM notes").fetchone()[0]
            note = new_note_for_scope(scope, top)
            self._db.execute(_INSERT, _values(note))
            self._set_tags(note.id, note.tags)
            return note

    def update_note(self, note: NoteItem) -> NoteItem:
        with self._lock, self._db:
            old = self._require(note.id)
            modified = (datetime.now(timezone.utc)
                        if (note.title, note.body, note.tags) != (old.title, old.body, old.tags)
                        else old.modified)
            n = note.with_changes(modified=modified)
            self._db.execute(_UPDATE, (
                n.title, n.body, n.modified.timestamp(),
                int(n.pinned), int(n.locked), int(n.archived), int(n.trashed),
                int(n.has_attachments), n.checklist_done, n.checklist_total,
                n.sync_state.name, n.notebook_id, n.color, n.icon, n.thumbnail_path,
                json.dumps(n.extra, default=str), n.id))
            self._set_tags(n.id, n.tags)
            return self._require(n.id)

    def rename_note(self, note_id: str, title: str) -> NoteItem:
        return self._update_one("UPDATE notes SET title = ?, modified = ? WHERE id = ?",
                                (title.strip(), datetime.now(timezone.utc).timestamp(), note_id), note_id)

    def set_pinned(self, note_id: str, pinned: bool) -> NoteItem:
        return self._update_one("UPDATE notes SET pinned = ? WHERE id = ?", (int(pinned), note_id), note_id)

    def set_locked(self, note_id: str, locked: bool) -> NoteItem:
        return self._update_one("UPDATE notes SET locked = ? WHERE id = ?", (int(locked), note_id), note_id)

    def move_to_notebook(self, note_ids: Sequence[str], notebook_id: str | None) -> None:
        with self._lock, self._db:
            self._db.executemany("UPDATE notes SET notebook_id = ? WHERE id = ?",
                                 [(notebook_id, i) for i in note_ids])

    def duplicate_note(self, note_id: str) -> NoteItem:
        with self._lock, self._db:
            src = self._require(note_id)
            self._db.execute("UPDATE notes SET sort_order = sort_order + 1 WHERE sort_order > ?",
                             (src.sort_order,))
            now = datetime.now(timezone.utc)
            copy = src.with_changes(
                id=uuid.uuid4().hex, title=f"{src.title or src.display_title} copy",
                created=now, modified=now, pinned=False, trashed=False, archived=False,
                sync_state=SyncState.LOCAL, sort_order=src.sort_order + 1, extra=dict(src.extra))
            self._db.execute(_INSERT, _values(copy))
            self._set_tags(copy.id, copy.tags)
            return copy

    def _set_trashed(self, note_ids: Sequence[str], value: int) -> None:
        with self._lock, self._db:
            self._db.executemany("UPDATE notes SET trashed = ? WHERE id = ?", [(value, i) for i in note_ids])

    def trash_notes(self, note_ids: Sequence[str]) -> None:
        self._set_trashed(note_ids, 1)

    def restore_notes(self, note_ids: Sequence[str]) -> None:
        self._set_trashed(note_ids, 0)

    def purge_notes(self, note_ids: Sequence[str]) -> None:
        with self._lock, self._db:
            self._db.executemany("DELETE FROM notes WHERE id = ?", [(i,) for i in note_ids])

    def reorder(self, ordered_ids: Sequence[str]) -> None:
        with self._lock, self._db:
            found: list[str] = []
            slots: list[int] = []
            for note_id in dict.fromkeys(ordered_ids):
                row = self._db.execute("SELECT sort_order FROM notes WHERE id = ?", (note_id,)).fetchone()
                if row is not None:
                    found.append(note_id)
                    slots.append(row[0])
            slots.sort()
            self._db.executemany("UPDATE notes SET sort_order = ? WHERE id = ?", list(zip(slots, found)))
