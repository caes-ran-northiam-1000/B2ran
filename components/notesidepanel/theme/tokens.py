from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtGui import QFont

from ..core.enums import Density

# Spacing scale in px. Pick from this instead of inventing new numbers.
SPACE = (0, 2, 4, 6, 8, 12, 16, 24)


@dataclass(frozen=True, slots=True)
class Tokens:
    """Sizes for one density. Pure data; widgets read it, nothing writes it."""

    # list rows
    pad_x: int                 # inner horizontal padding of a row card
    pad_y: int                 # inner vertical padding of a row card
    card_margin_x: float       # gap between the row edge and the card
    card_margin_y: float
    gap: float                 # vertical gap between title, snippet and footer
    accent_bar_w: float        # width of the per-note colour bar
    thumb_size: float

    # badges
    badge_size: float
    badge_gap: float

    # squircle corner radii
    radius_card: float         # row selection card
    radius_control: float      # icon buttons, the "+" button
    radius_field: float        # search pill
    radius_popup: float        # quick look, large surfaces

    # controls
    icon_px: int
    button_box: int

    # font scale factors relative to the widget font
    title_scale: float = 1.0
    body_scale: float = 0.93
    meta_scale: float = 0.85
    header_scale: float = 0.85     # section headers ("Pinned", "Today")
    heading_scale: float = 1.15    # panel title and popup titles

    @property
    def row_padding(self) -> tuple[int, int]:
        """Same shape as PanelOptions.row_padding."""
        return (self.pad_x, self.pad_y)

    def with_radius(self, radius_card: float) -> "Tokens":
        """Copy with a different card radius (PanelOptions.corner_radius)."""
        from dataclasses import replace
        return replace(self, radius_card=float(radius_card))


_COMFORTABLE = Tokens(
    pad_x=14, pad_y=10, card_margin_x=6.0, card_margin_y=1.0, gap=3.0,
    accent_bar_w=3.0, thumb_size=44.0,
    badge_size=14.0, badge_gap=4.0,
    radius_card=12.0, radius_control=9.0, radius_field=11.0, radius_popup=18.0,
    icon_px=16, button_box=28,
)

_COMPACT = Tokens(
    pad_x=10, pad_y=6, card_margin_x=6.0, card_margin_y=1.0, gap=2.0,
    accent_bar_w=3.0, thumb_size=36.0,
    badge_size=13.0, badge_gap=3.0,
    radius_card=10.0, radius_control=8.0, radius_field=10.0, radius_popup=16.0,
    icon_px=15, button_box=26,
)

_BY_DENSITY = {Density.COMFORTABLE: _COMFORTABLE, Density.COMPACT: _COMPACT}


@lru_cache(maxsize=16)
def tokens_for(density: Density, corner_radius: float | None = None) -> Tokens:
    """Tokens for `density`. `corner_radius` overrides the card radius when given."""
    base = _BY_DENSITY[density]
    return base if corner_radius is None else base.with_radius(corner_radius)


def scaled_font(font: QFont, factor: float) -> QFont:
    """Copy of `font` scaled by `factor`, working for point- and pixel-sized fonts."""
    f = QFont(font)
    if font.pointSizeF() > 0:
        f.setPointSizeF(font.pointSizeF() * factor)
    elif font.pixelSize() > 0:
        f.setPixelSize(max(1, round(font.pixelSize() * factor)))
    return f
