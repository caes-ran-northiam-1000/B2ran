from __future__ import annotations

from enum import Enum, auto

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF

from ..core.enums import SyncState
from ..core.note_item import NoteItem

BADGE_SIZE = 14.0
BADGE_GAP = 4.0

_ERROR_RED = QColor("#D9534F")
_AMBER = QColor("#E8A317")
_WHITE = QColor("#FFFFFF")


class BadgeKind(Enum):
    CONFLICT = auto()
    SYNC_ERROR = auto()
    SYNC_PENDING = auto()
    LOCK = auto()
    ATTACHMENT = auto()
    PIN = auto()


def badges_for(note: NoteItem) -> list[BadgeKind]:
    """Badges in left-to-right display order."""
    out: list[BadgeKind] = []
    if note.sync_state is SyncState.CONFLICT:
        out.append(BadgeKind.CONFLICT)
    elif note.sync_state is SyncState.ERROR:
        out.append(BadgeKind.SYNC_ERROR)
    elif note.sync_state is SyncState.PENDING:
        out.append(BadgeKind.SYNC_PENDING)
    if note.locked:
        out.append(BadgeKind.LOCK)
    if note.has_attachments:
        out.append(BadgeKind.ATTACHMENT)
    if note.pinned:
        out.append(BadgeKind.PIN)
    return out


def badges_width(count: int, size: float = BADGE_SIZE, gap: float = BADGE_GAP) -> float:
    return 0.0 if count <= 0 else count * size + (count - 1) * gap


def paint_badges(
    painter: QPainter, kinds: list[BadgeKind], rect: QRectF, color: QColor,
    size: float = BADGE_SIZE, gap: float = BADGE_GAP,
) -> float:
    """Right-align `kinds` inside `rect`, centred vertically. Returns width used."""
    total = badges_width(len(kinds), size, gap)
    x = rect.right() - total
    y = rect.center().y() - size / 2
    for kind in kinds:
        paint_badge(painter, kind, QRectF(x, y, size, size), color)
        x += size + gap
    return total


def _bang(painter: QPainter, s: float, top: float, bottom: float, dot: float) -> None:
    painter.setPen(QPen(_WHITE, max(1.2, s * 0.11), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(QPointF(0, top), QPointF(0, bottom))
    painter.drawPoint(QPointF(0, dot))


def paint_badge(painter: QPainter, kind: BadgeKind, rect: QRectF, color: QColor) -> None:
    s = rect.width()
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.translate(rect.center())
    pen = QPen(color, max(1.1, s * 0.095), Qt.PenStyle.SolidLine,
               Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if kind is BadgeKind.PIN:
        painter.rotate(40)
        painter.setBrush(color)
        painter.drawRoundedRect(QRectF(-s * 0.17, -s * 0.42, s * 0.34, s * 0.30), s * 0.06, s * 0.06)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(QPointF(-s * 0.26, -s * 0.12), QPointF(s * 0.26, -s * 0.12))
        painter.drawLine(QPointF(0, -s * 0.12), QPointF(0, s * 0.44))

    elif kind is BadgeKind.LOCK:
        painter.setBrush(color)
        painter.drawRoundedRect(QRectF(-s * 0.30, -s * 0.04, s * 0.60, s * 0.44), s * 0.08, s * 0.08)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        shackle = QPainterPath()
        shackle.moveTo(-s * 0.18, -s * 0.04)
        shackle.lineTo(-s * 0.18, -s * 0.18)
        shackle.arcTo(QRectF(-s * 0.18, -s * 0.36, s * 0.36, s * 0.36), 180, -180)
        shackle.lineTo(s * 0.18, -s * 0.04)
        painter.drawPath(shackle)

    elif kind is BadgeKind.ATTACHMENT:
        painter.rotate(35)
        r = s * 0.17
        clip = QPainterPath()
        clip.moveTo(-r, -s * 0.34)
        clip.lineTo(-r, s * 0.20)
        clip.arcTo(QRectF(-r, s * 0.20 - r, 2 * r, 2 * r), 180, 180)
        clip.lineTo(r, -s * 0.16)
        painter.drawPath(clip)
        painter.drawLine(QPointF(0, -s * 0.20), QPointF(0, s * 0.10))

    elif kind is BadgeKind.SYNC_PENDING:
        painter.drawEllipse(QRectF(-s * 0.32, -s * 0.32, s * 0.64, s * 0.64))
        painter.drawLine(QPointF(0, 0), QPointF(0, -s * 0.18))
        painter.drawLine(QPointF(0, 0), QPointF(s * 0.14, s * 0.08))

    elif kind is BadgeKind.SYNC_ERROR:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_ERROR_RED)
        painter.drawEllipse(QRectF(-s * 0.34, -s * 0.34, s * 0.68, s * 0.68))
        _bang(painter, s, -s * 0.16, s * 0.04, s * 0.17)

    elif kind is BadgeKind.CONFLICT:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_AMBER)
        painter.drawPolygon(QPolygonF([
            QPointF(0, -s * 0.38), QPointF(s * 0.40, s * 0.32), QPointF(-s * 0.40, s * 0.32),
        ]))
        _bang(painter, s, -s * 0.12, s * 0.06, s * 0.20)

    painter.restore()
