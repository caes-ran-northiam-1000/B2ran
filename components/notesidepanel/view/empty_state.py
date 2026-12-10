from __future__ import annotations

from enum import Enum, auto

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget


class EmptyKind(Enum):
    EMPTY = auto()
    NO_RESULTS = auto()
    LOADING = auto()
    ERROR = auto()


_DEFAULTS: dict[EmptyKind, tuple[str, str]] = {
    EmptyKind.EMPTY: ("No notes yet", "Create a note to get started."),
    EmptyKind.NO_RESULTS: ("No matching notes", "Try a different search or clear the filters."),
    EmptyKind.LOADING: ("Loading notes…", ""),
    EmptyKind.ERROR: ("Couldn't load notes", ""),
}


class EmptyStateOverlay(QWidget):
    """Centered message that covers a view's viewport while it has no rows."""

    actionClicked = Signal(object)      # EmptyKind

    def __init__(self, viewport: QWidget) -> None:
        super().__init__(viewport)
        self._host = viewport
        self._kind: EmptyKind | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._title = QLabel(self)
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = self._title.font()
        font.setBold(True)
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * 1.1)
        self._title.setFont(font)

        self._message = QLabel(self)
        self._message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._message.setWordWrap(True)

        self._button = QPushButton(self)
        self._button.clicked.connect(lambda: self.actionClicked.emit(self._kind))

        for label in (self._title, self._message):
            label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            layout.addWidget(label)
        layout.addSpacing(6)
        layout.addWidget(self._button, 0, Qt.AlignmentFlag.AlignHCenter)

        viewport.installEventFilter(self)
        self.hide()

    @property
    def kind(self) -> EmptyKind | None:
        return self._kind

    def show_state(self, kind: EmptyKind, title: str | None = None,
                   message: str | None = None, action_text: str | None = None) -> None:
        default_title, default_message = _DEFAULTS[kind]
        self._kind = kind
        self._title.setText(title if title is not None else default_title)
        self._message.setText(message if message is not None else default_message)
        self._message.setVisible(bool(self._message.text()))
        self._button.setText(action_text or "")
        self._button.setVisible(bool(action_text))
        self.setGeometry(self._host.rect())
        self.show()
        self.raise_()

    def hide_state(self) -> None:
        self._kind = None
        self.hide()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is self._host and event.type() == QEvent.Type.Resize:
            self.setGeometry(self._host.rect())
        return False
