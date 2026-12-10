"""
squircle_dropdown.py
====================
Reusable PySide6 squircle dropdown components.

Classes
-------
SquircleTheme            Colour palette (light / dark presets, fully customisable).
DropdownItem             One selectable option (text, data, enabled).
SquircleDropdownButton   The squircle button (acts like a combo box).
SquircleDropdownPanel    The matching squircle popup that lists the options.
SquircleSpinBox          Integer spin box with squircle field + squircle stepper buttons.
SquircleDoubleSpinBox    Same, for floating-point values.

Quick start
-----------
    btn = SquircleDropdownButton(["Apple", "Banana", ("Cherry", 42)],
                                 placeholder="Pick a fruit",
                                 radius=14, arrow_inset=16)
    btn.itemSelected.connect(lambda i, text, data: print(i, text, data))
    btn.currentIndexChanged.connect(print)

Run this file directly for a small demo.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional, Sequence, Tuple, Union

from PySide6.QtCore import (QElapsedTimer, QEvent, QEasingCurve, QPoint, QPointF, QRect,
                            QRectF, QSize, Qt, QTimer, Signal)
from PySide6.QtGui import QColor, QFontMetrics, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox,
                               QDoubleSpinBox, QSizePolicy, QSpinBox, QWidget)
from .hover_click_animation import Tween, lerp_color

__all__ = [
    "squircle_path",
    "SquircleTheme",
    "DropdownItem",
    "SquircleDropdownButton",
    "SquircleDropdownPanel",
    "SquircleSpinBox",
    "SquircleDoubleSpinBox",
]


# --------------------------------------------------------------------------- #
# Geometry
# --------------------------------------------------------------------------- #
def squircle_path(rect: QRectF, radius: float, exponent: float = 4.0,
                  smoothing: float = 1.25, steps: int = 28):
    """Return a QPainterPath of a continuous-corner rectangle ("squircle").

    Each corner follows a superellipse |x/e|^n + |y/e|^n = 1 instead of a
    circular arc, so curvature eases in/out of the straight edges.

    radius    : nominal corner radius in px (the corner extent is radius*smoothing)
    exponent  : superellipse exponent (2 = circle, 4-5 = iOS-like squircle)
    smoothing : how far the curve reaches along each edge, relative to radius
    """
    from PySide6.QtGui import QPainterPath

    r = QRectF(rect)
    path = QPainterPath()
    e = min(radius * smoothing, r.width() / 2.0, r.height() / 2.0)
    if e <= 0.5:
        path.addRect(r)
        return path

    p = 2.0 / exponent

    def sp(v: float) -> float:
        return math.copysign(abs(v) ** p, v)

    def corner(cx: float, cy: float, a0: float, a1: float) -> None:
        for i in range(steps + 1):
            t = a0 + (a1 - a0) * i / steps
            path.lineTo(cx + e * sp(math.cos(t)), cy + e * sp(math.sin(t)))

    x0, y0, x1, y1 = r.left(), r.top(), r.right(), r.bottom()
    pi = math.pi
    path.moveTo(x0 + e, y0)
    path.lineTo(x1 - e, y0)
    corner(x1 - e, y0 + e, -pi / 2, 0)            # top-right
    path.lineTo(x1, y1 - e)
    corner(x1 - e, y1 - e, 0, pi / 2)             # bottom-right
    path.lineTo(x0 + e, y1)
    corner(x0 + e, y1 - e, pi / 2, pi)            # bottom-left
    path.lineTo(x0, y0 + e)
    corner(x0 + e, y0 + e, pi, 3 * pi / 2)        # top-left
    path.closeSubpath()
    return path


# --------------------------------------------------------------------------- #
# Theme / data
# --------------------------------------------------------------------------- #
def _c(hex_or_rgba) -> QColor:
    return QColor(*hex_or_rgba) if isinstance(hex_or_rgba, tuple) else QColor(hex_or_rgba)


@dataclass
class SquircleTheme:
    button_bg: QColor = field(default_factory=lambda: _c("#FFFFFF"))
    button_bg_hover: QColor = field(default_factory=lambda: _c("#F4F5F7"))
    button_bg_pressed: QColor = field(default_factory=lambda: _c("#ECEEF1"))
    border: QColor = field(default_factory=lambda: _c("#D5D9E0"))
    accent: QColor = field(default_factory=lambda: _c("#4F6BED"))
    text: QColor = field(default_factory=lambda: _c("#1F2430"))
    text_placeholder: QColor = field(default_factory=lambda: _c("#8A90A0"))
    text_disabled: QColor = field(default_factory=lambda: _c("#A8ADBA"))
    arrow: QColor = field(default_factory=lambda: _c("#5A6072"))
    panel_bg: QColor = field(default_factory=lambda: _c("#FFFFFF"))
    panel_border: QColor = field(default_factory=lambda: _c("#D5D9E0"))
    row_hover: QColor = field(default_factory=lambda: _c("#F0F2F6"))
    row_selected: QColor = field(default_factory=lambda: _c((79, 107, 237, 30)))
    row_selected_text: QColor = field(default_factory=lambda: _c("#4F6BED"))
    shadow: QColor = field(default_factory=lambda: _c((0, 0, 0, 70)))

    @classmethod
    def light(cls) -> "SquircleTheme":
        return cls()

    @classmethod
    def dark(cls) -> "SquircleTheme":
        return cls(
            button_bg=_c("#2A2E39"), button_bg_hover=_c("#323744"),
            button_bg_pressed=_c("#262A34"), border=_c("#3D4351"),
            accent=_c("#7C93FF"), text=_c("#E8EAF0"),
            text_placeholder=_c("#8D93A5"), text_disabled=_c("#626879"),
            arrow=_c("#AEB4C6"), panel_bg=_c("#2A2E39"),
            panel_border=_c("#3D4351"), row_hover=_c("#353A48"),
            row_selected=_c((124, 147, 255, 40)),
            row_selected_text=_c("#7C93FF"), shadow=_c((0, 0, 0, 140)),
        )


@dataclass
class DropdownItem:
    text: str
    data: Any = None
    enabled: bool = True


ItemLike = Union[str, Tuple[str, Any], DropdownItem]


def _normalize(item: ItemLike) -> DropdownItem:
    if isinstance(item, DropdownItem):
        return item
    if isinstance(item, tuple):
        return DropdownItem(str(item[0]), item[1] if len(item) > 1 else None)
    return DropdownItem(str(item), item)


# --------------------------------------------------------------------------- #
# Popup panel
# --------------------------------------------------------------------------- #
class SquircleDropdownPanel(QWidget):
    """Squircle popup canvas that paints and hit-tests the option rows.

    Normally created and driven by SquircleDropdownButton, but it can be used
    standalone: call configure(...) then popup_below(anchor).
    """

    itemChosen = Signal(int)   # emitted with the row index the user picked
    closed = Signal()

    SHADOW = 14  # transparent margin (px) around the panel used for the shadow

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint
                         | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

        self._items: list[DropdownItem] = []
        self._theme = SquircleTheme.light()
        self._radius = 14.0
        self._inset = 16.0
        self._padding = 6.0
        self._row_height = 36.0
        self._max_visible = 8
        self._current = -1
        self._hover = -1
        self._scroll = 0.0

    # -- configuration ------------------------------------------------------ #
    def configure(self, items: Sequence[DropdownItem], current: int,
                  theme: SquircleTheme, radius: float, inset: float,
                  padding: float, row_height: float, max_visible: int) -> None:
        self._items = list(items)
        self._current = current
        self._theme = theme
        self._radius = radius
        self._inset = inset
        self._padding = padding
        self._row_height = row_height
        self._max_visible = max(1, max_visible)
        self._hover = current if current >= 0 else -1
        self._scroll = 0.0

    # -- geometry helpers --------------------------------------------------- #
    def _visible_rows(self) -> int:
        return min(len(self._items), self._max_visible)

    def _content_rect(self) -> QRectF:
        s = self.SHADOW
        return QRectF(s, s, self.width() - 2 * s, self.height() - 2 * s)

    def _max_scroll(self) -> float:
        return max(0.0, (len(self._items) - self._visible_rows()) * self._row_height)

    def _row_rect(self, i: int) -> QRectF:
        c = self._content_rect()
        pad = self._padding
        return QRectF(c.left() + pad,
                      c.top() + pad + i * self._row_height - self._scroll,
                      c.width() - 2 * pad, self._row_height)

    def _index_at(self, pos: QPointF) -> int:
        c = self._content_rect()
        pad = self._padding
        if not (c.left() + pad <= pos.x() <= c.right() - pad):
            return -1
        view_top = c.top() + pad
        view_bottom = view_top + self._visible_rows() * self._row_height
        if not (view_top <= pos.y() < view_bottom):
            return -1
        idx = int((pos.y() - view_top + self._scroll) // self._row_height)
        return idx if 0 <= idx < len(self._items) else -1

    def _ensure_visible(self, i: int) -> None:
        if i < 0:
            return
        top = i * self._row_height
        view_h = self._visible_rows() * self._row_height
        if top < self._scroll:
            self._scroll = top
        elif top + self._row_height > self._scroll + view_h:
            self._scroll = top + self._row_height - view_h
        self._scroll = max(0.0, min(self._scroll, self._max_scroll()))

    # -- showing ------------------------------------------------------------ #
    def popup_below(self, anchor: QWidget, gap: int = 6,
                    min_width: int = 0) -> None:
        s = self.SHADOW
        w = max(anchor.width(), min_width)
        ch = int(self._padding * 2 + self._visible_rows() * self._row_height)
        self.setFixedSize(w + 2 * s, ch + 2 * s)

        tl = anchor.mapToGlobal(QPoint(0, 0))
        screen = (anchor.screen() or self.screen()).availableGeometry()

        x = tl.x()
        y = tl.y() + anchor.height() + gap
        if y + ch > screen.bottom() and tl.y() - gap - ch >= screen.top():
            y = tl.y() - gap - ch                      # flip above the anchor
        x = max(screen.left(), min(x, screen.right() + 1 - w))

        self._ensure_visible(self._current)
        self.move(x - s, y - s)                         # content aligns to anchor
        self.show()
        self.setFocus()

    # -- painting ----------------------------------------------------------- #
    def paintEvent(self, _event) -> None:
        from PySide6.QtGui import QPainterPath  # noqa: F401  (typing only)
        t = self._theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        c = self._content_rect()

        # soft layered shadow
        layers = self.SHADOW - 3
        p.setPen(Qt.NoPen)
        for i in range(layers, 0, -1):
            col = QColor(t.shadow)
            col.setAlpha(int(t.shadow.alpha() * 0.25 * (1 - i / layers) ** 2))
            p.setBrush(col)
            p.drawPath(squircle_path(c.adjusted(-i, -i, i, i).translated(0, 3),
                                     self._radius + i * 0.5))

        # panel body
        body = squircle_path(c.adjusted(.5, .5, -.5, -.5), self._radius)
        p.setBrush(t.panel_bg)
        p.setPen(QPen(t.panel_border, 1))
        p.drawPath(body)

        # rows
        p.save()
        p.setClipRect(c.adjusted(0, self._padding, 0, -self._padding))
        row_radius = max(6.0, self._radius - self._padding * 0.8)
        fm = QFontMetrics(self.font())
        for i, item in enumerate(self._items):
            r = self._row_rect(i)
            if r.bottom() < c.top() or r.top() > c.bottom():
                continue
            selected = i == self._current
            hovered = i == self._hover and item.enabled

            if hovered or selected:
                p.setPen(Qt.NoPen)
                p.setBrush(t.row_hover if hovered else t.row_selected)
                p.drawPath(squircle_path(r, row_radius))
                if hovered and selected:
                    p.setBrush(t.row_selected)
                    p.drawPath(squircle_path(r, row_radius))

            if not item.enabled:
                p.setPen(t.text_disabled)
            elif selected:
                p.setPen(t.row_selected_text)
            else:
                p.setPen(t.text)

            right_reserved = self._inset + 14 if selected else self._inset * 0.75
            text_rect = QRectF(r.left() + self._inset * 0.75, r.top(),
                               r.width() - self._inset * 0.75 - right_reserved, r.height())
            p.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft,
                       fm.elidedText(item.text, Qt.ElideRight, int(text_rect.width())))

            if selected:                                   # check mark
                cx = r.right() - self._inset * 0.75 - 5
                cy = r.center().y()
                pen = QPen(t.row_selected_text, 1.8)
                pen.setCapStyle(Qt.RoundCap)
                pen.setJoinStyle(Qt.RoundJoin)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawPolyline([QPointF(cx - 5, cy), QPointF(cx - 1.5, cy + 3.5),
                                QPointF(cx + 5, cy - 3.5)])
        p.restore()

    # -- interaction -------------------------------------------------------- #
    def mouseMoveEvent(self, e) -> None:
        idx = self._index_at(e.position())
        if idx != self._hover:
            self._hover = idx
            self.update()

    def leaveEvent(self, _e) -> None:
        self._hover = -1
        self.update()

    def mousePressEvent(self, e) -> None:
        if not self._content_rect().contains(e.position()):
            self.close()

    def mouseReleaseEvent(self, e) -> None:
        idx = self._index_at(e.position())
        if idx >= 0 and self._items[idx].enabled:
            self.itemChosen.emit(idx)
            self.close()

    def wheelEvent(self, e) -> None:
        if self._max_scroll() <= 0:
            return
        self._scroll -= e.angleDelta().y() / 120.0 * self._row_height
        self._scroll = max(0.0, min(self._scroll, self._max_scroll()))
        self._hover = self._index_at(e.position())
        self.update()

    def _step(self, direction: int) -> None:
        n = len(self._items)
        i = self._hover
        for _ in range(n):
            i = (i + direction) % n if i >= 0 else (0 if direction > 0 else n - 1)
            if self._items[i].enabled:
                self._hover = i
                self._ensure_visible(i)
                self.update()
                return

    def keyPressEvent(self, e: QKeyEvent) -> None:
        k = e.key()
        if k == Qt.Key_Down:
            self._step(1)
        elif k == Qt.Key_Up:
            self._step(-1)
        elif k == Qt.Key_Home:
            self._hover = -1
            self._step(1)
        elif k == Qt.Key_End:
            self._hover = -1
            self._step(-1)
        elif k in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            if 0 <= self._hover < len(self._items) and self._items[self._hover].enabled:
                self.itemChosen.emit(self._hover)
                self.close()
        elif k == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(e)

    def hideEvent(self, e) -> None:
        super().hideEvent(e)
        self.closed.emit()


# --------------------------------------------------------------------------- #
# Button
# --------------------------------------------------------------------------- #
class SquircleDropdownButton(QAbstractButton):
    """Squircle dropdown button with an inset chevron and a matching popup.

    Signals
    -------
    currentIndexChanged(int)            selection changed (also via code)
    itemSelected(int, str, object)      user picked an option (index, text, data)
    menuOpened() / menuClosed()
    """

    currentIndexChanged = Signal(int)
    itemSelected = Signal(int, str, object)
    menuOpened = Signal()
    menuClosed = Signal()

    def __init__(self, items: Optional[Iterable[ItemLike]] = None, *,
                 placeholder: str = "Select…",
                 radius: float = 14.0,
                 arrow_inset: float = 16.0,
                 arrow_size: float = 10.0,
                 text_padding: float = 16.0,
                 theme: Optional[SquircleTheme] = None,
                 parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._items: list[DropdownItem] = []
        self._current = -1
        self._placeholder = placeholder
        self._radius = radius
        self._arrow_inset = arrow_inset
        self._arrow_size = arrow_size
        self._text_padding = text_padding
        self._theme = theme or SquircleTheme.light()
        self._hover_anim = Tween(self, self.update)
        self._press_anim = Tween(self, self.update)
        self._ripple_pos = QPointF()
        self._ripple_anim = Tween(self, self.update, 1.0)

        # panel options
        self._menu_gap = 6
        self._row_height = 36.0
        self._panel_padding = 6.0
        self._max_visible = 8
        self._menu_min_width = 0

        self._panel = SquircleDropdownPanel(self)
        self._panel.itemChosen.connect(self._on_chosen)
        self._panel.closed.connect(self._on_panel_closed)
        self._since_close = QElapsedTimer()

        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setFixedHeight(40)
        self.clicked.connect(self._toggle_menu)

        if items:
            self.setItems(items)

    # -- item API ----------------------------------------------------------- #
    def setItems(self, items: Iterable[ItemLike], current: int = -1) -> None:
        self._panel.close()
        self._items = [_normalize(i) for i in items]
        self._current = -1
        self.setCurrentIndex(current)
        self.updateGeometry()
        self.update()

    def addItem(self, text: str, data: Any = None, enabled: bool = True) -> None:
        self._panel.close()
        self._items.append(DropdownItem(text, data, enabled))
        self.updateGeometry()

    def clear(self) -> None:
        self.setItems([])

    def count(self) -> int:
        return len(self._items)

    def currentIndex(self) -> int:
        return self._current

    def currentText(self) -> str:
        return self._items[self._current].text if self._current >= 0 else ""

    def currentData(self) -> Any:
        return self._items[self._current].data if self._current >= 0 else None

    def setCurrentIndex(self, index: int) -> None:
        index = index if 0 <= index < len(self._items) else -1
        if index != self._current:
            self._current = index
            self.update()
            self.currentIndexChanged.emit(index)

    def setItemEnabled(self, index: int, enabled: bool) -> None:
        if 0 <= index < len(self._items):
            self._items[index].enabled = enabled

    # -- configuration ------------------------------------------------------ #
    def setPlaceholderText(self, text: str) -> None:
        self._placeholder = text
        self.update()

    def setRadius(self, radius: float) -> None:
        self._radius = float(radius)
        self.update()

    def setArrowInset(self, inset: float) -> None:
        self._arrow_inset = float(inset)
        self.updateGeometry()
        self.update()

    def setArrowSize(self, size: float) -> None:
        self._arrow_size = float(size)
        self.updateGeometry()
        self.update()

    def setTextPadding(self, px: float) -> None:
        self._text_padding = float(px)
        self.updateGeometry()
        self.update()

    def setTheme(self, theme: SquircleTheme) -> None:
        self._theme = theme
        self.update()

    def setMenuOptions(self, *, gap: Optional[int] = None,
                       row_height: Optional[float] = None,
                       padding: Optional[float] = None,
                       max_visible: Optional[int] = None,
                       min_width: Optional[int] = None) -> None:
        if gap is not None:
            self._menu_gap = gap
        if row_height is not None:
            self._row_height = row_height
        if padding is not None:
            self._panel_padding = padding
        if max_visible is not None:
            self._max_visible = max_visible
        if min_width is not None:
            self._menu_min_width = min_width

    def isMenuOpen(self) -> bool:
        return self._panel.isVisible()

    # -- geometry ----------------------------------------------------------- #
    def _effective_inset(self) -> float:
        # keep the chevron clear of the curved corner region
        return max(self._arrow_inset, self._radius * 0.6)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        texts = [i.text for i in self._items] + [self._placeholder]
        text_w = max((fm.horizontalAdvance(t) for t in texts), default=60)
        w = (self._text_padding + text_w + 12 + self._arrow_size
             + self._effective_inset())
        return QSize(int(math.ceil(w)), 40)

    def minimumSizeHint(self) -> QSize:
        return QSize(int(self._text_padding + self._arrow_size
                         + self._effective_inset() + 40), 40)

    def enterEvent(self, event) -> None:
        self._hover_anim.to(1.0, 140)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_anim.to(0.0, 200)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        if event.button() == Qt.LeftButton and self.isEnabled():
            self._press_anim.to(1.0, 80)
            self._ripple_pos = QPointF(event.position())
            self._ripple_anim.jump(0.0)
            self._ripple_anim.to(1.0, 480, QEasingCurve.OutQuad)

    def mouseReleaseEvent(self, event) -> None:
        self._press_anim.to(0.0, 320, QEasingCurve.OutBack)
        super().mouseReleaseEvent(event)

    # -- painting ----------------------------------------------------------- #
    def paintEvent(self, _event) -> None:
        t = self._theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        if not self.isEnabled():
            p.setOpacity(0.5)

        is_open = self._panel.isVisible()
        hover, press = self._hover_anim.value, self._press_anim.value
        bg = lerp_color(lerp_color(t.button_bg, t.button_bg_hover, hover),
                        t.button_bg_pressed, press)
        border = (t.accent if (self.hasFocus() or is_open)
                  else lerp_color(t.border, t.accent, hover * 0.6))

        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        center = rect.center()
        p.translate(center)
        scale = 1.0 - 0.035 * press
        p.scale(scale, scale)
        p.translate(-center.x(), -center.y())
        p.setBrush(bg)
        p.setPen(QPen(border, 1))
        path = squircle_path(rect, self._radius)
        p.drawPath(path)

        ripple = self._ripple_anim.value
        if ripple < 1.0:
            p.save()
            p.setClipPath(path)
            color = QColor(t.accent)
            color.setAlpha(int(60 * (1.0 - ripple)))
            radius = math.hypot(rect.width(), rect.height()) * ripple
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawEllipse(self._ripple_pos, radius, radius)
            p.restore()

        # chevron, vertically centred and inset from the right edge
        size = self._arrow_size
        inset = self._effective_inset()
        cx = self.width() - inset - size / 2
        cy = self.height() / 2
        half, depth = size / 2, size * 0.5
        d = -1 if is_open else 1
        pen = QPen(t.arrow, 1.8)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPolyline([QPointF(cx - half, cy - d * depth / 2),
                        QPointF(cx, cy + d * depth / 2),
                        QPointF(cx + half, cy - d * depth / 2)])

        # label
        left = self._text_padding
        right = cx - half - 12
        text_rect = QRectF(left, 0, max(0.0, right - left), self.height())
        has_value = self._current >= 0
        label = self.currentText() if has_value else self._placeholder
        p.setPen(t.text if has_value else t.text_placeholder)
        fm = QFontMetrics(self.font())
        p.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(label, Qt.ElideRight, int(text_rect.width())))

    # -- menu --------------------------------------------------------------- #
    def _toggle_menu(self) -> None:
        if self._panel.isVisible():
            self._panel.close()
            return
        # a click that just dismissed the popup must not reopen it
        if self._since_close.isValid() and self._since_close.elapsed() < 200:
            return
        self.showMenu()

    def showMenu(self) -> None:
        if not self._items:
            return
        self._panel.configure(
            self._items, self._current, self._theme, self._radius,
            self._effective_inset(), self._panel_padding, self._row_height,
            self._max_visible)
        self._panel.popup_below(self, self._menu_gap, self._menu_min_width)
        self.menuOpened.emit()
        self.update()

    def hideMenu(self) -> None:
        self._panel.close()

    def _on_chosen(self, index: int) -> None:
        self.setCurrentIndex(index)
        item = self._items[index]
        self.itemSelected.emit(index, item.text, item.data)

    def _on_panel_closed(self) -> None:
        self._since_close.start()
        self.menuClosed.emit()
        self.update()

    def keyPressEvent(self, e: QKeyEvent) -> None:
        if e.key() in (Qt.Key_Down, Qt.Key_Up) and not self._panel.isVisible():
            self.showMenu()
            return
        if e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter) and not e.isAutoRepeat():
            self._press_anim.to(1.0, 80, QEasingCurve.OutCubic)
            self._ripple_pos = QPointF(self.rect().center())
            self._ripple_anim.jump(0.0)
            self._ripple_anim.to(1.0, 480, QEasingCurve.OutQuad)
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e: QKeyEvent) -> None:
        if e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter) and not e.isAutoRepeat():
            self._press_anim.to(0.0, 320, QEasingCurve.OutBack)
        super().keyReleaseEvent(e)


# --------------------------------------------------------------------------- #
# Spin boxes
# --------------------------------------------------------------------------- #
def _css(c: QColor) -> str:
    return f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"


class _SquircleSpinMixin:
    """Shared look & behaviour for SquircleSpinBox / SquircleDoubleSpinBox.

    The native buttons are hidden and the whole control is painted as one
    squircle that contains two smaller squircle stepper buttons. The stepper
    buttons are inset from the outer edge and use a concentric (smaller)
    radius, so they never crowd the curved corners.

    stepper_style
        "stacked" : value on the left, up/down chevrons stacked on the right
        "sides"   : "-" button on the left, "+" button on the right, value centred
    """

    _SQ_GAP = 2          # px between the two stacked buttons
    _SQ_REPEAT_DELAY = 380
    _SQ_REPEAT_RATE = 55

    # -- setup -------------------------------------------------------------- #
    def _sq_init(self, radius, button_inset, button_width, text_padding,
                 stepper_style, theme) -> None:
        if stepper_style not in ("stacked", "sides"):
            raise ValueError("stepper_style must be 'stacked' or 'sides'")
        self._sq_radius = float(radius)
        self._sq_button_inset = float(button_inset)
        self._sq_button_width = float(button_width)
        self._sq_text_padding = float(text_padding)
        self._sq_style = stepper_style
        self._sq_theme = theme or SquircleTheme.light()
        self._sq_hover: Optional[str] = None
        self._sq_pressed: Optional[str] = None
        self._sq_fixing = False

        self._sq_timer = QTimer(self)
        self._sq_timer.timeout.connect(self._sq_on_repeat)

        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.setFrame(False)
        self.setMouseTracking(True)
        self.setFixedHeight(40)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.lineEdit().installEventFilter(self)
        self.valueChanged.connect(lambda *_: self.update())
        self._sq_apply_style()

    def _sq_apply_style(self) -> None:
        t = self._sq_theme
        le = self.lineEdit()
        sel = QColor(t.accent)
        sel.setAlpha(70)
        le.setStyleSheet(
            "QLineEdit { background: transparent; border: none; padding: 0px;"
            f" margin: 0px; color: {_css(t.text)};"
            f" selection-background-color: {_css(sel)};"
            f" selection-color: {_css(t.text)}; }}")
        self.setAlignment(Qt.AlignCenter if self._sq_style == "sides"
                          else Qt.AlignLeft | Qt.AlignVCenter)
        self._sq_relayout()

    def _sq_relayout(self) -> None:
        self.lineEdit().setGeometry(self._sq_edit_rect())
        self.updateGeometry()
        self.update()

    # -- configuration ------------------------------------------------------ #
    def setRadius(self, radius: float) -> None:
        self._sq_radius = float(radius)
        self._sq_relayout()

    def setButtonInset(self, inset: float) -> None:
        self._sq_button_inset = float(inset)
        self._sq_relayout()

    def setButtonWidth(self, width: float) -> None:
        self._sq_button_width = float(width)
        self._sq_relayout()

    def setTextPadding(self, px: float) -> None:
        self._sq_text_padding = float(px)
        self._sq_relayout()

    def setStepperStyle(self, style: str) -> None:
        if style not in ("stacked", "sides"):
            raise ValueError("stepper_style must be 'stacked' or 'sides'")
        self._sq_style = style
        self._sq_apply_style()

    def setTheme(self, theme: SquircleTheme) -> None:
        self._sq_theme = theme
        self._sq_apply_style()

    # -- geometry ----------------------------------------------------------- #
    def _sq_inset(self) -> float:
        return max(self._sq_button_inset, self._sq_radius * 0.3)

    def _sq_button_rects(self) -> Tuple[QRectF, QRectF]:
        """Return (up_rect, down_rect)."""
        w, h, i = float(self.width()), float(self.height()), self._sq_inset()
        if self._sq_style == "sides":
            s = max(0.0, h - 2 * i)
            return QRectF(w - i - s, i, s, s), QRectF(i, i, s, s)
        bw = self._sq_button_width
        bh = max(0.0, (h - 2 * i - self._SQ_GAP) / 2)
        x = w - i - bw
        return QRectF(x, i, bw, bh), QRectF(x, i + bh + self._SQ_GAP, bw, bh)

    def _sq_edit_rect(self) -> QRect:
        up, down = self._sq_button_rects()
        if self._sq_style == "sides":
            x0, x1 = down.right() + 6, up.left() - 6
        else:
            x0, x1 = self._sq_text_padding, up.left() - 6
        return QRect(int(x0), 0, max(10, int(x1 - x0)), self.height())

    def _sq_button_radius(self) -> float:
        # concentric with the outer shape (outer extent = radius * 1.25)
        return max(4.0, self._sq_radius - self._sq_inset() / 1.25)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        pre, suf = self.prefix(), self.suffix()
        text_w = max(fm.horizontalAdvance(pre + self.textFromValue(self.minimum()) + suf),
                     fm.horizontalAdvance(pre + self.textFromValue(self.maximum()) + suf))
        text_w = min(text_w, fm.horizontalAdvance("8" * 12))
        h = self.minimumHeight() or 40
        i = self._sq_inset()
        if self._sq_style == "sides":
            w = 2 * (i + max(0.0, h - 2 * i) + 6) + text_w
        else:
            w = self._sq_text_padding + text_w + 6 + self._sq_button_width + i
        return QSize(int(math.ceil(w)) + 2, h)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.lineEdit().setGeometry(self._sq_edit_rect())

    # -- painting ----------------------------------------------------------- #
    def _sq_step_allowed(self, kind: str) -> bool:
        if not self.isEnabled() or self.isReadOnly():
            return False
        flag = (QAbstractSpinBox.StepEnabledFlag.StepUpEnabled if kind == "up"
                else QAbstractSpinBox.StepEnabledFlag.StepDownEnabled)
        return bool(self.stepEnabled() & flag)

    def paintEvent(self, _event) -> None:
        t = self._sq_theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        if not self.isEnabled():
            p.setOpacity(0.5)

        focused = self.lineEdit().hasFocus()
        rect = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        p.setBrush(t.button_bg)
        p.setPen(QPen(t.accent if focused else t.border, 1))
        p.drawPath(squircle_path(rect, self._sq_radius))

        up, down = self._sq_button_rects()
        base_opacity = p.opacity()
        for kind, r in (("up", up), ("down", down)):
            allowed = self._sq_step_allowed(kind)
            if allowed and self._sq_pressed == kind:
                bg, fg = t.row_selected, t.accent
            elif allowed and self._sq_hover == kind:
                bg, fg = t.button_bg_pressed, t.text
            else:
                bg, fg = t.row_hover, t.arrow
            p.setOpacity(base_opacity if allowed else base_opacity * 0.4)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawPath(squircle_path(r, self._sq_button_radius()))
            self._sq_draw_glyph(p, kind, r, fg)
        p.setOpacity(base_opacity)

    def _sq_draw_glyph(self, p: QPainter, kind: str, r: QRectF, color: QColor) -> None:
        pen = QPen(color, 1.7)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        cx, cy = r.center().x(), r.center().y()
        if self._sq_style == "sides":
            half = max(3.5, min(r.width(), r.height()) * 0.18)
            p.drawLine(QPointF(cx - half, cy), QPointF(cx + half, cy))
            if kind == "up":
                p.drawLine(QPointF(cx, cy - half), QPointF(cx, cy + half))
        else:
            hw, hd = 3.6, 1.9
            s = -1 if kind == "up" else 1
            p.drawPolyline([QPointF(cx - hw, cy - s * hd), QPointF(cx, cy + s * hd),
                            QPointF(cx + hw, cy - s * hd)])

    # -- interaction -------------------------------------------------------- #
    def _sq_hit(self, pos: QPointF) -> Optional[str]:
        up, down = self._sq_button_rects()
        if up.contains(pos):
            return "up"
        if down.contains(pos):
            return "down"
        return None

    def _sq_step(self, kind: str) -> bool:
        if not self._sq_step_allowed(kind):
            return False
        direction = 1 if kind == "up" else -1
        self.stepBy(direction)
        self.userStepped.emit(direction)
        return True

    def _sq_on_repeat(self) -> None:
        if self._sq_pressed is None or not self._sq_step(self._sq_pressed):
            self._sq_timer.stop()
            return
        self._sq_timer.setInterval(self._SQ_REPEAT_RATE)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            kind = self._sq_hit(e.position())
            if kind and self.isEnabled() and not self.isReadOnly():
                self._sq_pressed = kind
                self.setFocus()
                self._sq_step(kind)
                self._sq_timer.start(self._SQ_REPEAT_DELAY)
                self.update()
                e.accept()
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        kind = self._sq_hit(e.position())
        if kind != self._sq_hover:
            self._sq_hover = kind
            if kind:
                self.setCursor(Qt.PointingHandCursor)
            else:
                self.unsetCursor()
            self.update()
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:
        self._sq_timer.stop()
        if self._sq_pressed is not None:
            self._sq_pressed = None
            self.update()
        super().mouseReleaseEvent(e)

    def leaveEvent(self, e) -> None:
        self._sq_hover = None
        self.update()
        super().leaveEvent(e)

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.lineEdit():
            t = ev.type()
            if t in (QEvent.Type.Enter, QEvent.Type.FocusIn, QEvent.Type.FocusOut):
                if t == QEvent.Type.Enter and self._sq_hover is not None:
                    self._sq_hover = None
                self.update()
            elif t in (QEvent.Type.Resize, QEvent.Type.Move) and not self._sq_fixing:
                want = self._sq_edit_rect()
                if obj.geometry() != want:       # keep Qt from re-laying the editor
                    self._sq_fixing = True
                    obj.setGeometry(want)
                    self._sq_fixing = False
        return super().eventFilter(obj, ev)


class SquircleSpinBox(_SquircleSpinMixin, QSpinBox):
    """Integer spin box. Use the inherited valueChanged(int), setPrefix(),
    setSuffix(), setWrapping(), setReadOnly() ... as with any QSpinBox.

    userStepped(int) fires with +1 / -1 when the user clicks a stepper button.
    """

    userStepped = Signal(int)

    def __init__(self, minimum: int = 0, maximum: int = 99,
                 value: Optional[int] = None, step: int = 1, *,
                 prefix: str = "", suffix: str = "",
                 radius: float = 14.0, button_inset: float = 5.0,
                 button_width: float = 22.0, text_padding: float = 16.0,
                 stepper_style: str = "stacked",
                 theme: Optional[SquircleTheme] = None,
                 parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setRange(minimum, maximum)
        self.setSingleStep(step)
        self.setPrefix(prefix)
        self.setSuffix(suffix)
        if value is not None:
            self.setValue(value)
        self._sq_init(radius, button_inset, button_width, text_padding,
                      stepper_style, theme)


class SquircleDoubleSpinBox(_SquircleSpinMixin, QDoubleSpinBox):
    """Floating-point variant of SquircleSpinBox (adds `decimals`)."""

    userStepped = Signal(int)

    def __init__(self, minimum: float = 0.0, maximum: float = 99.99,
                 value: Optional[float] = None, step: float = 1.0, *,
                 decimals: int = 2, prefix: str = "", suffix: str = "",
                 radius: float = 14.0, button_inset: float = 5.0,
                 button_width: float = 22.0, text_padding: float = 16.0,
                 stepper_style: str = "stacked",
                 theme: Optional[SquircleTheme] = None,
                 parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setDecimals(decimals)
        self.setRange(minimum, maximum)
        self.setSingleStep(step)
        self.setPrefix(prefix)
        self.setSuffix(suffix)
        if value is not None:
            self.setValue(value)
        self._sq_init(radius, button_inset, button_width, text_padding,
                      stepper_style, theme)


# --------------------------------------------------------------------------- #
# Demo
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    import sys
    from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout

    app = QApplication(sys.argv)

    win = QWidget()
    win.setWindowTitle("Squircle dropdown demo")
    win.setStyleSheet("QWidget#root { background: #F3F4F8; }")
    win.setObjectName("root")
    win.resize(360, 640)
    lay = QVBoxLayout(win)
    lay.setContentsMargins(28, 28, 28, 28)
    lay.setSpacing(14)

    status = QLabel("Nothing selected yet")
    status.setStyleSheet("color:#5A6072;")

    fruits = SquircleDropdownButton(
        ["Apple", "Banana", ("Cherry", {"id": 3}), "Dragon fruit", "Elderberry",
         "Fig", "Grape", "Honeydew", "Kiwi", "Lemon"],
        placeholder="Pick a fruit", radius=14, arrow_inset=16)
    fruits.setItemEnabled(3, False)
    fruits.itemSelected.connect(
        lambda i, text, data: status.setText(f"Selected #{i}: {text}  data={data!r}"))

    roomy = SquircleDropdownButton(["Small", "Medium", "Large"],
                                   placeholder="Size", radius=22, arrow_inset=26)
    roomy.setFixedHeight(48)
    roomy.setMenuOptions(row_height=40, padding=8)
    roomy.setCurrentIndex(1)

    dark = SquircleDropdownButton(["Light", "Dark", "System"],
                                  placeholder="Theme", radius=12,
                                  theme=SquircleTheme.dark())
    dark.setCurrentIndex(2)

    qty = SquircleSpinBox(0, 20, 3, suffix=" items")
    qty.valueChanged.connect(lambda v: status.setText(f"Quantity: {v}"))

    price = SquircleDoubleSpinBox(0, 999, 19.99, 0.5, decimals=2, prefix="$ ",
                                  stepper_style="sides", radius=22, button_inset=6)
    price.setFixedHeight(48)
    price.valueChanged.connect(lambda v: status.setText(f"Price: {v:.2f}"))

    level = SquircleSpinBox(0, 100, 50, 5, suffix=" %", radius=12,
                            theme=SquircleTheme.dark())

    for w in (QLabel("Default"), fruits, QLabel("Larger radius / inset"), roomy,
              QLabel("Dark theme"), dark,
              QLabel("Spin box (stacked steppers)"), qty,
              QLabel("Spin box (side steppers)"), price,
              QLabel("Spin box (dark)"), level, status):
        lay.addWidget(w)
    lay.addStretch(1)

    win.show()
    sys.exit(app.exec())
