from __future__ import annotations

from PySide6.QtCore import Qt


class NoteRole:
    """Custom item data roles used by the model, proxy and delegate.

    Plain ints (not an Enum) so they can be passed straight to Qt APIs.
    """

    _BASE = int(Qt.ItemDataRole.UserRole) + 100

    NoteRole = _BASE            # the full NoteItem
    IdRole = _BASE + 1
    TitleRole = _BASE + 2
    SnippetRole = _BASE + 3
    BodyRole = _BASE + 4
    CreatedRole = _BASE + 5
    ModifiedRole = _BASE + 6
    PinnedRole = _BASE + 7
    LockedRole = _BASE + 8
    AttachmentRole = _BASE + 9
    ChecklistRole = _BASE + 10  # (done, total)
    SyncStateRole = _BASE + 11
    TagsRole = _BASE + 12
    ColorRole = _BASE + 13
    IconRole = _BASE + 14
    ThumbnailRole = _BASE + 15
    SortOrderRole = _BASE + 16
    SectionRole = _BASE + 17    # group header label for this row
    IsHeaderRole = _BASE + 18   # True if row is a section header
    SearchTermRole = _BASE + 19 # current query, for highlight painting
