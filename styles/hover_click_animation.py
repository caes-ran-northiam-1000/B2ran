import math
from PySide6.QtCore import Qt, QObject, QPointF, QRectF, QEasingCurve, QVariantAnimation
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy

# --------------------------------------------------------------------------- #
# Reusable pieces
# --------------------------------------------------------------------------- #
class Tween(QObject):
    """One animated float. `.value` is read in paintEvent; `on_change` repaints."""

    def __init__(self, parent, on_change, value=0.0):
        super().__init__(parent)
        self.value = float(value)
        self._cb = on_change
        self._anim = QVariantAnimation(self)
        self._anim.valueChanged.connect(self._set)

    def to(self, end, ms=140, curve=QEasingCurve.OutCubic):
        self._anim.stop()
        self._anim.setDuration(ms)
        self._anim.setEasingCurve(curve)
        self._anim.setStartValue(self.value)
        self._anim.setEndValue(float(end))
        self._anim.start()

    def jump(self, v):
        self._anim.stop()
        self._set(v)

    def _set(self, v):
        self.value = float(v)
        self._cb()


def lerp_color(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))                      # safe with overshooting curves
    return QColor(*(int(x + (y - x) * t) for x, y in (
        (a.red(), b.red()), (a.green(), b.green()),
        (a.blue(), b.blue()), (a.alpha(), b.alpha()))))


# --------------------------------------------------------------------------- #
# Squircle button with animated hover + press + click ripple
# --------------------------------------------------------------------------- #
class SquircleButton(QAbstractButton):
    def __init__(self, text="", *, radius=14.0, theme=None,
                 press_scale=0.04, ripple=True, parent=None):
        super().__init__(parent)
        from .squircle_dropdown import SquircleTheme, squircle_path

        self.setText(text)
        self._radius = radius
        self._theme = theme or SquircleTheme.light()
        self._squircle_path = squircle_path
        self._press_scale = press_scale
        self._ripple_on = ripple
        self._ripple_pos = QPointF()

        self._hover = Tween(self, self.update)     # 0..1
        self._press = Tween(self, self.update)     # 0..1 (may overshoot on release)
        self._ripple = Tween(self, self.update, 1.0)  # 0..1, 1 = finished/hidden

        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setFixedHeight(40)

    def setTheme(self, theme):
        self._theme = theme
        self.update()

    def setRadius(self, r):
        self._radius = float(r)
        self.update()

    def sizeHint(self):
        w = QFontMetrics(self.font()).horizontalAdvance(self.text()) + 40
        return super().sizeHint().expandedTo(self.minimumSizeHint()).boundedTo(
            self.maximumSize()).__class__(w, 40)

    # ---- animation triggers ------------------------------------------------
    def enterEvent(self, e):
        self._hover.to(1.0, 140)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover.to(0.0, 200)
        super().leaveEvent(e)

    def _press_in(self, pos=None):
        self._press.to(1.0, 80, QEasingCurve.OutCubic)
        if self._ripple_on:
            self._ripple_pos = QPointF(pos) if pos is not None else QPointF(self.rect().center())
            self._ripple.jump(0.0)
            self._ripple.to(1.0, 480, QEasingCurve.OutQuad)

    def _press_out(self):
        self._press.to(0.0, 320, QEasingCurve.OutBack)   # small spring-back

    def mousePressEvent(self, e):
        super().mousePressEvent(e)
        if e.button() == Qt.LeftButton and self.isEnabled():
            self._press_in(e.position())

    def mouseReleaseEvent(self, e):
        self._press_out()
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        super().keyPressEvent(e)
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._press_in()

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._press_out()
        super().keyReleaseEvent(e)

    # ---- painting ----------------------------------------------------------
    def paintEvent(self, _):
        t = self._theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        if not self.isEnabled():
            p.setOpacity(0.5)

        h, pr = self._hover.value, self._press.value
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)   # room to scale

        # press: scale the whole button around its centre
        s = 1.0 - self._press_scale * pr
        c = rect.center()
        p.translate(c)
        p.scale(s, s)
        p.translate(-c.x(), -c.y())

        bg = lerp_color(lerp_color(t.button_bg, t.button_bg_hover, h),
                        t.button_bg_pressed, pr)
        border = lerp_color(t.border, t.accent, 1.0 if self.hasFocus() else h * 0.6)

        path = self._squircle_path(rect, self._radius)
        p.setBrush(bg)
        p.setPen(QPen(border, 1))
        p.drawPath(path)

        # click ripple, clipped to the squircle
        rp = self._ripple.value
        if 0.0 < rp < 1.0:
            p.save()
            p.setClipPath(path)
            col = QColor(t.accent)
            col.setAlpha(int(60 * (1.0 - rp)))
            r = math.hypot(rect.width(), rect.height()) * rp
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawEllipse(self._ripple_pos, r, r)
            p.restore()

        p.setPen(lerp_color(t.text, t.accent, h * 0.35))
        p.drawText(rect, Qt.AlignCenter, self.text())
