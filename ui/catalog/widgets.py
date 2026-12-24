from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QPushButton


def cover_pixmap(data, width, height):
    if not data:
        return QPixmap()
    pixmap = QPixmap()
    if pixmap.loadFromData(data):
        return pixmap.scaled(
            width, height, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
    return pixmap


def card_cover(data, width, height):
    source = QPixmap()
    if not data or not source.loadFromData(data):
        return source
    source = source.scaled(
        width, height, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation
    )
    result = QPixmap(width, height)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(0, 0, width, height, 10, 10)
    painter.setClipPath(clip)
    painter.drawPixmap((width - source.width()) // 2, (height - source.height()) // 2, source)
    painter.end()
    return result


def label(text, *, size=16, muted=False, bold=False):
    widget = QLabel(text)
    widget.setProperty("role", "muted" if muted else "text")
    widget.setStyleSheet(f"font-size: {size}px; font-weight: {'bold' if bold else 'normal'}")
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


def button(text, action=None):
    widget = QPushButton(text)
    if action is not None:
        widget.clicked.connect(action)
    return widget


def divider():
    frame = QFrame()
    frame.setObjectName("rule")
    frame.setFixedHeight(1)
    return frame
