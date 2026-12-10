from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QToolButton, QWidget

from ..core.options import PanelOptions
from ..theme.icons import make_icon
from ..theme.palette import with_alpha
from ..view.squircle import paint_squircle


class IconToolButton(QToolButton):
    """Flat square icon button with a squircle hover/pressed background.

    Colours come from the palette at paint time, so it follows theme changes
    without any refresh code. Also used by the sort/filter menu buttons and
    the bulk action bar.
    """

    def __init__(self, icon_name: str, tooltip: str = "", parent: QWidget | None = None, *,
                 box: int = 28, icon_px: int = 16, radius: float = 9.0) -> None:
        super().__init__(parent)
        self._name = icon_name
        self._px = icon_px
        self._radius = radius
        self._tint: QColor | None = None
        self.setFixedSize(box, box)
        self.setToolTip(tooltip)
        self.setAutoRaise(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def set_icon_name(self, name: str) -> None:
        self._name = name
        self.update()

    def set_tint(self, color: QColor | None) -> None:
        self._tint = color
        self.update()

    def paintEvent(self, event) -> None:
        text = self.palette().color(QPalette.ColorRole.WindowText)
        p = QPainter(self)
        fill = None
        if self.isEnabled():
            if self.isDown() or self.isChecked():
                fill = with_alpha(text, 0.16)
            elif self.underMouse():
                fill = with_alpha(text, 0.08)
        if fill is not None:
            paint_squircle(p, QRectF(self.rect()), self._radius, fill)
        color = with_alpha(self._tint, 0.95) if self._tint is not None else with_alpha(text, 0.78)
        icon = make_icon(self._name, color, self._px)
        r = QRect(0, 0, self._px, self._px)
        r.moveCenter(self.rect().center())
        mode = QPalette.ColorGroup.Normal
        icon.paint(p, r, Qt.AlignmentFlag.AlignCenter,
                   icon.Mode.Normal if self.isEnabled() else icon.Mode.Disabled)


class NewNoteButton(QToolButton):
    """Accent-coloured squircle "+" button."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(28, 28)
        self.setToolTip("New note")
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def paintEvent(self, event) -> None:
        pal = self.palette()
        fill = QColor(pal.color(QPalette.ColorRole.Highlight))
        if not self.isEnabled():
            fill.setAlphaF(0.4)
        elif self.isDown():
            fill = fill.darker(118)
        elif self.underMouse():
            fill = fill.lighter(112)
        p = QPainter(self)
        paint_squircle(p, QRectF(self.rect()), 9.0, fill)
        icon = make_icon("plus", pal.color(QPalette.ColorRole.HighlightedText), 14)
        r = QRect(0, 0, 14, 14)
        r.moveCenter(self.rect().center())
        icon.paint(p, r)


class _ElidedLabel(QLabel):
    """Single-line label that elides instead of forcing the layout wider."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        font = self.font()
        font.setBold(True)
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * 1.15)
        self.setFont(font)

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(text)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        elided = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), elided)


class HeaderBar(QWidget):
    """Scope title, visible count, tool buttons (added by the panel), new-note, collapse."""

    newClicked = Signal()
    collapseClicked = Signal()

    def __init__(self, options: PanelOptions | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 10, 8)
        layout.setSpacing(4)

        self._title = _ElidedLabel("All Notes", self)
        self._count = QLabel(self)
        self._count.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self._tools = QHBoxLayout()
        self._tools.setContentsMargins(0, 0, 0, 0)
        self._tools.setSpacing(2)
        self._new = NewNoteButton(self)
        self._collapse = IconToolButton("chevron_left", "Collapse panel", self)

        layout.addWidget(self._title)
        layout.addSpacing(4)
        layout.addWidget(self._count)
        layout.addStretch(1)
        layout.addLayout(self._tools)
        layout.addSpacing(2)
        layout.addWidget(self._new)
        layout.addWidget(self._collapse)

        self._new.clicked.connect(self.newClicked)
        self._collapse.clicked.connect(self.collapseClicked)
        self.apply_options(options or PanelOptions())

    def set_title(self, text: str) -> None:
        self._title.setText(text)

    def set_count(self, count: int | None) -> None:
        self._count.setText("" if count is None else str(count))

    def add_tool(self, widget: QWidget) -> None:
        self._tools.addWidget(widget)

    def set_collapse_visible(self, visible: bool) -> None:
        self._collapse.setVisible(visible)

    def apply_options(self, options: PanelOptions) -> None:
        self._count.setVisible(options.show_count)
        self._new.setVisible(options.show_new_button)
