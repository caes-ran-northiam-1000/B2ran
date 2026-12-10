from __future__ import annotations

from PySide6.QtCore import QEvent, QMargins, QObject, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QWidget

from ..theme.icons import make_icon
from ..theme.palette import outline, surface, with_alpha
from ..view.squircle import paint_squircle

_PAD = QMargins(10, 2, 10, 8)     # space between the widget edge and the pill
_ICON = 14
_RADIUS = 11.0


class SearchBar(QWidget):
    """Squircle search field: magnifier icon, clear button, debounced `queryChanged`."""

    queryChanged = Signal(str)       # debounced; emitted immediately when cleared
    returnPressed = Signal()         # query is flushed first
    escapePressed = Signal()         # Esc on an empty field
    downPressed = Signal()           # hand focus to the list

    def __init__(self, placeholder: str = "Search notes", debounce_ms: int = 150,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._edit = QLineEdit(self)
        self._edit.setFrame(False)
        self._edit.setPlaceholderText(placeholder)
        self._edit.setClearButtonEnabled(True)
        self._edit.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
        pal = self._edit.palette()
        pal.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
        self._edit.setPalette(pal)
        self._edit.installEventFilter(self)
        self.setFocusProxy(self._edit)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(_PAD.left() + 10 + _ICON + 6, _PAD.top() + 3,
                                  _PAD.right() + 6, _PAD.bottom() + 3)
        layout.addWidget(self._edit)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(debounce_ms)
        self._timer.timeout.connect(self._flush)
        self._edit.textChanged.connect(self._on_text)
        self._edit.returnPressed.connect(self._on_return)

    # ---- API ----------------------------------------------------------
    def text(self) -> str:
        return self._edit.text()

    def set_text(self, text: str, emit: bool = True) -> None:
        if emit:
            self._edit.setText(text)
            return
        self._timer.stop()
        self._edit.blockSignals(True)
        self._edit.setText(text)
        self._edit.blockSignals(False)

    def clear(self) -> None:
        self._edit.clear()

    def set_debounce(self, ms: int) -> None:
        self._timer.setInterval(max(0, int(ms)))

    def set_placeholder(self, text: str) -> None:
        self._edit.setPlaceholderText(text)

    def focus_search(self) -> None:
        self._edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self._edit.selectAll()

    # ---- internals ----------------------------------------------------
    def _on_text(self, text: str) -> None:
        if not text:
            self._timer.stop()
            self.queryChanged.emit("")
        else:
            self._timer.start()

    def _flush(self) -> None:
        self.queryChanged.emit(self._edit.text())

    def _on_return(self) -> None:
        if self._timer.isActive():
            self._timer.stop()
            self._flush()
        self.returnPressed.emit()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is self._edit:
            kind = event.type()
            if kind == QEvent.Type.KeyPress:
                key = event.key()
                if key == Qt.Key.Key_Down:
                    self.downPressed.emit()
                    return True
                if key == Qt.Key.Key_Escape:
                    if self._edit.text():
                        self._edit.clear()
                    else:
                        self.escapePressed.emit()
                    return True
            elif kind in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
                self.update()
        return super().eventFilter(obj, event)

    def paintEvent(self, event) -> None:
        pal = self.palette()
        pill = QRectF(self.rect()).adjusted(_PAD.left(), _PAD.top(), -_PAD.right(), -_PAD.bottom())
        if self._edit.hasFocus():
            border, width = with_alpha(pal.color(QPalette.ColorRole.Highlight), 0.85), 1.5
        else:
            border, width = outline(pal, 0.08), 1.0
        p = QPainter(self)
        paint_squircle(p, pill, _RADIUS, surface(pal, 0.07), border, width)
        icon = make_icon("search", with_alpha(pal.color(QPalette.ColorRole.WindowText), 0.55), _ICON)
        r = QRect(0, 0, _ICON, _ICON)
        r.moveCenter(QPoint(int(pill.left()) + 10 + _ICON // 2, int(pill.center().y())))
        icon.paint(p, r)
