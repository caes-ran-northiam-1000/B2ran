from PySide6.QtCore import Qt, QRectF, QTimer, QEasingCurve, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import QAbstractScrollArea, QScrollBar


class PillScrollBar(QScrollBar):
    """Translucent, theme-aware pill scrollbar (vertical or horizontal).

    - No track, no arrows: just a fully rounded handle.
    - Colour comes from the palette's Text role (or setColor()), drawn with alpha,
      so it adapts to light/dark themes on its own.
    - Handle thickens and brightens on hover/drag; optional auto-fade when idle.
    """

    def __init__(self, orientation=Qt.Vertical, parent=None, *,
                 thickness=14,          # widget extent across the bar
                 handle=6,              # idle handle thickness
                 handle_hover=10,       # hover/drag handle thickness
                 margin=2,              # clear space at the ends
                 min_length=32,         # shortest the pill may get
                 alpha=(70, 130, 180),  # idle, hover, dragging (0-255)
                 auto_hide=False,
                 color=None):
        super().__init__(orientation, parent)
        self._handle, self._handle_hover = float(handle), float(handle_hover)
        self._margin, self._min_len = float(margin), float(min_length)
        self._alpha, self._auto_hide, self._color = alpha, auto_hide, color
        self._hover = 0.0                      # 0..1 animated
        self._fade = 0.0 if auto_hide else 1.0 # 0..1 animated
        self._dragging, self._grab = False, 0.0
        self._anims = {}

        if orientation == Qt.Vertical:
            self.setFixedWidth(thickness)
        else:
            self.setFixedHeight(thickness)

        self._idle = QTimer(self, singleShot=True, interval=900)
        self._idle.timeout.connect(self._on_idle)
        self.valueChanged.connect(self._poke)

    # ---- public config ----------------------------------------------------
    def setColor(self, color):            # None -> follow the palette again
        self._color = QColor(color) if color is not None else None
        self.update()

    def setAutoHide(self, on: bool):
        self._auto_hide = on
        self._animate("fade", 1.0 if not on else 0.0)

    # ---- geometry ---------------------------------------------------------
    def _vertical(self):
        return self.orientation() == Qt.Vertical

    def _span(self):
        """(origin, length, handle_len, handle_start) along the scroll axis."""
        m = self._margin
        origin = m
        length = (self.height() if self._vertical() else self.width()) - 2 * m
        rng = self.maximum() - self.minimum()
        if rng <= 0 or length <= 0:
            return origin, length, 0.0, origin
        page = self.pageStep()
        hl = min(length, max(self._min_len, length * page / (rng + page)))
        t = (self.value() - self.minimum()) / rng
        return origin, length, hl, origin + t * (length - hl)

    def _handle_rect(self) -> QRectF:
        _, _, hl, start = self._span()
        if hl <= 0:
            return QRectF()
        th = self._handle + (self._handle_hover - self._handle) * self._hover
        if self._vertical():
            return QRectF((self.width() - th) / 2, start, th, hl)
        return QRectF(start, (self.height() - th) / 2, hl, th)

    # ---- painting ---------------------------------------------------------
    def paintEvent(self, _e):
        r = self._handle_rect()
        if r.isNull():
            return
        idle, hov, drag = self._alpha
        a = drag if self._dragging else idle + (hov - idle) * self._hover
        c = QColor(self._color or self.palette().color(QPalette.Text))
        c.setAlpha(int(a * self._fade))

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        rad = min(r.width(), r.height()) / 2          # pill
        p.drawRoundedRect(r, rad, rad)

    # ---- interaction ------------------------------------------------------
    def _axis(self, pt):
        return pt.y() if self._vertical() else pt.x()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return super().mousePressEvent(e)
        _, _, hl, start = self._span()
        pos = self._axis(e.position())
        if hl > 0 and start <= pos <= start + hl:
            self._dragging, self._grab = True, pos - start
            self.setSliderDown(True)
            self._animate("hover", 1.0)
            self.update()
        elif hl > 0:                                   # click on empty track: page
            step = self.pageStep()
            self.setValue(self.value() + (step if pos > start else -step))
        e.accept()

    def mouseMoveEvent(self, e):
        if not self._dragging:
            return super().mouseMoveEvent(e)
        origin, length, hl, _ = self._span()
        travel = length - hl
        if travel > 0:
            t = (self._axis(e.position()) - self._grab - origin) / travel
            t = max(0.0, min(1.0, t))
            rng = self.maximum() - self.minimum()
            self.setSliderPosition(self.minimum() + int(round(t * rng)))
        e.accept()

    def mouseReleaseEvent(self, e):
        if self._dragging:
            self._dragging = False
            self.setSliderDown(False)
            if not self.underMouse():
                self._animate("hover", 0.0)
            self._idle.start()
            self.update()
        e.accept()

    def enterEvent(self, e):
        self._animate("hover", 1.0)
        self._animate("fade", 1.0)
        self._idle.stop()
        super().enterEvent(e)

    def leaveEvent(self, e):
        if not self._dragging:
            self._animate("hover", 0.0)
            self._idle.start()
        super().leaveEvent(e)

    # ---- fade / hover animation -------------------------------------------
    def _poke(self, *_):                      # value changed (wheel, keys, code)
        if self._auto_hide:
            self._animate("fade", 1.0)
            self._idle.start()

    def _on_idle(self):
        if self._auto_hide and not self._dragging and not self.underMouse():
            self._animate("fade", 0.0, 300)

    def _animate(self, name, end, ms=140):
        a = self._anims.get(name)
        if a is None:
            a = QVariantAnimation(self)
            a.setEasingCurve(QEasingCurve.OutCubic)
            a.valueChanged.connect(lambda v, n=name: self._set(n, v))
            self._anims[name] = a
        a.stop()
        a.setDuration(ms)
        a.setStartValue(getattr(self, "_" + name))
        a.setEndValue(float(end))
        a.start()

    def _set(self, name, v):
        setattr(self, "_" + name, float(v))
        self.update()


def install_pill_scrollbars(area: QAbstractScrollArea, **kwargs):
    """Install animated pill scrollbars on any Qt abstract scroll area."""
    if not isinstance(area.verticalScrollBar(), PillScrollBar):
        area.setVerticalScrollBar(PillScrollBar(Qt.Vertical, **kwargs))
        area.verticalScrollBar().valueChanged.connect(area.viewport().update)
        area.verticalScrollBar().rangeChanged.connect(
            lambda *_: area.viewport().update()
        )
    if not isinstance(area.horizontalScrollBar(), PillScrollBar):
        area.setHorizontalScrollBar(PillScrollBar(Qt.Horizontal, **kwargs))
        area.horizontalScrollBar().valueChanged.connect(area.viewport().update)
        area.horizontalScrollBar().rangeChanged.connect(
            lambda *_: area.viewport().update()
        )


class PillScrollBarController:
    """Explicitly install pill scrollbars on widgets owned by the app."""

    def __init__(self, **kwargs):
        self._kwargs = kwargs

    @staticmethod
    def _areas(root):
        areas = [root] if isinstance(root, QAbstractScrollArea) else []
        areas.extend(root.findChildren(QAbstractScrollArea))
        return areas

    def apply(self, root):
        for area in self._areas(root):
            install_pill_scrollbars(area, **self._kwargs)

    def setColor(self, color, root):
        self._kwargs["color"] = QColor(color) if color is not None else None
        for area in self._areas(root):
            for bar in (area.verticalScrollBar(), area.horizontalScrollBar()):
                if isinstance(bar, PillScrollBar):
                    bar.setColor(self._kwargs["color"])
