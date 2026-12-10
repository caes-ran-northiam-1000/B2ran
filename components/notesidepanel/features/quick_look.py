from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QFontMetrics, QGuiApplication, QPainter, QPalette
from PySide6.QtWidgets import QAbstractItemView, QFrame, QLabel, QTextBrowser, QVBoxLayout, QWidget

from ..core.note_item import NoteItem
from ..theme.palette import outline, surface, with_alpha
from ..view.squircle import paint_squircle

if TYPE_CHECKING:  # pragma: no cover
    from ..widgets.note_side_panel import NoteSidePanel

ContentProvider = Callable[[NoteItem], "str | None"]


class _SafeBrowser(QTextBrowser):
    """Markdown view that never follows links or loads files or network resources."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        self.document().setDocumentMargin(0)

    def loadResource(self, resource_type, name):            # noqa: N802 - Qt override
        return None


class QuickLookPopup(QWidget):
    """Frameless squircle card that shows a note without taking keyboard focus."""

    def __init__(self, parent: QWidget, width: int = 380, height: int = 280) -> None:
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.resize(width, height)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(4)
        self._title = QLabel(self)
        font = self._title.font()
        font.setBold(True)
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * 1.15)
        self._title.setFont(font)
        self._meta = QLabel(self)
        self._meta.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self._body = _SafeBrowser(self)
        layout.addWidget(self._title)
        layout.addWidget(self._meta)
        layout.addSpacing(6)
        layout.addWidget(self._body, 1)

    def set_content(self, title: str, meta: str, markdown: str) -> None:
        width = self.width() - 36
        self._title.setText(QFontMetrics(self._title.font()).elidedText(
            title, Qt.TextElideMode.ElideRight, width))
        self._meta.setText(QFontMetrics(self._meta.font()).elidedText(
            meta, Qt.TextElideMode.ElideRight, width))
        self._body.setMarkdown(markdown)
        self._body.verticalScrollBar().setValue(0)

    def paintEvent(self, event) -> None:
        pal = self.palette()
        p = QPainter(self)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        paint_squircle(p, rect.translated(0, 2), 18.0, with_alpha(pal.color(QPalette.ColorRole.Shadow), 0.10))
        paint_squircle(p, rect.adjusted(0, 0, 0, -2), 18.0, surface(pal, 0.035), outline(pal, 0.16))


class QuickLookController(QObject):
    """Space-bar preview of the selected note, Finder style.

    Press the key to open, press it again or Esc to close. While open it follows the
    selection (arrow keys) and closes on multi-selection, focus loss, collapse,
    scope change or when the app goes to the background. The popup never takes focus.
    Locked notes show a placeholder, never their text. Use `set_content_provider`
    to supply your own Markdown (decrypted text, rendered attachments, ...).

    Space also feeds the list's type-ahead search, so the key is configurable.
    """

    shown = Signal(str)
    hidden = Signal()

    def __init__(self, panel: "NoteSidePanel", *, key: Qt.Key = Qt.Key.Key_Space,
                 max_chars: int = 4000, width: int = 380, height: int = 280) -> None:
        super().__init__(panel)
        self._panel = panel
        self._view = panel.view
        self._key = key
        self._max_chars = max_chars
        self._content: ContentProvider | None = None
        self._current: str | None = None
        self._popup = QuickLookPopup(panel, width, height)
        self._popup.hide()

        self._defer = QTimer(self)
        self._defer.setSingleShot(True)
        self._defer.setInterval(0)
        self._defer.timeout.connect(self._refresh)

        self._view.installEventFilter(self)
        panel.selectionIdsChanged.connect(self._on_selection)
        panel.collapsedChanged.connect(lambda *_: self.hide_popup())
        panel.scopeChanged.connect(lambda *_: self.hide_popup())
        app = QGuiApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(self._on_app_state)

    # ---- API ----------------------------------------------------------
    def set_content_provider(self, provider: ContentProvider | None) -> None:
        """`provider(note)` returns Markdown, or None to use the built-in text."""
        self._content = provider

    def is_visible(self) -> bool:
        return self._popup.isVisible()

    def toggle(self) -> None:
        if self.is_visible():
            self.hide_popup()
            return
        ids = self._panel.selected_ids()
        note_id = ids[0] if len(ids) == 1 else (self._panel.current_id() if not ids else None)
        if note_id:
            self.show_for(note_id)

    def show_for(self, note_id: str) -> None:
        note = self._panel.note(note_id)
        if note is None:
            return
        self._current = note_id
        self._popup.set_content(note.display_title, self._meta_line(note), self._markdown(note))
        self._place(note_id)
        self._popup.show()
        self.shown.emit(note_id)

    def hide_popup(self) -> None:
        self._defer.stop()
        if self._popup.isVisible():
            self._popup.hide()
            self._current = None
            self.hidden.emit()

    def uninstall(self) -> None:
        self.hide_popup()
        self._view.removeEventFilter(self)
        self._popup.deleteLater()
        self.deleteLater()

    # ---- content ------------------------------------------------------
    @staticmethod
    def _meta_line(note: NoteItem) -> str:
        parts = [note.modified.astimezone().strftime("%d %b %Y, %H:%M")]
        if note.tags:
            parts.append("  ".join(f"#{t}" for t in note.tags))
        return " · ".join(parts)

    def _markdown(self, note: NoteItem) -> str:
        if self._content is not None:
            custom = self._content(note)
            if custom is not None:
                return custom
        if note.locked:
            return "*This note is locked.*"
        body = note.body.strip()
        if not body:
            return "*Empty note*"
        if len(body) > self._max_chars:
            body = body[: self._max_chars].rstrip() + "\n\n…"
        return body

    # ---- placement ----------------------------------------------------
    def _place(self, note_id: str) -> None:
        panel, view, popup = self._panel, self._view, self._popup
        screen = panel.screen().availableGeometry()
        idx = panel.proxy.index_for_id(note_id)
        origin = panel.mapToGlobal(QPoint(0, 0))
        row_top = (view.viewport().mapToGlobal(view.visualRect(idx).topLeft()).y()
                   if idx.isValid() else origin.y())
        size = popup.size()
        right = origin.x() + panel.width() + 8
        left = origin.x() - size.width() - 8
        x = right if right + size.width() <= screen.right() else max(screen.left(), left)
        y = min(max(row_top, screen.top() + 8), screen.bottom() - size.height() - 8)
        popup.move(x, y)

    # ---- events -------------------------------------------------------
    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is not self._view:
            return False
        kind = event.type()
        if kind == QEvent.Type.KeyPress:
            if (event.key() == self._key and event.modifiers() == Qt.KeyboardModifier.NoModifier
                    and self._view.state() != QAbstractItemView.State.EditingState):
                if not event.isAutoRepeat():
                    self.toggle()
                return True
            if event.key() == Qt.Key.Key_Escape and self.is_visible():
                self.hide_popup()
                return True
        elif kind in (QEvent.Type.FocusOut, QEvent.Type.Hide):
            self.hide_popup()
        return False

    def _on_selection(self, ids: list[str]) -> None:
        if not self.is_visible():
            return
        if len(ids) == 1:
            self._current = ids[0]
            self._defer.start()         # let the view scroll first, then place the card
        else:
            self.hide_popup()

    def _refresh(self) -> None:
        if self._current and self.is_visible():
            self.show_for(self._current)

    def _on_app_state(self, state) -> None:
        if state != Qt.ApplicationState.ApplicationActive:
            self.hide_popup()


def install(panel: "NoteSidePanel", **options) -> QuickLookController:
    existing = panel.findChild(QuickLookController)
    return existing if existing is not None else QuickLookController(panel, **options)
