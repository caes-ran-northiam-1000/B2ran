from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen

DEFAULT_EXPONENT = 4.0     # 2.0 = circular corner, 4-5 = squircle


@lru_cache(maxsize=256)
def squircle_path(
    width: float, height: float, radius: float,
    exponent: float = DEFAULT_EXPONENT, steps: int = 16,
) -> QPainterPath:
    """Closed path at the origin; corners follow |x|^n + |y|^n = r^n."""
    r = max(0.0, min(radius, width / 2, height / 2))
    e = 2.0 / exponent
    corners = (  # centre x, centre y, sign x, sign y, t start, t end (clockwise from top-right)
        (width - r, r, 1, -1, math.pi / 2, 0.0),
        (width - r, height - r, 1, 1, 0.0, math.pi / 2),
        (r, height - r, -1, 1, math.pi / 2, 0.0),
        (r, r, -1, -1, 0.0, math.pi / 2),
    )
    pts: list[QPointF] = []
    for cx, cy, sx, sy, t0, t1 in corners:
        for i in range(steps + 1):
            t = t0 + (t1 - t0) * i / steps
            pts.append(QPointF(
                cx + sx * r * abs(math.cos(t)) ** e,
                cy + sy * r * abs(math.sin(t)) ** e,
            ))
    path = QPainterPath(pts[0])
    for p in pts[1:]:
        path.lineTo(p)
    path.closeSubpath()
    return path


def squircle_path_for(rect: QRectF, radius: float, exponent: float = DEFAULT_EXPONENT) -> QPainterPath:
    """Squircle positioned at `rect` (a fresh copy, safe to modify)."""
    base = squircle_path(round(rect.width(), 2), round(rect.height(), 2), float(radius), exponent)
    return base.translated(rect.topLeft())


def paint_squircle(
    painter: QPainter, rect: QRectF, radius: float,
    fill: QColor | None = None, border: QColor | None = None,
    border_width: float = 1.0, exponent: float = DEFAULT_EXPONENT,
) -> None:
    if rect.width() <= 0 or rect.height() <= 0:
        return
    if border is not None:
        half = border_width / 2
        rect = rect.adjusted(half, half, -half, -half)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(border, border_width) if border is not None else Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(fill) if fill is not None else Qt.BrushStyle.NoBrush)
    painter.drawPath(squircle_path_for(rect, radius, exponent))
    painter.restore()
