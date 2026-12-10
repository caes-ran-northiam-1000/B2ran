from __future__ import annotations

import importlib
import logging
from collections import Counter
from contextlib import contextmanager
from typing import Any, Callable, Iterable, Mapping, Sequence

from PySide6.QtCore import QCoreApplication, QPoint, QTimer, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPalette
from PySide6.QtWidgets import QMenu, QMessageBox, QVBoxLayout, QWidget

from ..core.enums import ActionId, Density, ScopeKind, SortMode
from ..core.note_item import NoteItem
from ..core.options import PanelOptions
from ..core.protocols import NoteProvider, Scope
from ..core.roles import NoteRole as R
from ..model.note_list_model import NoteListModel
from ..model.proxy_model import NoteFilterProxyModel, NoteFilters
from ..view.empty_state import EmptyKind
from ..view.note_list_view import NoteListView
from .bulk_action_bar import BulkActionBar
from .collapsible import CollapsibleFrame
from .filter_menu import FilterMenuButton
from .header_bar import HeaderBar
from .search_bar import SearchBar
from .sort_menu import SortMenuButton

_log = logging.getLogger(__name__)
_ROOT = __name__.rsplit(".", 2)[0]          # "notesidepanel"

MenuBuilder = Callable[["NoteSidePanel", "list[str]"], "QMenu | None"]

_PROVIDER_ACTIONS = frozenset({
    ActionId.PIN, ActionId.LOCK, ActionId.DUPLICATE, ActionId.DELETE,
    ActionId.RESTORE, ActionId.DELETE_FOREVER, ActionId.ARCHIVE,
})


def _optional(module: str):
    """Import `<root>.<module>`, or return None if that package part isn't installed."""
    try:
        return importlib.import_module(f"{_ROOT}.{module}")
    except ModuleNotFoundError as exc:
        if (exc.name or "").startswith(f"{_ROOT}.{module.split('.')[0]}"):
            return None
        raise


def _enum(cls, name):
    try:
        return cls[str(name)]
    except KeyError:
        return None


def _as_bool(value) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in ("true", "false"):
        return value.lower() == "true"
    return None


def _as_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _count(n: int) -> str:
    return "1 note" if n == 1 else f"{n} notes"


class NoteSidePanel(CollapsibleFrame):
    """Searchable, sortable, filterable list of notes. The widget most hosts import.

    Storage: pass a `NoteProvider` and the panel performs actions through it
    and keeps its list in sync. With no provider the panel is display-only:
    it emits `actionRequested` / `newNoteRequested` and the host calls
    `add_note`, `update_note`, `remove_notes`.

    `actionRequested` fires only for actions the panel can't finish itself
    (MOVE, TAG, EXPORT, SHARE, ... or anything when no provider is set).
    """

    # selection
    noteSelected = Signal(str)          # one note selected ("" when selection becomes empty)
    noteActivated = Signal(str)         # double click / Enter
    selectionIdsChanged = Signal(list)
    # results of work the panel did through the provider
    noteCreated = Signal(str)
    noteRenamed = Signal(str, str)      # also fires for inline renames without a provider
    notesChanged = Signal(list)         # pinned / locked / archived flags changed
    notesRemoved = Signal(list)         # trashed, restored, purged or archived out of this list
    # requests the host must handle
    newNoteRequested = Signal()
    actionRequested = Signal(object, list)      # ActionId, note ids
    contextMenuRequested = Signal(list, QPoint) # only when the built-in menu is disabled
    # state changes
    searchChanged = Signal(str)
    scopeChanged = Signal(object)
    sortChanged = Signal(object, bool)
    filtersChanged = Signal(object)
    optionsChanged = Signal(object)
    errorOccurred = Signal(str)

    def __init__(
        self, provider: NoteProvider | None = None, options: PanelOptions | None = None,
        parent: QWidget | None = None, *,
        resizable: bool | None = None, use_builtin_actions: bool = True,
    ) -> None:
        options = options or PanelOptions()
        super().__init__(
            parent,
            min_width=options.min_width, default_width=options.default_width,
            max_width=options.max_width,
            resizable=options.collapsible if resizable is None else resizable,
            collapsible=options.collapsible,
        )
        self._options = options
        self._provider: NoteProvider | None = None
        self._scope = Scope(ScopeKind.ALL, None, options.header_title)
        self._last_single = ""
        self._quiet_depth = 0
        self._restoring = False
        self._menu_builder: MenuBuilder | None = None
        self._shortcuts: object | None = None

        self._state_timer = QTimer(self)
        self._state_timer.setSingleShot(True)
        self._state_timer.setInterval(500)
        self._state_timer.timeout.connect(self.save_state)
        self._tags_timer = QTimer(self)
        self._tags_timer.setSingleShot(True)
        self._tags_timer.setInterval(250)
        self._tags_timer.timeout.connect(self._refresh_tags)

        self._model = NoteListModel(parent=self)
        self._proxy = NoteFilterProxyModel(options, self)
        self._proxy.setSourceModel(self._model)
        self._proxy.set_scope(self._scope)

        self._build_ui()
        self._connect()
        self._sync_widgets()
        self._header.set_count(self._proxy.rowCount())

        if use_builtin_actions:
            self._load_actions()
        if options.settings_key is not None:
            persistence = _optional("settings.persistence")
            if persistence is not None:
                self.restore_state(persistence.load_state(options.settings_key))
            app = QCoreApplication.instance()
            if app is not None:
                app.aboutToQuit.connect(self.save_state)
        if provider is not None:
            self.set_provider(provider)

    # ==== construction ==================================================
    def _build_ui(self) -> None:
        o = self._options
        body = QWidget(self)
        body.setBackgroundRole(QPalette.ColorRole.Base)
        body.setAutoFillBackground(True)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._header = HeaderBar(o, body)
        self._filter_btn = FilterMenuButton(self._proxy.filters(), body)
        self._sort_btn = SortMenuButton(o, body)
        self._header.add_tool(self._filter_btn)
        self._header.add_tool(self._sort_btn)
        self._header.set_title(self._scope.label)

        self._search = SearchBar(debounce_ms=o.search_debounce_ms, parent=body)
        self._view = NoteListView(o, body)
        self._view.setModel(self._proxy)
        self._view.set_scope(self._scope)
        self._view.set_sort_mode(o.default_sort)
        self._bulk = BulkActionBar(o.enabled_actions, body)

        layout.addWidget(self._header)
        layout.addWidget(self._search)
        layout.addWidget(self._view, 1)
        layout.addWidget(self._bulk)
        self.set_content(body)
        self._body = body

    def _connect(self) -> None:
        self._header.newClicked.connect(self.request_new_note)
        self._header.collapseClicked.connect(self.collapse)
        self._search.queryChanged.connect(self._on_query)
        self._search.returnPressed.connect(self._on_search_enter)
        self._search.downPressed.connect(lambda: self._focus_list(True))
        self._search.escapePressed.connect(lambda: self._focus_list(False))
        self._sort_btn.optionsChanged.connect(self.set_options)
        self._filter_btn.filtersChanged.connect(self.set_filters)
        self._bulk.actionTriggered.connect(lambda action: self.perform(action))
        self._bulk.clearRequested.connect(self.clear_selection)

        self._view.noteActivated.connect(self.noteActivated)
        self._view.selectionIdsChanged.connect(self._on_selection)
        self._view.contextMenuRequested.connect(self._on_context_menu)
        self._view.escapePressed.connect(self._on_escape)
        self._view.emptyActionRequested.connect(self._on_empty_action)

        self._model.titleEdited.connect(self._on_title_edited)
        for sig in (self._model.modelReset, self._model.rowsInserted,
                    self._model.rowsRemoved, self._model.dataChanged):
            sig.connect(lambda *_: self._tags_timer.start())
        self._proxy.visibleCountChanged.connect(self._header.set_count)

        self.collapsedChanged.connect(lambda *_: self._schedule_state_save())
        self.widthChanged.connect(lambda *_: self._schedule_state_save())

    def _load_actions(self) -> None:
        menus = _optional("actions.context_menu")
        keys = _optional("actions.shortcuts")
        if menus is not None:
            self._menu_builder = menus.build_context_menu
        if keys is not None:
            self._shortcuts = keys.install_shortcuts(self)

    def _sync_widgets(self) -> None:
        o = self._options
        self._header.apply_options(o)
        self._header.set_collapse_visible(self.is_collapsible())
        self._search.setVisible(o.show_search)
        self._search.set_debounce(o.search_debounce_ms)
        self._sort_btn.setVisible(o.show_sort_menu)
        self._sort_btn.set_options(o)
        self._filter_btn.setVisible(o.show_filter_menu)
        self._bulk.set_enabled_actions(o.enabled_actions)

    # ==== public: access ================================================
    @property
    def options(self) -> PanelOptions:
        return self._options

    @property
    def scope(self) -> Scope:
        return self._scope

    @property
    def provider(self) -> NoteProvider | None:
        return self._provider

    @property
    def view(self) -> NoteListView:
        return self._view

    @property
    def model(self) -> NoteListModel:
        return self._model

    @property
    def proxy(self) -> NoteFilterProxyModel:
        return self._proxy

    @property
    def header(self) -> HeaderBar:
        return self._header

    @property
    def search_bar(self) -> SearchBar:
        return self._search

    def note(self, note_id: str) -> NoteItem | None:
        return self._model.note_by_id(note_id)

    def notes_for(self, ids: Iterable[str]) -> list[NoteItem]:
        return [n for n in map(self._model.note_by_id, ids) if n is not None]

    def notes(self) -> list[NoteItem]:
        return self._model.notes()

    def visible_ids(self) -> list[str]:
        return [str(self._proxy.index(r, 0).data(R.IdRole)) for r in range(self._proxy.rowCount())]

    # ==== public: configuration =========================================
    def set_options(self, options: PanelOptions) -> None:
        old = self._options
        if options == old:
            return
        self._options = options
        self._proxy.apply_options(options)
        self._view.apply_options(options)
        self._view.set_sort_mode(options.default_sort)
        self.set_width_limits(options.min_width, options.max_width, options.default_width)
        if options.collapsible != old.collapsible:
            self.set_collapsible(options.collapsible)
            self.set_resizable(options.collapsible)
        self._sync_widgets()
        if (options.default_sort, options.sort_descending) != (old.default_sort, old.sort_descending):
            self.sortChanged.emit(options.default_sort, options.sort_descending)
        self._schedule_state_save()
        self.optionsChanged.emit(options)

    def set_header_title(self, text: str) -> None:
        self._header.set_title(text)

    def set_context_menu_builder(self, builder: MenuBuilder | None) -> None:
        """Replace the built-in menu. `None` disables it and emits `contextMenuRequested`."""
        self._menu_builder = builder

    def set_loading(self, loading: bool) -> None:
        self._view.set_loading(loading)

    def set_error(self, message: str | None) -> None:
        self._view.set_error(message)

    # ==== public: provider and data =====================================
    def set_provider(self, provider: NoteProvider | None) -> None:
        self._provider = provider
        if provider is not None:
            self.reload()

    def reload(self) -> None:
        if self._provider is None:
            return
        with self._quiet(resync=True):
            self._reload_notes()

    def _reload_notes(self) -> bool:
        keep = self.selected_ids()
        self._view.set_error(None)
        try:
            notes = list(self._provider.list_notes(self._scope))
        except Exception as exc:                       # noqa: BLE001 - provider code is foreign
            _log.exception("NoteProvider.list_notes failed")
            self._view.set_error(str(exc))
            self.errorOccurred.emit(str(exc))
            return False
        self._model.set_notes(notes)
        self._view.select_ids(keep, scroll=False)
        return True

    def set_notes(self, notes: Iterable[NoteItem]) -> None:
        with self._quiet(resync=True):
            keep = self.selected_ids()
            self._model.set_notes(notes)
            self._view.select_ids(keep, scroll=False)

    def add_note(self, note: NoteItem, select: bool = False) -> None:
        self._model.add_note(note, row=0)
        if select:
            self.select(note.id)

    def update_note(self, note: NoteItem) -> None:
        self._model.update_note(note)

    def update_notes(self, notes: Iterable[NoteItem]) -> None:
        self._model.update_notes(notes)

    def remove_notes(self, ids: Sequence[str]) -> None:
        with self._keep_position(ids):
            self._model.remove_notes(ids)

    # ==== public: scope, search, filters ================================
    def set_scope(self, scope: Scope, *, reload: bool = True) -> None:
        changed = scope != self._scope
        self._scope = scope
        with self._quiet(resync=True):
            self._proxy.set_scope(scope)
            self._view.set_scope(scope)
            self._header.set_title(scope.label)
            if reload and self._provider is not None:
                self._reload_notes()
        if changed:
            self.scopeChanged.emit(scope)

    def set_query(self, text: str) -> None:
        self._search.set_text(text)

    def query(self) -> str:
        return self._proxy.query()

    def set_filters(self, filters: NoteFilters) -> None:
        if filters == self._proxy.filters():
            return
        with self._quiet(resync=False):
            self._proxy.set_filters(filters)
        self._filter_btn.set_filters(filters)
        self._view.viewport().update()
        self.filtersChanged.emit(filters)
        self._schedule_state_save()

    def filters(self) -> NoteFilters:
        return self._proxy.filters()

    def focus_search(self) -> None:
        if self.is_collapsed():
            self.expand()
        self._search.focus_search()

    # ==== public: selection =============================================
    def selected_ids(self) -> list[str]:
        return self._view.selected_ids()

    def current_id(self) -> str | None:
        return self._view.current_id()

    def select(self, note_id: str, scroll: bool = True) -> None:
        self._view.select_ids([note_id], scroll=scroll)

    def select_ids(self, ids: list[str], scroll: bool = True) -> None:
        self._view.select_ids(ids, scroll=scroll)

    def select_all(self) -> None:
        self._view.selectAll()

    def clear_selection(self) -> None:
        self._view.clearSelection()

    def begin_rename(self, note_id: str | None = None) -> None:
        note_id = note_id or self.current_id()
        idx = self._proxy.index_for_id(note_id) if note_id else None
        if idx is not None and idx.isValid():
            self._view.scrollTo(idx)
            self._view.setCurrentIndex(idx)
            self._view.edit(idx)

    # ==== public: actions ===============================================
    def request_new_note(self) -> None:
        if self._provider is None:
            self.newNoteRequested.emit()
            return
        ok, note = self._call(self._provider.create_note, self._scope)
        if not ok or note is None:
            return
        if self._search.text():
            self._search.clear()
        if self._proxy.filters().active:
            self.set_filters(NoteFilters())
        self._model.add_note(note, row=0)
        self.select(note.id)
        self.noteCreated.emit(note.id)

    def perform(self, action: ActionId, ids: Sequence[str] | None = None) -> None:
        """Single entry point used by the context menu, bulk bar and shortcuts."""
        ids = list(self.selected_ids() if ids is None else ids)
        if action is ActionId.DELETE and self._scope.kind is ScopeKind.TRASH:
            action = ActionId.DELETE_FOREVER
        if not ids or not self._options.allows(action):
            return
        if action is ActionId.RENAME:
            if self._options.inline_rename:
                self.begin_rename(ids[0])
                return
            ids = ids[:1]
        elif action is ActionId.COPY_TEXT:
            self._copy_text(ids)
            return
        elif action in _PROVIDER_ACTIONS and self._provider is not None:
            self._run_provider_action(action, ids)
            return
        self.actionRequested.emit(action, ids)

    def _run_provider_action(self, action: ActionId, ids: list[str]) -> None:
        p = self._provider
        if action is ActionId.PIN:
            self._toggle_flag(ids, "pinned", p.set_pinned)
        elif action is ActionId.LOCK:
            self._toggle_flag(ids, "locked", p.set_locked)
        elif action is ActionId.ARCHIVE:
            self._toggle_archive(ids)
        elif action is ActionId.DUPLICATE:
            self._duplicate(ids)
        elif action is ActionId.DELETE:
            self._trash(ids)
        elif action is ActionId.RESTORE:
            self._restore(ids)
        elif action is ActionId.DELETE_FOREVER:
            self._purge(ids)

    def _toggle_flag(self, ids: list[str], attr: str, setter: Callable[[str, bool], NoteItem]) -> None:
        notes = self.notes_for(ids)
        if not notes:
            return
        target = not all(getattr(n, attr) for n in notes)
        changed: list[str] = []
        for n in notes:
            if getattr(n, attr) == target:
                continue
            ok, updated = self._call(setter, n.id, target)
            if ok:
                self._model.update_note(updated if updated is not None
                                        else n.with_changes(**{attr: target}))
                changed.append(n.id)
        if changed:
            self.notesChanged.emit(changed)

    def _toggle_archive(self, ids: list[str]) -> None:
        archive = self._scope.kind is not ScopeKind.ARCHIVE
        changed: list[str] = []
        with self._keep_position(ids):
            for n in self.notes_for(ids):
                wanted = n.with_changes(archived=archive)
                ok, updated = self._call(self._provider.update_note, wanted)
                if ok:
                    self._model.update_note(updated if updated is not None else wanted)
                    changed.append(n.id)
        if changed:
            self.notesChanged.emit(changed)
            self.notesRemoved.emit(changed)

    def _duplicate(self, ids: list[str]) -> None:
        new_ids: list[str] = []
        for note_id in ids:
            ok, copy = self._call(self._provider.duplicate_note, note_id)
            if ok and copy is not None:
                self._model.add_note(copy)
                new_ids.append(copy.id)
                self.noteCreated.emit(copy.id)
        if new_ids:
            self._view.select_ids(new_ids)

    def _trash(self, ids: list[str]) -> None:
        if self._options.confirm_delete and not self._confirm(f"Move {_count(len(ids))} to Trash?"):
            return
        ok = False
        with self._keep_position(ids):
            ok, _ = self._call(self._provider.trash_notes, ids)
            if ok:
                self._refresh_notes(ids)
        if ok:
            self.notesRemoved.emit(ids)

    def _restore(self, ids: list[str]) -> None:
        ok = False
        with self._keep_position(ids):
            ok, _ = self._call(self._provider.restore_notes, ids)
            if ok:
                self._refresh_notes(ids)
        if ok:
            self.notesRemoved.emit(ids)

    def _purge(self, ids: list[str]) -> None:
        if not self._confirm(f"Permanently delete {_count(len(ids))}? This can't be undone."):
            return
        ok = False
        with self._keep_position(ids):
            ok, _ = self._call(self._provider.purge_notes, ids)
            if ok:
                self._model.remove_notes(ids)
        if ok:
            self.notesRemoved.emit(ids)

    def _refresh_notes(self, ids: Sequence[str]) -> None:
        """Re-read notes from the provider; notes it no longer knows are removed."""
        gone: list[str] = []
        for note_id in ids:
            ok, note = self._call(self._provider.get_note, note_id)
            if not ok:
                continue
            if note is None:
                gone.append(note_id)
            else:
                self._model.update_note(note)
        if gone:
            self._model.remove_notes(gone)

    def _copy_text(self, ids: list[str]) -> None:
        parts = []
        for n in self.notes_for(ids):
            title, body = n.title.strip(), n.body.strip()
            parts.append(f"{title}\n\n{body}" if title and body else (title or body))
        QGuiApplication.clipboard().setText("\n\n---\n\n".join(parts))

    def _confirm(self, text: str) -> bool:
        answer = QMessageBox.question(
            self, "Notes", text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _call(self, fn: Callable[..., Any], *args: Any) -> tuple[bool, Any]:
        try:
            return True, fn(*args)
        except Exception as exc:                       # noqa: BLE001 - provider code is foreign
            _log.exception("NoteProvider call failed")
            self.errorOccurred.emit(str(exc))
            return False, None

    # ==== selection plumbing ============================================
    @contextmanager
    def _quiet(self, resync: bool):
        """Mute selection signals while the list is rebuilt, then report the net change."""
        self._quiet_depth += 1
        try:
            yield
        finally:
            self._quiet_depth -= 1
            if self._quiet_depth == 0:
                self._publish_selection(self.selected_ids(), single=resync)

    @contextmanager
    def _keep_position(self, ids: Sequence[str]):
        """If the selection is removed, select the neighbour that takes its place."""
        had = bool(set(self.selected_ids()) & set(ids))
        rows = [r for r in (self._proxy.index_for_id(i).row() for i in ids) if r >= 0]
        anchor = min(rows) if rows else -1
        with self._quiet(resync=True):
            yield
            if had and anchor >= 0 and not self.selected_ids() and self._proxy.rowCount() > 0:
                target = self._proxy.index(min(anchor, self._proxy.rowCount() - 1), 0)
                self._view.select_ids([str(target.data(R.IdRole))])

    def _on_selection(self, ids: list[str]) -> None:
        if self._quiet_depth:
            return
        self._publish_selection(ids, single=True)

    def _publish_selection(self, ids: list[str], single: bool) -> None:
        self._bulk.set_selection(len(ids), self._scope.kind)
        self.selectionIdsChanged.emit(ids)
        if not single:
            return
        if len(ids) == 1:
            if ids[0] != self._last_single:
                self._last_single = ids[0]
                self.noteSelected.emit(ids[0])
        elif not ids and self._last_single:
            self._last_single = ""
            self.noteSelected.emit("")

    # ==== event handlers ================================================
    def _on_query(self, text: str) -> None:
        with self._quiet(resync=False):
            self._proxy.set_query(text)
        self._view.viewport().update()
        self.searchChanged.emit(text)

    def _on_search_enter(self) -> None:
        if self._proxy.rowCount() == 0:
            return
        first = str(self._proxy.index(0, 0).data(R.IdRole))
        self.select(first)
        self.noteActivated.emit(first)
        self._view.setFocus()

    def _focus_list(self, select_first: bool) -> None:
        self._view.setFocus(Qt.FocusReason.TabFocusReason)
        if select_first and not self.selected_ids() and self._proxy.rowCount():
            self.select(str(self._proxy.index(0, 0).data(R.IdRole)))

    def _on_escape(self) -> None:
        if self._search.text():
            self._search.clear()
        elif len(self.selected_ids()) > 1:
            self.clear_selection()

    def _on_empty_action(self, kind: EmptyKind) -> None:
        if kind is EmptyKind.EMPTY:
            self.request_new_note()
        elif kind is EmptyKind.ERROR:
            self.reload()

    def _on_context_menu(self, ids: list[str], pos: QPoint) -> None:
        if self._menu_builder is None:
            self.contextMenuRequested.emit(ids, pos)
            return
        menu = self._menu_builder(self, ids)
        if menu is None:
            return
        if not menu.isEmpty():
            menu.exec(pos)
        menu.deleteLater()

    def _on_title_edited(self, note_id: str, title: str) -> None:
        if self._provider is not None:
            ok, updated = self._call(self._provider.rename_note, note_id, title)
            if ok and updated is not None:
                self._model.update_note(updated)
            elif not ok:
                self._refresh_notes([note_id])         # undo the optimistic edit
                return
        self.noteRenamed.emit(note_id, title)

    def _refresh_tags(self) -> None:
        counts = Counter(t for n in self._model.notes() if not n.trashed for t in n.tags)
        self._filter_btn.set_available_tags(sorted(counts, key=str.casefold))

    # ==== persistence ===================================================
    def state(self) -> dict[str, Any]:
        """JSON-friendly snapshot of the user's panel preferences."""
        o, f = self._options, self._proxy.filters()
        return {
            "width": self.expanded_width(),
            "collapsed": self.is_collapsed(),
            "sort": o.default_sort.name,
            "descending": o.sort_descending,
            "density": o.density.name,
            "preview_lines": o.preview_lines,
            "show_date": o.show_date,
            "show_tags": o.show_tags,
            "group_by_date": o.group_by_date,
            "pinned_first": o.pinned_first,
            "filter_tag": f.tag or "",
            "pinned_only": f.pinned_only,
            "locked_only": f.locked_only,
            "attachments_only": f.attachments_only,
        }

    def restore_state(self, state: Mapping[str, Any] | None) -> None:
        if not state:
            return
        self._restoring = True
        try:
            changes: dict[str, Any] = {}
            sort = _enum(SortMode, state.get("sort"))
            if sort is not None:
                changes["default_sort"] = sort
            density = _enum(Density, state.get("density"))
            if density is not None:
                changes["density"] = density
            lines = _as_int(state.get("preview_lines"))
            if lines is not None and 0 <= lines <= 6:
                changes["preview_lines"] = lines
            for key, field in (("descending", "sort_descending"), ("show_date", "show_date"),
                               ("show_tags", "show_tags"), ("group_by_date", "group_by_date"),
                               ("pinned_first", "pinned_first")):
                value = _as_bool(state.get(key))
                if value is not None:
                    changes[field] = value
            if changes:
                self.set_options(self._options.with_changes(**changes))

            tag = state.get("filter_tag")
            self.set_filters(NoteFilters(
                tag=tag if isinstance(tag, str) and tag else None,
                pinned_only=_as_bool(state.get("pinned_only")) is True,
                locked_only=_as_bool(state.get("locked_only")) is True,
                attachments_only=_as_bool(state.get("attachments_only")) is True,
            ))
            width = _as_int(state.get("width"))
            if width is not None:
                self.set_expanded_width(width)
            if _as_bool(state.get("collapsed")) is True:
                self.set_collapsed(True, animated=False)
        finally:
            self._restoring = False

    def save_state(self) -> None:
        key = self._options.settings_key
        if key is None:
            return
        persistence = _optional("settings.persistence")
        if persistence is not None:
            persistence.save_state(key, self.state())

    def _schedule_state_save(self) -> None:
        if not self._restoring and self._options.settings_key is not None:
            self._state_timer.start()
