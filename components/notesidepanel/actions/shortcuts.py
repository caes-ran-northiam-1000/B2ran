from __future__ import annotations

from typing import TYPE_CHECKING, Mapping, Sequence, Union

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QKeySequence, QShortcut

from ..core.enums import ActionId
from .registry import SPECS, can_create_in, default_shortcuts

if TYPE_CHECKING:  # pragma: no cover
    from ..widgets.note_side_panel import NoteSidePanel

NEW_NOTE = "new_note"
FOCUS_SEARCH = "focus_search"

_PANEL_DEFAULTS: dict[str, tuple[str, ...]] = {
    NEW_NOTE: ("Ctrl+N",),
    FOCUS_SEARCH: ("Ctrl+F",),
}

Key = Union[ActionId, str]
Binding = Union[str, Sequence[str], None]       # None disables the shortcut
_NATIVE = QKeySequence.SequenceFormat.NativeText


def _as_tuple(value: Binding) -> tuple[str, ...]:
    if value is None:
        return ()
    return (value,) if isinstance(value, str) else tuple(value)


def _valid(text: str) -> bool:
    return bool(text) and not QKeySequence(text).isEmpty()


class PanelShortcuts(QObject):
    """Keyboard bindings for a NoteSidePanel. Created by `install_shortcuts()`.

    Where each shortcut is active:
      * Note actions (delete, rename, pin, ...) use `Qt.WidgetShortcut` on the
        list view, so they fire only while the list has focus. That keeps Delete
        and F2 working normally in the search box and in the inline title editor.
      * New note and Find use the whole panel (or the whole window when
        `window_wide=True`; a collapsed panel can then be re-opened by Find).

    Two actions bound to the same sequence in the same scope make Qt treat
    both as ambiguous and fire neither, so keep overrides unique.
    Auto-repeat is off for every binding, so holding Delete can't trash a row
    at a time.
    """

    def __init__(self, panel: "NoteSidePanel", overrides: Mapping[Key, Binding] | None = None,
                 *, window_wide: bool = False) -> None:
        super().__init__(panel)
        self._panel = panel
        self._overrides: dict[Key, Binding] = dict(overrides or {})
        self._window_wide = window_wide
        self._enabled = True
        self._defaults: dict[Key, tuple[str, ...]] = {**default_shortcuts(), **_PANEL_DEFAULTS}
        self._shortcuts: list[QShortcut] = []
        self._by_key: dict[Key, list[QShortcut]] = {}
        panel.optionsChanged.connect(self.refresh)
        self._rebuild()

    # ---- queries ------------------------------------------------------
    def sequences(self, key: Key) -> tuple[str, ...]:
        if key in self._overrides:
            return tuple(s for s in _as_tuple(self._overrides[key]) if _valid(s))
        return self._defaults.get(key, ())

    def display_text(self, key: Key) -> str:
        """Platform-native text of the first sequence, or "" if unbound."""
        seqs = self.sequences(key)
        return QKeySequence(seqs[0]).toString(_NATIVE) if seqs else ""

    def bindings(self) -> dict[Key, tuple[str, ...]]:
        """Effective bindings for every known action (handy for a settings screen)."""
        return {key: self.sequences(key) for key in self._defaults}

    # ---- control ------------------------------------------------------
    def is_enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        """Suspend all bindings, for example while a host dialog is open."""
        self._enabled = bool(enabled)
        self.refresh()

    def set_overrides(self, overrides: Mapping[Key, Binding]) -> None:
        self._overrides = dict(overrides)
        self._rebuild()

    def set_window_wide(self, value: bool) -> None:
        if bool(value) != self._window_wide:
            self._window_wide = bool(value)
            self._rebuild()

    def refresh(self, *_) -> None:
        """Enable or disable bindings from the panel's current options."""
        o = self._panel.options
        for key, items in self._by_key.items():
            if key == NEW_NOTE:
                allowed = o.show_new_button
            elif key == FOCUS_SEARCH:
                allowed = o.show_search
            else:
                allowed = o.allows(key)
            for sc in items:
                sc.setEnabled(self._enabled and allowed)

    # ---- construction -------------------------------------------------
    def _clear(self) -> None:
        for sc in self._shortcuts:
            sc.setEnabled(False)            # drop out of the shortcut map right away
            sc.deleteLater()
        self._shortcuts.clear()
        self._by_key.clear()

    def _make(self, key: Key, text: str, widget, context: Qt.ShortcutContext, handler) -> None:
        sc = QShortcut(QKeySequence(text), widget)
        sc.setContext(context)
        sc.setAutoRepeat(False)
        sc.activated.connect(handler)
        self._shortcuts.append(sc)
        self._by_key.setdefault(key, []).append(sc)

    def _rebuild(self) -> None:
        self._clear()
        panel = self._panel
        view = panel.view

        for spec in SPECS:
            for text in self.sequences(spec.id):
                self._make(spec.id, text, view, Qt.ShortcutContext.WidgetShortcut,
                           lambda a=spec.id: self._fire(a))

        ctx = (Qt.ShortcutContext.WindowShortcut if self._window_wide
               else Qt.ShortcutContext.WidgetWithChildrenShortcut)
        for text in self.sequences(NEW_NOTE):
            self._make(NEW_NOTE, text, panel, ctx, self._new_note)
        for text in self.sequences(FOCUS_SEARCH):
            self._make(FOCUS_SEARCH, text, panel, ctx, self._focus_search)
        self.refresh()

    # ---- handlers -----------------------------------------------------
    def _fire(self, action: ActionId) -> None:
        if self._enabled:
            self._panel.perform(action)         # enforces enabled_actions and Trash routing

    def _new_note(self) -> None:
        if self._enabled and can_create_in(self._panel.scope.kind):
            self._panel.request_new_note()

    def _focus_search(self) -> None:
        if self._enabled:
            self._panel.focus_search()


def install_shortcuts(
    panel: "NoteSidePanel", overrides: Mapping[Key, Binding] | None = None,
    *, window_wide: bool = False,
) -> PanelShortcuts:
    """Attach shortcuts to `panel`. Idempotent: returns the existing instance if present."""
    existing = panel.findChild(PanelShortcuts)
    if existing is not None:
        if overrides is not None:
            existing.set_overrides(overrides)
        return existing
    return PanelShortcuts(panel, overrides, window_wide=window_wide)


def shortcut_text(panel: "NoteSidePanel", key: Key) -> str:
    """Display text for `key`, using the panel's bindings or the defaults if none installed."""
    installed = panel.findChild(PanelShortcuts)
    if installed is not None:
        return installed.display_text(key)
    seqs = {**default_shortcuts(), **_PANEL_DEFAULTS}.get(key, ())
    return QKeySequence(seqs[0]).toString(_NATIVE) if seqs else ""
