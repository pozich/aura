from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QPushButton, QSlider, QStyle

DEFAULTS = {
    "bookmark": "Ctrl+B",
    "back": "Esc",
    "next_tab": "Alt+Right",
    "previous_tab": "Alt+Left",
    "chat": "/",
    "previous_book": "Left",
    "next_book": "Right",
    "previous_category": "Up",
    "next_category": "Down",
    "open": "Space",
    "previous_part": "Left",
    "next_part": "Right",
    "scroll_up": "Up",
    "scroll_down": "Down",
    "a": "A",
    "d": "D",
    "w": "W",
    "s": "S",
}
READER = {"bookmark", "previous_part", "next_part", "scroll_up", "scroll_down"}
GENERAL = {"back", "next_tab", "previous_tab", "chat"}


def conflicts(name, other):
    return name != other and (name in GENERAL or other in GENERAL or (name in READER) == (other in READER))


def sequence(event):
    key = event.key()
    if key in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_unknown):
        return ""
    value = QKeySequence(event.keyCombination()).toString()
    return value.translate(str.maketrans("ФВЦЫ", "ADWS")) if value[-1:] in ("Ф", "В", "Ц", "Ы") else value


class KeyButton(QPushButton):
    changed = Signal(str, str)

    def __init__(self, name, value):
        super().__init__(value)
        self.name = name
        self.original = value
        self.recording = False
        self.setFixedHeight(27)
        self.setStyleSheet(
            "QPushButton {padding:1px 6px; font-size:14px; border:none; background:rgba(125,139,150,18)}"
            "QPushButton:hover {background:rgba(125,139,150,55)}"
        )
        self.setToolTip("Нажмите и введите сочетание. Щелчок снаружи отменяет ввод.")
        self.clicked.connect(self.start)

    def start(self):
        self.setFocus()
        self.recording = True
        self.setText("Нажмите…")

    def focusOutEvent(self, event):
        self.recording = False
        self.setText(self.original)
        super().focusOutEvent(event)

    def keyPressEvent(self, event):
        if not self.recording:
            super().keyPressEvent(event)
            return
        value = sequence(event)
        if value:
            self.recording = False
            self.setText(self.original)
            self.changed.emit(self.name, value)
        event.accept()


class JumpSlider(QSlider):
    def _set_from_pointer(self, event):
        x = round(event.position().x()) - 7
        span = max(1, self.width() - 14)
        self.setValue(QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), x, span))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setSliderDown(True)
            self._set_from_pointer(event)
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self._set_from_pointer(event)

    def mouseReleaseEvent(self, event):
        self.setSliderDown(False)
        super().mouseReleaseEvent(event)
