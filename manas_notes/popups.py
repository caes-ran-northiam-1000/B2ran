"""Reusable squircle popup surfaces and menu controls."""

import math

from PySide6.QtCore import Qt, Signal, QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget, QVBoxLayout, QPushButton, QMenu


def squircle_path(rect, radius=16.0, exponent=4.0, samples=96):
    """Create a smooth superellipse path fitted inside rect."""
    rect = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
    if rect.width() <= 0 or rect.height() <= 0:
        return QPainterPath()

    exponent = max(2.0, float(exponent))
    rx = min(float(radius), rect.width() / 2)
    ry = min(float(radius), rect.height() / 2)
    cx, cy = rect.center().x(), rect.center().y()

    path = QPainterPath()
    for i in range(samples + 1):
        angle = 2 * math.pi * i / samples
        c, s = math.cos(angle), math.sin(angle)
        x = math.copysign(abs(c) ** (2 / exponent), c)
        y = math.copysign(abs(s) ** (2 / exponent), s)
        point = (cx + rx * x, cy + ry * y)
        if i == 0:
            path.moveTo(*point)
        else:
            path.lineTo(*point)
    path.closeSubpath()
    return path


class SquircleCanvas(QWidget):
    """Frameless popup canvas with a painted superellipse surface."""

    closeRequested = Signal()

    def __init__(
        self, parent=None, radius=16,
        background="#ffffff", border="#deded9",
        border_width=1.0, padding=8,
    ):
        super().__init__(
            parent,
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint,
        )
        self._radius = float(radius)
        self._background = QColor(background)
        self._border = QColor(border)
        self._border_width = float(border_width)

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setObjectName("squirclePopupCanvas")

        self.content_layout = QVBoxLayout(self)
        self.content_layout.setContentsMargins(
            padding, padding, padding, padding
        )
        self.content_layout.setSpacing(3)
        self.setMinimumWidth(180)

    def set_colors(self, background, border):
        self._background = QColor(background)
        self._border = QColor(border)
        self.update()

    def popup_at(self, global_position):
        self.adjustSize()
        self.move(global_position)
        self.show()
        self.raise_()
        self.activateWindow()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(
            self._border_width / 2,
            self._border_width / 2,
            -self._border_width / 2,
            -self._border_width / 2,
        )
        path = squircle_path(rect, self._radius)
        painter.fillPath(path, self._background)
        if self._border_width > 0:
            painter.setPen(QPen(self._border, self._border_width))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)


class MenuItem(QPushButton):
    """Flat, left-aligned item for custom popup canvases."""

    triggered = Signal()

    def __init__(self, text="", parent=None, destructive=False):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFlat(True)
        self.setMinimumHeight(34)
        self.setObjectName(
            "squircleMenuItemDestructive"
            if destructive else "squircleMenuItem"
        )
        self.setStyleSheet("""
            QPushButton {
                text-align: left;
                padding: 7px 11px;
                border: 0;
                border-radius: 9px;
                background: transparent;
                color: palette(text);
            }
            QPushButton:hover {
                background: rgba(128, 128, 128, 38);
            }
            QPushButton:pressed {
                background: rgba(128, 128, 128, 65);
            }
            QPushButton:disabled {
                color: palette(mid);
            }
            QPushButton#squircleMenuItemDestructive {
                color: #c04444;
            }
            QPushButton#squircleMenuItemDestructive:hover {
                background: rgba(192, 68, 68, 28);
            }
        """)
        self.clicked.connect(self.triggered.emit)


class SquircleMenu(QMenu):
    """QMenu-compatible rounded menu retaining native QAction behavior."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setObjectName("squircleMenu")
        self.setSeparatorsCollapsible(True)
        self.setContentsMargins(5, 5, 5, 5)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
