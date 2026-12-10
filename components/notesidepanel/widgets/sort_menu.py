from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMenu, QToolButton, QWidget

from ..core.enums import Density, SortMode
from ..core.options import PanelOptions
from .header_bar import IconToolButton

_SORT_LABELS = (
    (SortMode.MODIFIED, "Date modified"),
    (SortMode.CREATED, "Date created"),
    (SortMode.TITLE, "Title"),
    (SortMode.MANUAL, "Manual"),
)
_DENSITY_LABELS = ((Density.COMFORTABLE, "Comfortable"), (Density.COMPACT, "Compact"))
_PREVIEW_LABELS = ((0, "None"), (1, "1 line"), (2, "2 lines"), (3, "3 lines"))


class SortMenu(QMenu):
    """Sort order and list view options. Edits a PanelOptions and emits the new copy.

    `sync()` updates the check marks from outside and never emits.
    """

    optionsChanged = Signal(object)         # PanelOptions

    def __init__(self, options: PanelOptions, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._options = options
        self._build()
        self.sync(options)

    # ---- construction -------------------------------------------------
    def _choice(self, menu: QMenu, group: QActionGroup, text: str, data) -> QAction:
        act = QAction(text, self)
        act.setCheckable(True)
        act.setData(data)
        group.addAction(act)
        menu.addAction(act)
        return act

    def _toggle(self, text: str, field: str) -> QAction:
        act = QAction(text, self)
        act.setCheckable(True)
        act.triggered.connect(lambda checked=False, f=field: self._apply(**{f: bool(checked)}))
        self.addAction(act)
        return act

    def _build(self) -> None:
        self.addSection("Sort by")
        self._sort_group = QActionGroup(self)
        self._sort_actions = {
            mode: self._choice(self, self._sort_group, label, mode.name)
            for mode, label in _SORT_LABELS
        }
        self._sort_group.triggered.connect(self._on_sort)

        self.addSection("Order")
        self._order_group = QActionGroup(self)
        self._order_actions = (
            self._choice(self, self._order_group, "", True),
            self._choice(self, self._order_group, "", False),
        )
        self._order_group.triggered.connect(self._on_order)

        self.addSection("View")
        density_menu = self.addMenu("Density")
        self._density_group = QActionGroup(self)
        self._density_actions = {
            d: self._choice(density_menu, self._density_group, label, d.name)
            for d, label in _DENSITY_LABELS
        }
        self._density_group.triggered.connect(lambda a: self._apply(density=Density[a.data()]))

        preview_menu = self.addMenu("Preview")
        self._preview_group = QActionGroup(self)
        self._preview_actions = {
            n: self._choice(preview_menu, self._preview_group, label, n)
            for n, label in _PREVIEW_LABELS
        }
        self._preview_group.triggered.connect(lambda a: self._apply(preview_lines=int(a.data())))

        self.addSeparator()
        self._show_date = self._toggle("Show dates", "show_date")
        self._show_tags = self._toggle("Show tags", "show_tags")
        self._group_date = self._toggle("Group by date", "group_by_date")
        self._pinned_first = self._toggle("Pinned notes on top", "pinned_first")

    # ---- state --------------------------------------------------------
    def options(self) -> PanelOptions:
        return self._options

    def sync(self, options: PanelOptions) -> None:
        self._options = o = options
        mode = o.default_sort
        self._sort_actions[mode].setChecked(True)

        first, second = self._order_actions
        if mode is SortMode.TITLE:
            first.setText("A to Z")
            first.setData(False)
            second.setText("Z to A")
            second.setData(True)
        else:
            first.setText("Newest first")
            first.setData(True)
            second.setText("Oldest first")
            second.setData(False)
        for act in (first, second):
            act.setChecked(bool(act.data()) == o.sort_descending)
            act.setEnabled(mode is not SortMode.MANUAL)

        self._density_actions[o.density].setChecked(True)
        preview = self._preview_actions.get(o.preview_lines)
        if preview is not None:
            preview.setChecked(True)
        else:
            self._preview_group.setExclusive(False)
            for act in self._preview_actions.values():
                act.setChecked(False)
            self._preview_group.setExclusive(True)

        self._show_date.setChecked(o.show_date)
        self._show_tags.setChecked(o.show_tags)
        self._group_date.setChecked(o.group_by_date)
        self._group_date.setEnabled(mode in (SortMode.MODIFIED, SortMode.CREATED))
        self._pinned_first.setChecked(o.pinned_first)
        self._pinned_first.setEnabled(mode is not SortMode.MANUAL)

    # ---- handlers -----------------------------------------------------
    def _on_sort(self, action: QAction) -> None:
        mode = SortMode[action.data()]
        self._apply(default_sort=mode, sort_descending=mode is not SortMode.TITLE)

    def _on_order(self, action: QAction) -> None:
        self._apply(sort_descending=bool(action.data()))

    def _apply(self, **changes) -> None:
        self._options = self._options.with_changes(**changes)
        self.sync(self._options)
        self.optionsChanged.emit(self._options)


class SortMenuButton(IconToolButton):
    """Toolbar button that pops up a SortMenu."""

    optionsChanged = Signal(object)

    def __init__(self, options: PanelOptions, parent: QWidget | None = None) -> None:
        super().__init__("sort", "Sort and view options", parent)
        self._menu = SortMenu(options, self)
        self.setMenu(self._menu)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._menu.optionsChanged.connect(self.optionsChanged)

    def set_options(self, options: PanelOptions) -> None:
        self._menu.sync(options)

    def sort_menu(self) -> SortMenu:
        return self._menu
