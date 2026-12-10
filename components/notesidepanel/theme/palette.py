from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor, QPalette

_R = QPalette.ColorRole


def mix(a: QColor, b: QColor, t: float) -> QColor:
    """Linear blend: t=0 gives `a`, t=1 gives `b`."""
    return QColor(
        round(a.red() * (1 - t) + b.red() * t),
        round(a.green() * (1 - t) + b.green() * t),
        round(a.blue() * (1 - t) + b.blue() * t),
    )


def with_alpha(color: QColor, alpha: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def is_dark(palette: QPalette) -> bool:
    return palette.color(_R.Window).lightness() < 128


def surface(palette: QPalette, strength: float = 0.06) -> QColor:
    """A subtle raised/sunken surface: the base colour tinted toward the text colour."""
    return mix(palette.color(_R.Base), palette.color(_R.Text), strength)


def outline(palette: QPalette, strength: float = 0.12) -> QColor:
    return mix(palette.color(_R.Base), palette.color(_R.Text), strength)


def muted(palette: QPalette, alpha: float = 0.62, role: QPalette.ColorRole = _R.Text) -> QColor:
    return with_alpha(palette.color(role), alpha)

# Semantic colours and per-row palette decisions used by the custom delegate.

DANGER = QColor("#D9534F")
WARNING = QColor("#E8A317")
MATCH_HIGHLIGHT = QColor(255, 200, 0, 110)


@dataclass(frozen=True, slots=True)
class RowColors:
    fill: QColor | None
    text: QColor
    muted: QColor


def row_colors(palette: QPalette, *, selected: bool, focused: bool, hovered: bool) -> RowColors:
    """Resolve row colours while keeping an unfocused selection visually quiet."""
    base, text = palette.color(_R.Base), palette.color(_R.Text)
    if selected and focused:
        fill, foreground = palette.color(_R.Highlight), palette.color(_R.HighlightedText)
    elif selected:
        fill, foreground = mix(base, text, 0.14), text
    elif hovered:
        fill, foreground = mix(base, text, 0.06), text
    else:
        fill, foreground = None, text
    return RowColors(fill, foreground, with_alpha(foreground, 0.62))
