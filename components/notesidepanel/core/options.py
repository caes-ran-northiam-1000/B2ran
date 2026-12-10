from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from .enums import ActionId, DateMode, Density, SortMode


def _default_actions() -> frozenset[ActionId]:
    return frozenset({
        ActionId.PIN, ActionId.RENAME, ActionId.DUPLICATE, ActionId.MOVE,
        ActionId.TAG, ActionId.LOCK, ActionId.EXPORT, ActionId.COPY_TEXT,
        ActionId.ARCHIVE, ActionId.DELETE, ActionId.RESTORE,
        ActionId.DELETE_FOREVER,
    })


@dataclass(frozen=True, slots=True)
class PanelOptions:
    """All look and behavior settings. Immutable; use `with_changes()`."""

    # appearance
    density: Density = Density.COMFORTABLE
    preview_lines: int = 2              # 0 hides the snippet
    show_date: bool = True
    date_mode: DateMode = DateMode.AUTO
    show_badges: bool = True
    show_tags: bool = False
    show_thumbnails: bool = False
    use_squircle: bool = True           # squircle selection and card shape
    corner_radius: int = 12

    # header
    header_title: str = "All Notes"
    show_count: bool = True
    show_new_button: bool = True
    show_search: bool = True
    show_sort_menu: bool = True
    show_filter_menu: bool = True

    # behavior
    default_sort: SortMode = SortMode.MODIFIED
    sort_descending: bool = True
    pinned_first: bool = True
    group_by_date: bool = False
    multi_select: bool = True
    inline_rename: bool = True
    confirm_delete: bool = False
    search_debounce_ms: int = 150
    search_in_body: bool = True

    # actions shown in the context menu and bound to shortcuts
    enabled_actions: frozenset[ActionId] = field(default_factory=_default_actions)

    # sizing
    min_width: int = 220
    default_width: int = 300
    max_width: int = 520
    collapsible: bool = True

    # persistence: QSettings group name; None disables saving
    settings_key: str | None = "NoteSidePanel"

    def with_changes(self, **changes: Any) -> "PanelOptions":
        return replace(self, **changes)

    def allows(self, action: ActionId) -> bool:
        return action in self.enabled_actions

    @property
    def row_padding(self) -> tuple[int, int]:
        """(horizontal, vertical) padding for the current density."""
        return (10, 6) if self.density is Density.COMPACT else (14, 10)
