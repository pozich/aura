from __future__ import annotations

THEMES: dict[str, dict] = {
    "amoled": {
        "bg": "#000000",
        "bg2": "#111111",
        "accent": "#e5e5e5",
        "accent_hover": "#ffffff",
        "light": False,
    },
    "cream": {"bg": "#efe3cc", "bg2": "#e4d4b4", "accent": "#8a6d3f", "accent_hover": "#a9875a", "light": True},
    "hunter": {
        "bg": "#16241c",
        "bg2": "#1d2f24",
        "accent": "#b89b5e",
        "accent_hover": "#cdb377",
        "light": False,
    },
    "bordeaux": {
        "bg": "#2a1414",
        "bg2": "#341a1a",
        "accent": "#a97468",
        "accent_hover": "#c08e81",
        "light": False,
    },
    "navy": {"bg": "#0f172a", "bg2": "#1e293b", "accent": "#2563eb", "accent_hover": "#3b82f6", "light": False},
    "tobacco": {
        "bg": "#241a10",
        "bg2": "#2e2216",
        "accent": "#b8905f",
        "accent_hover": "#cca677",
        "light": False,
    },
    "graphite": {
        "bg": "#1c1c1c",
        "bg2": "#262626",
        "accent": "#9a9a9a",
        "accent_hover": "#b5b5b5",
        "light": False,
    },
    "olive": {
        "bg": "#1f2416",
        "bg2": "#2a3120",
        "accent": "#a8a063",
        "accent_hover": "#bdb57c",
        "light": False,
    },
}

THEME_LABELS: dict[str, str] = {
    "amoled": "AMOLED",
    "cream": "Крем",
    "hunter": "Хантер",
    "bordeaux": "Бордо",
    "navy": "Нэви",
    "tobacco": "Табак",
    "graphite": "Графит",
    "olive": "Олива",
}
THEME_ORDER = ["navy", "hunter", "bordeaux", "tobacco", "graphite", "olive", "cream", "amoled"]

DEFAULT_THEME = "navy"
ACCENT_LIGHT = "#60a5fa"

BOOK_HUES = [
    "#4c1d95",
    "#9f1239",
    "#155e75",
    "#854d0e",
    "#166534",
    "#6b21a8",
    "#9a3412",
    "#1e3a8a",
]


def hue_for(book_id: int) -> str:
    return BOOK_HUES[book_id % len(BOOK_HUES)]


def _mix_channel(c: int, target: int, amount: float) -> int:
    return round(c + (target - c) * amount)


def _lighten(hex_color: str, amount: float = 0.35) -> str:
    hex_color = hex_color.lstrip("#")
    r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    return f"#{_mix_channel(r, 255, amount):02x}{_mix_channel(g, 255, amount):02x}{_mix_channel(b, 255, amount):02x}"


def _darken(hex_color: str, amount: float = 0.35) -> str:
    hex_color = hex_color.lstrip("#")
    r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    return f"#{_mix_channel(r, 0, amount):02x}{_mix_channel(g, 0, amount):02x}{_mix_channel(b, 0, amount):02x}"


def _relative_luminance(hex_color: str) -> float:
    hex_color = hex_color.lstrip("#")
    r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    return 0.299 * r + 0.587 * g + 0.114 * b


def theme_colors(theme_id: str) -> dict:
    palette = dict(THEMES.get(theme_id, THEMES[DEFAULT_THEME]))
    palette["accent_light"] = (
        _darken(palette["accent"], 0.3) if palette["light"] else _lighten(palette["accent"])
    )
    palette["on_accent"] = "#141414" if _relative_luminance(palette["accent"]) > 150 else "#ffffff"
    return palette


def text_primary_for(theme_id: str) -> str:
    return "#241f16" if theme_colors(theme_id)["light"] else "#f1f5f9"


def text_secondary_for(theme_id: str) -> str:
    return "#6b5d4f" if theme_colors(theme_id)["light"] else "#94a3b8"


def overlay_tint(theme_id: str, opacity: float) -> str:
    base = "0, 0, 0" if theme_colors(theme_id)["light"] else "255, 255, 255"
    return f"rgba({base}, {opacity})"


def resolve_font_family(font_family: str | None) -> str:
    if not font_family or font_family == "system":
        from PySide6.QtGui import QFontDatabase

        return QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family()
    return font_family


def build_stylesheet(theme_id: str = DEFAULT_THEME, font_size: int = 14, font_family: str | None = None) -> str:
    palette = theme_colors(theme_id)
    bg, bg2, accent, accent_hover = palette["bg"], palette["bg2"], palette["accent"], palette["accent_hover"]
    accent_light = palette["accent_light"]
    on_accent = palette["on_accent"]

    if palette["light"]:
        text_primary, text_secondary, text_dim = "#241f16", "#6b5d4f", "#8a7a68"
        border = "rgba(0, 0, 0, 0.12)"
        card_bg, card_bg_hover = "rgba(0, 0, 0, 0.05)", "rgba(0, 0, 0, 0.10)"
        header_bg = "rgba(0, 0, 0, 0.05)"
    else:
        text_primary, text_secondary, text_dim = "#f1f5f9", "#94a3b8", "#64748b"
        border = "rgba(255, 255, 255, 0.10)"
        card_bg, card_bg_hover = "rgba(255, 255, 255, 0.05)", "rgba(255, 255, 255, 0.10)"
        header_bg = "rgba(255, 255, 255, 0.06)"

    font_rule = f'font-family: "{font_family}";' if font_family and font_family != "system" else ""

    return f"""
QWidget {{
    background-color: {bg};
    color: {text_primary};
    font-size: {font_size}px;
    selection-background-color: {accent};
    selection-color: {on_accent};
    {font_rule}
}}

QFrame#rule {{border:none;background:{border};max-height:1px;min-height:1px;}}
QLabel {{
    background: transparent;
}}

QLabel[role="title"] {{
    font-size: {font_size + 6}px;
    font-weight: 600;
}}

QLabel[role="muted"] {{
    color: {text_secondary};
}}

QPushButton {{
    background-color: {card_bg};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 6px 14px;
    color: {text_primary};
}}

QPushButton:hover {{
    background-color: {card_bg_hover};
}}

QPushButton:disabled {{
    color: {text_dim};
}}

QPushButton[role="accent"] {{
    background-color: {accent};
    color: {on_accent};
    border: none;
}}

QPushButton[role="accent"]:hover {{
    background-color: {accent_hover};
    color: {on_accent};
}}

QPushButton[role="accent"]:disabled {{
    background-color: {border};
    color: {text_dim};
}}

QPushButton[role="category"] {{
    padding: 7px 16px;
    border-radius: 12px;
    color: {text_secondary};
    font-weight: 500;
}}
QPushButton[role="category"]:hover {{color:{text_primary};background:{card_bg_hover};}}
QPushButton[role="category"]:checked, QPushButton[role="category"]:pressed {{
    background:{accent};
    color:{on_accent};
    border:1px solid {accent};
}}
QPushButton[role="addBook"] {{
    border:2px dashed {border};
    border-radius:12px;
    color:{text_secondary};
}}
QPushButton[role="addBook"]:hover {{border-color:{accent_hover};color:{text_primary};}}
QFrame#shade {{background:rgba(0,0,0,155);}}
QFrame#bookForm {{background:{bg};border:1px solid {border};border-radius:20px;}}
QFrame#bookForm QLineEdit, QFrame#bookForm QComboBox {{background:{bg2};padding:0 12px;}}
QFrame#bookForm QComboBox QLineEdit {{border:0;padding:0;}}
QFrame#bookForm QPushButton#create {{background:{accent};color:{on_accent};border:none;}}
QFrame#bookForm QPushButton#create:hover {{background:{accent_hover};}}
QFrame#bookForm QPushButton#create:disabled {{background:{card_bg_hover};color:{text_dim};}}
QFrame#bookForm QPushButton#close {{font-size:26px;padding:0;border:none;background:transparent;}}
QFrame#bookForm QPushButton#close:hover {{background:{card_bg_hover};}}
QPushButton[role="chip_add"] {{
    border-style: dashed;
    border-width: 1px;
    border-color: {border};
    border-radius: 14px;
    padding: 4px 14px;
    background-color: transparent;
    color: {text_dim};
}}

QPushButton[role="chip_add"]:hover {{
    background-color: transparent;
    border-color: {accent_light};
    color: {accent_light};
}}

QPushButton[role="table_cell"] {{
    border-radius: 0px;
    border: none;
    background-color: transparent;
    color: {text_primary};
}}

QPushButton[role="table_cell"]:hover {{
    background-color: {card_bg_hover};
}}

QPushButton[role="font_row"] {{
    text-align: left;
    border: none;
    background: transparent;
    padding: 4px 8px;
    color: {text_primary};
}}

QPushButton[role="font_row"]:hover {{
    background-color: {card_bg};
}}

QPushButton[role="font_row"][active="true"] {{
    color: {accent_light};
}}

QLabel[role="theme_selected"] {{
    color: {accent_light};
}}

QComboBox, QSpinBox {{
    border: 1px solid {border};
    border-radius: 8px;
    padding: 5px 10px;
    background: {card_bg};
    color: {text_primary};
}}
QComboBox {{padding-right:20px;}}
QComboBox QAbstractItemView {{background:{bg2};border:1px solid {border};padding:4px;}}
QComboBox QAbstractItemView::item {{min-height:30px;padding:3px 8px;}}
QLineEdit, QTextEdit {{
    background-color: {card_bg};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 6px 10px;
    color: {text_primary};
    selection-background-color: {accent};
    selection-color: {on_accent};
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QTextEdit:focus {{border-color:{accent_hover};}}
QLineEdit:disabled, QTextEdit:disabled {{
    color: {text_dim};
    background-color: transparent;
}}

QFrame[role="card"] {{
    background-color: {card_bg};
    border: 1px solid {border};
    border-radius: 12px;
}}

QListWidget {{
    background-color: transparent;
    border: none;
}}

QListWidget#notes::item {{padding:9px 12px;border-radius:7px;margin:2px 0;}}
QListWidget#notes::item:hover {{background:{card_bg_hover};}}
QListWidget#notes::item:selected {{background:{accent};color:{on_accent};}}
QScrollArea {{
    border: none;
    background: transparent;
}}

QTableWidget {{
    background-color: transparent;
    gridline-color: {border};
    alternate-background-color: {card_bg};
    border: 1px solid {border};
    border-radius: 8px;
}}

QTableWidget::item {{
    padding: 5px 9px;
}}

QHeaderView::section {{
    background-color: {header_bg};
    color: {text_secondary};
    padding: 6px;
    border: none;
    border-right: 1px solid {border};
}}

QHeaderView {{
    background-color: transparent;
}}

QTableCornerButton::section {{
    background-color: {header_bg};
    border: none;
}}

QAbstractItemView::item:selected {{
    background: {accent};
    color: {on_accent};
}}
QTabWidget::pane {{ border: none; border-top:1px solid {border}; }}
QTabWidget::tab-bar {{ left: 32px; }}
QTabBar::tab {{
    margin: 8px 4px;
    min-width: 158px;
    padding: 11px 20px;
    background: {card_bg};
    color: {text_secondary};
    border: 1px solid {border};
    border-radius: 15px;
}}
QTabBar::tab:hover {{ background: {card_bg_hover}; color: {text_primary}; }}
QTabBar::tab:selected {{ background: {accent}; color: {on_accent}; border-color: {accent}; }}
QTabWidget#evaluation QTabBar::tab {{margin:3px 5px;padding:8px 14px;border:0;border-radius:0;background:transparent;}}
QTabWidget#evaluation QTabBar::tab:selected {{color:{text_primary};border-bottom:2px solid {accent_hover};}}
QTabWidget#evaluation QTabBar::tab:hover {{background:{card_bg};}}
QSlider:horizontal {{ min-height: 24px; }}
QSlider::groove:horizontal {{ height: 4px; background: {card_bg_hover}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {accent_hover}; width: 14px; margin: -5px 0; border-radius: 7px; }}
QSlider::handle:horizontal:hover {{ background: {accent_light}; }}
QFrame#chatGrip {{background:rgba(124,150,165,55);}}
QFrame#chatGrip:hover {{background:{accent};}}
QScrollBar:vertical {{background:transparent;width:9px;margin:2px 0;}}
QScrollBar:horizontal {{background:transparent;height:9px;margin:0 2px;}}
QScrollBar::handle {{background:rgba(138,151,173,122);border-radius:4px;min-height:32px;min-width:32px;}}
QScrollBar::handle:hover {{background:{accent_hover};}}
QScrollBar::add-line, QScrollBar::sub-line {{height:0;width:0;border:none;}}
QScrollBar::add-page, QScrollBar::sub-page {{background:transparent;}}
QTextBrowser#answer, QTextBrowser#myMessage {{padding:0;border:0;border-radius:14px;background:{bg2};}}
QTextBrowser#myMessage {{background: rgba({int(accent[1:3], 16)}, {int(accent[3:5], 16)}, {int(accent[5:], 16)}, 50);}}
QProgressBar {{
    background-color: {border};
    border: none;
    border-radius: 3px;
    max-height: 6px;
    text-align: center;
}}

QProgressBar::chunk {{
    background-color: {accent_hover};
    border-radius: 3px;
}}

"""


def apply_theme(
    app, theme_id: str = DEFAULT_THEME, font_size: int = 14, font_family: str | None = None
) -> None:
    from PySide6.QtGui import QColor, QPalette

    colors = theme_colors(theme_id)
    palette = app.palette()
    palette.setColor(QPalette.Highlight, QColor(colors["accent"]))
    palette.setColor(QPalette.HighlightedText, QColor(colors["on_accent"]))
    app.setPalette(palette)
    app.setStyleSheet(build_stylesheet(theme_id, font_size, font_family))
