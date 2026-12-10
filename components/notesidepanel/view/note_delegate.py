from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QModelIndex, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QLineEdit, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget

from ..core.enums import DateMode, Density, SortMode
from ..core.note_item import NoteItem
from ..core.options import PanelOptions
from ..core.roles import NoteRole as R
from ..model.grouping import header_for, note_date
from ..utils.dates import format_note_date
from .badges import badges_for, badges_width, paint_badges
from .highlight import draw_text_block, highlight_ranges, query_tokens
from .squircle import paint_squircle, squircle_path_for

CARD_MARGIN_X = 6.0
CARD_MARGIN_Y = 1.0
ACCENT_BAR_W = 3.0
THUMB_SIZE = 44.0
_HIGHLIGHT_BG = QColor(255, 200, 0, 110)

ThumbnailProvider = Callable[[NoteItem], "QPixmap | None"]


@dataclass(frozen=True, slots=True)
class _Metrics:
    title_font: QFont
    body_font: QFont
    meta_font: QFont
    header_font: QFont
    title_h: float
    body_h: float
    meta_h: float
    header_h: float
    row_h: float
    gap: float
    footer: bool


def _scaled(font: QFont, factor: float) -> QFont:
    f = QFont(font)
    if font.pointSizeF() > 0:
        f.setPointSizeF(font.pointSizeF() * factor)
    elif font.pixelSize() > 0:
        f.setPixelSize(max(1, round(font.pixelSize() * factor)))
    return f


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(
        round(a.red() * (1 - t) + b.red() * t),
        round(a.green() * (1 - t) + b.green() * t),
        round(a.blue() * (1 - t) + b.blue() * t),
    )


class NoteDelegate(QStyledItemDelegate):
    """Paints one note row: title + badges, snippet, footer (date, checklist, tags).

    Row height is uniform (it depends only on options and font), so sizeHint
    never has to measure text, which keeps big lists fast.
    """

    def __init__(self, options: PanelOptions, parent=None) -> None:
        super().__init__(parent)
        self._options = options
        self._sort_mode = options.default_sort
        self._cache: dict[str, _Metrics] = {}
        self._thumb_provider: ThumbnailProvider | None = None

    # ---- configuration ------------------------------------------------
    def set_options(self, options: PanelOptions) -> None:
        self._options = options
        self._cache.clear()

    def set_sort_mode(self, mode: SortMode) -> None:
        self._sort_mode = mode

    def set_thumbnail_provider(self, provider: ThumbnailProvider | None) -> None:
        """Hook used by features/thumbnails. Return a (pre-scaled) pixmap or None."""
        self._thumb_provider = provider

    # ---- metrics ------------------------------------------------------
    def _metrics(self, base: QFont) -> _Metrics:
        key = base.key()
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        o = self._options
        title_font = QFont(base)
        title_font.setWeight(QFont.Weight.DemiBold)
        body_font = _scaled(base, 0.93)
        meta_font = _scaled(base, 0.85)
        header_font = _scaled(base, 0.85)
        header_font.setWeight(QFont.Weight.Bold)

        title_h = QFontMetricsF(title_font).lineSpacing()
        body_h = QFontMetricsF(body_font).lineSpacing()
        meta_h = QFontMetricsF(meta_font).lineSpacing()
        header_h = QFontMetricsF(header_font).height() + 12
        pad_h, pad_v = o.row_padding
        gap = 2.0 if o.density is Density.COMPACT else 3.0
        footer = (o.show_date and o.date_mode is not DateMode.HIDDEN) or o.show_tags

        row_h = 2 * CARD_MARGIN_Y + 2 * pad_v + title_h
        if o.preview_lines > 0:
            row_h += gap + body_h * o.preview_lines
        if footer:
            row_h += gap + meta_h

        m = _Metrics(title_font, body_font, meta_font, header_font,
                     title_h, body_h, meta_h, header_h, row_h, gap, footer)
        self._cache[key] = m
        return m

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        m = self._metrics(option.font)
        h = m.row_h + (m.header_h if header_for(index) else 0.0)
        return QSize(option.rect.width() or 200, math.ceil(h))

    def title_rect(self, option: QStyleOptionViewItem, index: QModelIndex) -> QRectF:
        """Title line geometry in view coordinates (used by inline rename)."""
        m = self._metrics(option.font)
        pad_h, pad_v = self._options.row_padding
        top = option.rect.top() + (m.header_h if header_for(index) else 0.0)
        return QRectF(
            option.rect.left() + CARD_MARGIN_X + pad_h,
            top + CARD_MARGIN_Y + pad_v,
            option.rect.width() - 2 * (CARD_MARGIN_X + pad_h),
            m.title_h,
        )

    # ---- painting -----------------------------------------------------
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        note = index.data(R.NoteRole)
        if not isinstance(note, NoteItem):
            super().paint(painter, option, index)
            return

        o = self._options
        m = self._metrics(option.font)
        pal = option.palette
        pad_h, pad_v = o.row_padding
        rect = QRectF(option.rect)

        header = header_for(index)
        if header:
            self._paint_header(painter, QRectF(rect.left(), rect.top(), rect.width(), m.header_h),
                               header, m, pal, pad_h)
            rect.setTop(rect.top() + m.header_h)

        # ---- state colours
        state = option.state
        selected = bool(state & QStyle.StateFlag.State_Selected)
        hovered = bool(state & QStyle.StateFlag.State_MouseOver)
        active = (bool(state & QStyle.StateFlag.State_Active)
                  and option.widget is not None and option.widget.hasFocus())
        base, text = pal.color(QPalette.ColorRole.Base), pal.color(QPalette.ColorRole.Text)
        if selected and active:
            fill, fg = pal.color(QPalette.ColorRole.Highlight), pal.color(QPalette.ColorRole.HighlightedText)
        elif selected:
            fill, fg = _mix(base, text, 0.14), text
        elif hovered:
            fill, fg = _mix(base, text, 0.06), text
        else:
            fill, fg = None, text
        muted = QColor(fg)
        muted.setAlphaF(0.62)

        # ---- card
        card = rect.adjusted(CARD_MARGIN_X, CARD_MARGIN_Y, -CARD_MARGIN_X, -CARD_MARGIN_Y)
        if fill is not None:
            self._fill_card(painter, card, fill)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        content = card.adjusted(pad_h, pad_v, -pad_h, -pad_v)

        accent = QColor(note.color) if note.color else QColor()
        if accent.isValid():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent)
            painter.drawRoundedRect(
                QRectF(card.left() + 5, content.top(), ACCENT_BAR_W, content.height()), 1.5, 1.5)
            content.setLeft(content.left() + ACCENT_BAR_W + 2)

        if o.show_thumbnails and self._thumb_provider is not None:
            pm = self._thumb_provider(note)
            if pm is not None and not pm.isNull():
                side = min(THUMB_SIZE, content.height())
                target = QRectF(content.right() - side, content.center().y() - side / 2, side, side)
                content.setRight(content.right() - side - 8)
                crop = float(min(pm.width(), pm.height()))
                source = QRectF((pm.width() - crop) / 2, (pm.height() - crop) / 2, crop, crop)
                painter.save()
                painter.setClipPath(squircle_path_for(target, 8))
                painter.drawPixmap(target, pm, source)
                painter.restore()

        tokens = query_tokens(index.data(R.SearchTermRole) or "")
        y = content.top()

        # ---- title + badges
        kinds = badges_for(note) if o.show_badges else []
        badge_w = badges_width(len(kinds))
        title = note.display_title
        if note.icon:
            title = f"{note.icon}  {title}"
        title_rect = QRectF(content.left(), y,
                            content.width() - (badge_w + 6 if kinds else 0), m.title_h)
        draw_text_block(painter, title_rect, title, m.title_font, fg, 1,
                        highlight_ranges(title, tokens), _HIGHLIGHT_BG)
        if kinds:
            paint_badges(painter, kinds,
                         QRectF(content.right() - badge_w, y, badge_w, m.title_h), muted)
        y += m.title_h

        # ---- snippet
        if o.preview_lines > 0:
            y += m.gap
            snippet = index.data(R.SnippetRole) or ""
            height = m.body_h * o.preview_lines
            draw_text_block(painter, QRectF(content.left(), y, content.width(), height),
                            snippet, m.body_font, muted, o.preview_lines,
                            highlight_ranges(snippet, tokens), _HIGHLIGHT_BG)
            y += height

        # ---- footer
        if m.footer:
            y += m.gap
            parts: list[str] = []
            if o.show_date and o.date_mode is not DateMode.HIDDEN:
                parts.append(format_note_date(note_date(note, self._sort_mode, o.date_mode)))
            if note.has_checklist:
                parts.append(f"✓ {note.checklist_done}/{note.checklist_total}")
            if o.show_tags and note.tags:
                parts.append("  ".join(f"#{t}" for t in note.tags))
            if parts:
                draw_text_block(painter, QRectF(content.left(), y, content.width(), m.meta_h),
                                " · ".join(parts), m.meta_font, muted, 1)
        painter.restore()

    def _fill_card(self, painter: QPainter, card: QRectF, fill: QColor) -> None:
        o = self._options
        if o.use_squircle:
            paint_squircle(painter, card, o.corner_radius, fill)
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(card, o.corner_radius, o.corner_radius)
        painter.restore()

    def _paint_header(self, painter: QPainter, rect: QRectF, label: str,
                      m: _Metrics, pal: QPalette, pad_h: float) -> None:
        painter.save()
        painter.setFont(m.header_font)
        color = QColor(pal.color(QPalette.ColorRole.Text))
        color.setAlphaF(0.55)
        painter.setPen(color)
        area = rect.adjusted(CARD_MARGIN_X + pad_h, 0, -(CARD_MARGIN_X + pad_h), -2)
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
        painter.drawText(area, flags, label)
        painter.restore()

    # ---- inline editor (triggers are wired by features/inline_rename) --
    def createEditor(self, parent: QWidget, option: QStyleOptionViewItem, index: QModelIndex):
        if not self._options.inline_rename:
            return None
        editor = QLineEdit(parent)
        editor.setFont(self._metrics(option.font).title_font)
        return editor

    def setEditorData(self, editor: QWidget, index: QModelIndex) -> None:
        if isinstance(editor, QLineEdit):
            editor.setText(str(index.data(Qt.ItemDataRole.EditRole) or ""))
            editor.selectAll()

    def setModelData(self, editor: QWidget, model, index: QModelIndex) -> None:
        if isinstance(editor, QLineEdit):
            model.setData(index, editor.text(), Qt.ItemDataRole.EditRole)

    def updateEditorGeometry(self, editor: QWidget, option: QStyleOptionViewItem,
                             index: QModelIndex) -> None:
        editor.setGeometry(self.title_rect(option, index).toRect().adjusted(-4, -2, 4, 2))
