from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any

from .enums import SyncState


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True, slots=True)
class NoteItem:
    """Immutable view-model of a note. The host owns the real storage.

    Use `with_changes()` to produce modified copies.
    """

    id: str
    title: str = ""
    body: str = ""
    created: datetime = field(default_factory=_now)
    modified: datetime = field(default_factory=_now)

    pinned: bool = False
    locked: bool = False
    archived: bool = False
    trashed: bool = False

    has_attachments: bool = False
    checklist_done: int = 0
    checklist_total: int = 0

    sync_state: SyncState = SyncState.LOCAL
    tags: tuple[str, ...] = ()
    notebook_id: str | None = None

    color: str | None = None            # "#RRGGBB" accent, optional
    icon: str | None = None             # emoji or icon name, optional
    thumbnail_path: str | None = None
    sort_order: int = 0                 # used by SortMode.MANUAL

    extra: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)

    # ---- construction -------------------------------------------------
    @classmethod
    def new(cls, title: str = "", body: str = "", **kwargs: Any) -> "NoteItem":
        return cls(id=uuid.uuid4().hex, title=title, body=body, **kwargs)

    def with_changes(self, **changes: Any) -> "NoteItem":
        return replace(self, **changes)

    # ---- derived values ----------------------------------------------
    @property
    def display_title(self) -> str:
        """Explicit title, else the first non-empty body line, else a placeholder."""
        if self.title.strip():
            return self.title.strip()
        for line in self.body.splitlines():
            stripped = line.strip().lstrip("#>-*• ").strip()
            if stripped:
                return stripped
        return "Untitled"

    @property
    def has_checklist(self) -> bool:
        return self.checklist_total > 0

    @property
    def is_conflicted(self) -> bool:
        return self.sync_state is SyncState.CONFLICT
