"""Main notes workspace widget: navigation, editing, autosave, tags and links."""
from __future__ import annotations
import re
import shutil
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, Signal, QEvent, QProcess, QPointF, QRectF, QUrl, QEasingCurve
from PySide6.QtGui import (QAction, QKeySequence, QTextCursor, QTextCharFormat, QTextBlockFormat, QTextListFormat, QFont, QColor, QLinearGradient, QPainter, QTextDocument, QPainterPath, QPen)
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLineEdit,
    QTextEdit, QSplitter, QMessageBox, QFrame, QScrollBar,
    QInputDialog, QFileDialog, QToolBar, QMenu, QDialog, QTextBrowser, QToolButton,
    QPlainTextEdit, QSizePolicy, QGraphicsDropShadowEffect)
from styles.SquircleLabel import SquircleLabel as QLabel
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from .popups import SquircleMenu
from .models import Note, TEMPLATES, new_id
from .store import LocalStore, ConflictError, StoreError
from .body import word_count, reading_minutes, headings
from .links import backlinks, outgoing
from .export import export_note, import_files
from .commands import COMMANDS
from .math_canvas import ASSET_DIR, canvas_shell, render_markdown
from styles.hover_click_animation import SquircleButton, Tween
from styles.squircle_dropdown import SquircleTheme
from components.notesidepanel import ActionId, Density, NoteSidePanel, PanelOptions, Scope, ScopeKind
from components.notesidepanel.features import install_all
from .sidepanel_provider import B2ranNoteProvider

def _composer_mic_glyph(painter: QPainter, rect: QRectF, color: QColor):
    cx, cy = rect.center().x(), rect.center().y()
    painter.drawRoundedRect(QRectF(cx - 3.2, cy - 8, 6.4, 10.5), 3.2, 3.2)
    painter.drawArc(QRectF(cx - 6.5, cy - 4, 13, 10), 180 * 16, 180 * 16)
    painter.drawLine(QPointF(cx, cy + 6), QPointF(cx, cy + 8.5))


def _composer_read_aloud_glyph(painter: QPainter, rect: QRectF, color: QColor):
    cx, cy = rect.center().x(), rect.center().y()
    path = QPainterPath()
    path.moveTo(cx - 8, cy - 2.5)
    path.lineTo(cx - 4.5, cy - 2.5)
    path.lineTo(cx, cy - 6)
    path.lineTo(cx, cy + 6)
    path.lineTo(cx - 4.5, cy + 2.5)
    path.lineTo(cx - 8, cy + 2.5)
    path.closeSubpath()
    painter.drawPath(path)
    painter.drawArc(QRectF(cx - 1, cy - 4.5, 7, 9), -60 * 16, 120 * 16)
    painter.drawArc(QRectF(cx + 1, cy - 8, 9, 16), -60 * 16, 120 * 16)


def _composer_send_glyph(painter: QPainter, rect: QRectF, color: QColor):
    cx, cy = rect.center().x(), rect.center().y()
    painter.drawLine(QPointF(cx, cy + 6), QPointF(cx, cy - 6))
    painter.drawLine(QPointF(cx - 5, cy - 1), QPointF(cx, cy - 6))
    painter.drawLine(QPointF(cx + 5, cy - 1), QPointF(cx, cy - 6))


def _composer_stop_glyph(painter: QPainter, rect: QRectF, color: QColor):
    side = 9.0
    painter.setBrush(color)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(QRectF(rect.center().x() - side / 2,
                                   rect.center().y() - side / 2, side, side), 1.8, 1.8)


from PySide6.QtGui import QPalette

class ComposerIconButton(QToolButton):
    """Compact, round, palette-aware icon button used by the floating Composer."""

    def __init__(self, glyph, parent=None, size=38, accessible_name=""):
        super().__init__(parent)
        self._glyph = glyph
        self._hover_anim = Tween(self, self.update)
        self._press_anim = Tween(self, self.update)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if accessible_name:
            self.setAccessibleName(accessible_name)

    def set_glyph(self, glyph):
        self._glyph = glyph
        self.update()

    def enterEvent(self, event):
        self._hover_anim.to(1.0, 140)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover_anim.to(0.0, 200)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._press_anim.to(1.0, 80)

    def mouseReleaseEvent(self, event):
        self._press_anim.to(0.0, 260, QEasingCurve.OutBack)
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        palette = self.palette()
        hover = self._hover_anim.value if self.isEnabled() else 0.0
        press = self._press_anim.value
        center = rect.center()
        painter.translate(center)
        painter.scale(1.0 - 0.045 * press, 1.0 - 0.045 * press)
        painter.translate(-center.x(), -center.y())
        if hover > 0:
            painter.setPen(Qt.PenStyle.NoPen)
            color = QColor(palette.color(QPalette.ColorRole.AlternateBase))
            color.setAlpha(int(100 * hover))
            painter.setBrush(color)
            painter.drawEllipse(rect)
        color = palette.color(
            QPalette.ColorRole.Text if self.isEnabled() else QPalette.ColorRole.Mid
        )
        painter.setPen(QPen(color, 1.7, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        self._glyph(painter, rect, color)
        painter.end()


class ComposerSendButton(ComposerIconButton):
    """Filled accent send control when enabled; subdued outline when empty."""

    def __init__(self, parent=None):
        super().__init__(_composer_send_glyph, parent, size=32,
                         accessible_name="Send AI prompt")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        palette = self.palette()
        if self.isEnabled():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(palette.color(QPalette.ColorRole.Highlight))
            painter.drawEllipse(rect)
            color = QColor("#FFFFFF")
        else:
            color = palette.color(QPalette.ColorRole.Mid)
            painter.setPen(QPen(palette.color(QPalette.ColorRole.Mid), 1))
            painter.setBrush(palette.color(QPalette.ColorRole.Base))
            painter.drawEllipse(rect)
        painter.setPen(QPen(color, 2, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        _composer_send_glyph(painter, rect, color)
        painter.end()


class ComposerPromptEdit(QPlainTextEdit):
    """Auto-growing multiline prompt editor; Enter sends, Shift+Enter adds a line.

    `text()` is provided as a compatibility shim for the existing AI submit path,
    which previously consumed a QLineEdit.
    """

    submitted = Signal()
    textChangedSimple = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("aiComposerPrompt")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(35)
        self.setMaximumHeight(134)
        self.setPlaceholderText("Ask a question, explore an idea, or type / for prompt tools…")
        self.document().setDocumentMargin(0)
        self.document().documentLayout().documentSizeChanged.connect(self._fit)
        self.textChanged.connect(self._fit)
        self.textChanged.connect(self.textChangedSimple.emit)
        self._fit()

    def text(self) -> str:
        return self.toPlainText()

    def _fit(self, *_args):
        document_height = self.document().documentLayout().documentSize().height()
        height = max(35, min(134, int(document_height) + 5))
        if self.height() != height:
            self.setFixedHeight(height)

    def keyPressEvent(self, event):
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier)):
            self.submitted.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class FadeTextEdit(QTextEdit):
    """QTextEdit with subtle theme-aware fades at scrollable viewport edges.

    Fades appear only in directions where more document content exists. They
    are painted over the viewport (not inserted into the document), so they do
    not affect Markdown, selection, cursor placement, or saved note content.
    """

    def __init__(self, fade_height: int = 42, parent=None):
        super().__init__(parent)
        self.fade_height = max(0, int(fade_height))
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        bar = self.verticalScrollBar()
        bar.valueChanged.connect(self.viewport().update)
        bar.rangeChanged.connect(lambda _minimum, _maximum: self.viewport().update())

    def _fade_color(self) -> QColor:
        # QTextEdit's Base palette role follows the active application theme.
        color = self.viewport().palette().color(QPalette.ColorRole.Base)
        if not color.isValid():
            color = self.palette().color(QPalette.ColorRole.Window)
        return color

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.fade_height <= 0:
            return

        viewport = self.viewport()
        rect = viewport.rect()
        if rect.width() <= 0 or rect.height() <= 0:
            return

        scrollbar = self.verticalScrollBar()
        minimum = scrollbar.minimum()
        maximum = scrollbar.maximum()
        value = scrollbar.value()
        if maximum <= minimum:
            return

        fade_height = min(self.fade_height, rect.height() // 2)
        if fade_height <= 0:
            return

        color = self._fade_color()
        transparent = QColor(color)
        transparent.setAlpha(0)
        painter = QPainter(viewport)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        # Fade the upper edge only after the document has been scrolled down.
        if value > minimum:
            top = QLinearGradient(0, rect.top(), 0, rect.top() + fade_height)
            top.setColorAt(0.0, color)
            top.setColorAt(1.0, transparent)
            painter.fillRect(rect.left(), rect.top(), rect.width(), fade_height, top)

        painter.end()


class NotesWorkspace(QWidget):
    noteChanged = Signal(str)
    dictateRequested = Signal()
    def __init__(self, store: LocalStore | None = None, parent=None):
        super().__init__(parent); self.store = store or LocalStore(); self.notes: list[Note] = []
        self.current: Note | None = None; self._loading = False; self._dirty = False
        self._scrollbar_controller = None
        self._button_theme = SquircleTheme.light()
        self._timer = QTimer(self); self._timer.setSingleShot(True); self._timer.setInterval(500); self._timer.timeout.connect(self.save_current)
        self._build(); self.reload()

    def set_scrollbar_controller(self, controller):
        self._scrollbar_controller = controller

    def set_button_theme(self, theme):
        self._button_theme = theme
        for button in self.findChildren(SquircleButton):
            button.setTheme(theme)

    def _install_dialog_scrollbars(self, dialog):
        if self._scrollbar_controller is not None:
            self._scrollbar_controller.apply(dialog)

    def _build(self):
        root = QHBoxLayout(self); root.setContentsMargins(10,10,10,10)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(8)
        split.setStyleSheet("""
            QSplitter::handle:horizontal {
                background: rgba(120, 128, 144, 48);
                margin: 0 3px;
                border-radius: 3px;
            }
            QSplitter::handle:horizontal:hover {
                background: rgba(100, 120, 220, 150);
            }
        """)
        root.addWidget(split)
        panel_options = PanelOptions(
            header_title="B2ran Notes", density=Density.COMFORTABLE,
            preview_lines=2, show_tags=True, confirm_delete=True,
            settings_key="B2ran/NoteSidePanel",
            enabled_actions=frozenset({
                ActionId.PIN, ActionId.RENAME, ActionId.DUPLICATE, ActionId.TAG,
                ActionId.LOCK, ActionId.COPY_TEXT, ActionId.ARCHIVE,
                ActionId.DELETE, ActionId.RESTORE, ActionId.DELETE_FOREVER,
            }),
        )
        self.note_panel = NoteSidePanel(
            B2ranNoteProvider(self.store), panel_options, parent=split,
            resizable=False,
        )
        self.list = self.note_panel.view
        self.search = self.note_panel.search_bar
        self.note_panel.noteSelected.connect(self._select_panel_note)
        self.note_panel.noteCreated.connect(self._panel_note_created)
        self.note_panel.notesChanged.connect(lambda *_: self._panel_notes_changed())
        self.note_panel.notesRemoved.connect(lambda *_: self._panel_notes_changed())
        self.note_panel.noteRenamed.connect(self._panel_note_renamed)
        self.note_panel.actionRequested.connect(self._panel_action_requested)
        self.panel_controllers = install_all(
            self.note_panel, undo=True, drag_drop=True, quick_look=True,
            saved_searches=True, inline_rename=True, thumbnails=False,
        )
        split.addWidget(self.note_panel)
        self.new_btn = self.note_panel.header._new
        self.note_panel.header.newClicked.disconnect(self.note_panel.request_new_note)
        self.new_btn.clicked.connect(self.new_note)
        self.import_btn = SquircleButton("Import", theme=self._button_theme, parent=self)
        self.import_btn.clicked.connect(self.import_notes)
        self.trash_btn = SquircleButton("Trash", theme=self._button_theme, parent=self)
        self.trash_btn.setToolTip("Show trashed notes")
        self.trash_btn.clicked.connect(self._toggle_trash_scope)
        self.note_panel.header.add_tool(self.import_btn)
        self.note_panel.header.add_tool(self.trash_btn)
        right = QWidget(); rl = QVBoxLayout(right); rl.setContentsMargins(8,0,0,0)
        self.title_edit = QLineEdit(); self.title_edit.setPlaceholderText("Untitled note"); self.title_edit.setStyleSheet("font-size:22px; font-weight:600; padding:10px; border:0; background:transparent"); self.title_edit.textChanged.connect(self._changed)
        # Keep the title model field for autosave and the Floating Composer, but
        # remove its redundant visible header row to give the canvas more height.
        self.title_edit.hide()
        self._rich_mode = False
        self._webview_preview = False
        self._webview_markdown = ""
        bar = QToolBar(); self._toolbar = bar
        drawer_button = SquircleButton("☰", theme=self._button_theme, parent=self)
        drawer_button.setAccessibleName("Toggle notes drawer")
        drawer_button.setToolTip("Hide notes drawer")
        drawer_button.clicked.connect(self.note_panel.toggle)
        self.note_panel.collapsedChanged.connect(
            lambda collapsed: drawer_button.setToolTip(
                "Show notes drawer" if collapsed else "Hide notes drawer"
            )
        )
        bar.addWidget(drawer_button)
        self.drawer_button = drawer_button
        # Keep the frequent formatting controls visible; place secondary commands
        # behind a native overflow menu so the editor toolbar stays compact.
        primary_actions = [
            ("Bold", lambda: self._wrap("**")),
            ("Italic", lambda: self._wrap("*")),
            ("Heading", lambda: self._prefix("## ")),
            ("Task", lambda: self._prefix("- [ ] ")),
            ("Link", lambda: self._wrap("[", "](url)")),
        ]
        self._editing_actions = []
        for label, callback in primary_actions:
            action = QAction(label, self)
            action.triggered.connect(callback)
            bar.addAction(action)
            self._editing_actions.append(action)

        self.overflow_menu = SquircleMenu(self)
        overflow_actions = [
            ("Quote", lambda: self._block_style("quote")),
            ("Code", lambda: self._block_style("code")),
            ("Find", self.find_in_note),
            ("History", self.show_history),
            ("Comment", self.add_comment),
            ("Comments", self.show_comments),
            ("Outline", self.show_outline),
            ("Export", self.export_current),
            ("Pin", self.toggle_pin),
            ("Archive", self.archive_current),
        ]
        for label, callback in overflow_actions:
            action = QAction(label, self)
            action.triggered.connect(callback)
            self.overflow_menu.addAction(action)
            if label in {"Quote", "Code"}:
                self._editing_actions.append(action)

        self.overflow_menu.addSeparator()
        self.show_stats_action = QAction("Show the Stats", self)
        self.show_stats_action.setToolTip("View word count, reading time, revision and link statistics")
        self.show_stats_action.triggered.connect(self.show_stats)
        self.overflow_menu.addAction(self.show_stats_action)

        overflow_button = QToolButton(self)
        overflow_button.setText("…")
        overflow_button.setToolTip("More editor actions")
        overflow_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        overflow_button.setMenu(self.overflow_menu)
        bar.addWidget(overflow_button)
        self.overflow_button = overflow_button

        rich_action = QAction("Rich Mode", self)
        rich_action.setCheckable(True)
        rich_action.setShortcut(QKeySequence("Ctrl+Shift+R"))
        rich_action.setToolTip(
            "Toggle editable formatted-text mode in the note canvas"
        )
        rich_action.toggled.connect(self.set_rich_mode)
        self.overflow_menu.addAction(rich_action)
        self._rich_mode_action = rich_action
        self.addAction(rich_action)

        preview_action = QAction("Webview Preview", self)
        preview_action.setCheckable(True)
        preview_action.setToolTip("Show a full, read-only Markdown and KaTeX preview")
        preview_action.toggled.connect(self.set_webview_preview)
        self.overflow_menu.addAction(preview_action)
        self._webview_preview_action = preview_action

        math_action = QAction("Insert math…", self)
        math_action.setToolTip("Insert a LaTeX formula using $…$ or $$…$$")
        math_action.triggered.connect(self.insert_math)
        self.overflow_menu.addAction(math_action)
        self._editing_actions.append(math_action)

        rl.addWidget(bar)
        # A dedicated stage owns the scrolling editor and all floating overlays.
        # This is deliberate: QScrollArea/QTextEdit manage their own viewport
        # child, so placing overlays inside QTextEdit can produce unreliable z-order.
        self.editor_container = QWidget(right)
        self.editor_container.setObjectName("noteEditorContainer")
        self.editor_container.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.editor_container.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.editor_container.setAutoFillBackground(False)
        self.editor_container_layout = QHBoxLayout(self.editor_container)
        self.editor_container_layout.setContentsMargins(0, 0, 0, 0)
        self.editor_container_layout.setSpacing(0)

        self.editor = FadeTextEdit(fade_height=42)
        self.editor.setAcceptRichText(True)
        self.editor.setPlaceholderText("Start writing…\n\nUse [[Note title]] to link another page.")
        self.editor.setTabStopDistance(32)
        # Keep the note canvas visually clean; vertical scrolling remains native.
        self.editor.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.editor.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.editor.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.editor.textChanged.connect(self._changed)
        self.editor.textChanged.connect(self._queue_math_preview)
        self.editor_container_layout.addWidget(self.editor, 1)

        self.math_preview = QWebEngineView(self.editor_container)
        self.math_preview.setObjectName("mathPreview")
        self.math_preview.setAccessibleName("Read-only KaTeX webview preview")
        self.math_preview.settings().setAttribute(
            QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False
        )
        self.math_preview.settings().setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False
        )
        self.math_preview.settings().setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True
        )
        self._math_preview_dark = False
        self.math_preview.loadFinished.connect(self._math_preview_loaded)
        self.math_preview.setHtml(
            canvas_shell(), QUrl.fromLocalFile(str(ASSET_DIR.resolve()) + "/")
        )
        self.math_preview.hide()
        self.editor_container_layout.addWidget(self.math_preview, 1)
        rl.addWidget(self.editor_container, 1)

        # A full-editor overlay layer carries only non-interactive visual effects.
        # It is transparent to mouse input; the Composer and scroll buttons are
        # separate siblings above it, so they retain normal interaction.
        self.editor_overlay_layer = QWidget(self.editor_container)
        self.editor_overlay_layer.setObjectName("editorOverlayLayer")
        self.editor_overlay_layer.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        self.editor_overlay_layer.setAttribute(
            Qt.WidgetAttribute.WA_NoSystemBackground, True
        )
        self.editor_overlay_layer.setAttribute(
            Qt.WidgetAttribute.WA_TranslucentBackground, True
        )
        self.editor_overlay_layer.setAutoFillBackground(False)
        self.editor_overlay_layer.setGeometry(self.editor_container.rect())
        self.editor_overlay_layer.show()

        # The gradient is pinned to the stage's physical bottom edge (bottom == 0),
        # not to the shortened text viewport or a reserved footer/margin area.

        # Floating jump controls share the stage parent and remain stationary.
        self.editor_scroll_controls = QFrame(self.editor_container)
        self.editor_scroll_controls.setObjectName("editorScrollControls")
        self.editor_scroll_controls.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        controls_layout = QVBoxLayout(self.editor_scroll_controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(30)

        self.scroll_to_top_button = SquircleButton(
            "↑", radius=24, theme=self._button_theme,
            parent=self.editor_scroll_controls,
        )
        self.scroll_to_top_button.setText("↑")
        self.scroll_to_top_button.setAccessibleName("Scroll note to top")
        self.scroll_to_top_button.setToolTip("Scroll to top")
        self.scroll_to_top_button.setFixedSize(48, 48)
        scroll_arrow_font = QFont(self.font())
        scroll_arrow_font.setPointSize(20)
        self.scroll_to_top_button.setFont(scroll_arrow_font)
        self.scroll_to_top_button.clicked.connect(
            lambda: self.editor.verticalScrollBar().setValue(0)
        )
        controls_layout.addWidget(self.scroll_to_top_button)

        self.scroll_to_bottom_button = SquircleButton(
            "↓", radius=24, theme=self._button_theme,
            parent=self.editor_scroll_controls,
        )
        self.scroll_to_bottom_button.setText("↓")
        self.scroll_to_bottom_button.setAccessibleName("Scroll note to bottom")
        self.scroll_to_bottom_button.setToolTip("Scroll to bottom")
        self.scroll_to_bottom_button.setFixedSize(48, 48)
        self.scroll_to_bottom_button.setFont(scroll_arrow_font)
        self.scroll_to_bottom_button.clicked.connect(
            self._schedule_scroll_to_visual_bottom
        )
        controls_layout.addWidget(self.scroll_to_bottom_button)

        self.editor_scroll_controls.setStyleSheet("""
            QFrame#editorScrollControls { background: transparent; border: 0; }
        """)
        self.editor_scroll_controls.adjustSize()
        self.editor_container.installEventFilter(self)
        self.editor_overlay_layer.installEventFilter(self)
        self.editor.installEventFilter(self)
        self.editor.viewport().installEventFilter(self)
        self.editor_overlay_layer.setGeometry(self.editor_container.rect())
        self._position_editor_scroll_controls()
        self.editor_scroll_controls.show()
        self.editor_scroll_controls.raise_()
        QTimer.singleShot(0, self._position_editor_overlays)
        # Floating AI Composer, rebuilt around a layered outer surface and an
        # auto-growing multiline prompt. The root remains a transparent overlay;
        # only the outer shell/card paint a surface, so editor margins stay clear.
        self.ai_composer = QFrame(self.editor_container)
        self.ai_composer.setObjectName("aiComposerFrame")
        self.ai_composer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.ai_composer.setStyleSheet(
            "QFrame#aiComposerFrame { background: transparent; border: none; }"
        )
        composer_host_layout = QVBoxLayout(self.ai_composer)
        composer_host_layout.setContentsMargins(0, 0, 0, 0)
        composer_host_layout.setSpacing(0)

        self.ai_composer_outer = QFrame(self.ai_composer)
        self.ai_composer_outer.setObjectName("aiComposerOuter")
        outer_layout = QVBoxLayout(self.ai_composer_outer)
        outer_layout.setContentsMargins(22, 13, 22, 14)
        outer_layout.setSpacing(10)

        self.ai_composer_title = QLabel("UNTITLED CONVERSATION")
        self.ai_composer_title.setObjectName("aiComposerTitle")
        self.ai_composer_title.set_background(QColor(0, 0, 0, 0))
        self.ai_composer_title.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        title_font = QFont(self.ai_composer_title.font())
        title_font.setBold(True)
        title_font.setPointSizeF(max(9.5, title_font.pointSizeF() - 0.5))
        self.ai_composer_title.setFont(title_font)
        outer_layout.addWidget(self.ai_composer_title)

        self.ai_composer_card = QFrame(self.ai_composer_outer)
        self.ai_composer_card.setObjectName("aiComposerCard")
        card_layout = QVBoxLayout(self.ai_composer_card)
        card_layout.setContentsMargins(20, 13, 16, 10)
        card_layout.setSpacing(6)

        self.ai_prompt = ComposerPromptEdit(self.ai_composer_card)
        card_layout.addWidget(self.ai_prompt)

        composer_actions = QHBoxLayout()
        composer_actions.setContentsMargins(0, 0, 0, 0)
        composer_actions.setSpacing(6)

        self.ai_mic = ComposerIconButton(
            _composer_mic_glyph, self.ai_composer_card, size=29,
            accessible_name="Use system dictation"
        )
        self.ai_mic.setObjectName("aiComposerMic")
        self.ai_mic.setToolTip(
            "Use your operating system's dictation while the prompt is focused"
        )
        self.ai_mic.clicked.connect(self.dictateRequested.emit)

        self.ai_read_aloud = ComposerIconButton(
            _composer_read_aloud_glyph, self.ai_composer_card, size=30,
            accessible_name="Read aloud"
        )
        self.ai_read_aloud.setObjectName("aiComposerReadAloud")
        self.ai_read_aloud.setToolTip(
            "Read the Composer prompt, or the selected/current note if the prompt is empty"
        )
        self.ai_read_aloud.clicked.connect(self.toggle_read_aloud)

        self.ai_send = ComposerSendButton(self.ai_composer_card)
        self.ai_send.setObjectName("aiComposerSend")
        self.ai_send.setToolTip("Send prompt to the configured AI service")
        self.ai_send.setEnabled(False)

        composer_actions.addWidget(self.ai_mic)
        composer_actions.addStretch(1)
        composer_actions.addWidget(self.ai_read_aloud)
        composer_actions.addSpacing(4)
        composer_actions.addWidget(self.ai_send)
        card_layout.addLayout(composer_actions)
        outer_layout.addWidget(self.ai_composer_card)

        self.ai_composer_message = QLabel("")
        self.ai_composer_message.setObjectName("aiComposerMessage")
        self.ai_composer_message.set_background(QColor(0, 0, 0, 0))
        self.ai_composer_message.setWordWrap(True)
        self.ai_composer_message.hide()
        outer_layout.addWidget(self.ai_composer_message)

        composer_host_layout.addWidget(self.ai_composer_outer)
        shadow = QGraphicsDropShadowEffect(self.ai_composer_outer)
        # A tighter, softer shadow avoids visible spill at the lower corners.
        # Keep the floating depth subtle and prevent shadow spill at the corners.
        # Minimize the remaining lower-corner shadow without flattening the card.
        shadow.setBlurRadius(12)
        shadow.setOffset(0, 1)
        shadow.setColor(QColor(20, 30, 60, 9))
        self.ai_composer_outer.setGraphicsEffect(shadow)

        # The multiline prompt preserves the existing MainWindow API through
        # ComposerPromptEdit.text(), and Enter submits while Shift+Enter wraps.
        self.ai_prompt.submitted.connect(self.ai_send.click)
        self.ai_prompt.textChangedSimple.connect(self._composer_prompt_changed)

        self._ai_composer_enabled = False
        self._composer_document_clearance = 0
        self._editor_base_bottom_margin = float(
            self.editor.document().rootFrame().frameFormat().bottomMargin()
        )
        self._speech_process = None
        self.ai_composer.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, False
        )
        self.ai_composer.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.ai_composer.hide()
        self.editor.textChanged.connect(
            lambda: QTimer.singleShot(0, self._position_ai_composer)
        )
        self.title_edit.textChanged.connect(self._update_ai_composer_title)
        self._update_ai_composer_title(self.title_edit.text())
        split.addWidget(right); split.setSizes([300, 880])
        split.handle(1).setCursor(Qt.CursorShape.SizeHorCursor)
        self._install_shortcuts()
        QTimer.singleShot(0, self._position_editor_overlays)

    def _position_editor_scroll_controls(self):
        """Pin the complete button stack to the editor stage's top-right corner."""
        controls = getattr(self, "editor_scroll_controls", None)
        stage = getattr(self, "editor_container", None)
        if controls is None or stage is None:
            return
        margin = 22
        controls.adjustSize()
        width = controls.sizeHint().width()
        height = controls.sizeHint().height()
        x = max(margin, stage.width() - width - margin)
        controls.setGeometry(x, margin, width, height)

    def eventFilter(self, watched, event):
        stage = getattr(self, "editor_container", None)
        editor = getattr(self, "editor", None)
        if (
            stage is not None
            and watched in (stage, getattr(self, "editor_overlay_layer", None), editor,
                            editor.viewport() if editor is not None else None)
            and event.type() in (QEvent.Type.Resize, QEvent.Type.Show)
        ):
            self._position_editor_overlays()
        return super().eventFilter(watched, event)

    def _position_editor_overlays(self):
        """Lay out the transparent visual layer and interactive sibling overlays."""
        stage = getattr(self, "editor_container", None)
        overlay_layer = getattr(self, "editor_overlay_layer", None)
        if stage is not None and overlay_layer is not None:
            overlay_layer.setGeometry(stage.rect())
            overlay_layer.raise_()
        self._position_editor_scroll_controls()
        self._position_ai_composer()

    def _set_document_bottom_clearance(self, pixels: int):
        """Extend the document's real scroll range below the final note line.

        The clearance is applied to the root frame, not to QTextEdit viewport
        margins. It is presentation-only and never becomes Markdown/plain text.
        Re-check the actual frame format every time: setPlainText()/setMarkdown()
        can rebuild document formatting while leaving a stale cached pixel value.
        """
        editor = getattr(self, "editor", None)
        if editor is None:
            return

        pixels = max(0, int(pixels))
        root_frame = editor.document().rootFrame()
        frame_format = root_frame.frameFormat()
        base_margin = float(getattr(self, "_editor_base_bottom_margin", 0.0))
        target_margin = base_margin + pixels
        current_margin = float(frame_format.bottomMargin())

        # Compare the live QTextFrameFormat, not just our previous requested
        # value. This catches document replacement and Rich Mode reformatting.
        if abs(current_margin - target_margin) >= 0.5:
            frame_format.setBottomMargin(target_margin)
            root_frame.setFrameFormat(frame_format)
            editor.document().markContentsDirty(
                0, max(1, editor.document().characterCount())
            )
            editor.viewport().update()

        self._composer_document_clearance = pixels

    def _scroll_to_visual_bottom(self):
        """Scroll to the document's recalculated bottom after layout has settled."""
        editor = getattr(self, "editor", None)
        if editor is None:
            return

        # Repositioning also recalculates the Composer height and its matching
        # document clearance before querying the scrollbar's true maximum.
        if getattr(self, "_ai_composer_enabled", False):
            self._position_ai_composer()

        document_layout = editor.document().documentLayout()
        document_layout.documentSize()  # Force pending layout measurement.
        bar = editor.verticalScrollBar()
        bar.setValue(bar.maximum())
        editor.viewport().update()

    def _schedule_scroll_to_visual_bottom(self):
        """Follow appended content after Qt has recalculated document geometry."""
        QTimer.singleShot(0, self._scroll_to_visual_bottom)
        # A second pass covers queued QTextDocument layout and resize events.
        QTimer.singleShot(60, self._scroll_to_visual_bottom)

    def _position_ai_composer(self):
        """Float the Composer above the bottom fade; preserve scroll room in-document."""
        composer = getattr(self, "ai_composer", None)
        editor = getattr(self, "editor", None)
        stage = getattr(self, "editor_container", None)
        if composer is None or editor is None or stage is None:
            return

        if not getattr(self, "_ai_composer_enabled", False):
            self._set_document_bottom_clearance(0)
            composer.hide()
            return

        stage_width = stage.width()
        stage_height = stage.height()
        if stage_width < 100 or stage_height < 100:
            return

        # Responsive 75% width, capped for large editor stages.
        width = max(1, min(920, int(stage_width * 0.75), stage_width - 32))
        composer.setFixedWidth(width)
        composer.adjustSize()
        height = composer.sizeHint().height()

        bottom_inset = 26
        # Leave a full 24 px breathing gap after the final line, in addition
        # to the Composer's measured height and its visual bottom inset.
        content_gap = 24
        clearance = height + bottom_inset + content_gap
        self._set_document_bottom_clearance(clearance)

        x = max(16, (stage_width - width) // 2)
        y = max(0, stage_height - height - bottom_inset)
        composer.setGeometry(x, y, width, height)
        composer.show()
        composer.raise_()

    def _read_aloud_text(self) -> str:
        """Read the Composer prompt first; otherwise selected or complete note text."""
        prompt = getattr(self, "ai_prompt", None)
        prompt_text = prompt.toPlainText().strip() if prompt is not None else ""
        if prompt_text:
            text = prompt_text
        else:
            cursor = self.editor.textCursor()
            if self._webview_preview:
                document = QTextDocument()
                document.setMarkdown(self.markdown_content())
                text = document.toPlainText()
            elif cursor.hasSelection():
                text = cursor.selectedText().replace("\u2029", "\n").replace("\u2028", "\n")
            else:
                document = QTextDocument()
                document.setMarkdown(self.editor.toPlainText())
                text = document.toPlainText()
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    def toggle_read_aloud(self):
        """Start or stop native system speech without blocking the UI thread."""
        process = self._speech_process
        if process is not None and process.state() != QProcess.ProcessState.NotRunning:
            process.terminate()
            QTimer.singleShot(700, lambda p=process: p.kill() if p.state() != QProcess.ProcessState.NotRunning else None)
            return

        text = self._read_aloud_text()
        if not text:
            QMessageBox.information(self, "Read aloud", "There is no note text to read.")
            return

        if sys.platform == "darwin":
            program = shutil.which("say") or ("/usr/bin/say" if Path("/usr/bin/say").exists() else None)
            arguments = ["-f", "-"]
        elif sys.platform.startswith("win"):
            program = shutil.which("powershell") or shutil.which("pwsh")
            script = (
                "Add-Type -AssemblyName System.Speech; "
                "$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$speaker.Speak([Console]::In.ReadToEnd()); $speaker.Dispose()"
            )
            arguments = ["-NoProfile", "-NonInteractive", "-Command", script]
        else:
            program = shutil.which("espeak-ng") or shutil.which("espeak")
            arguments = ["--stdin"]

        if not program:
            QMessageBox.information(
                self,
                "Read aloud unavailable",
                "No supported system speech engine was found. On macOS, the built-in 'say' command is normally available.",
            )
            return

        process = QProcess(self)
        process.finished.connect(self._read_aloud_finished)
        process.start(program, arguments)
        if not process.waitForStarted(1200):
            self._speech_process = None
            self._set_read_aloud_button(False)
            QMessageBox.warning(self, "Read aloud", f"Could not start the speech engine: {process.errorString()}")
            process.deleteLater()
            return

        self._speech_process = process
        process.errorOccurred.connect(self._read_aloud_error)
        self._set_read_aloud_button(True)
        process.write(text.encode("utf-8"))
        process.closeWriteChannel()

    def _set_read_aloud_button(self, active: bool):
        button = getattr(self, "ai_read_aloud", None)
        if button is None:
            return
        button.set_glyph(_composer_stop_glyph if active else _composer_read_aloud_glyph)
        button.setAccessibleName("Stop read aloud" if active else "Read aloud")
        button.setToolTip(
            "Stop reading aloud" if active else
            "Read the Composer prompt, or selected/current note text when the prompt is empty"
        )

    def _read_aloud_finished(self, *_args):
        self._set_read_aloud_button(False)
        process = self._speech_process
        self._speech_process = None
        if process is not None:
            process.deleteLater()

    def _read_aloud_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            process = self._speech_process
            self._speech_process = None
            self._set_read_aloud_button(False)
            message = process.errorString() if process is not None else "Speech engine failed to start."
            QMessageBox.warning(self, "Read aloud", message)
            if process is not None:
                process.deleteLater()

    def stop_read_aloud(self):
        process = self._speech_process
        if process is not None and process.state() != QProcess.ProcessState.NotRunning:
            process.terminate()
            QTimer.singleShot(
                700,
                lambda p=process: p.kill()
                if self._speech_process is p and p.state() != QProcess.ProcessState.NotRunning
                else None,
            )
        self._set_read_aloud_button(False)

    def _composer_prompt_changed(self):
        """Keep send state and overlay geometry in sync with the growing prompt."""
        prompt = getattr(self, "ai_prompt", None)
        send = getattr(self, "ai_send", None)
        if prompt is not None and send is not None:
            send.setEnabled(bool(prompt.toPlainText().strip()))
        QTimer.singleShot(0, self._position_ai_composer)

    def set_ai_composer_enabled(self, enabled: bool):
        """Control composer visibility independently of AI service configuration."""
        self._ai_composer_enabled = bool(enabled)
        self.ai_composer.setVisible(self._ai_composer_enabled)
        self._position_editor_overlays()

    def _update_ai_composer_title(self, title: str = ""):
        title = (title or "").strip() or "Untitled conversation"
        self.ai_composer_title.setText(title.upper())

    def set_ai_composer_message(self, message: str = "", *, error: bool = False):
        self.ai_composer_message.setProperty("error", bool(error))
        self.ai_composer_message.setText(message)
        self.ai_composer_message.setVisible(bool(message))
        # Re-polish so the error/success palette updates immediately.
        self.ai_composer_message.style().unpolish(self.ai_composer_message)
        self.ai_composer_message.style().polish(self.ai_composer_message)
        self._position_ai_composer()

    def markdown_content(self) -> str:
        """Return the note as Markdown, regardless of the active editor mode."""
        if self._webview_preview:
            return self._webview_markdown
        if self._rich_mode:
            return self.editor.toMarkdown()
        return self.editor.toPlainText()

    def _load_editor_markdown(self, markdown: str):
        """Load Markdown and immediately restore presentation-only scroll room."""
        if self._rich_mode:
            self.editor.setMarkdown(markdown)
        else:
            self.editor.setPlainText(markdown)
        if self._webview_preview:
            self._webview_markdown = markdown
        self._queue_math_preview()

        # Reapply the presentation-only buffer after replacing the document.
        self._position_ai_composer()
        QTimer.singleShot(0, self._position_ai_composer)

    def set_rich_mode(self, enabled: bool):
        """Toggle editable formatted text while keeping Markdown as the source."""
        enabled = bool(enabled)

        if enabled == self._rich_mode:
            return

        markdown = self.markdown_content()
        cursor_position = self.editor.textCursor().position()
        self._loading = True
        try:
            self._rich_mode = enabled
            if enabled:
                self.editor.setMarkdown(markdown)
            else:
                self.editor.setPlainText(markdown)
            cursor = self.editor.textCursor()
            cursor.setPosition(min(cursor_position, max(0, self.editor.document().characterCount() - 1)))
            self.editor.setTextCursor(cursor)
            if enabled:
                self._queue_math_preview()

        finally:
            self._loading = False

        # Reapply the dynamic scroll buffer without marking the note as edited.
        self._position_ai_composer()
        QTimer.singleShot(0, self._position_ai_composer)
        self.editor.setFocus()

    def set_webview_preview(self, enabled: bool):
        """Swap the editor canvas for a read-only rendered Markdown/KaTeX view."""
        enabled = bool(enabled)
        if enabled == self._webview_preview:
            return

        if enabled:
            self._webview_markdown = self.markdown_content()
            self._webview_preview = True
            self.editor.setReadOnly(True)
            self.editor.hide()
            self.math_preview.show()
            self.editor_scroll_controls.hide()
            for action in self._editing_actions:
                action.setEnabled(False)
            self._queue_math_preview()
            return

        markdown = self._webview_markdown
        self._webview_preview = False
        self._loading = True
        try:
            if self._rich_mode:
                self.editor.setMarkdown(markdown)
            else:
                self.editor.setPlainText(markdown)
        finally:
            self._loading = False
        self._webview_markdown = ""
        self.math_preview.hide()
        self.editor.setReadOnly(False)
        self.editor.show()
        self.editor_scroll_controls.show()
        for action in self._editing_actions:
            action.setEnabled(True)
        self.editor.setFocus()
        self._position_editor_overlays()

    def _math_preview_loaded(self, success: bool):
        self._math_preview_ready = bool(success)
        if success:
            self._queue_math_preview()

    def _queue_math_preview(self, *_args):
        if not hasattr(self, "math_preview") or not self._webview_preview:
            return
        if not hasattr(self, "_math_preview_timer"):
            self._math_preview_timer = QTimer(self)
            self._math_preview_timer.setSingleShot(True)
            self._math_preview_timer.setInterval(180)
            self._math_preview_timer.timeout.connect(self._render_math_preview)
        self._math_preview_timer.start()

    def _render_math_preview(self):
        if not getattr(self, "_math_preview_ready", False):
            return
        import json
        markdown_html = render_markdown(self.markdown_content())
        script = "renderNote(" + json.dumps(markdown_html) + "," + json.dumps(
            "dark" if self._math_preview_dark else "light"
        ) + ")"
        self.math_preview.page().runJavaScript(script)

    def set_math_preview_dark(self, dark: bool):
        self._math_preview_dark = bool(dark)
        self._queue_math_preview()

    def insert_math(self):
        """Insert a Markdown math span/block at the current editor cursor."""
        if self._webview_preview:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Insert math")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("LaTeX formula"))
        formula = QPlainTextEdit(dialog)
        formula.setPlaceholderText(r"Example: \frac{-b \pm \sqrt{b^2-4ac}}{2a}")
        formula.setMinimumSize(460, 140)
        layout.addWidget(formula)
        display = QCheckBox("Display equation on its own line", dialog)
        display.setChecked(True)
        layout.addWidget(display)
        buttons = QHBoxLayout(); buttons.addStretch(1)
        cancel = SquircleButton("Cancel", theme=self._button_theme, parent=dialog)
        insert = SquircleButton("Insert", theme=self._button_theme, parent=dialog)
        cancel.clicked.connect(dialog.reject); insert.clicked.connect(dialog.accept)
        buttons.addWidget(cancel); buttons.addWidget(insert)
        layout.addLayout(buttons)
        self._install_dialog_scrollbars(dialog)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        value = formula.toPlainText().strip()
        if not value:
            return
        source = f"$$\n{value}\n$$" if display.isChecked() else f"${value}$"
        cursor = self.editor.textCursor()
        if display.isChecked():
            before = "" if cursor.atBlockStart() else "\n"
            after = "\n" if cursor.atBlockEnd() else "\n"
            source = before + source + after
        cursor.insertText(source)
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()

        # A presentation change is not a content edit.
        self._update_status()

    def _append_markdown(self, markdown: str):
        """Append source Markdown without interpreting or rewriting it."""
        if self._webview_preview:
            self._webview_markdown += markdown
            self._queue_math_preview()
            self._changed()
            self._schedule_scroll_to_visual_bottom()
            return
        cursor = self.editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if self._rich_mode:
            cursor.insertMarkdown(markdown)
        else:
            cursor.insertText(markdown)
        self.editor.setTextCursor(cursor)

        # Prompt/response insertion should follow the newly expanded document,
        # including the Composer-sized trailing scroll buffer.
        self._schedule_scroll_to_visual_bottom()

    def append_ai_turn(self, prompt: str, response: str | None = None):
        """Append a separated AI turn to the Markdown source editor."""
        if not self.current:
            return

        existing = self.markdown_content().strip()
        prefix = "\n\n" if existing else ""

        markdown = (
            prefix
            + "---\n\n"
            + "**You**\n\n"
            + prompt.strip()
            + "\n\n"
            + "**AI**\n\n"
        )

        if response is not None:
            markdown += response.strip() + "\n\n---\n"

        self._append_markdown(markdown)
        self._changed()

    def finish_ai_turn(self, response: str):
        """Finish an AI turn in either editor mode."""
        if not self.current:
            return

        self._append_markdown(
            response.strip() + "\n\n---\n"
        )
        self._changed()

    def clean_all_prompts(self):
        """Remove only prompt text in Manas AI-turn blocks; retain answers and prose.

        AI turns are written as `---`, `**You**`, prompt, `**AI**`, answer,
        `---`. Only the explicitly labelled You section is removed. Text outside
        these structured blocks is left untouched.
        """
        if not self.current:
            QMessageBox.information(self, "Clean All Prompts", "Open a note first.")
            return
        if not self.save_current():
            return

        markdown = self.markdown_content()
        pattern = re.compile(
            r"(?ms)(^---[ \t]*\n+)[ \t]*\*\*You\*\*[ \t]*\n+.*?"
            r"\n+[ \t]*\*\*AI\*\*[ \t]*\n+"
        )
        cleaned, count = pattern.subn(r"\1**AI**\n\n", markdown)
        if count == 0:
            QMessageBox.information(
                self, "Clean All Prompts",
                "No saved AI prompt blocks were found. Your note was not changed."
            )
            return

        answer = QMessageBox.question(
            self,
            "Clean All Prompts",
            f"Remove {count} prompt block(s) while keeping AI answers and all other note text?\n\n"
            "A version-history snapshot will be created first.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        # save_current() below creates the pre-change history snapshot before persisting.
        self._loading = True
        try:
            self._load_editor_markdown(cleaned)
        finally:
            self._loading = False
        self._dirty = True
        if self.save_current():
            QMessageBox.information(
                self, "Clean All Prompts",
                f"Removed {count} prompt block(s). AI answers and other note text were preserved."
            )

    def _install_shortcuts(self):
        for key, slot in [("Ctrl+N", self.new_note), ("Ctrl+S", self.save_current), ("Ctrl+K", self.search.setFocus), ("Ctrl+Backspace", self.trash_current), ("Ctrl+Shift+E", self.export_current), ("Ctrl+F", self.find_in_note)]:
            a = QAction(self); a.setShortcut(QKeySequence(key)); a.triggered.connect(slot); self.addAction(a)

    def reload(self, select_id: str | None = None):
        self.notes = self.store.list_notes()
        self.refresh_list(select_id)

    def refresh_list(self, select_id: str | None = None):
        if isinstance(select_id, bool): select_id = None
        selected = select_id or (self.current.id if self.current else None)
        self.note_panel.reload()
        if selected:
            self.note_panel.select(selected, scroll=False)
        elif not self.note_panel.visible_ids():
            self._show_empty()

    def _show_note_context_menu(self, position):
        """Show note-specific actions for the item under the pointer."""
        item = self.list.itemAt(position)
        if item is None:
            return
        note_id = item.data(Qt.ItemDataRole.UserRole)
        try:
            note = self.store.get(note_id)
        except StoreError as exc:
            QMessageBox.warning(self, "Could not open note", str(exc))
            return

        menu = SquircleMenu(self.list)
        open_action = menu.addAction("Open")
        rename_action = menu.addAction("Rename…")
        duplicate_action = menu.addAction("Duplicate")
        menu.addSeparator()
        pin_action = menu.addAction("Unpin" if note.pinned else "Pin / Favorite")
        archive_action = menu.addAction("Unarchive" if note.archived else "Archive")
        export_action = menu.addAction("Export…")
        menu.addSeparator()
        delete_action = menu.addAction("Move to Trash…")

        chosen = menu.exec(self.list.viewport().mapToGlobal(position))
        if chosen is open_action:
            self._open_note_by_id(note_id)
        elif chosen is rename_action:
            self._rename_note_by_id(note_id)
        elif chosen is duplicate_action:
            self._duplicate_note_by_id(note_id)
        elif chosen is pin_action:
            self._toggle_note_pin_by_id(note_id)
        elif chosen is archive_action:
            self._toggle_note_archive_by_id(note_id)
        elif chosen is export_action:
            self._export_note_by_id(note_id)
        elif chosen is delete_action:
            self._trash_note_by_id(note_id)

    def _open_context_note(self, item):
        if item is not None:
            self._open_note_by_id(item.data(Qt.ItemDataRole.UserRole))

    def _open_note_by_id(self, note_id):
        if self.note_panel.proxy.index_for_id(note_id).isValid():
            self.note_panel.select(note_id)
        elif any(note.id == note_id for note in self.store.list_notes(include_trashed=True)):
            self.note_panel.set_scope(Scope.all())
            self.note_panel.select(note_id)

    def _rename_note_by_id(self, note_id):
        if not self.save_current():
            return
        try:
            note = self.store.get(note_id)
        except StoreError as exc:
            QMessageBox.warning(self, "Rename note", str(exc))
            return
        title, ok = QInputDialog.getText(self, "Rename note", "Note title:", text=note.title)
        title = title.strip()
        if not ok or not title or title == note.title:
            return
        note.title = title
        try:
            self.store.save(note)
        except StoreError as exc:
            QMessageBox.critical(self, "Rename failed", str(exc))
            return
        if self.current and self.current.id == note_id:
            self._loading = True
            self.title_edit.setText(title)
            self._loading = False
            self.current = note
        self.reload(self.current.id if self.current else None)

    def _duplicate_note_by_id(self, note_id):
        if not self.save_current():
            return
        try:
            note = self.store.get(note_id)
            duplicate = self.store.create(note.title + " (copy)", note.content)
            duplicate.tags = list(note.tags)
            self.store.save(duplicate)
        except StoreError as exc:
            QMessageBox.critical(self, "Duplicate failed", str(exc))
            return
        self.reload(self.current.id if self.current else None)

    def _toggle_note_pin_by_id(self, note_id):
        if not self.save_current():
            return
        try:
            note = self.store.get(note_id)
            note.pinned = not note.pinned
            self.store.save(note)
        except StoreError as exc:
            QMessageBox.critical(self, "Pin update failed", str(exc))
            return
        self.reload(self.current.id if self.current else None)

    def _toggle_note_archive_by_id(self, note_id):
        if not self.save_current():
            return
        try:
            note = self.store.get(note_id)
            note.archived = not note.archived
            self.store.save(note)
        except StoreError as exc:
            QMessageBox.critical(self, "Archive update failed", str(exc))
            return
        self.reload(self.current.id if self.current else None)

    def _export_note_by_id(self, note_id):
        if not self.save_current():
            return
        try:
            note = self.store.get(note_id)
        except StoreError as exc:
            QMessageBox.warning(self, "Export note", str(exc))
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export note", note.title,
            "Markdown (*.md);;HTML (*.html);;JSON (*.json);;ZIP bundle (*.zip)"
        )
        if not path:
            return
        if not Path(path).suffix:
            path += ".md"
        try:
            export_note(note, path)
            QMessageBox.information(self, "Export", f"Exported to {path}")
        except Exception as exc:
            QMessageBox.critical(self, "Export failed", str(exc))

    def _trash_note_by_id(self, note_id):
        if not self.save_current():
            return
        try:
            note = self.store.get(note_id)
        except StoreError as exc:
            QMessageBox.warning(self, "Move to trash", str(exc))
            return
        if QMessageBox.question(
            self, "Move to trash", f"Move ‘{note.title}’ to trash?"
        ) != QMessageBox.StandardButton.Yes:
            return
        note.trashed = True
        try:
            self.store.save(note)
        except StoreError as exc:
            QMessageBox.critical(self, "Move to trash failed", str(exc))
            return
        was_current = bool(self.current and self.current.id == note_id)
        if was_current:
            self.current = None
        self.reload(self.current.id if self.current else None)
        if was_current:
            selected = self.note_panel.current_id()
            if selected:
                self._select_panel_note(selected)
            else:
                self._show_empty()

    def _select_panel_note(self, nid):
        if not nid:
            return
        if self.current and self.current.id == nid: return
        if not self.save_current(): return
        try: note = self.store.get(nid)
        except StoreError as exc: QMessageBox.warning(self, "Could not open note", str(exc)); return
        self.current = note; self._loading = True
        self.title_edit.setText(note.title); self._load_editor_markdown(note.content)
        self._loading = False; self._dirty = False; self._update_status()

    def _panel_note_created(self, note_id):
        self.notes = self.store.list_notes()
        self._open_note_by_id(note_id)

    def _panel_notes_changed(self):
        self.notes = self.store.list_notes()
        self.note_panel.reload()

    def _panel_note_renamed(self, note_id, title):
        self.notes = self.store.list_notes()
        if self.current and self.current.id == note_id:
            self._loading = True
            self.title_edit.setText(title)
            self._loading = False
            try:
                self.current = self.store.get(note_id)
            except StoreError:
                pass

    def _panel_action_requested(self, action, note_ids):
        if action is ActionId.TAG:
            tag, ok = QInputDialog.getText(self, "Add Tags", "Tags (comma-separated):")
            if not ok:
                return
            for note_id in note_ids:
                try:
                    note = self.store.get(note_id)
                    note.tags = sorted(set(note.tags) | {part.strip().lstrip("#") for part in tag.split(",") if part.strip()})
                    self.store.save(note)
                except StoreError as exc:
                    QMessageBox.warning(self, "Tag notes", str(exc))
            self._panel_notes_changed()

    def _toggle_trash_scope(self):
        if self.note_panel.scope.kind is ScopeKind.TRASH:
            self.note_panel.set_scope(Scope.all())
            self.trash_btn.setText("Trash")
        else:
            self.note_panel.set_scope(Scope.trash())
            self.trash_btn.setText("Notes")

    def _show_empty(self):
        self.current = None; self._loading = True
        self.title_edit.clear(); self.editor.clear(); self._loading = False
        if self._webview_preview:
            self._webview_markdown = ""
            self._queue_math_preview()
    def _changed(self, *_):
        if self._loading or not self.current: return
        self._dirty = True; self._timer.start()

    def save_current(self) -> bool:
        self._timer.stop()
        if not self.current or not self._dirty: return True
        self.store.snapshot(self.current)
        self.current.title = self.title_edit.text().strip() or "Untitled"
        self.current.content = self.markdown_content()
        try: self.store.save(self.current)
        except ConflictError as exc:
            answer = QMessageBox.question(self, "Note changed elsewhere", f"{exc}\n\nReload the disk version? Choose No to keep editing without overwriting.")
            if answer == QMessageBox.StandardButton.Yes:
                self.current = self.store.get(self.current.id); self._loading = True; self.title_edit.setText(self.current.title); self._load_editor_markdown(self.current.content); self._loading = False; self._dirty = False
            return False
        except StoreError as exc: QMessageBox.critical(self, "Save failed", str(exc)); return False
        self._dirty = False; self.notes = self.store.list_notes()
        self.note_panel.reload()
        self._update_status(); self.noteChanged.emit(self.current.id); return True

    def _update_status(self):
        """Stats are intentionally not rendered persistently in the editor."""
        return

    def show_stats(self):
        """Show note statistics in a compact popup, on demand."""
        if not self.current:
            QMessageBox.information(self, "Note statistics", "Select a note to view its statistics.")
            return
        if not self.save_current():
            return
        note = self.current
        content = self.markdown_content()
        outgoing_count = len(outgoing(note, self.notes))
        backlink_count = len(backlinks(note, self.notes))

        dialog = QDialog(self)
        dialog.setWindowTitle("Note Statistics")
        dialog.setMinimumWidth(340)
        layout = QVBoxLayout(dialog)
        title = QLabel(note.title or "Untitled")
        title.setStyleSheet("font-size: 17px; font-weight: 600; padding-bottom: 6px;")
        layout.addWidget(title)
        values = [
            ("Words", f"{word_count(content):,}"),
            ("Estimated reading time", f"{reading_minutes(content)} min"),
            ("Revision", str(note.revision)),
            ("Outgoing links", str(outgoing_count)),
            ("Backlinks", str(backlink_count)),
        ]
        for label, value in values:
            row = QHBoxLayout()
            name = QLabel(label)
            result = QLabel(value)
            result.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            result.setStyleSheet("font-weight: 600;")
            row.addWidget(name, 1)
            row.addWidget(result)
            layout.addLayout(row)
        buttons = QHBoxLayout(); buttons.addStretch(1)
        close_button = SquircleButton("Close", theme=self._button_theme, parent=dialog)
        close_button.clicked.connect(dialog.accept)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)
        self._install_dialog_scrollbars(dialog)
        dialog.exec()

    def new_note(self, template: str | None = None):
        if not self.save_current(): return
        if not template:
            from PySide6.QtWidgets import QInputDialog
            template, ok = QInputDialog.getItem(self, "New note", "Template", list(TEMPLATES), 0, False)
            if not ok: return
        note = self.store.create(template if template != "Blank" else "Untitled", TEMPLATES.get(template, ""))
        self.notes.append(note); self.reload(note.id)

    def duplicate_current(self):
        if not self.current: return
        self.save_current(); n = self.store.create(self.current.title + " (copy)", self.current.content); n.tags = list(self.current.tags); self.store.save(n); self.reload(n.id)

    def toggle_pin(self):
        if not self.current or not self.save_current(): return
        self.current.pinned = not self.current.pinned; self._dirty = True; self.save_current()

    def archive_current(self):
        if not self.current or not self.save_current(): return
        self.current.archived = not self.current.archived; self._dirty = True; self.save_current(); self.reload()

    def trash_current(self):
        if not self.current or not self.save_current(): return
        if QMessageBox.question(self, "Move to trash", f"Move ‘{self.current.title}’ to trash?") != QMessageBox.StandardButton.Yes: return
        self.current.trashed = True; self._dirty = True; nid = self.current.id
        if self.save_current(): self.current = None; self.reload()

    def show_trash(self):
        trashed = [n for n in self.store.list_notes() if n.trashed]
        if not trashed: QMessageBox.information(self, "Trash", "Trash is empty."); return
        labels = [n.title for n in trashed]; choice, ok = QInputDialog.getItem(self, "Trash", "Choose a note to restore or delete", labels, 0, False)
        if not ok: return
        n = trashed[labels.index(choice)]
        action, ok = QInputDialog.getItem(self, "Trash action", "Action", ["Restore", "Delete permanently"], 0, False)
        if not ok: return
        if action == "Restore": n.trashed = False; self.store.save(n)
        elif QMessageBox.question(self, "Delete permanently", f"Permanently delete ‘{n.title}’? This cannot be undone.") == QMessageBox.StandardButton.Yes: self.store.delete(n.id)
        self.reload()

    def import_notes(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Import notes", "", "Notes (*.md *.markdown *.txt *.json *.zip)")
        if not paths: return
        try:
            imported = import_files(paths)
            for n in imported: n.id = new_id(); n.revision = 0; self.store.save(n, expected_revision=-1)
            self.reload(imported[0].id if imported else None)
        except Exception as exc: QMessageBox.critical(self, "Import failed", str(exc))

    def export_current(self):
        if not self.current or not self.save_current(): return
        path, _ = QFileDialog.getSaveFileName(self, "Export note", self.current.title, "Markdown (*.md);;HTML (*.html);;JSON (*.json);;ZIP bundle (*.zip)")
        if path:
            if not Path(path).suffix: path += ".md"
            try: export_note(self.current, path); QMessageBox.information(self, "Export", f"Exported to {path}")
            except Exception as exc: QMessageBox.critical(self, "Export failed", str(exc))

    def _wrap(self, before: str, after: str | None = None):
        """Apply formatting to the selection or future typing, preserving the cursor."""
        cursor = self.editor.textCursor()
        fmt = QTextCharFormat()
        if before == "**":
            fmt.setFontWeight(QFont.Weight.Bold)
        elif before == "*":
            fmt.setFontItalic(True)
        elif before == "`":
            fmt.setFontFamilies(["monospace"])
            fmt.setBackground(QColor("#eeeeee"))
        elif before == "[":
            fmt.setAnchor(True)
            fmt.setAnchorHref("url")
            fmt.setForeground(QColor("#3978c6"))
            fmt.setFontUnderline(True)
        if cursor.hasSelection():
            cursor.mergeCharFormat(fmt)
        else:
            self.editor.mergeCurrentCharFormat(fmt)
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()

    def _prefix(self, prefix: str):
        """Apply heading or list formatting to the current paragraph."""
        cursor = self.editor.textCursor()
        block = cursor.blockFormat()
        if prefix.startswith("#"):
            block.setHeadingLevel(2)
            cursor.setBlockFormat(block)
            fmt = QTextCharFormat()
            fmt.setFontWeight(QFont.Weight.Bold)
            fmt.setFontPointSize(18)
            cursor.mergeCharFormat(fmt)
        elif prefix.startswith("-"):
            list_format = QTextListFormat()
            list_format.setStyle(QTextListFormat.Style.ListDisc)
            cursor.createList(list_format)
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()

    def _block_style(self, style: str):
        """Apply editable blockquote or code-block styling."""
        cursor = self.editor.textCursor()
        block = cursor.blockFormat()
        char = QTextCharFormat()
        if style == "quote":
            block.setLeftMargin(24)
            block.setRightMargin(12)
            block.setBackground(QColor("#eeeeee"))
            cursor.setBlockFormat(block)
            char.setFontItalic(True)
            char.setForeground(QColor("#666666"))
        elif style == "code":
            block.setLeftMargin(12)
            block.setRightMargin(12)
            block.setTopMargin(5)
            block.setBottomMargin(5)
            block.setBackground(QColor("#eeeeee"))
            cursor.setBlockFormat(block)
            char.setFontFamilies(["monospace"])
            char.setFontPointSize(10)
        if cursor.hasSelection():
            cursor.mergeCharFormat(char)
        else:
            self.editor.mergeCurrentCharFormat(char)
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()

    def find_in_note(self):
        if not self.current: return
        term, ok = QInputDialog.getText(self, "Find in note", "Find text:")
        if not ok or not term: return
        cursor = self.editor.textCursor()
        found = self.editor.find(term)
        if not found:
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            self.editor.setTextCursor(cursor)
            if not self.editor.find(term): QMessageBox.information(self, "Find", f"‘{term}’ was not found.")

    def show_history(self):
        if not self.current: return
        self.save_current()
        snapshots = list(reversed(self.current.snapshots))
        if not snapshots:
            QMessageBox.information(self, "Version history", "No earlier snapshots yet. Snapshots are created when you save changes.")
            return
        labels = [f"{s.created_at} — {s.title}" for s in snapshots]
        choice, ok = QInputDialog.getItem(self, "Version history", "Choose a snapshot to restore", labels, 0, False)
        if not ok: return
        snap = snapshots[labels.index(choice)]
        if QMessageBox.question(self, "Restore snapshot", "Replace the current title and content with this snapshot? A new snapshot will be created first.") != QMessageBox.StandardButton.Yes: return
        self.store.snapshot(self.current)
        self.current.title, self.current.content = snap.title, snap.content
        self._loading = True; self.title_edit.setText(snap.title); self._load_editor_markdown(snap.content); self._loading = False
        self._dirty = True; self.save_current()

    def add_comment(self):
        if not self.current: return
        text, ok = QInputDialog.getMultiLineText(self, "Comment", "Comment on this note:")
        if not ok or not text.strip(): return
        from .models import Comment, new_id, now_iso
        self.current.comments.append(Comment(new_id("comment"), "", text.strip()[:4000], now_iso()))
        self._dirty = True
        if self.save_current(): QMessageBox.information(self, "Comment saved", "Your comment was saved with this note.")

    def show_comments(self):
        if not self.current: return
        comments = self.current.comments
        if not comments:
            QMessageBox.information(self, "Comments", "This note has no comments yet.")
            return
        lines = [f"{c.created_at}  {'[resolved]' if c.resolved else '[open]'}\n{c.text}" for c in comments]
        QMessageBox.information(self, "Comments", "\n\n────────────────────\n\n".join(lines))

    def show_outline(self):
        if not self.current: return
        items = headings(self.markdown_content())
        if not items:
            QMessageBox.information(self, "Outline", "No Markdown headings in this note.")
            return
        labels = [f"{'  ' * (level - 1)}H{level}  {title}" for level, title in items]
        choice, ok = QInputDialog.getItem(self, "Outline", "Jump to heading", labels, 0, False)
        if ok:
            title = items[labels.index(choice)][1]
            cursor = self.editor.textCursor(); cursor.movePosition(QTextCursor.MoveOperation.Start)
            while not cursor.isNull():
                cursor = self.editor.document().find(title, cursor)
                if cursor.isNull(): break
                if cursor.block().text().lstrip().startswith("#"):
                    self.editor.setTextCursor(cursor); self.editor.setFocus(); break
                cursor.movePosition(QTextCursor.MoveOperation.NextCharacter)

    def closeEvent(self, event):
        self.stop_read_aloud()
        if not self.save_current(): event.ignore(); return
        super().closeEvent(event)
