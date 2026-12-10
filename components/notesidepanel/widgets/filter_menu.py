from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, time, timedelta
from typing import Sequence

from PySide6.QtCore import QDate, QPointF, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QPainter, QPalette
from PySide6.QtWidgets import (
    QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QMenu, QToolButton, QWidget,
)

from ..model.proxy_model import NoteFilters
from .header_bar import IconToolButton

_PRESETS = (
    ("any", "Any time"),
    ("today", "Today"),
    ("7d", "Past 7 days"),
    ("30d", "Past 30 days"),
    ("1y", "Past year"),
    ("custom", "Custom range…"),
)
_PRESET_LABEL = dict(_PRESETS)


def _preset_range(key: str, now: datetime | None = None) -> tuple[datetime | None, datetime | None]:
    now = now or datetime.now().astimezone()
    start_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if key == "today":
        return start_today, None
    if key == "7d":
        return now - timedelta(days=7), None
    if key == "30d":
        return now - timedelta(days=30), None
    if key == "1y":
        return now - timedelta(days=365), None
    return None, None


def _qdate(d: date) -> QDate:
    return QDate(d.year, d.month, d.day)


class _DateRangeDialog(QDialog):
    def __init__(self, date_from: datetime | None, date_to: datetime | None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Modified between")
        today = date.today()
        start = date_from.astimezone().date() if date_from else today - timedelta(days=30)
        end = date_to.astimezone().date() if date_to else today

        self._from = QDateEdit(_qdate(start), self)
        self._to = QDateEdit(_qdate(end), self)
        for edit in (self._from, self._to):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("d MMM yyyy")

        form = QFormLayout(self)
        form.addRow("From", self._from)
        form.addRow("To", self._to)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self) -> tuple[datetime, datetime]:
        a, b = self._from.date().toPython(), self._to.date().toPython()
        if a > b:
            a, b = b, a
        return (datetime.combine(a, time.min).astimezone(),
                datetime.combine(b, time.max).astimezone())


class FilterMenu(QMenu):
    """Tag, pinned, locked, attachments and modified-date filters.

    Emits `filtersChanged(NoteFilters)` on user action. `set_filters()` and
    `set_available_tags()` update the menu without emitting.
    """

    filtersChanged = Signal(object)

    def __init__(self, filters: NoteFilters | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._filters = filters or NoteFilters()
        self._tags: list[str] = []
        self._preset = "any" if not (self._filters.date_from or self._filters.date_to) else "custom"
        self._tag_actions: list[QAction] = []

        self._tag_menu = self.addMenu("Tag")
        self._tag_group = QActionGroup(self)
        self.addSeparator()
        self._pinned = self._toggle("Pinned only", "pinned_only")
        self._locked = self._toggle("Locked only", "locked_only")
        self._attach = self._toggle("Has attachments", "attachments_only")
        self.addSeparator()

        self._date_menu = self.addMenu("Modified")
        self._date_group = QActionGroup(self)
        self._date_actions: dict[str, QAction] = {}
        for key, label in _PRESETS:
            act = QAction(label, self._date_menu)
            act.setCheckable(True)
            act.triggered.connect(lambda _c=False, k=key: self._on_date(k))
            self._date_group.addAction(act)
            self._date_menu.addAction(act)
            self._date_actions[key] = act
            if key == "any":
                self._date_menu.addSeparator()

        self.addSeparator()
        self._clear = self.addAction("Clear filters")
        self._clear.triggered.connect(self._on_clear)

        self._rebuild_tags()
        self._sync()

    # ---- construction helpers -----------------------------------------
    def _toggle(self, text: str, field: str) -> QAction:
        act = QAction(text, self)
        act.setCheckable(True)
        act.triggered.connect(lambda checked=False, f=field: self._emit(**{f: bool(checked)}))
        self.addAction(act)
        return act

    def _rebuild_tags(self) -> None:
        for act in self._tag_actions:
            self._tag_group.removeAction(act)
            act.deleteLater()
        self._tag_actions.clear()
        self._tag_menu.clear()

        tags = list(self._tags)
        active = self._filters.tag
        if active and active.casefold() not in {t.casefold() for t in tags}:
            tags.append(active)

        for label, value in [("Any tag", None)] + [(t, t) for t in tags]:
            act = QAction(label.replace("&", "&&"), self._tag_menu)
            act.setCheckable(True)
            act.setData(value)
            act.triggered.connect(lambda _c=False, v=value: self._emit(tag=v))
            self._tag_group.addAction(act)
            self._tag_menu.addAction(act)
            self._tag_actions.append(act)
            if value is None and tags:
                self._tag_menu.addSeparator()
        self._tag_menu.setEnabled(bool(tags))

    # ---- state --------------------------------------------------------
    def filters(self) -> NoteFilters:
        return self._filters

    def set_filters(self, filters: NoteFilters) -> None:
        self._filters = filters
        if not (filters.date_from or filters.date_to):
            self._preset = "any"
        elif self._preset == "any":
            self._preset = "custom"
        self._rebuild_tags()
        self._sync()

    def set_available_tags(self, tags: Sequence[str]) -> None:
        tags = list(tags)
        if tags == self._tags:
            return
        self._tags = tags
        self._rebuild_tags()
        self._sync()

    def _sync(self) -> None:
        f = self._filters
        self._pinned.setChecked(f.pinned_only)
        self._locked.setChecked(f.locked_only)
        self._attach.setChecked(f.attachments_only)
        for act in self._tag_actions:
            value = act.data()
            act.setChecked(
                (value is None and f.tag is None)
                or (value is not None and f.tag is not None and value.casefold() == f.tag.casefold())
            )
        for key, act in self._date_actions.items():
            act.setChecked(key == self._preset)
        self._tag_menu.setTitle(f"Tag: {f.tag}".replace("&", "&&") if f.tag else "Tag")
        self._date_menu.setTitle(
            "Modified" if self._preset == "any" else f"Modified: {_PRESET_LABEL[self._preset]}")
        self._clear.setEnabled(f.active)

    # ---- handlers -----------------------------------------------------
    def _emit(self, **changes) -> None:
        self._filters = replace(self._filters, **changes)
        self._sync()
        self.filtersChanged.emit(self._filters)

    def _on_date(self, key: str) -> None:
        if key == "custom":
            dlg = _DateRangeDialog(self._filters.date_from, self._filters.date_to, self.parentWidget())
            if not dlg.exec():
                self._sync()                 # restore the previous check mark
                return
            self._preset = "custom"
            start, end = dlg.values()
            self._emit(date_from=start, date_to=end)
            return
        self._preset = key
        start, end = _preset_range(key)
        self._emit(date_from=start, date_to=end)

    def _on_clear(self) -> None:
        self._preset = "any"
        self._filters = NoteFilters()
        self._sync()
        self.filtersChanged.emit(self._filters)


class FilterMenuButton(IconToolButton):
    """Toolbar button with a FilterMenu. Shows an accent dot while filters are active."""

    filtersChanged = Signal(object)

    def __init__(self, filters: NoteFilters | None = None, parent: QWidget | None = None) -> None:
        super().__init__("filter", "Filter notes", parent)
        self._menu = FilterMenu(filters, self)
        self._active = self._menu.filters().active
        self.setMenu(self._menu)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._menu.filtersChanged.connect(self._on_changed)

    def _on_changed(self, filters: NoteFilters) -> None:
        self._active = filters.active
        self.update()
        self.filtersChanged.emit(filters)

    def set_filters(self, filters: NoteFilters) -> None:
        self._menu.set_filters(filters)
        self._active = filters.active
        self.update()

    def set_available_tags(self, tags: Sequence[str]) -> None:
        self._menu.set_available_tags(tags)

    def filter_menu(self) -> FilterMenu:
        return self._menu

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._active:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.palette().color(QPalette.ColorRole.Highlight))
            p.drawEllipse(QPointF(self.width() - 8, 8), 3.2, 3.2)
