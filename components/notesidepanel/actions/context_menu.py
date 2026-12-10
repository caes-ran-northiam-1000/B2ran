from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import QMenu

from ..core.enums import ActionId, ScopeKind
from ..theme.icons import make_icon, themed_icon
from .registry import available_specs, can_create_in, icon_for, label_for
from .shortcuts import NEW_NOTE, shortcut_text

if TYPE_CHECKING:  # pragma: no cover
    from ..widgets.note_side_panel import NoteSidePanel

ExtendMenu = Callable[[QMenu, "NoteSidePanel", "list[str]"], None]

_DANGER = QColor("#D9534F")
_ICON_PX = 16


def _icon(menu: QMenu, name: str | None, danger: bool = False) -> QIcon | None:
    if name is None:
        return None
    return make_icon(name, _DANGER, _ICON_PX) if danger else themed_icon(menu, name, _ICON_PX)


def _add(menu: QMenu, text: str, slot: Callable[[], None], *,
         icon: QIcon | None = None, shortcut: str = "", name: str = ""):
    # "\t" puts the key hint in the shortcut column without registering a real
    # shortcut on the (short-lived) menu, so it can never clash with the panel's own.
    act = menu.addAction(f"{text}\t{shortcut}" if shortcut else text)
    if icon is not None:
        act.setIcon(icon)
    if name:
        act.setObjectName(name)
    act.triggered.connect(lambda _checked=False: slot())
    return act


def _blank_area(menu: QMenu, panel: "NoteSidePanel") -> None:
    options, kind = panel.options, panel.scope.kind
    if kind is ScopeKind.TRASH:
        if options.allows(ActionId.DELETE_FOREVER) and panel.proxy.rowCount() > 0:
            text = "Delete Shown Permanently…" if panel.proxy.is_filtering else "Empty Trash…"
            _add(menu, text,
                 lambda: panel.perform(ActionId.DELETE_FOREVER, panel.visible_ids()),
                 icon=_icon(menu, "trash", danger=True), name="action_empty_trash")
    elif can_create_in(kind):
        _add(menu, "New Note", panel.request_new_note, icon=_icon(menu, "plus"),
             shortcut=shortcut_text(panel, NEW_NOTE), name="action_new_note")
    if panel.proxy.rowCount() > 0:
        if not menu.isEmpty():
            menu.addSeparator()
        _add(menu, "Select All", panel.select_all, name="action_select_all")


def build_context_menu(
    panel: "NoteSidePanel", ids: list[str], *, extend: ExtendMenu | None = None,
) -> QMenu | None:
    """Right-click menu for `ids` (an empty list means the blank area of the list).

    Returns None when there is nothing sensible to show. `extend(menu, panel, ids)`
    runs last and may append host-specific items. The caller owns the menu
    (NoteSidePanel pops it up and deletes it).
    """
    ids = list(ids)
    notes = panel.notes_for(ids)
    if ids and not notes:
        return None

    menu = QMenu(panel)
    if not ids:
        _blank_area(menu, panel)
    else:
        last_group: int | None = None
        for spec in available_specs(panel.options, panel.scope.kind, len(notes)):
            if last_group is not None and spec.group != last_group:
                menu.addSeparator()
            last_group = spec.group
            _add(
                menu, label_for(spec, notes),
                lambda a=spec.id: panel.perform(a, ids),     # ids frozen at build time
                icon=_icon(menu, icon_for(spec, notes), spec.danger),
                shortcut=shortcut_text(panel, spec.id),
                name=f"action_{spec.id.name.lower()}",
            )

    if extend is not None:
        extend(menu, panel, ids)
    if menu.isEmpty():
        menu.deleteLater()
        return None
    return menu


def make_menu_builder(extend: ExtendMenu | None = None):
    """A builder for `panel.set_context_menu_builder(...)` that adds your own items.

        panel.set_context_menu_builder(make_menu_builder(extend=my_extra_items))
    """
    def builder(panel: "NoteSidePanel", ids: list[str]) -> QMenu | None:
        return build_context_menu(panel, ids, extend=extend)
    return builder
