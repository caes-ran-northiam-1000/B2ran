from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, Qt, QSize, Signal
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..theme.palette import with_alpha

HANDLE_WIDTH = 6
_UNBOUNDED = 16777215


class _ResizeHandle(QWidget):
    pressed = Signal(int)          # global x
    moved = Signal(int)
    released = Signal()
    resetRequested = Signal()

    def __init__(self, edge: Qt.Edge, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._edge = edge
        self._dragging = False
        self._hover = False
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setToolTip("Drag to resize, double-click to reset")

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self.pressed.emit(int(event.globalPosition().x()))
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            self.moved.emit(int(event.globalPosition().x()))
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.released.emit()
            self.update()
            event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.resetRequested.emit()

    def paintEvent(self, event) -> None:
        pal = self.palette()
        p = QPainter(self)
        right = self._edge == Qt.Edge.RightEdge
        p.fillRect(self.width() - 1 if right else 0, 0, 1, self.height(),
                   with_alpha(pal.color(QPalette.ColorRole.WindowText), 0.12))
        if self._hover or self._dragging:
            p.fillRect(self.width() - 2 if right else 0, 0, 2, self.height(),
                       with_alpha(pal.color(QPalette.ColorRole.Highlight), 0.7))


class CollapsibleFrame(QWidget):
    """Hosts one content widget; adds a drag handle, collapse/expand and width limits.

    Put it in a QHBoxLayout (not a QSplitter): it manages its own fixed width.
    When `resizable` is False the width is left to the host layout and only
    collapsing is controlled here. The content keeps a constant width while
    collapsing, so it slides out instead of reflowing.
    """

    collapsedChanged = Signal(bool)
    widthChanged = Signal(int)          # the expanded width changed

    def __init__(
        self, parent: QWidget | None = None, *,
        min_width: int = 220, default_width: int = 300, max_width: int = 520,
        resizable: bool = True, collapsible: bool = True,
        edge: Qt.Edge = Qt.Edge.RightEdge, animated: bool = True,
    ) -> None:
        super().__init__(parent)
        self._min_w = int(min_width)
        self._max_w = max(int(max_width), self._min_w)
        self._default_w = self._clamp(default_width)
        self._expanded_width = self._default_w
        self._resizable = resizable
        self._collapsible = collapsible
        self._edge = edge
        self._animated = animated
        self._collapsed = False
        self._animating = False
        self._content: QWidget | None = None
        self._drag_x = 0
        self._drag_w = 0

        self._handle = _ResizeHandle(edge, self)
        self._handle.pressed.connect(self._on_drag_start)
        self._handle.moved.connect(self._on_drag)
        self._handle.resetRequested.connect(lambda: self.set_expanded_width(self._default_w))

        self._anim = QPropertyAnimation(self, b"animatedWidth", self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._on_anim_finished)

        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self._sync_constraints()

    # ---- animated property --------------------------------------------
    def _get_animated_width(self) -> int:
        return self.width()

    def _set_animated_width(self, value: int) -> None:
        self.setFixedWidth(max(0, int(value)))

    animatedWidth = Property(int, _get_animated_width, _set_animated_width)

    # ---- content ------------------------------------------------------
    def set_content(self, widget: QWidget) -> None:
        if self._content is not None:
            self._content.setParent(None)
        self._content = widget
        widget.setParent(self)
        widget.setVisible(not self._collapsed)
        self._handle.raise_()
        self._relayout()

    def content(self) -> QWidget | None:
        return self._content

    # ---- configuration ------------------------------------------------
    def _clamp(self, width: int) -> int:
        return max(self._min_w, min(self._max_w, int(width)))

    def set_width_limits(self, min_width: int, max_width: int, default_width: int | None = None) -> None:
        self._min_w = int(min_width)
        self._max_w = max(int(max_width), self._min_w)
        if default_width is not None:
            self._default_w = self._clamp(default_width)
        self._expanded_width = self._clamp(self._expanded_width)
        self._sync_constraints()

    def width_limits(self) -> tuple[int, int]:
        return self._min_w, self._max_w

    def set_resizable(self, value: bool) -> None:
        value = bool(value)
        if value == self._resizable:
            return
        if not value and not self._collapsed and self.width() > 0:
            self._expanded_width = self._clamp(self.width())
        self._resizable = value
        self._sync_constraints()

    def set_collapsible(self, value: bool) -> None:
        self._collapsible = bool(value)
        if not value and self._collapsed:
            self.set_collapsed(False, animated=False)

    def is_resizable(self) -> bool:
        return self._resizable

    def is_collapsible(self) -> bool:
        return self._collapsible

    # ---- width --------------------------------------------------------
    def expanded_width(self) -> int:
        return self._expanded_width

    def set_expanded_width(self, width: int) -> None:
        w = self._clamp(width)
        if w == self._expanded_width:
            return
        self._expanded_width = w
        if self._resizable and not self._collapsed and not self._animating:
            self.setFixedWidth(w)
        self.updateGeometry()
        self._relayout()
        self.widthChanged.emit(w)

    def _on_drag_start(self, global_x: int) -> None:
        self._drag_x = global_x
        self._drag_w = self.width()

    def _on_drag(self, global_x: int) -> None:
        delta = global_x - self._drag_x
        if self._edge == Qt.Edge.LeftEdge:
            delta = -delta
        self.set_expanded_width(self._drag_w + delta)

    # ---- collapse -----------------------------------------------------
    def is_collapsed(self) -> bool:
        return self._collapsed

    def collapse(self, animated: bool | None = None) -> None:
        self.set_collapsed(True, animated)

    def expand(self, animated: bool | None = None) -> None:
        self.set_collapsed(False, animated)

    def toggle(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, collapsed: bool, animated: bool | None = None) -> None:
        collapsed = bool(collapsed)
        if collapsed and not self._collapsible:
            return
        if collapsed == self._collapsed:
            return
        animated = self._animated if animated is None else animated
        self._anim.stop()
        if collapsed and not self._resizable and self.width() > 0:
            self._expanded_width = self._clamp(self.width())
        start = self.width()
        self._collapsed = collapsed
        self._handle.hide()
        if self._content is not None and not collapsed:
            self._content.show()
        end = 0 if collapsed else self._expanded_width
        if animated and self.isVisible():
            self._animating = True
            self._anim.setStartValue(start)
            self._anim.setEndValue(end)
            self._anim.start()
        else:
            self._animating = False
            self._finish_state()
        self.collapsedChanged.emit(collapsed)

    def _on_anim_finished(self) -> None:
        self._animating = False
        self._finish_state()

    def _finish_state(self) -> None:
        if self._content is not None:
            self._content.setVisible(not self._collapsed)
        self._sync_constraints()

    def _sync_constraints(self) -> None:
        if self._collapsed:
            self.setFixedWidth(0)
        elif self._resizable:
            self.setFixedWidth(self._expanded_width)
        else:
            self.setMinimumWidth(self._min_w)
            self.setMaximumWidth(_UNBOUNDED)
        self._handle.setVisible(self._resizable and not self._collapsed and not self._animating)
        self.updateGeometry()
        self._relayout()

    # ---- geometry -----------------------------------------------------
    def _relayout(self) -> None:
        if self._content is None:
            return
        w, h = self.width(), self.height()
        hw = HANDLE_WIDTH if self._resizable else 0
        if self._animating or self._collapsed:
            cw = max(self._expanded_width - hw, 0)      # constant width: slide, don't squash
        else:
            cw = max(w - hw, 0)
        if self._edge == Qt.Edge.RightEdge:
            self._content.setGeometry(0, 0, cw, h)
            self._handle.setGeometry(w - hw, 0, hw, h)
        else:
            self._content.setGeometry(w - cw, 0, cw, h)
            self._handle.setGeometry(0, 0, hw, h)
        self._handle.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._relayout()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._relayout()

    def sizeHint(self) -> QSize:
        ch = self._content.sizeHint().height() if self._content else 0
        return QSize(0 if self._collapsed else self._expanded_width, max(ch, 240))

    def minimumSizeHint(self) -> QSize:
        if self._collapsed:
            return QSize(0, 0)
        ch = self._content.minimumSizeHint().height() if self._content else 0
        return QSize(self._min_w, ch)
