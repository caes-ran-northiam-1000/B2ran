from __future__ import annotations

from functools import lru_cache
from typing import Callable, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QWidget

_BOX = 24.0          # every icon is drawn in a 24 x 24 box
_STROKE = 1.9
Point = tuple[float, float]
_Painter = Callable[[QPainter], None]


def _lines(p: QPainter, *segments: tuple[float, float, float, float]) -> None:
    for x1, y1, x2, y2 in segments:
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def _path(p: QPainter, points: Sequence[Point], closed: bool = False) -> None:
    path = QPainterPath(QPointF(*points[0]))
    for pt in points[1:]:
        path.lineTo(QPointF(*pt))
    if closed:
        path.closeSubpath()
    p.drawPath(path)


def _plus(p):          _lines(p, (12, 5, 12, 19), (5, 12, 19, 12))
def _close(p):         _lines(p, (6, 6, 18, 18), (18, 6, 6, 18))
def _check(p):         _path(p, [(5, 12.5), (10, 17.5), (19, 7)])
def _chev_left(p):     _path(p, [(15, 5), (8, 12), (15, 19)])
def _chev_right(p):    _path(p, [(9, 5), (16, 12), (9, 19)])
def _chev_down(p):     _path(p, [(5, 9), (12, 16), (19, 9)])
def _sort(p):          _lines(p, (4, 7, 20, 7), (4, 12, 15, 12), (4, 17, 10, 17))
def _filter(p):        _path(p, [(4, 5), (20, 5), (14, 12.5), (14, 19), (10, 17), (10, 12.5)], True)
def _folder(p):        _path(p, [(3, 6.5), (9, 6.5), (11, 9), (21, 9), (21, 19), (3, 19)], True)
def _export(p):
    _path(p, [(5, 12), (5, 20), (19, 20), (19, 12)])
    _lines(p, (12, 15, 12, 3))
    _path(p, [(8, 7), (12, 3), (16, 7)])


def _search(p):
    p.drawEllipse(QPointF(10.5, 10.5), 6.5, 6.5)
    _lines(p, (15.5, 15.5, 20, 20))


def _tag(p):
    _path(p, [(4, 4), (12.5, 4), (20.5, 12), (12, 20.5), (4, 12)], True)
    p.drawEllipse(QPointF(8.5, 8.5), 1.2, 1.2)


def _trash(p):
    _lines(p, (4, 7, 20, 7), (10, 11, 10, 16), (14, 11, 14, 16))
    _path(p, [(9, 7), (9, 4), (15, 4), (15, 7)])
    _path(p, [(6, 7), (7, 20), (17, 20), (18, 7)])


def _archive(p):
    p.drawRoundedRect(QRectF(3.5, 4, 17, 4.5), 1, 1)
    _path(p, [(5, 8.5), (5, 20), (19, 20), (19, 8.5)])
    _lines(p, (10, 12.5, 14, 12.5))


def _restore(p):
    p.drawArc(QRectF(5, 4, 14, 14), 0, 270 * 16)
    _path(p, [(9, 15), (12, 18), (9, 21)])


def _pin(p):
    p.translate(12, 12)
    p.rotate(40)
    p.translate(-12, -12)
    p.setBrush(p.pen().color())
    p.drawRoundedRect(QRectF(9, 3, 6, 8), 1.5, 1.5)
    p.setBrush(Qt.BrushStyle.NoBrush)
    _lines(p, (6.5, 11, 17.5, 11), (12, 11, 12, 21))


_PAINTERS: dict[str, _Painter] = {
    "plus": _plus, "close": _close, "check": _check,
    "chevron_left": _chev_left, "chevron_right": _chev_right, "chevron_down": _chev_down,
    "sort": _sort, "filter": _filter, "search": _search,
    "folder": _folder, "tag": _tag, "export": _export, "trash": _trash,
    "archive": _archive, "restore": _restore, "pin": _pin,
}


def available_icons() -> list[str]:
    return sorted(_PAINTERS)


def _render(name: str, color: QColor, size: int, dpr: float) -> QPixmap:
    px = QPixmap(round(size * dpr), round(size * dpr))
    px.setDevicePixelRatio(dpr)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(size / _BOX, size / _BOX)
    p.setPen(QPen(color, _STROKE, Qt.PenStyle.SolidLine,
                  Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    _PAINTERS[name](p)
    p.end()
    return px


@lru_cache(maxsize=512)
def _cached(name: str, rgba: int, size: int) -> QIcon:
    color = QColor.fromRgba(rgba)
    icon = QIcon()
    for dpr in (1.0, 2.0):
        icon.addPixmap(_render(name, color, size, dpr))
    return icon


def make_icon(name: str, color: QColor, size: int = 16) -> QIcon:
    """Vector icon rendered at 1x and 2x, cached per (name, colour, size)."""
    if name not in _PAINTERS:
        raise ValueError(f"unknown icon {name!r}; available: {', '.join(available_icons())}")
    return _cached(name, color.rgba(), int(size))


def themed_icon(
    widget: QWidget, name: str, size: int = 16,
    role: QPalette.ColorRole = QPalette.ColorRole.WindowText, alpha: float = 0.78,
) -> QIcon:
    color = QColor(widget.palette().color(role))
    color.setAlphaF(alpha)
    return make_icon(name, color, size)


def register_icon(name: str, painter: _Painter, *, replace: bool = False) -> None:
    """Register a custom painter drawn in the package's 24 x 24 icon box."""
    if not name or not isinstance(name, str):
        raise ValueError("icon name must be a non-empty string")
    if not callable(painter):
        raise TypeError("painter must be callable")
    if name in _PAINTERS and not replace:
        return
    _PAINTERS[name] = painter
    _cached.cache_clear()
