from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton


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
