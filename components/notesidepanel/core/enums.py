from __future__ import annotations

from enum import Enum, auto


class SortMode(Enum):
    MODIFIED = auto()
    CREATED = auto()
    TITLE = auto()
    MANUAL = auto()


class DateMode(Enum):
    AUTO = auto()      # follow the sort mode (created when sorting by created)
    MODIFIED = auto()
    CREATED = auto()
    HIDDEN = auto()


class Density(Enum):
    COMPACT = auto()
    COMFORTABLE = auto()


class ScopeKind(Enum):
    ALL = auto()
    NOTEBOOK = auto()
    TAG = auto()
    PINNED = auto()
    RECENT = auto()
    ARCHIVE = auto()
    TRASH = auto()


class SyncState(Enum):
    LOCAL = auto()
    SYNCED = auto()
    PENDING = auto()
    ERROR = auto()
    CONFLICT = auto()


class ActionId(Enum):
    """Every action the panel can offer. Hosts enable a subset via PanelOptions."""
    OPEN_NEW_WINDOW = auto()
    PIN = auto()
    RENAME = auto()
    DUPLICATE = auto()
    MOVE = auto()
    TAG = auto()
    LOCK = auto()
    EXPORT = auto()
    COPY_LINK = auto()
    COPY_TEXT = auto()
    SHARE = auto()
    ARCHIVE = auto()
    DELETE = auto()
    RESTORE = auto()
    DELETE_FOREVER = auto()
