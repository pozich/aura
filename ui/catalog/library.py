from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QRadialGradient
from PySide6.QtWidgets import QComboBox, QFrame, QLineEdit, QScrollArea, QWidget

from ui.styles import THEMES

from .widgets import button, label


PANEL_ACTION_STYLE = (
    "QPushButton {background: transparent; border: none; color: #d4d4d4}"
    "QPushButton:hover, QPushButton:focus {color: #ffffff}"
)


class LibraryPage(QWidget):
    open_storage = Signal()
    search_changed = Signal(str)
    add_category_requested = Signal()

    def __init__(self, theme):
        super().__init__()
        self.theme = theme
        self.books = []
        self.catalog_has_books = False
        self.category_titles = []
        self.recommendations = []
        self.selected = 0
        self.search = QLineEdit(placeholderText="Поиск по названию или автору…")
        self.search.textChanged.connect(self.search_changed.emit)
        self.sort = QComboBox()
        self.sort.addItems(["По дате добавления", "По названию"])
        self.sort.currentIndexChanged.connect(self._select_sort)
        self.categories = label("Категории", muted=True)
        self.active_category = label("Все книги", size=32, bold=True)
        self.categories_hint = label("Добавьте книги, чтобы собрать свою библиотеку.", muted=True)
        self.categories_hint.setWordWrap(True)
        self.categories_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.other_categories = label("", size=18, muted=True)
        self.other_categories.setWordWrap(True)
        self.other_categories.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.category_list = QScrollArea()
        self.category_list.setFrameShape(QFrame.Shape.NoFrame)
        self.category_list.setWidgetResizable(True)
        self.category_list.setWidget(self.other_categories)
        self.category_list.setStyleSheet("QScrollArea {background: transparent}")
        self.category_list.viewport().setAutoFillBackground(False)
        self.add_category = button("+\nДобавить категорию", self.add_category_requested.emit)
        self.add_category.setStyleSheet(PANEL_ACTION_STYLE)
        self.add_category.setCursor(Qt.CursorShape.PointingHandCursor)
        self.right_title = label("Рекомендации", size=21, bold=True)
        self.recommendations_hint = label(
            "Добавьте книгу, и мы предложим, что почитать дальше.", muted=True
        )
        self.recommendations_hint.setWordWrap(True)
        self.recommendations_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.add_link = button("+\nПерейти в хранилище", self.open_storage.emit)
        self.add_link.setStyleSheet(PANEL_ACTION_STYLE)
        self.add_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.recommendations_list = label("", size=16)
        self.empty_title = label("В библиотеке пока нет книг", size=22, bold=True)
        self.empty_caption = label("Добавьте первую книгу, чтобы начать чтение.", muted=True)
        self.details = label("", size=22, bold=True)
        self.details.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.previous_book = button("‹", lambda: self._step(-1))
        self.next_book = button("›", lambda: self._step(1))
        for widget in (
            self.search, self.sort, self.categories, self.active_category,
            self.categories_hint, self.category_list, self.add_category,
            self.right_title, self.recommendations_hint, self.add_link,
            self.recommendations_list, self.empty_title, self.empty_caption,
            self.details, self.previous_book, self.next_book,
        ):
            widget.setParent(self)
        self._refresh()

    def set_books(self, books):
        self.catalog_has_books = bool(books)
        self.set_search_results(books)

    def set_search_results(self, books):
        self.books = list(books)
        self.selected = 0
        self._select_sort(self.sort.currentIndex())

    def set_recommendations(self, titles):
        self.recommendations = list(titles)
        self._refresh()

    def set_categories(self, categories):
        self.category_titles = [category.title for category in categories]
        self._refresh()

    def _select_sort(self, index):
        self.books.sort(key=(lambda book: book.title.casefold()) if index else (lambda book: book.id))
        self._refresh()

    def _step(self, direction):
        self.selected = max(0, min(self.selected + direction, len(self.books) - 1))
        self._refresh()

    def _refresh(self):
        has_books = bool(self.books)
        self.search.setVisible(self.catalog_has_books)
        self.sort.setVisible(self.catalog_has_books)
        self.right_title.setVisible(self.catalog_has_books)
        self.recommendations_hint.setVisible(not self.catalog_has_books)
        self.add_link.setVisible(not self.catalog_has_books)
        self.recommendations_list.setVisible(self.catalog_has_books)
        self.recommendations_list.setText("\n\n".join(self.recommendations[:5]) or "Рекомендаций пока нет")
        self.empty_title.setVisible(not has_books)
        self.empty_caption.setVisible(not has_books)
        if not has_books and self.search.text():
            self.empty_title.setText("Книги не найдены")
            self.empty_caption.setText("Попробуйте изменить запрос.")
        else:
            self.empty_title.setText("В библиотеке пока нет книг")
            self.empty_caption.setText("Добавьте первую книгу, чтобы начать чтение.")
        self.categories.setVisible(self.catalog_has_books)
        self.active_category.setVisible(self.catalog_has_books)
        self.categories_hint.setVisible(not self.catalog_has_books)
        titles = self.category_titles or list(dict.fromkeys(
            book.category_title for book in self.books if book.category_title
        ))
        self.category_list.setVisible(bool(titles))
        self.other_categories.setText("\n\n".join(titles))
        self.other_categories.setMinimumHeight(self.other_categories.sizeHint().height())
        self.details.setVisible(has_books)
        self.previous_book.setVisible(self.selected > 0)
        self.next_book.setVisible(self.selected + 1 < len(self.books))
        if has_books:
            book = self.books[self.selected]
            self.details.setText(f"{book.author}\n{book.title}")
        self._position_widgets()
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_widgets()

    def _position_widgets(self):
        width = self.width()
        mid = width // 2
        self.search.setGeometry(28, 29, max(200, width - 352), 43)
        self.sort.setGeometry(width - 308, 29, 280, 43)
        self.categories.setGeometry(32, 111, 222, 30)
        self.active_category.setGeometry(32, 176, 220, 45)
        self.categories_hint.setGeometry(44, 111, 250, 56)
        action_y = (self.height() - 126) // 2
        if self.catalog_has_books:
            action_y = max(action_y, 390)
        self.add_category.setGeometry(40, action_y, 258, 126)
        list_y = 235 if self.catalog_has_books else 178
        self.category_list.setGeometry(44, list_y, 250, max(0, action_y - list_y))
        self.right_title.setGeometry(width - 290, 111, 250, 36)
        self.recommendations_hint.setGeometry(width - 290, 111, 250, 56)
        self.add_link.setGeometry(width - 294, (self.height() - 126) // 2, 258, 126)
        self.recommendations_list.setGeometry(width - 290, 167, 250, 330)
        self.recommendations_list.setWordWrap(True)
        self.recommendations_list.setAlignment(Qt.AlignmentFlag.AlignTop)
        for widget, y in ((self.empty_title, -28), (self.empty_caption, 13)):
            widget.setGeometry(mid - 330, self.height() // 2 + y, 660, 35)
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.details.setGeometry(mid - 320, 503, 640, 75)
        self.previous_book.setGeometry(mid - 344, 520, 44, 42)
        self.next_book.setGeometry(mid + 300, 520, 44, 42)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        center = width / 2
        palette = THEMES[self.theme]
        painter.fillRect(self.rect(), QColor(palette["bg"]))
        glow = QRadialGradient(QPointF(center, height / 2), 440)
        color = QColor("#ffffff" if self.theme == "amoled" else palette["accent"])
        for stop, alpha in ((0, 51), (0.43, 29), (0.74, 9), (1, 0)):
            color.setAlpha(alpha)
            glow.setColorAt(stop, color)
        painter.fillRect(self.rect(), glow)

        colors = ("#791b3a", "#155e75", "#44306b", "#284d58", "#532867")
        for i in range(max(0, self.selected - 2), min(len(self.books), self.selected + 3)):
            offset = i - self.selected
            w = 204 if offset == 0 else 178 if abs(offset) == 1 else 164
            h = w * 3 // 2
            x = round(center + offset * 250 - w / 2)
            y = 145 + (306 - h) // 2
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors[i % len(colors)]))
            painter.drawRoundedRect(x, y, w, h, 10, 10)
            painter.setPen(QColor("#ffffff"))
            text = painter.fontMetrics().elidedText(self.books[i].title, Qt.TextElideMode.ElideRight, w - 24)
            painter.drawText(x + 12, y + h - 45, text)

        for x, direction in ((0, 1), (width, -1)):
            fade = QLinearGradient(x, 0, x + direction * 416, 0)
            edge = QColor(palette["bg"])
            fade.setColorAt(0, edge)
            fade.setColorAt(0.70, edge)
            edge.setAlpha(0)
            fade.setColorAt(1, edge)
            painter.fillRect(x if direction == 1 else x - 416, 83, 416, max(0, height - 110), fade)
