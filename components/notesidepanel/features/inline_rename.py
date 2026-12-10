from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QModelIndex, QObject, QPoint, QPointF, QTimer, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QGuiApplication
from PySide6.QtWidgets import QApplication, QStyleOptionViewItem

from ..core.enums import ActionId, ScopeKind
from ..core.roles import NoteRole as R

if TYPE_CHECKING:  # pragma: no cover
    from ..widgets.note_side_panel import NoteSidePanel


class InlineRenameController(QObject):
    """Mouse triggers for renaming a note in place.

    The editor itself lives in `NoteDelegate`, and F2 is already bound by
    `actions/shortcuts.py`. This adds:

    * double_click_title: double-clicking the title text renames; double-clicking
      anywhere else on the row still activates the note.
    * slow_click: clicking the title of the already-selected note, then waiting a
      moment, renames it (Explorer and Finder style). Off by default.

    Renaming is refused in the Trash scope, and when `inline_rename` or
    `ActionId.RENAME` is disabled in the panel's options.
    """

    def __init__(self, panel: "NoteSidePanel", *, double_click_title: bool = True,
                 slow_click: bool = False) -> None:
        super().__init__(panel)
        self._panel = panel
        self._view = panel.view
        self._vp = self._view.viewport()
        self._dbl = double_click_title
        self._slow = slow_click
        self._armed: str | None = None

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._slow_fire)
        self._vp.installEventFilter(self)
        self._view.installEventFilter(self)
        panel.selectionIdsChanged.connect(lambda *_: self._cancel())

    # ---- API ----------------------------------------------------------
    def can_rename(self) -> bool:
        o = self._panel.options
        return o.inline_rename and o.allows(ActionId.RENAME) and self._panel.scope.kind is not ScopeKind.TRASH

    def start(self, note_id: str | None = None) -> None:
        if self.can_rename():
            self._panel.begin_rename(note_id)

    def uninstall(self) -> None:
        self._cancel()
        self._vp.removeEventFilter(self)
        self._view.removeEventFilter(self)
        self.deleteLater()

    # ---- hit testing --------------------------------------------------
    def _title_hit(self, pos: QPoint) -> QModelIndex | None:
        view = self._view
        idx = view.indexAt(pos)
        if not idx.isValid():
            return None
        opt = QStyleOptionViewItem()
        opt.rect = view.visualRect(idx)
        opt.font = view.font()
        opt.widget = view
        rect = view.delegate.title_rect(opt, idx)
        font = QFont(view.font())
        font.setWeight(QFont.Weight.DemiBold)
        text = str(idx.data(R.TitleRole) or "")
        icon = idx.data(R.IconRole)
        if icon:
            text = f"{icon}  {text}"
        rect.setWidth(min(rect.width(), QFontMetricsF(font).horizontalAdvance(text) + 16))
        return idx if rect.adjusted(0, -3, 0, 3).contains(QPointF(pos)) else None

    # ---- events -------------------------------------------------------
    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        kind = event.type()
        if obj is self._vp:
            if kind == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
                self._cancel()
                if self._dbl and self.can_rename():
                    idx = self._title_hit(event.position().toPoint())
                    if idx is not None:
                        self.start(str(idx.data(R.IdRole)))
                        return True             # swallow it, so the note isn't also "activated"
            elif kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self._cancel()
                self._arm(event)
            elif kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                self._release(event)
            elif kind in (QEvent.Type.Wheel, QEvent.Type.Leave):
                self._cancel()
        elif obj is self._view and kind in (QEvent.Type.KeyPress, QEvent.Type.FocusOut):
            self._cancel()
        return False

    def _arm(self, event) -> None:
        if not (self._slow and self.can_rename()):
            return
        if event.modifiers() != Qt.KeyboardModifier.NoModifier:
            return
        idx = self._title_hit(event.position().toPoint())
        if idx is None:
            return
        note_id = str(idx.data(R.IdRole))
        if self._panel.selected_ids() == [note_id]:      # only an already-selected note
            self._armed = note_id

    def _release(self, event) -> None:
        if self._armed is None:
            return
        idx = self._title_hit(event.position().toPoint())
        if idx is not None and str(idx.data(R.IdRole)) == self._armed:
            self._timer.start(QApplication.doubleClickInterval() + 150)
        else:
            self._armed = None

    def _slow_fire(self) -> None:
        note_id, self._armed = self._armed, None
        if (note_id and self._panel.selected_ids() == [note_id]
                and QGuiApplication.mouseButtons() == Qt.MouseButton.NoButton):
            self.start(note_id)

    def _cancel(self) -> None:
        self._timer.stop()
        self._armed = None


def install(panel: "NoteSidePanel", **options) -> InlineRenameController:
    existing = panel.findChild(InlineRenameController)
    return existing if existing is not None else InlineRenameController(panel, **options)
