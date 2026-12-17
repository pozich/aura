from xml.etree.ElementTree import ParseError

import pypdfium2
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QMessageBox, QScrollArea, QTextBrowser, QVBoxLayout

from data.book_import import read_book_parts, render_pdf_page

from .widgets import button, label


READ_ERRORS = (OSError, ParseError, ValueError, pypdfium2.PdfiumError)


class BookReader(QDialog):
    position_changed = Signal(int)

    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(920, 720)
        self.document = None
        self.parts = []
        self.index = 0
        self.text = QTextBrowser()
        self.page = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.pages = QScrollArea(widgetResizable=True)
        self.pages.setWidget(self.page)
        self.counter = label("")
        self.previous = button("Назад", lambda: self._move(-1))
        self.next = button("Вперёд", lambda: self._move(1))
        navigation = QHBoxLayout()
        navigation.addWidget(self.previous)
        navigation.addWidget(self.counter, alignment=Qt.AlignmentFlag.AlignCenter)
        navigation.addWidget(self.next)

        layout = QVBoxLayout(self)
        layout.addWidget(self.text, 1)
        layout.addWidget(self.pages, 1)
        layout.addLayout(navigation)

    def load(self, path, *, position=0):
        if path.suffix.lower() == ".pdf":
            self.document = pypdfium2.PdfDocument(path)
            self.count = len(self.document)
        else:
            self.parts = read_book_parts(path)
            self.count = len(self.parts)
        if not self.count:
            raise ValueError("В файле не найдено содержимое для чтения.")
        self.text.setVisible(self.document is None)
        self.pages.setVisible(self.document is not None)
        self._show_part(min(max(0, position), self.count - 1))

    def release(self):
        if self.document is not None:
            self.document.close()
            self.document = None
        self.deleteLater()

    def _move(self, direction):
        index = self.index + direction
        if not 0 <= index < self.count:
            return
        try:
            self._show_part(index)
        except READ_ERRORS:
            QMessageBox.warning(self, "Чтение книги", "Не удалось открыть эту страницу.")
        else:
            self.position_changed.emit(self.index)

    def _show_part(self, index):
        if self.document is not None:
            pixmap = QPixmap()
            if not pixmap.loadFromData(render_pdf_page(self.document, index, 1100)):
                raise ValueError("Не удалось отобразить страницу PDF.")
            self.page.setPixmap(pixmap)
            self.pages.verticalScrollBar().setValue(0)
            self.counter.setText(f"Страница {index + 1} из {self.count}")
        else:
            self.text.setPlainText(self.parts[index])
            self.counter.setText(f"Раздел {index + 1} из {self.count}")
        self.index = index
        self.previous.setEnabled(index > 0)
        self.next.setEnabled(index + 1 < self.count)
