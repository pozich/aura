from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QVBoxLayout


class ChatOverlay(QFrame):
    def __init__(self, parent, stack):
        super().__init__(parent)
        self.stack = stack
        self.preferred = 320
        self.grip = QFrame(self)
        self.grip.setCursor(Qt.SizeVerCursor)
        self.grip.setFixedHeight(10)
        self.grip.setObjectName("chatGrip")
        self.grip.mouseMoveEvent = self.drag
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.grip)
        self.hide()

    def drag(self, event):
        if event.buttons() & Qt.LeftButton:
            self.preferred = max(
                145, self.stack.height() - self.stack.mapFromGlobal(event.globalPosition().toPoint()).y()
            )
            self.window().place_chat()

    def place(self):
        rect = self.stack.geometry()
        h = min(max(145, rect.height() - 70), self.preferred)
        self.setGeometry(rect.x(), rect.bottom() + 1 - h, rect.width(), h)
        self.raise_()
