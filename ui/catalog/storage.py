from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLineEdit,
    QScrollArea, QVBoxLayout, QWidget,
)

from .widgets import button, label


class AddBookDialog(QDialog):
    submitted = Signal(str, str, str)

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Добавить книгу")
        self.setObjectName("AddBookDialog")
        self.setStyleSheet("QDialog#AddBookDialog {background: #131313; border-radius: 12px}")
        self.setFixedSize(580, 436)
        self.path = ""
        self.title_input = QLineEdit(placeholderText="Название книги")
        self.author_input = QLineEdit(placeholderText="Автор")
        self.filename = label("Файл не выбран", size=14, muted=True)
        self.status = label("", size=14)
        self.status.setWordWrap(True)
        self.submit = button("Создать", self._submit)
        self.submit.setFixedSize(192, 42)
        self.submit.setDefault(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 25)
        layout.setSpacing(16)
        layout.addWidget(label("Добавить", size=24, bold=True))
        layout.addWidget(label("Книга", muted=True))
        layout.addWidget(self.title_input)
        layout.addWidget(self.author_input)
        self.title_input.setFixedHeight(42)
        self.author_input.setFixedHeight(42)
        file_row = QHBoxLayout()
        file_row.addWidget(button("Выбрать файл…", self._choose_file), 2)
        file_row.addWidget(self.filename, 1)
        layout.addLayout(file_row)
        layout.addWidget(self.status)
        layout.addStretch()
        layout.addWidget(self.submit, alignment=Qt.AlignmentFlag.AlignHCenter)

    def _choose_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Выбрать книгу", "", "Книги (*.epub *.pdf *.fb2 *.fb2.zip)"
        )
        if path:
            self.path = path
            filename = Path(path).name
            self.filename.setText(self.filename.fontMetrics().elidedText(
                filename, Qt.TextElideMode.ElideMiddle, max(self.filename.width(), 115)
            ))
            self.filename.setToolTip(filename)
            if not self.title_input.text().strip():
                self.title_input.setText(Path(path).stem)

    def _submit(self):
        self.status.clear()
        self.submitted.emit(self.title_input.text(), self.author_input.text(), self.path)


class StoragePage(QWidget):
    add_book_requested = Signal(str, str, str)

    def __init__(self):
        super().__init__()
        self.dialog = AddBookDialog(self)
        self.dialog.submitted.connect(self.add_book_requested.emit)
        storage_layout = QVBoxLayout(self)
        storage_layout.setContentsMargins(38, 30, 38, 10)
        heading = QHBoxLayout()
        heading.addWidget(label("Все книги", size=20, bold=True))
        heading.addStretch()
        storage_layout.addLayout(heading)

        tiles = QWidget()
        self.storage_grid = QGridLayout(tiles)
        self.storage_grid.setContentsMargins(0, 0, 0, 0)
        self.storage_grid.setSpacing(24)
        self.storage_grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(tiles)
        storage_layout.addWidget(scroll, 1)
        self.set_books([])

    def set_books(self, books):
        while self.storage_grid.count():
            item = self.storage_grid.takeAt(0)
            item.widget().deleteLater()
        for index, book in enumerate(books):
            card = label(f"{book.title}\n{book.author}", size=18)
            card.setWordWrap(True)
            card.setContentsMargins(16, 12, 16, 12)
            card.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
            card.setFixedSize(180, 270)
            card.setStyleSheet("background: #401c36; border-radius: 10px; color: #ffffff")
            self.storage_grid.addWidget(card, index // 7, index % 7)
        index = len(books)
        add = button("+\nДобавить", self.dialog.open)
        add.setFixedSize(180, 270)
        self.storage_grid.addWidget(add, index // 7, index % 7)

    def show_add_error(self, message):
        self.dialog.status.setText(message)

    def reset_form(self):
        self.dialog.close()
        self.dialog.title_input.clear()
        self.dialog.author_input.clear()
        self.dialog.status.clear()
        self.dialog.path = ""
        self.dialog.filename.setText("Файл не выбран")
        self.dialog.filename.setToolTip("")
