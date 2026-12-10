from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QModelIndex

from ..core.enums import DateMode, SortMode
from ..core.note_item import NoteItem
from ..core.roles import NoteRole as R

PINNED_LABEL = "Pinned"
OTHER_LABEL = "Notes"      # the group under "Pinned" when date grouping is off


def note_date(note: NoteItem, sort_mode: SortMode, date_mode: DateMode) -> datetime:
    """The date a row displays and groups by."""
    if date_mode is DateMode.CREATED:
        return note.created
    if date_mode is DateMode.MODIFIED:
        return note.modified
    return note.created if sort_mode is SortMode.CREATED else note.modified


def _local_date(dt: datetime):
    return (dt.astimezone() if dt.tzinfo else dt).date()


def section_label(when: datetime, now: datetime | None = None) -> str:
    now = now or datetime.now().astimezone()
    days = (_local_date(now) - _local_date(when)).days
    if days <= 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    if days <= 7:
        return "Previous 7 Days"
    if days <= 30:
        return "Previous 30 Days"
    d = _local_date(when)
    return d.strftime("%B") if d.year == _local_date(now).year else d.strftime("%B %Y")


def section_for(
    note: NoteItem,
    sort_mode: SortMode,
    date_mode: DateMode,
    pinned_first: bool,
    group_by_date: bool,
    now: datetime | None = None,
) -> str:
    """Header label for `note`, or "" when no headers should be shown."""
    pin_sections = pinned_first and sort_mode is not SortMode.MANUAL
    if pin_sections and note.pinned:
        return PINNED_LABEL
    if group_by_date and sort_mode in (SortMode.MODIFIED, SortMode.CREATED):
        return section_label(note_date(note, sort_mode, date_mode), now)
    return OTHER_LABEL if pin_sections else ""


def header_for(index: QModelIndex) -> str | None:
    """Label to draw above this row, or None if it continues the previous group."""
    if not index.isValid():
        return None
    label = index.data(R.SectionRole)
    if not label:
        return None
    row = index.row()
    if row == 0:
        # "Notes" with nothing pinned above it would be a pointless header
        return None if label == OTHER_LABEL else label
    previous = index.sibling(row - 1, 0).data(R.SectionRole)
    return label if label != previous else None
