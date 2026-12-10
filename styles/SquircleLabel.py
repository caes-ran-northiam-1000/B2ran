"""Palette-aware QLabel with a superellipse (squircle) background."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPalette
from PySide6.QtWidgets import QLabel


def squircle_path(
    w: float, h: float, radius: float, n: float = 4.0, steps: int = 24,
) -> QPainterPath:
    """Build a rounded rectangle whose corners follow a superellipse."""
    if n <= 0:
        raise ValueError("n must be greater than zero")
    if steps < 1:
        raise ValueError("steps must be at least 1")
    r = max(0.0, min(float(radius), w / 2, h / 2))
    e = 2.0 / n
    corners = [
        (w - r, r, 1, -1, math.pi / 2, 0.0),
        (w - r, h - r, 1, 1, 0.0, math.pi / 2),
        (r, h - r, -1, 1, math.pi / 2, 0.0),
        (r, r, -1, -1, 0.0, math.pi / 2),
    ]
    points = []
    for cx, cy, sx, sy, t0, t1 in corners:
        for i in range(steps + 1):
            t = t0 + (t1 - t0) * i / steps
            dx = r * abs(math.cos(t)) ** e
            dy = r * abs(math.sin(t)) ** e
            points.append(QPointF(cx + sx * dx, cy + sy * dy))

    path = QPainterPath(points[0])
    for point in points[1:]:
        path.lineTo(point)
    path.closeSubpath()
    return path


class SquircleLabel(QLabel):
    """Word-wrapped QLabel with a soft palette tint and squircle corners."""

    def __init__(
        self, text: str = "", parent=None, *, radius: float = 16,
        exponent: float = 4.0, padding=(12, 10, 12, 10),
        background: QColor | None = None,
    ):
        super().__init__(text, parent)
        self._radius = radius
        self._exponent = exponent
        self._bg = QColor(background) if background is not None else None
        self._dark_theme: bool | None = None
        self.setWordWrap(True)
        self.setContentsMargins(*padding)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAutoFillBackground(False)

    def set_background(self, color: QColor | None):
        self._bg = QColor(color) if color is not None else None
        self.update()

    def set_theme(self, dark: bool):
        """Set the neutral label surface for the application's light or dark theme."""
        self._dark_theme = bool(dark)
        self.update()

    def set_radius(self, radius: float):
        self._radius = radius
        self.update()

    def set_exponent(self, n: float):
        if n <= 0:
            raise ValueError("exponent must be greater than zero")
        self._exponent = n
        self.update()

    def paintEvent(self, event):
        color = self._bg
        if color is None:
            dark = self._dark_theme
            if dark is None:
                dark = self.palette().color(QPalette.ColorRole.Window).lightness() < 128
            color = QColor("#37393E" if dark else "#E9E9E9")
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPath(squircle_path(
            self.width(), self.height(), self._radius, self._exponent,
        ))
        painter.end()
        super().paintEvent(event)


__all__ = ["SquircleLabel", "squircle_path"]
