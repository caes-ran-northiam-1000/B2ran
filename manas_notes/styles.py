"""Application palettes and stylesheet."""
LIGHT = {"bg":"#f7f7f5", "panel":"#ffffff", "text":"#242424", "muted":"#737373", "border":"#deded9", "accent":"#526c9d", "selection":"#dce5f5"}
DARK = {"bg":"#202124", "panel":"#292b2f", "text":"#e7e7e7", "muted":"#a5a5a5", "border":"#414348", "accent":"#9bb8f0", "selection":"#3b4c68"}


def _rgba(hex_color: str, alpha: int) -> str:
    """Convert a #RRGGBB palette colour to a Qt stylesheet rgba() value."""
    value = hex_color.lstrip("#")
    if len(value) != 6:
        raise ValueError(f"Expected #RRGGBB colour, got {hex_color!r}")
    red, green, blue = (int(value[index:index + 2], 16) for index in (0, 2, 4))
    return f"rgba({red}, {green}, {blue}, {max(0, min(255, int(alpha)))})"


def stylesheet(dark: bool = False) -> str:
    p = DARK if dark else LIGHT
    composer_outer = _rgba(p["bg"], 218)   # approximately 85% opaque
    composer_card = _rgba(p["panel"], 230)  # approximately 90% opaque
    composer_border = _rgba(p["border"], 205)
    return f"""
    QWidget {{ background: {p['bg']}; color: {p['text']}; font-size: 13px; }}
    QLineEdit, QPlainTextEdit, QTextEdit, QListWidget, QComboBox {{ background: {p['panel']}; border: 1px solid {p['border']}; border-radius: 6px; padding: 7px; selection-background-color: {p['selection']}; }}
    QPushButton {{ background: {p['panel']}; border: 1px solid {p['border']}; border-radius: 6px; padding: 7px 11px; }}
    QPushButton:hover {{ border-color: {p['accent']}; }}
    QListWidget::item {{ padding: 8px; border-radius: 5px; }}
    QListWidget::item:selected {{ background: {p['selection']}; color: {p['text']}; }}
    QToolBar {{ border: 0; spacing: 5px; }}
    QStatusBar {{ color: {p['muted']}; }}
    /* The editor stage and non-interactive overlay host must never paint a footer. */
    QWidget#noteEditorContainer {{ background: transparent; border: none; }}
    QWidget#editorOverlayLayer {{ background: transparent; border: none; }}
    QSplitter::handle {{ background: {p['border']}; width: 1px; }}
    QFrame#aiComposerFrame {{
        background: transparent;
        border: 0;
    }}
    QFrame#aiComposerOuter {{
        /* A translucent shell with gently softened corners. */
        background: {composer_outer};
        border: 1px solid {composer_border};
        border-radius: 26px;
    }}
    QFrame#aiComposerCard {{
        /* Keep the prompt readable while retaining a slight glass-like transparency. */
        background: {composer_card};
        border: 1px solid {composer_border};
        border-radius: 18px;
    }}
    QLabel#aiComposerTitle {{
        background: transparent;
        border: 0;
        color: {p['muted']};
        font-size: 12px;
        font-weight: 700;
        letter-spacing: 1px;
        padding: 0px 3px 1px 3px;
    }}
    QPlainTextEdit#aiComposerPrompt {{
        background: transparent;
        border: 0;
        border-radius: 8px;
        color: {p['text']};
        padding: 0px 2px;
        font-size: 16px;
        selection-background-color: {p['selection']};
    }}
    QToolButton#aiComposerMic,
    QToolButton#aiComposerReadAloud,
    QToolButton#aiComposerSend {{
        background: transparent;
        border: 0;
        padding: 0;
    }}
    QLabel#aiComposerMessage {{
        background: transparent;
        border: 0;
        color: {p['muted']};
        padding: 2px 4px;
    }}
    QLabel#aiComposerMessage[error="true"] {{
        color: #c04444;
    }}

    /* Global pill scrollbars */

    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 8px 3px;
        border: none;
    }}

    QScrollBar::handle:vertical {{
        background: {_rgba(p['muted'], 105)};
        min-height: 40px;
        border: none;
        border-radius: 5px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: {_rgba(p['muted'], 175)};
    }}

    QScrollBar::handle:vertical:pressed {{
        background: {_rgba(p['accent'], 205)};
    }}

    QScrollBar::add-line:vertical,
    QScrollBar::sub-line:vertical {{
        height: 0px;
        border: none;
        background: transparent;
    }}

    QScrollBar::add-page:vertical,
    QScrollBar::sub-page:vertical {{
        background: transparent;
        border: none;
    }}

    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 3px 8px;
        border: none;
    }}

    QScrollBar::handle:horizontal {{
        background: {_rgba(p['muted'], 105)};
        min-width: 40px;
        border: none;
        border-radius: 5px;
    }}

    QScrollBar::handle:horizontal:hover {{
        background: {_rgba(p['muted'], 175)};
    }}

    QScrollBar::handle:horizontal:pressed {{
        background: {_rgba(p['accent'], 205)};
    }}

    QScrollBar::add-line:horizontal,
    QScrollBar::sub-line:horizontal {{
        width: 0px;
        border: none;
        background: transparent;
    }}

    QScrollBar::add-page:horizontal,
    QScrollBar::sub-page:horizontal {{
        background: transparent;
        border: none;
    }}

    /* Rounded, theme-aware native menus */

    QMenu {{
        background: {p['panel']};
        color: {p['text']};
        border: 1px solid {p['border']};
        border-radius: 14px;
        padding: 6px;
        outline: none;
    }}

    QMenu::item {{
        background: transparent;
        color: {p['text']};
        padding: 8px 30px 8px 12px;
        margin: 2px 1px;
        border: none;
        border-radius: 8px;
        min-height: 18px;
    }}

    QMenu::item:selected {{
        background: {_rgba(p['accent'], 38)};
        color: {p['text']};
    }}

    QMenu::item:pressed {{
        background: {_rgba(p['accent'], 65)};
    }}

    QMenu::item:disabled {{
        color: {p['muted']};
    }}

    QMenu::item:checked {{
        background: {_rgba(p['selection'], 150)};
    }}

    QMenu::separator {{
        height: 1px;
        background: {p['border']};
        margin: 5px 8px;
    }}

    QMenu::right-arrow {{
        width: 8px;
        height: 8px;
    }}

    /* Combo-box popup surface */

    QComboBox QAbstractItemView {{
        background: {p['panel']};
        color: {p['text']};
        border: 1px solid {p['border']};
        selection-background-color: {p['selection']};
        outline: none;
        padding: 4px;
    }}

    QComboBox QAbstractItemView::item {{
        min-height: 26px;
        padding: 5px 8px;
        border-radius: 6px;
    }}

    QComboBox QAbstractItemView::item:hover {{
        background: {_rgba(p['accent'], 38)};
    }}

    QWidget#squirclePopupCanvas {{
        background: transparent;
        border: none;
    }}

    """
