from math import cos, sin, tau

from PySide6.QtCore import QElapsedTimer, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QRadialGradient
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from ui.styles import THEMES

from .widgets import button, card_cover, label


PANEL_ACTION_STYLE = (
    "QPushButton {background: transparent; border: none; color: #d4d4d4}"
    "QPushButton:hover, QPushButton:focus {color: #ffffff}"
)


def short_author(author):
    names = []
    for person in author.split(","):
        parts = person.split()
        if len(parts) in (2, 3):
            if len(parts) == 3:
                suffixes = ("ович", "евич", "овна", "евна", "ич")
                if parts[-1].casefold().endswith(suffixes) and not parts[1].casefold().endswith(suffixes):
                    parts = parts[1:] + parts[:1]
            names.append("".join(f"{name[0]}." for name in parts[:-1]) + parts[-1])
        else:
            names.append(" ".join(parts))
    return ", ".join(names)


class LibraryPage(QWidget):
    open_storage = Signal()
    read_requested = Signal(object)
    add_category_requested = Signal()
    delete_category_requested = Signal(int)

    def __init__(self, theme):
        super().__init__()
        self.theme = theme
        self.catalog = []
        self.books = []
        self.covers = {}
        self.category_titles = {}
        self.category_buttons = {}
        self.category_remove_buttons = {}
        self.category_id = None
        self.recommendations = []
        self.selected = 0
        self.glow_clock = QElapsedTimer()
        self.glow_clock.start()
        self.glow_timer = QTimer(self, interval=42)
        self.glow_timer.timeout.connect(self.update)
        self.search = QLineEdit(placeholderText="Поиск по названию или автору…")
        self.search.textChanged.connect(self._filter_books)
        self.sort = QComboBox()
        self.sort.addItems(["По дате добавления", "По названию"])
        self.sort.currentIndexChanged.connect(self._filter_books)
        self.categories = label("Категории", muted=True)
        light = THEMES[theme]["light"]
        text_color = "#55483e" if light else "#bcbcbc"
        active_color = "#3e3025" if light else "#f2f2f2"
        hover_bg = "rgba(0, 0, 0, 12)" if light else "rgba(255, 255, 255, 19)"
        self.category_button_style = (
            "QPushButton {background: transparent; text-align: left; border: none;"
            f"padding: 4px 8px; border-radius: 7px; font-size: 17px; color: {text_color}}}"
            f"QPushButton:hover, QPushButton:focus {{background: {hover_bg}; color: {active_color}}}"
            f"QPushButton:checked {{background: {hover_bg}; color: {active_color}; font-size: 26px; font-weight: bold}}"
        )
        self.all_books = button("Все книги", lambda: self._select_category(None))
        self.all_books.setCheckable(True)
        self.all_books.setChecked(True)
        self.all_books.setStyleSheet(self.category_button_style)
        self.all_books.setCursor(Qt.CursorShape.PointingHandCursor)
        self.all_books.setAccessibleName("Вернуться ко всем книгам")
        self.categories_hint = label("Добавьте книги, чтобы собрать свою библиотеку.", muted=True)
        self.categories_hint.setWordWrap(True)
        self.categories_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        category_content = QWidget()
        self.category_rows = QVBoxLayout(category_content)
        self.category_rows.setContentsMargins(0, 0, 0, 0)
        self.category_rows.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.category_list = QScrollArea()
        self.category_list.setFrameShape(QFrame.Shape.NoFrame)
        self.category_list.setWidgetResizable(True)
        self.category_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.category_list.setWidget(category_content)
        self.category_list.setStyleSheet("QScrollArea {background: transparent}")
        self.category_list.viewport().setAutoFillBackground(False)
        category_content.setAutoFillBackground(False)
        self.add_category = button("+\nДобавить категорию", self.add_category_requested.emit)
        self.add_category.setStyleSheet(PANEL_ACTION_STYLE)
        self.add_category.setCursor(Qt.CursorShape.PointingHandCursor)
        self.right_title = label("Рекомендации", size=21, bold=True)
        self.recommendations_hint = label(
            "Добавьте книгу, и мы предложим, что почитать дальше.", muted=True
        )
        self.recommendations_hint.setWordWrap(True)
        self.recommendations_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for hint in (self.categories_hint, self.recommendations_hint):
            hint.setStyleSheet(f"font-size: 16px; color: {text_color}; padding-bottom: 18px;"
                               "border-bottom: 1px solid rgba(138, 148, 154, 95)")
        self.add_link = button("+\nПерейти в хранилище", self.open_storage.emit)
        self.add_link.setStyleSheet(PANEL_ACTION_STYLE)
        self.add_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.recommendations_list = label("", size=16)
        self.empty_title = label("В библиотеке пока нет книг", size=22, bold=True)
        self.empty_caption = label("Добавьте первую книгу, чтобы начать чтение.", muted=True)
        self.details = label("", size=22, bold=True)
        self.details.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.author = label("", size=15, muted=True)
        self.author.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.previous_book = button("‹", lambda: self._step(-1))
        self.next_book = button("›", lambda: self._step(1))
        self.read_book = button("Читать", self._read_selected)
        for widget in (
            self.search, self.sort, self.categories, self.all_books,
            self.categories_hint, self.category_list, self.add_category,
            self.right_title, self.recommendations_hint, self.add_link,
            self.recommendations_list, self.empty_title, self.empty_caption,
            self.details, self.author, self.previous_book, self.next_book, self.read_book,
        ):
            widget.setParent(self)
        self._refresh()

    def set_books(self, books):
        self.catalog = list(books)
        self.covers.clear()
        self._filter_books()

    def set_recommendations(self, titles):
        self.recommendations = list(titles)
        self._refresh()

    def set_categories(self, categories):
        self.category_titles = {category.id: category.title for category in categories}
        if self.category_id not in self.category_titles:
            self.category_id = None
        self.category_buttons.clear()
        self.category_remove_buttons.clear()
        light = THEMES[self.theme]["light"]
        icon_color = "#796b60" if light else "#818181"
        hover_color = "#55483e" if light else "#adadad"
        while self.category_rows.count():
            old_row = self.category_rows.takeAt(0).widget()
            old_row.hide()
            old_row.deleteLater()
        for category_id, category_title in self.category_titles.items():
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 4, 0)
            display_title = category_title.replace("&", "&&")
            title = button(display_title, lambda checked=False, id_=category_id: self._select_category(id_))
            title.setCheckable(True)
            title.setFixedHeight(46)
            title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            title.setCursor(Qt.CursorShape.PointingHandCursor)
            title.setToolTip(category_title)
            title.setStyleSheet(self.category_button_style)
            self.category_buttons[category_id] = title
            remove = button("×", lambda checked=False, id_=category_id: self.delete_category_requested.emit(id_))
            remove.setFixedSize(36, 36)
            size_policy = remove.sizePolicy()
            size_policy.setRetainSizeWhenHidden(True)
            remove.setSizePolicy(size_policy)
            remove.setStyleSheet(
                "QPushButton {background: transparent; border: none; padding: 0; font-size: 24px;"
                f"color: {icon_color}}}"
                f"QPushButton:hover, QPushButton:focus {{background: transparent; color: {hover_color}}}"
            )
            remove.setToolTip("Удалить категорию")
            remove.setAccessibleName(f"Удалить категорию «{category_title}»")
            self.category_remove_buttons[category_id] = remove
            layout.addWidget(title, 1)
            layout.addWidget(remove)
            self.category_rows.addWidget(row)
        self._select_category(self.category_id)

    def _select_category(self, category_id):
        self.category_id = category_id
        self.all_books.setChecked(category_id is None)
        for id_, tab in self.category_buttons.items():
            tab.setChecked(id_ == category_id)
            self.category_remove_buttons[id_].setVisible(id_ != category_id)
        self._filter_books()

    def _filter_books(self):
        category = self.category_titles.get(self.category_id)
        query = self.search.text().strip().casefold()
        self.books = [
            book for book in self.catalog
            if (category is None or book.category_title == category)
            and (query in book.title.casefold() or query in book.author.casefold())
        ]
        self.books.sort(key=(lambda book: book.title.casefold()) if self.sort.currentIndex() else (lambda book: book.id))
        self.selected = 0
        self._refresh()

    def _step(self, direction):
        self.selected = max(0, min(self.selected + direction, len(self.books) - 1))
        self._refresh()

    def _read_selected(self):
        if self.books:
            self.read_requested.emit(self.books[self.selected])

    def _refresh(self):
        has_books = bool(self.books)
        has_catalog = bool(self.catalog)
        has_categories = bool(self.category_titles)
        self.search.setVisible(has_catalog)
        self.sort.setVisible(has_catalog)
        self.right_title.setVisible(has_catalog)
        self.recommendations_hint.setVisible(not has_catalog)
        self.add_link.setVisible(not has_catalog)
        self.recommendations_list.setVisible(has_catalog)
        self.recommendations_list.setText("\n\n".join(self.recommendations[:5]) or "Рекомендаций пока нет")
        self.empty_title.setVisible(not has_books)
        self.empty_caption.setVisible(not has_books)
        if not has_books and self.search.text().strip():
            self.empty_title.setText("Книги не найдены")
            self.empty_caption.setText("Попробуйте изменить запрос.")
        elif self.category_id is not None:
            self.empty_title.setText("В этой категории пока нет книг")
            self.empty_caption.setText("Добавьте или перенесите сюда книгу в хранилище.")
        else:
            self.empty_title.setText("В библиотеке пока нет книг")
            self.empty_caption.setText("Добавьте первую книгу, чтобы начать чтение.")
        self.categories.setVisible(has_catalog or has_categories)
        self.all_books.setVisible(has_catalog or has_categories)
        self.categories_hint.setVisible(not has_catalog and not has_categories)
        self.category_list.setVisible(has_categories)
        self.details.setVisible(has_books)
        self.read_book.setVisible(has_books)
        self.author.setVisible(has_books)
        self.previous_book.setVisible(self.selected > 0)
        self.next_book.setVisible(self.selected + 1 < len(self.books))
        if has_books:
            book = self.books[self.selected]
            self.author.setText(short_author(book.author))
            self.author.setToolTip(book.author)
            self.details.setText(book.title)
        self._position_widgets()
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_widgets()

    def showEvent(self, event):
        super().showEvent(event)
        self.glow_timer.start()

    def hideEvent(self, event):
        self.glow_timer.stop()
        super().hideEvent(event)

    def _position_widgets(self):
        width = self.width()
        mid = width // 2
        self.search.setGeometry(28, 29, max(200, width - 352), 43)
        self.sort.setGeometry(width - 308, 29, 280, 43)
        self.categories.setGeometry(32, 111, 116, 30)
        self.all_books.setGeometry(44, 148, 204, 46)
        hint_y = (self.height() - 126) // 2 - 105
        self.categories_hint.setGeometry(44, hint_y, 250, 78)
        action_y = (self.height() - 126) // 2
        has_sidebar = bool(self.catalog or self.category_titles)
        if has_sidebar:
            action_y = max(action_y, 390)
        self.add_category.setGeometry(40, action_y, 258, 126)
        list_y = 200
        self.category_list.setGeometry(44, list_y, 250, max(0, action_y - list_y))
        self.right_title.setGeometry(width - 290, 111, 250, 36)
        self.recommendations_hint.setGeometry(width - 290, hint_y, 250, 78)
        self.add_link.setGeometry(width - 294, (self.height() - 126) // 2, 258, 126)
        self.recommendations_list.setGeometry(width - 290, 167, 250, 330)
        self.recommendations_list.setWordWrap(True)
        self.recommendations_list.setAlignment(Qt.AlignmentFlag.AlignTop)
        for widget, y in ((self.empty_title, -28), (self.empty_caption, 13)):
            widget.setGeometry(mid - 330, self.height() // 2 + y, 660, 35)
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info_y = self._cover_height() + 144
        self.author.setGeometry(mid - 280, info_y, 560, 25)
        self.details.setGeometry(mid - 280, info_y + 27, 560, 42)
        self.previous_book.setGeometry(mid - 344, info_y + 15, 44, 42)
        self.next_book.setGeometry(mid + 300, info_y + 15, 44, 42)
        self.read_book.setGeometry(mid - 84, info_y + 81, 168, 42)

    def _cover_height(self):
        return max(306, min(480, self.height() - 316, round(self.width() * 0.255)))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        center = width / 2
        palette = THEMES[self.theme]
        painter.fillRect(self.rect(), QColor(palette["bg"]))
        color = QColor("#ffffff" if self.theme == "amoled" else palette["accent"])
        seconds = self.glow_clock.elapsed() / 1000
        bubbles = (
            (0.38, 0.45, 0.29, 22, 18, 0.4),
            (0.59, 0.57, 0.31, 20, 24, 2.1),
            (0.50, 0.25, 0.18, 14, 16, 4.5),
            (0.44, 0.73, 0.17, 12, 21, 5.3),
            (0.68, 0.33, 0.16, 13, 26, 3.2),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        for x, y, size, opacity, period, phase in bubbles:
            angle = seconds * tau / period + phase
            point = QPointF(width * (x + 0.085 * sin(angle)), height * (y + 0.12 * cos(angle)))
            radius = max(1, min(width, height) * size)
            glow = QRadialGradient(point, radius)
            for stop, strength in ((0, 1), (0.32, 0.66), (0.70, 0.16), (1, 0)):
                color.setAlpha(round(opacity * strength))
                glow.setColorAt(stop, color)
            painter.setBrush(glow)
            painter.drawEllipse(point, radius, radius)

        colors = ("#791b3a", "#155e75", "#44306b", "#284d58", "#532867")
        for i in range(max(0, self.selected - 2), min(len(self.books), self.selected + 3)):
            offset = i - self.selected
            scale = (1.0, 0.81, 0.70)[abs(offset)]
            w = round(self._cover_height() * scale * 2 / 3)
            h = w * 3 // 2
            spacing = min(width * 0.168, 330)
            x = round(center + offset * spacing - w / 2)
            y = 108 + (self._cover_height() - h) // 2
            book = self.books[i]
            cache_key = (book.id, w)
            if cache_key not in self.covers:
                self.covers[cache_key] = card_cover(book.cover_data, w, h)
            cover = self.covers[cache_key]
            if not cover.isNull():
                painter.drawPixmap(x, y, cover)
                continue
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors[i % len(colors)]))
            painter.drawRoundedRect(x, y, w, h, 10, 10)
            painter.setPen(QColor("#ffffff"))
            text = painter.fontMetrics().elidedText(book.title, Qt.TextElideMode.ElideRight, w - 24)
            painter.drawText(x + 12, y + h - 45, text)

        for x, direction in ((0, 1), (width, -1)):
            fade = QLinearGradient(x, 0, x + direction * 416, 0)
            edge = QColor(palette["bg"])
            fade.setColorAt(0, edge)
            fade.setColorAt(0.70, edge)
            edge.setAlpha(0)
            fade.setColorAt(1, edge)
            painter.fillRect(x if direction == 1 else x - 416, 83, 416, max(0, height - 110), fade)
