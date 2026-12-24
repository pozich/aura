from bisect import bisect_right
from xml.etree.ElementTree import ParseError

import pypdfium2
from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPixmap, QTextCursor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from data.book_import import reader_sections, render_pdf_page

from .icons import decorate
from .pages import ChapterRail, headings, page_starts
from .widgets import button, divider, label

READ_ERRORS = (OSError, ParseError, ValueError, pypdfium2.PdfiumError)


class BookReader(QWidget):
    dismissed = Signal()
    bookmark_requested = Signal()
    position_changed = Signal(int)

    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.heading = label(title, size=22, bold=True)
        self.heading.setWordWrap(True)
        top = QHBoxLayout()
        top.addWidget(self.heading, 1)
        self.number = 0
        self.offset = 0
        self.breakpoints = []
        self.chapters = []
        self.bookmarks = []
        self.save_quote = button("Закладка", self.bookmark_requested.emit)
        self.save_quote.setToolTip(
            "Сохранить выделение в блокнот · " + getattr(parent, "bindings", {}).get("bookmark", "Ctrl+B")
        )
        self.page_number = QSpinBox(minimum=1, maximum=1, prefix="Стр. ")
        self.page_number.setKeyboardTracking(False)
        self.page_number.valueChanged.connect(lambda n: self.jump(n - 1))
        top.addWidget(self.save_quote)
        self.rail = ChapterRail(self)
        self.timer = QTimer(self, singleShot=True, interval=100)
        self.timer.timeout.connect(self.reflow)
        self.toggle = button("Текст PDF", self._toggle)
        top.addWidget(self.toggle)
        self.dismiss = button("", self.dismissed.emit)
        top.addWidget(self.dismiss)
        self.document = None
        self.parts = []
        self.index = 0
        self.text = QTextBrowser()
        self.text.document().setDocumentMargin(24)
        self.text.viewport().installEventFilter(self)
        self.text.selectionChanged.connect(self._selection)
        self.save_quote.setEnabled(False)
        self.text.setStyleSheet("QTextBrowser {border:none; border-radius:12px; font-size:21px}")
        self.page = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.pages = QScrollArea(widgetResizable=True)
        self.pages.setWidget(self.page)
        self.counter = label("")
        self.previous = button("Назад", lambda: self._move(-1))
        self.next = button("Вперёд", lambda: self._move(1))
        self.apply_icons(getattr(parent, "theme", "navy"))
        self.first = 0
        navigation = QHBoxLayout()
        navigation.addStretch()
        navigation.addWidget(self.previous)
        navigation.addWidget(self.page_number)
        navigation.addWidget(self.counter, alignment=Qt.AlignmentFlag.AlignCenter)
        navigation.addWidget(self.next)
        navigation.addStretch()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 18, 30, 8)
        layout.addLayout(top)
        layout.addWidget(self.rail)
        layout.addWidget(self.text, 1)
        layout.addWidget(self.pages, 1)
        layout.addWidget(divider())
        layout.addLayout(navigation)

    def apply_icons(self, theme):
        for control, icon, title in (
            (self.previous, "left", "Предыдущая страница"),
            (self.next, "right", "Следующая страница"),
            (self.dismiss, "close", "Закрыть книгу"),
        ):
            control.setText("")
            control.setFixedSize(44, 38)
            control.setStyleSheet("padding:0;border:none")
            control.setToolTip(title)
            control.setAccessibleName(title)
            decorate(control, icon, theme)

    def _selection(self):
        self.save_quote.setText("Закладка")
        self.save_quote.setEnabled(self.text.textCursor().hasSelection() and not self.text.isHidden())

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Resize, QEvent.FontChange) and self.parts:
            self.timer.start()
        return False

    def load(self, path, *, position=None, offset=0):
        if path.suffix.lower() == ".pdf":
            self.document = pypdfium2.PdfDocument(path)
            self.count = len(self.document)
            self.breakpoints = [(i, 0) for i in range(self.count)]
            self.chapters = [(i, f"Страница {i + 1}") for i in range(0, self.count, max(1, self.count // 60))]
        else:
            self.parts, self.first = reader_sections(path)
            self.count = len(self.parts)
            self.text.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        if not self.count:
            raise ValueError("В файле не найдено содержимое для чтения.")
        self.toggle.setVisible(self.document is not None)
        self.text.setVisible(self.document is None)
        self.pages.setVisible(self.document is not None)
        self.index = min(max(self.first, position or 0), self.count - 1)
        self.offset = offset
        self.anchor = (self.index, offset)
        if self.parts:
            self.resize(
                self.parentWidget().stack.size() if hasattr(self.parentWidget(), "stack") else self.size()
            )
            self.layout().activate()
            self.reflow(False)
        else:
            self.jump(self.index, False)

    def reflow(self, notify=True):
        if not self.parts:
            return
        size = self.text.contentsRect().size()
        width, height = max(300, size.width() - 48), max(110, size.height() - 48)
        signature = (width, height, self.text.font().toString())
        if signature == getattr(self, "signature", None):
            return
        self.signature = signature
        self.breakpoints = [
            (i, start)
            for i in range(self.first, self.count)
            for start in page_starts(self.parts[i], self.text.font(), width, height)
        ]
        self.chapters = [
            (self.page_for(i, offset), title) for i, offset, title in headings(self.parts, self.first)
        ]
        anchor = getattr(self, "anchor", (self.index, self.offset))
        self.jump(self.page_for(*anchor), notify, anchor=anchor)

    def page_for(self, section, offset):
        return max(0, bisect_right(self.breakpoints, (section, offset)) - 1)

    def highlight_bookmarks(self):
        selections = []
        text = self.text.toPlainText()
        for section, offset, quote in self.bookmarks:
            if section != self.index:
                continue
            start = max(0, offset - self.offset)
            end = min(len(text), offset - self.offset + len(quote))
            if start >= end:
                continue
            mark = QTextEdit.ExtraSelection()
            mark.cursor = self.text.textCursor()
            mark.cursor.setPosition(len(text[:start].encode("utf-16-le")) // 2)
            mark.cursor.setPosition(len(text[:end].encode("utf-16-le")) // 2, QTextCursor.KeepAnchor)
            mark.format.setBackground(QColor(241, 182, 54, 75))
            selections.append(mark)
        self.text.setExtraSelections(selections)
        self.rail.update()

    def open_bookmark(self, section, offset, quote):
        self.jump(self.page_for(section, offset), anchor=(section, offset))
        if self.document is not None and self.text.isHidden():
            self._toggle()
        text = self.text.toPlainText()
        start = max(0, offset - self.offset)
        end = min(len(text), start + len(quote))
        if start < end:
            cursor = self.text.textCursor()
            cursor.setPosition(len(text[:start].encode("utf-16-le")) // 2)
            cursor.setPosition(len(text[:end].encode("utf-16-le")) // 2, QTextCursor.KeepAnchor)
            self.text.setTextCursor(cursor)
            self.text.ensureCursorVisible()

    def _toggle(self):
        show_text = self.text.isHidden()
        self.text.setVisible(show_text)
        self.pages.setVisible(not show_text)
        self.toggle.setText("Оригинал PDF" if show_text else "Текст PDF")
        self._selection()

    def source(self, book):
        cursor = self.text.textCursor()
        if not cursor.hasSelection() or self.text.isHidden():
            cursor = self.text.cursorForPosition(self.text.viewport().rect().center())
        text = self.text.toPlainText()
        raw = text.encode("utf-16-le")

        def offset(pos):
            return len(raw[: pos * 2].decode("utf-16-le", errors="ignore"))

        start, end = offset(cursor.selectionStart()), offset(cursor.selectionEnd())
        if self.document is not None:
            parts, index = [text], 0
        else:
            parts, index = self.parts[self.first :], self.index - self.first
        return book.title, book.author, self.number + 1, parts, index, start + self.offset, end + self.offset

    def release(self):
        self.text.viewport().removeEventFilter(self)
        self.timer.stop()
        if self.document is not None:
            self.document.close()
            self.document = None
        self.deleteLater()

    def _move(self, direction):
        self.jump(self.number + direction)

    def jump(self, number, notify=True, anchor=None):
        if not 0 <= number < len(self.breakpoints):
            return
        self.number = number
        index, self.offset = self.breakpoints[number]
        self.anchor = anchor or (index, self.offset)
        try:
            self._show_part(index)
        except READ_ERRORS:
            QMessageBox.warning(self, "Чтение книги", "Не удалось открыть эту страницу.")
            return
        self.page_number.blockSignals(True)
        self.page_number.setMaximum(len(self.breakpoints))
        self.page_number.setValue(number + 1)
        self.page_number.blockSignals(False)
        self.counter.setText(f"из {len(self.breakpoints)}")
        self.previous.setEnabled(number > 0)
        self.next.setEnabled(number + 1 < len(self.breakpoints))
        self.highlight_bookmarks()
        if notify:
            self.position_changed.emit(self.index)

    def _show_part(self, index):
        if self.document is not None:
            pixmap = QPixmap()
            if not pixmap.loadFromData(render_pdf_page(self.document, index, 1100)):
                raise ValueError("Не удалось отобразить страницу PDF.")
            page = self.document[index]
            try:
                text_page = page.get_textpage()
                try:
                    text = text_page.get_text_range().strip()
                finally:
                    text_page.close()
            finally:
                page.close()
            self.text.setPlainText(text)
            self.text.setPlaceholderText("У страницы нет текстового слоя. Выберите другую страницу.")
            self.page.setPixmap(pixmap)
            self.pages.verticalScrollBar().setValue(0)
            self.counter.setText(f"Страница {index + 1} из {self.count}")
        else:
            end = len(self.parts[index])
            if self.number + 1 < len(self.breakpoints):
                following, stop = self.breakpoints[self.number + 1]
                if following == index:
                    end = stop
            self.text.setPlainText(self.parts[index][self.offset : end].rstrip())
            self.text.verticalScrollBar().setValue(0)
        self.index = index
