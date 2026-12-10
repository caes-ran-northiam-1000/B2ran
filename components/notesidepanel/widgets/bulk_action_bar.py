from __future__ import annotations

from typing import Iterable

from PySide6.QtCore import QEasingCurve, QMargins, QPropertyAnimation, QRectF, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ..core.enums import ActionId, ScopeKind
from ..theme.palette import outline, surface
from ..view.squircle import paint_squircle
from .header_bar import IconToolButton

_PAD = QMargins(10, 4, 10, 8)
_UNBOUNDED = 16777215
_DANGER = QColor("#D9534F")

_Entry = tuple[ActionId, str, str]      # action, icon name, tooltip

_DEFAULT: tuple[_Entry, ...] = (
    (ActionId.PIN, "pin", "Pin / unpin"),
    (ActionId.MOVE, "folder", "Move to…"),
    (ActionId.TAG, "tag", "Add tag…"),
    (ActionId.EXPORT, "export", "Export…"),
    (ActionId.ARCHIVE, "archive", "Archive"),
    (ActionId.DELETE, "trash", "Move to Trash"),
)
_LAYOUTS: dict[ScopeKind, tuple[_Entry, ...]] = {
    ScopeKind.TRASH: (
        (ActionId.RESTORE, "restore", "Restore"),
        (ActionId.DELETE_FOREVER, "trash", "Delete forever"),
    ),
    ScopeKind.ARCHIVE: (
        (ActionId.ARCHIVE, "restore", "Unarchive"),
        (ActionId.MOVE, "folder", "Move to…"),
        (ActionId.TAG, "tag", "Add tag…"),
        (ActionId.DELETE, "trash", "Move to Trash"),
    ),
}


class BulkActionBar(QWidget):
    """Slides in under the list when several notes are selected.

    The panel feeds it the selection size and the current scope; it only
    emits which action was clicked.
    """

    actionTriggered = Signal(object)     # ActionId
    clearRequested = Signal()

    def __init__(self, enabled_actions: Iterable[ActionId] = (), parent: QWidget | None = None, *,
                 min_count: int = 2, animated: bool = True) -> None:
        super().__init__(parent)
        self._enabled = frozenset(enabled_actions)
        self._scope_kind = ScopeKind.ALL
        self._min = min_count
        self._animated = animated
        self._shown = False

        outer = QHBoxLayout(self)
        outer.setContentsMargins(_PAD.left() + 12, _PAD.top() + 5, _PAD.right() + 6, _PAD.bottom() + 5)
        outer.setSpacing(2)
        self._label = QLabel(self)
        font = self._label.font()
        font.setBold(True)
        self._label.setFont(font)
        self._buttons = QHBoxLayout()
        self._buttons.setContentsMargins(0, 0, 0, 0)
        self._buttons.setSpacing(2)
        self._close = IconToolButton("close", "Clear selection", self)
        outer.addWidget(self._label)
        outer.addStretch(1)
        outer.addLayout(self._buttons)
        outer.addSpacing(4)
        outer.addWidget(self._close)
        self._close.clicked.connect(self.clearRequested)

        self._anim = QPropertyAnimation(self, b"maximumHeight", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._on_anim_finished)

        self.hide()
        self._rebuild()

    # ---- API ----------------------------------------------------------
    def set_selection(self, count: int, scope_kind: ScopeKind = ScopeKind.ALL) -> None:
        if scope_kind is not self._scope_kind:
            self._scope_kind = scope_kind
            self._rebuild()
        if count:
            self._label.setText(f"{count} selected")
        self._set_shown(count >= self._min)

    def set_enabled_actions(self, actions: Iterable[ActionId]) -> None:
        actions = frozenset(actions)
        if actions != self._enabled:
            self._enabled = actions
            self._rebuild()

    # ---- buttons ------------------------------------------------------
    def _rebuild(self) -> None:
        while self._buttons.count():
            item = self._buttons.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for action, icon, tip in _LAYOUTS.get(self._scope_kind, _DEFAULT):
            if action not in self._enabled:
                continue
            btn = IconToolButton(icon, tip, self)
            if action in (ActionId.DELETE, ActionId.DELETE_FOREVER):
                btn.set_tint(_DANGER)
            btn.clicked.connect(lambda _=False, a=action: self.actionTriggered.emit(a))
            self._buttons.addWidget(btn)

    # ---- show / hide animation ----------------------------------------
    def _set_shown(self, shown: bool) -> None:
        if shown == self._shown:
            return
        self._shown = shown
        self._anim.stop()
        parent = self.parentWidget()
        if not self._animated or parent is None or not parent.isVisible():
            self.setMaximumHeight(_UNBOUNDED)
            self.setVisible(shown)
            return
        if shown:
            if not self.isVisible():
                self.setMaximumHeight(0)
                self.show()
            self._anim.setStartValue(self.height())
            self._anim.setEndValue(self.sizeHint().height())
        else:
            self._anim.setStartValue(self.height())
            self._anim.setEndValue(0)
        self._anim.start()

    def _on_anim_finished(self) -> None:
        if not self._shown:
            self.hide()
        self.setMaximumHeight(_UNBOUNDED)

    def paintEvent(self, event) -> None:
        pal = self.palette()
        rect = QRectF(self.rect()).adjusted(_PAD.left(), _PAD.top(), -_PAD.right(), -_PAD.bottom())
        p = QPainter(self)
        paint_squircle(p, rect, 12.0, surface(pal, 0.08), outline(pal, 0.10))
