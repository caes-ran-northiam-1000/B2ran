from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Mapping, Protocol, Sequence

from PySide6.QtCore import QObject, QPointF, QSettings, Signal
from PySide6.QtGui import QPainterPath
from PySide6.QtWidgets import QInputDialog, QLineEdit, QMenu, QToolButton

from ..model.proxy_model import NoteFilters
from ..theme.icons import register_icon
from ..widgets.header_bar import IconToolButton

if TYPE_CHECKING:  # pragma: no cover
    from ..widgets.note_side_panel import NoteSidePanel

_MAX_NAME = 60


def _bookmark(p) -> None:
    path = QPainterPath(QPointF(7, 4))
    for x, y in ((17, 4), (17, 20), (12, 16), (7, 20)):
        path.lineTo(QPointF(x, y))
    path.closeSubpath()
    p.drawPath(path)


register_icon("bookmark", _bookmark)


@dataclass(frozen=True, slots=True)
class SavedSearch:
    """A named query plus filters. Dates are relative so they never go stale."""

    id: str
    name: str
    query: str = ""
    tag: str | None = None
    pinned_only: bool = False
    locked_only: bool = False
    attachments_only: bool = False
    modified_within_days: int | None = None      # 0 = today, N = the past N days
    builtin: bool = False

    def to_filters(self, now: datetime | None = None) -> NoteFilters:
        now = now or datetime.now().astimezone()
        date_from = None
        if self.modified_within_days is not None:
            date_from = (now.replace(hour=0, minute=0, second=0, microsecond=0)
                         if self.modified_within_days == 0
                         else now - timedelta(days=self.modified_within_days))
        return NoteFilters(tag=self.tag, pinned_only=self.pinned_only, locked_only=self.locked_only,
                           attachments_only=self.attachments_only, date_from=date_from)

    @classmethod
    def capture(cls, name: str, query: str, filters: NoteFilters,
                now: datetime | None = None, search_id: str | None = None) -> "SavedSearch":
        """Snapshot the current state. Only open-ended dates ("since ...") are kept."""
        now = now or datetime.now().astimezone()
        days = None
        if filters.date_from is not None and filters.date_to is None:
            start = filters.date_from.astimezone()
            days = 0 if start.date() == now.date() else max(1, round((now - start).total_seconds() / 86400))
        return cls(search_id or uuid.uuid4().hex, name.strip()[:_MAX_NAME], query.strip(), filters.tag,
                   filters.pinned_only, filters.locked_only, filters.attachments_only, days)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "query": self.query, "tag": self.tag,
                "pinned_only": self.pinned_only, "locked_only": self.locked_only,
                "attachments_only": self.attachments_only,
                "modified_within_days": self.modified_within_days}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SavedSearch | None":
        try:
            name = str(data["name"]).strip()
            if not name:
                return None
            days = data.get("modified_within_days")
            days = int(days) if days is not None else None
            tag = data.get("tag")
            return cls(str(data.get("id") or uuid.uuid4().hex), name[:_MAX_NAME],
                       str(data.get("query") or ""), str(tag) if tag else None,
                       bool(data.get("pinned_only")), bool(data.get("locked_only")),
                       bool(data.get("attachments_only")),
                       days if days is not None and days >= 0 else None)
        except (KeyError, TypeError, ValueError, AttributeError):
            return None


def default_smart_filters() -> tuple[SavedSearch, ...]:
    """Ready-made entries for `install(panel, builtins=default_smart_filters())`."""
    return (
        SavedSearch("builtin-today", "Edited today", modified_within_days=0),
        SavedSearch("builtin-week", "Edited this week", modified_within_days=7),
        SavedSearch("builtin-pinned", "Pinned", pinned_only=True),
        SavedSearch("builtin-attachments", "With attachments", attachments_only=True),
        SavedSearch("builtin-locked", "Locked notes", locked_only=True),
    )


# ---- persistence -------------------------------------------------------------
class SavedSearchStore(Protocol):
    def load(self) -> list[SavedSearch]: ...
    def save(self, items: Sequence[SavedSearch]) -> None: ...


class MemoryStore:
    def __init__(self, items: Sequence[SavedSearch] = ()) -> None:
        self._items = list(items)

    def load(self) -> list[SavedSearch]:
        return list(self._items)

    def save(self, items: Sequence[SavedSearch]) -> None:
        self._items = list(items)


class QSettingsStore:
    """JSON list under one QSettings key. Set the app's organization and application
    name first (QCoreApplication.setOrganizationName / setApplicationName)."""

    def __init__(self, key: str = "NoteSidePanel/saved_searches") -> None:
        self._key = key

    def load(self) -> list[SavedSearch]:
        raw = QSettings().value(self._key, "")
        try:
            data = json.loads(raw) if isinstance(raw, str) and raw else []
        except ValueError:
            return []
        if not isinstance(data, list):
            return []
        found = (SavedSearch.from_dict(d) for d in data if isinstance(d, dict))
        return [s for s in found if s is not None]

    def save(self, items: Sequence[SavedSearch]) -> None:
        settings = QSettings()
        settings.setValue(self._key, json.dumps([s.to_dict() for s in items]))
        settings.sync()


# ---- controller ------------------------------------------------------------
class SavedSearchController(QObject):
    """Saved searches and smart filters, behind a bookmark button in the panel header."""

    searchesChanged = Signal()
    applied = Signal(str)            # search id

    def __init__(self, panel: "NoteSidePanel", store: SavedSearchStore | None = None, *,
                 builtins: Sequence[SavedSearch] = (), show_button: bool = True) -> None:
        super().__init__(panel)
        self._panel = panel
        self._builtins = tuple(replace(b, builtin=True) for b in builtins)
        if store is None:
            key = panel.options.settings_key
            store = QSettingsStore(f"{key}/saved_searches") if key else MemoryStore()
        self._store = store
        self._items = [s for s in store.load() if not s.builtin]
        self._active: str | None = None
        self._button: IconToolButton | None = None
        self._menu = QMenu(panel)
        self._menu.aboutToShow.connect(self._rebuild_menu)
        if show_button:
            self._button = IconToolButton("bookmark", "Saved searches", panel)
            self._button.setMenu(self._menu)
            self._button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            panel.header.add_tool(self._button)
        panel.searchChanged.connect(self._on_state_changed)
        panel.filtersChanged.connect(self._on_state_changed)

    # ---- data ---------------------------------------------------------
    def all(self) -> list[SavedSearch]:
        return [*self._builtins, *self._items]

    def user_searches(self) -> list[SavedSearch]:
        return list(self._items)

    def active_id(self) -> str | None:
        return self._active

    def menu(self) -> QMenu:
        """Pop this up from your own button when `show_button=False`."""
        return self._menu

    def _find(self, search_id: str) -> SavedSearch | None:
        return next((s for s in self.all() if s.id == search_id), None)

    def _persist(self) -> None:
        self._store.save(self._items)
        self.searchesChanged.emit()

    # ---- operations ---------------------------------------------------
    def apply(self, search_id: str) -> None:
        s = self._find(search_id)
        if s is None:
            return
        self._panel.set_query(s.query)
        self._panel.set_filters(s.to_filters())
        self._active = s.id
        self.applied.emit(s.id)

    def clear_all(self) -> None:
        self._panel.set_query("")
        self._panel.set_filters(NoteFilters())
        self._active = None

    def add_current(self, name: str) -> SavedSearch | None:
        name = name.strip()[:_MAX_NAME]
        if not name or not self.has_state():
            return None
        same = next((s for s in self._items if s.name.casefold() == name.casefold()), None)
        saved = SavedSearch.capture(name, self._panel.search_bar.text(), self._panel.filters(),
                                    search_id=same.id if same else None)
        self._items = [saved if s is same else s for s in self._items]
        if same is None:
            self._items.append(saved)
        self._active = saved.id
        self._persist()
        return saved

    def rename(self, search_id: str, name: str) -> None:
        name = name.strip()[:_MAX_NAME]
        if not name:
            return
        self._items = [replace(s, name=name) if s.id == search_id else s for s in self._items]
        self._persist()

    def remove(self, search_id: str) -> None:
        self._items = [s for s in self._items if s.id != search_id]
        if self._active == search_id:
            self._active = None
        self._persist()

    def has_state(self) -> bool:
        return bool(self._panel.search_bar.text().strip()) or self._panel.filters().active

    # ---- prompts ------------------------------------------------------
    def prompt_save(self) -> None:
        if not self.has_state():
            return
        label = "Name"
        if self._panel.filters().date_to is not None:
            label += "\n(Custom date ranges aren't saved.)"
        guess = self._panel.search_bar.text().strip() or self._panel.filters().tag or "My search"
        name, ok = QInputDialog.getText(self._panel, "Save Search", label, QLineEdit.EchoMode.Normal, guess)
        if ok:
            self.add_current(name)

    def _prompt_rename(self, search_id: str) -> None:
        s = self._find(search_id)
        if s is None:
            return
        name, ok = QInputDialog.getText(self._panel, "Rename Saved Search", "Name",
                                        QLineEdit.EchoMode.Normal, s.name)
        if ok:
            self.rename(search_id, name)

    # ---- state tracking -----------------------------------------------
    def _matches(self, s: SavedSearch) -> bool:
        f = self._panel.filters()
        return (self._panel.query().casefold() == s.query.strip().casefold()
                and (f.tag or "").casefold() == (s.tag or "").casefold()
                and f.pinned_only == s.pinned_only and f.locked_only == s.locked_only
                and f.attachments_only == s.attachments_only
                and (f.date_from is not None) == (s.modified_within_days is not None))

    def _on_state_changed(self, *_) -> None:
        if self._active is None:
            return
        s = self._find(self._active)
        if s is None or not self._matches(s):
            self._active = None

    # ---- menu ---------------------------------------------------------
    def _rebuild_menu(self) -> None:
        menu = self._menu
        menu.clear()
        items = self.all()
        if not items:
            menu.addAction("No saved searches").setEnabled(False)
        for s in items:
            act = menu.addAction(s.name.replace("&", "&&"))
            act.setCheckable(True)
            act.setChecked(s.id == self._active)
            act.triggered.connect(lambda _c=False, sid=s.id: self.apply(sid))
        menu.addSeparator()
        save = menu.addAction("Save Current Search…")
        save.setEnabled(self.has_state())
        save.triggered.connect(self.prompt_save)
        clear = menu.addAction("Clear Search and Filters")
        clear.setEnabled(self.has_state())
        clear.triggered.connect(self.clear_all)
        if self._items:
            manage = menu.addMenu("Manage")
            rename, delete = manage.addMenu("Rename"), manage.addMenu("Delete")
            for s in self._items:
                label = s.name.replace("&", "&&")
                rename.addAction(label).triggered.connect(lambda _c=False, sid=s.id: self._prompt_rename(sid))
                delete.addAction(label).triggered.connect(lambda _c=False, sid=s.id: self.remove(sid))


def install(panel: "NoteSidePanel", store: SavedSearchStore | None = None, **options) -> SavedSearchController:
    existing = panel.findChild(SavedSearchController)
    return existing if existing is not None else SavedSearchController(panel, store, **options)
