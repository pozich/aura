from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ui.styles import text_primary_for

PATHS = {
    "author": "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21a8 7 0 0 1 16 0",
    "topics": "M3 3h9l9 9-9 9-9-9ZM7 7h1v1H7Z",
    "refresh": "M20 4v6h-6M20 10a8 8 0 1 0 0 5",
    "send": "M21 3 3 10l8 3 3 8 7-18ZM11 13 21 3",
    "up": "m5 15 7-7 7 7",
    "down": "m5 9 7 7 7-7",
    "left": "M20 12H4m7-7-7 7 7 7",
    "right": "M4 12h16m-7-7 7 7-7 7",
    "close": "M6 6l12 12M6 18 18 6",
    "Библиотека": "M4 4v16M9 4v16M14 5l5 15",
    "Хранилище": "M3 5h7l2 3h9v12H3Z",
    "Блокноты": "M6 3h14v18H6ZM3 7h5M3 12h5M3 17h5",
    "Чат": "M3 4h18v13H9l-6 4ZM7 9h10M7 13h6",
    "ИИ": "M10 4q0 8 8 8-8 0-8 8 0-8-8-8 8 0 8-8ZM19 2v6M16 5h6",
    "Экспертная оценка": "M12 3v18M4 6h16M7 21h10M5 6l-4 9h8ZM19 6l-4 9h8Z",
    "Статистика": "M4 20V10M12 20V4M20 20V8",
    "История": "M3 5v6h6M3 11a9 9 0 1 1 2 7M12 7v6l4 2",
    "Настройки": "M3 6h5m4 0h9M3 18h10m4 0h4M10 4a2 2 0 1 0 .01 0M15 16a2 2 0 1 0 .01 0",
    "Чтение": "M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
}


def symbol(name, theme, size=20):
    color = text_primary_for(theme)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{PATHS[name]}" '
        f'fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


def decorate(control, name, theme, size=20):
    control.setIcon(symbol(name, theme, size))
    control.setIconSize(QSize(size, size))


def app_icon():
    renderer = QSvgRenderer(str(Path(__file__).resolve().parents[1] / "aura.svg"))
    icon = QIcon()
    for edge in (16, 24, 32, 48, 64, 128, 256):
        pixmap = QPixmap(edge, edge)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        icon.addPixmap(pixmap)
    return icon
