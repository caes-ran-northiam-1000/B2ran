from __future__ import annotations

import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetricsF, QPainter,
    QTextCharFormat, QTextLayout, QTextOption,
)

_ELLIPSIS = "…"
Range = tuple[int, int]


def query_tokens(query: str) -> tuple[str, ...]:
    return tuple(t for t in (query or "").split() if t)


def highlight_ranges(text: str, tokens: tuple[str, ...] | list[str]) -> list[Range]:
    """Case-insensitive, merged [start, end) spans of every token in `text`."""
    if not text or not tokens:
        return []
    spans: list[Range] = []
    for tok in tokens:
        for m in re.finditer(re.escape(tok), text, re.IGNORECASE):
            spans.append((m.start(), m.end()))
    if not spans:
        return []
    spans.sort()
    merged = [spans[0]]
    for s, e in spans[1:]:
        ls, le = merged[-1]
        if s <= le:
            merged[-1] = (ls, max(le, e))
        else:
            merged.append((s, e))
    return merged


def _shift(ranges, offset: int, limit: int) -> list[Range]:
    out: list[Range] = []
    for s, e in ranges:
        s2, e2 = max(s - offset, 0), min(e - offset, limit)
        if e2 > s2:
            out.append((s2, e2))
    return out


def _draw_line(painter: QPainter, x: float, y: float, text: str, font: QFont,
               ranges: list[Range], hl_bg: QColor | None, hl_fg: QColor | None) -> None:
    layout = QTextLayout(text, font)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapMode.NoWrap)
    layout.setTextOption(opt)
    if ranges and hl_bg is not None:
        formats = []
        for s, e in ranges:
            fr = QTextLayout.FormatRange()
            fr.start, fr.length = s, e - s
            fmt = QTextCharFormat()
            fmt.setBackground(QBrush(hl_bg))
            if hl_fg is not None:
                fmt.setForeground(QBrush(hl_fg))
            fr.format = fmt
            formats.append(fr)
        layout.setFormats(formats)
    layout.beginLayout()
    line = layout.createLine()
    line.setLineWidth(1.0e6)
    line.setPosition(QPointF(0, 0))
    layout.endLayout()
    layout.draw(painter, QPointF(x, y))


def _wrap(text: str, font: QFont, width: float, max_lines: int) -> tuple[list[tuple[int, int]], bool]:
    layout = QTextLayout(text, font)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(opt)
    spans: list[tuple[int, int]] = []
    truncated = False
    layout.beginLayout()
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        if len(spans) == max_lines:      # probe line: more text remains
            truncated = True
            break
        spans.append((line.textStart(), line.textLength()))
    layout.endLayout()
    return spans, truncated


def draw_text_block(
    painter: QPainter, rect: QRectF, text: str, font: QFont, color: QColor,
    max_lines: int = 1, ranges: list[Range] | None = None,
    hl_bg: QColor | None = None, hl_fg: QColor | None = None,
) -> float:
    """Wrapped text, at most `max_lines`, last line elided with "…".

    Search highlights are painted behind matches. Returns the height used.
    """
    if not text or max_lines < 1 or rect.width() <= 0:
        return 0.0
    text = text.replace("\n", " ")
    ranges = ranges or []
    fm = QFontMetricsF(font)
    line_h = fm.lineSpacing()
    spans, truncated = _wrap(text, font, rect.width(), max_lines)

    painter.save()
    painter.setFont(font)
    painter.setPen(color)
    y = rect.top()
    last = len(spans) - 1
    for i, (start, length) in enumerate(spans):
        if i == last and truncated:
            seg = fm.elidedText(text[start:], Qt.TextElideMode.ElideRight, rect.width())
            clip = len(seg) - (1 if seg.endswith(_ELLIPSIS) else 0)
        else:
            seg = text[start:start + length].rstrip()
            clip = len(seg)
        _draw_line(painter, rect.left(), y, seg, font, _shift(ranges, start, clip), hl_bg, hl_fg)
        y += line_h
    painter.restore()
    return y - rect.top()
