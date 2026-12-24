import sqlite3
from math import cos, sin, tau

from PySide6.QtCore import (
    QEasingCurve,
    QElapsedTimer,
    QPointF,
    QRect,
    QSize,
    Qt,
    QThreadPool,
    QTimer,
    QUrl,
    QVariantAnimation,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QIcon,
    QLinearGradient,
    QPainter,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from data.discovery import EDITIONS, discover, suggestions
from data.litres_cover import recommendation_cover, resolve_edition
from ui.styles import THEMES

from .gemini_task import GeminiTask
from .icons import decorate
from .pages import measure_pages
from .reader import BookReader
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


class LibraryCategory(QPushButton):
    def __init__(self, title):
        super().__init__()
        self.setAccessibleName(title)
        self.setToolTip(title)
        self.setCheckable(True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(46)
        self.setCursor(Qt.PointingHandCursor)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_title()

    def fit_title(self):
        font = self.font()
        font.setPixelSize(26 if self.isChecked() else 17)
        font.setBold(self.isChecked())
        text = QFontMetrics(font).elidedText(self.accessibleName(), Qt.ElideRight, max(1, self.width() - 20))
        self.setText(text.replace("&", "&&"))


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
        self.profiles = {}
        self.picks = []
        self.pending_catalog = None
        self.key_loader = lambda: None
        self.motion = QVariantAnimation(self, duration=185)
        self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.motion.valueChanged.connect(lambda _: self.update())
        self.cover_rects = []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.selected = 0
        self.glow_clock = QElapsedTimer()
        self.glow_clock.start()
        self.glow_timer = QTimer(self, interval=42)
        self.glow_timer.timeout.connect(self.update)
        self.search = QLineEdit(placeholderText="Поиск по названию или автору…")
        self.search.textChanged.connect(self._filter_books)
        self.locations = {}
        self.counts = {}
        self.measuring = set()
        self.measure_timer = QTimer(self, singleShot=True, interval=160)
        self.measure_timer.timeout.connect(self._measure)
        self.progress_bar = QProgressBar(self, minimum=0, maximum=1000, textVisible=False)
        self.progress_bar.setFixedHeight(5)
        self.progress_bar.setStyleSheet(
            "QProgressBar {border:0;border-radius:2px;background:rgba(127,139,160,48)}"
        )
        self.progress = label("", size=14, muted=True)
        self.progress.setAlignment(Qt.AlignCenter)
        self.progress.setParent(self)
        self.sort = QComboBox()
        self.sort.setStyleSheet(
            "QComboBox {border-radius:17px;padding-left:18px;background:rgba(127,145,159,26);border:1px solid rgba(145,155,169,52)}"
        )
        self.sort.addItems(["По дате добавления", "По названию"])
        self.sort.currentIndexChanged.connect(self._filter_books)
        self.categories = label("Категории", size=21, bold=True)
        self._palette(theme)
        text_color = self.hint_color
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
        self.category_list.setStyleSheet("QScrollArea, QWidget {background: transparent}")
        self.category_list.viewport().setAutoFillBackground(False)
        category_content.setAutoFillBackground(False)
        self.add_category = button("+\nДобавить категорию", self.add_category_requested.emit)
        self.add_category.setStyleSheet(PANEL_ACTION_STYLE)
        self.add_category.setCursor(Qt.CursorShape.PointingHandCursor)
        self.right_title = label("Рекомендации", size=21, bold=True)
        self.recommendations_hint = label("Добавьте книгу, и мы предложим, что почитать дальше.", muted=True)
        self.recommendations_hint.setWordWrap(True)
        self.recommendations_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for hint in (self.categories_hint, self.recommendations_hint):
            hint.setStyleSheet(
                f"font-size: 16px; color: {text_color}; padding-bottom: 18px;"
                "border-bottom: 1px solid rgba(138, 148, 154, 95)"
            )
        self.add_link = button("+\nПерейти в хранилище", self.open_storage.emit)
        self.add_link.setStyleSheet(PANEL_ACTION_STYLE)
        self.add_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.recommendations_list = QScrollArea()
        self.recommendations_list.setWidgetResizable(True)
        self.recommendations_list.setFrameShape(QFrame.NoFrame)
        self.recommendations_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.recommendations_list.setStyleSheet(
            "QScrollArea, QWidget#shelf, QWidget#qt_scrollarea_viewport {background:transparent;border:0}"
        )
        shelf = QWidget(objectName="shelf")
        self.recommendations_list.setWidget(shelf)
        self.recommendations_list.viewport().setAutoFillBackground(False)
        shelf.setAutoFillBackground(False)
        self.recommendations_list.verticalScrollBar().setSingleStep(45)
        self.thumbnails = {}
        self.placeholders = {}
        self.loading_covers = set()
        self.cover_timer = QTimer(self, interval=450, singleShot=True)
        self.cover_timer.timeout.connect(self._load_covers)
        self.suggestions = []
        self.descriptions = []
        self.expanded_pick = None
        rows = QVBoxLayout(shelf)
        rows.setSpacing(12)
        rows.setContentsMargins(0, 0, 0, 0)
        for index in range(4):
            item = button("")
            item.setFixedSize(176, 260)
            item.setIconSize(QSize(168, 252))
            item.setCursor(Qt.PointingHandCursor)
            item.setStyleSheet(
                "QPushButton {padding:0;border:2px solid transparent;border-radius:12px;background:transparent}"
                "QPushButton:hover, QPushButton:focus {border-color:palette(highlight)}"
            )
            item.clicked.connect(lambda checked=False, n=index: self._details(n))
            rows.addWidget(item, alignment=Qt.AlignHCenter)
            self.suggestions.append(item)
            detail = QWidget()
            detail.setStyleSheet("background:transparent")
            box = QVBoxLayout(detail)
            box.setContentsMargins(8, 0, 8, 4)
            summary = label("", size=14, muted=True)
            summary.setWordWrap(True)
            box.addWidget(summary)
            link = button("Открыть на Литрес ↗", lambda checked=False, n=index: self._litres(n))
            link.setStyleSheet("font-size:14px; padding:5px")
            box.addWidget(link)
            detail.hide()
            self.descriptions.append((detail, summary))
            rows.addWidget(detail)
        rows.addStretch()
        self.more = button("", self._discover)
        self.more.setParent(self)
        self.more.setFixedSize(36, 36)
        self.more.setAccessibleName("Обновить рекомендации с Gemini")
        self.more.setStyleSheet("padding:0;border:none;background:rgba(127,145,159,28)")
        self.more.setToolTip("Отправить Gemini названия и анализ или короткие фрагменты до восьми книг")

        self.empty_title = label("В библиотеке пока нет книг", size=22, bold=True)
        self.empty_caption = label("Добавьте первую книгу, чтобы начать чтение.", muted=True)
        self.details = label("", size=22, bold=True)
        self.details.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.author = label("", size=15, muted=True)
        self.author.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.read_book = button("Читать", self._read_selected)
        for widget in (
            self.search,
            self.sort,
            self.categories,
            self.all_books,
            self.categories_hint,
            self.category_list,
            self.add_category,
            self.right_title,
            self.recommendations_hint,
            self.add_link,
            self.recommendations_list,
            self.empty_title,
            self.empty_caption,
            self.details,
            self.author,
            self.read_book,
        ):
            widget.setParent(self)
        self.change_theme(theme)
        self._refresh()

    def _palette(self, theme):
        light = THEMES[theme]["light"]
        text_color = "#55483e" if light else "#bcbcbc"
        active_color = "#3e3025" if light else "#f2f2f2"
        hover_bg = "rgba(0, 0, 0, 12)" if light else "rgba(255, 255, 255, 19)"
        self.category_button_style = (
            "QPushButton {background: rgba(138,149,162,15); text-align: left; border: none;"
            f"padding: 4px 8px; border-radius: 7px; font-size: 17px; color: {text_color}}}"
            f"QPushButton:hover, QPushButton:focus {{background: {hover_bg}; color: {active_color}}}"
            f"QPushButton:checked {{background: {hover_bg}; color: {active_color}; font-size: 26px; font-weight: bold}}"
        )
        self.hint_color = text_color

    def change_theme(self, theme):
        self.theme = theme
        decorate(self.more, "refresh", theme)
        self._palette(theme)
        self.all_books.setStyleSheet(self.category_button_style)
        for tab in self.category_buttons.values():
            tab.setStyleSheet(self.category_button_style)
        for hint in (self.categories_hint, self.recommendations_hint):
            hint.setStyleSheet(
                f"font-size:16px;color:{self.hint_color};padding-bottom:18px;"
                "border-bottom:1px solid rgba(138,148,154,95)"
            )
        for action in (self.add_link, self.add_category):
            action.setStyleSheet(
                PANEL_ACTION_STYLE
                if not THEMES[theme]["light"]
                else "background:transparent;border:none;color:#55483e"
            )
        self.update()

    def set_books(self, books):
        self.expanded_pick = None
        self.catalog = list(books)
        self.picks = suggestions(self.catalog, self.profiles)
        self.covers.clear()
        self._filter_books()

    def _miniature(self, title, author):
        key = title, author
        if key in self.thumbnails:
            return self.thumbnails[key]
        if key in self.placeholders:
            return self.placeholders[key]
        pix = QPixmap(336, 504)
        colors = ("#875055", "#326775", "#806447", "#595483", "#376353")
        pix.fill(QColor(colors[sum(map(ord, title)) % len(colors)]))
        painter = QPainter(pix)
        painter.setPen(QColor("#f6e3c1"))
        painter.drawRect(16, 16, 303, 471)
        painter.setFont(QFont("Serif", 30))
        painter.drawText(QRect(32, 55, 272, 260), Qt.AlignCenter | Qt.TextWordWrap, title)
        painter.drawLine(90, 325, 246, 325)
        painter.setFont(QFont("Serif", 17))
        painter.drawText(QRect(30, 338, 276, 112), Qt.AlignCenter | Qt.TextWordWrap, author)
        painter.end()
        self.placeholders[key] = QIcon(pix)
        return self.placeholders[key]

    def _load_covers(self):
        if not self.isVisible():
            return
        for title, author, _ in self.picks[:4]:
            key = title, author
            if key in self.thumbnails or key in self.loading_covers:
                continue
            self.loading_covers.add(key)
            task = GeminiTask(lambda pair=key: (pair, recommendation_cover(*pair)))
            task.signals.finished.connect(self._cover_ready)
            QThreadPool.globalInstance().start(task)

    @Slot(object, str)
    def _cover_ready(self, result, error):
        if not result:
            return
        key, data = result
        self.loading_covers.discard(key)
        pix = card_cover(data, 336, 504)
        if not pix.isNull():
            self.thumbnails[key] = QIcon(pix)
            for item, pick in zip(self.suggestions, self.picks):
                if tuple(pick[:2]) == key:
                    item.setIcon(self.thumbnails[key])

    def _suggest(self):
        keys = tuple((title, author) for title, author, _ in self.picks)
        if keys != getattr(self, "shown_keys", None):
            self.shown_keys = keys
            self.expanded_pick = None
            self.recommendations_list.verticalScrollBar().setValue(0)
            self.placeholders = {k: v for k, v in self.placeholders.items() if k in keys}
            self.thumbnails = {k: v for k, v in self.thumbnails.items() if k in keys}
            self.cover_timer.start()
        for i, item in enumerate(self.suggestions):
            item.setVisible(i < len(self.picks))
            if i < len(self.picks):
                title, author, reason = self.picks[i]
                item.setIcon(self._miniature(title, author))
                item.setAccessibleName(f"{title} — {author}")
                item.setToolTip(f"{title} — {author}\n{reason}")
                self.descriptions[i][1].setText(
                    f"{title} · {author}\n" + EDITIONS.get(title, ("", reason))[1][:220]
                )

    def _details(self, index):
        self.expanded_pick = None if self.expanded_pick == index else index
        self._position_widgets()
        if self.expanded_pick is not None:
            QTimer.singleShot(
                0,
                self,
                lambda: (
                    self.recommendations_list.ensureWidgetVisible(self.descriptions[index][0], 0, 12)
                    if self.expanded_pick == index
                    else None
                ),
            )

    def _litres(self, index):
        title, author, _ = self.picks[index]
        if getattr(self, "opening", False):
            return
        self.opening = True
        task = GeminiTask(resolve_edition, title, author)
        task.signals.finished.connect(self._open_edition)
        QThreadPool.globalInstance().start(task)

    @Slot(object, str)
    def _open_edition(self, url, error):
        self.opening = False
        if error or not url or not QDesktopServices.openUrl(QUrl(url)):
            QMessageBox.information(self, "Литрес", "Не удалось открыть страницу книги.")

    def _discover(self):
        try:
            key = self.key_loader()
        except (ValueError, OSError, sqlite3.Error):
            key = None
        if not key:
            QMessageBox.information(self, "Рекомендации", "Добавьте ключ Gemini в настройках.")
            return
        self.pending_catalog = self.catalog
        self.more.setEnabled(False)
        self.more.setToolTip("Gemini подбирает новые книги…")
        self.right_title.setText("Подбираем…")
        task = GeminiTask(discover, self.catalog, self.profiles, key, [t for t, *_ in self.picks])
        task.signals.finished.connect(self._discovered)
        QThreadPool.globalInstance().start(task)

    @Slot(object, str)
    def _discovered(self, result, error):
        self.more.setEnabled(True)
        self.more.setToolTip("Обновить рекомендации с Gemini")
        self.right_title.setText("Рекомендации")
        if self.pending_catalog == self.catalog:
            if error:
                QMessageBox.information(self, "Рекомендации", error)
            else:
                self.expanded_pick = None
                self.recommendations_list.verticalScrollBar().setValue(0)
                self.picks = result
                self._suggest()
                self._position_widgets()
        self.pending_catalog = None

    def step_category(self, direction):
        ids = [None, *self.category_titles]
        self._select_category(ids[(ids.index(self.category_id) + direction) % len(ids)])
        if self.category_id is not None:
            self.category_list.ensureWidgetVisible(self.category_buttons[self.category_id])

    def mousePressEvent(self, event):
        self.setFocus()
        if event.button() == Qt.LeftButton:
            for rect, index in reversed(self.cover_rects):
                if rect.contains(event.position().toPoint()) and index < len(self.books):
                    if index == self.selected:
                        self._read_selected()
                    else:
                        self._step(index - self.selected)
                    return
        super().mousePressEvent(event)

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
            layout.addWidget(label("└" if category_id == list(self.category_titles)[-1] else "├", muted=True))
            title = LibraryCategory(category_title)
            title.clicked.connect(lambda checked=False, id_=category_id: self._select_category(id_))
            title.setStyleSheet(self.category_button_style)
            self.category_buttons[category_id] = title
            remove = button(
                "×", lambda checked=False, id_=category_id: self.delete_category_requested.emit(id_)
            )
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
            tab.fit_title()
            self.category_remove_buttons[id_].setVisible(id_ != category_id)
            if tab.isChecked():
                self.category_list.ensureWidgetVisible(tab, 0, 4)
        self._filter_books()

    def _filter_books(self):
        category = self.category_titles.get(self.category_id)
        query = self.search.text().strip().casefold()
        self.books = [
            book
            for book in self.catalog
            if (category is None or book.category_title == category)
            and (query in book.title.casefold() or query in book.author.casefold())
        ]
        self.books.sort(
            key=(lambda book: book.title.casefold()) if self.sort.currentIndex() else (lambda book: book.id)
        )
        self.motion.stop()
        self.selected = 0
        self._refresh()

    def _step(self, direction):
        old = self.selected
        self.selected = max(0, min(self.selected + direction, len(self.books) - 1))
        if old != self.selected:
            start = (
                self.motion.currentValue() if self.motion.state() == QVariantAnimation.Running else float(old)
            )
            self.motion.stop()
            self.motion.setStartValue(start)
            self.motion.setEndValue(float(self.selected))
            self.motion.start()
        self._refresh()

    def _read_selected(self):
        if self.books:
            self.read_requested.emit(self.books[self.selected])

    def _identity(self, book):
        return (book.id, book.file_path, self.width(), self.height(), self.font().toString())

    def _measure(self):
        if not self.books or not self.isVisible():
            return
        book = self.books[self.selected]
        identity = self._identity(book)
        if not book.file_path or identity in self.counts or identity in self.measuring:
            return
        template = BookReader(self, f"{book.title}   ·   {book.author}")
        template.pages.hide()
        template.toggle.hide()
        template.ensurePolished()
        template.resize(self.size())
        template.layout().activate()
        size = template.text.contentsRect().size()
        self.measuring.add(identity)
        task = GeminiTask(measure_pages, identity, template.text.font(), size.width() - 48, size.height() - 48)
        template.release()
        task.signals.finished.connect(self._measured)
        QThreadPool.globalInstance().start(task)

    @Slot(object, str)
    def _measured(self, result, error):
        if not result:
            return
        identity, pages = result
        self.measuring.discard(identity)
        self.counts[identity] = pages
        if self.books and self._identity(self.books[self.selected]) == identity:
            self.update_progress()

    def update_progress(self):
        self.progress.setVisible(bool(self.books))
        self.progress_bar.setVisible(bool(self.books))
        if not self.books:
            return
        book = self.books[self.selected]
        location = self.locations.get(book.id)
        total = self.counts.get(self._identity(book))
        if total is None and book.file_path:
            self.measure_timer.start()
        fraction = location[2] / location[3] if location and location[3] else 0
        self.progress_bar.setValue(round(fraction * 1000))
        if total is None and location:
            total = location[3]
        if not total:
            self.progress.setText(
                "Считаем страницы…" if total is None and book.file_path else "Нет данных о страницах"
            )
            return
        if not location:
            self.progress.setText(f"Всего страниц — {total}    ·    0%")
            return
        page = max(1, round(fraction * total))
        self.progress.setText(f"Стр. {page} из {total}    ·    {fraction:.0%}")

    def _refresh(self):
        has_books = bool(self.books)
        has_catalog = bool(self.catalog)
        has_categories = bool(self.category_titles)
        self.search.setVisible(has_catalog)
        self.sort.setVisible(has_catalog)
        self.right_title.setVisible(has_catalog)
        self.more.setVisible(has_catalog)
        self.recommendations_hint.setVisible(not has_catalog)
        self.add_link.setVisible(not has_catalog)
        self.recommendations_list.setVisible(has_catalog)
        self._suggest()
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
        if has_books:
            book = self.books[self.selected]
            self.author.setText(short_author(book.author))
            self.author.setToolTip(book.author)
            self.details.setText(book.title)
        self.update_progress()
        self._position_widgets()
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_widgets()
        self.update_progress()

    def showEvent(self, event):
        super().showEvent(event)
        self.cover_timer.start()
        self.glow_timer.start()
        self.update_progress()

    def hideEvent(self, event):
        self.cover_timer.stop()
        self.glow_timer.stop()
        super().hideEvent(event)

    def _position_widgets(self):
        width = self.width()
        mid = width // 2
        self.search.setGeometry(28, 29, max(200, width - 352), 43)
        self.sort.setGeometry(width - 308, 29, 280, 43)
        self.categories.setGeometry(40, 111, 210, 36)
        self.all_books.setGeometry(40, 158, 250, 48)
        hint_y = 111
        self.categories_hint.setGeometry(44, hint_y, 250, 78)
        action_y = (self.height() - 126) // 2
        has_sidebar = bool(self.catalog or self.category_titles)
        if has_sidebar:
            action_y = min(max(action_y, 390), self.height() - 105)
        self.add_category.setGeometry(40, action_y, 258, 98 if has_sidebar else 126)
        list_y = 212
        self.category_list.setGeometry(44, list_y, 250, max(0, action_y - list_y))
        self.right_title.setGeometry(width - 290, 111, 215, 36)
        self.more.move(width - 78, 111)
        self.recommendations_hint.setGeometry(width - 290, hint_y, 250, 78)
        self.add_link.setGeometry(width - 294, (self.height() - 126) // 2, 258, 126)
        available = self.height() - 160
        for i, item in enumerate(self.suggestions):
            item.setVisible(i < len(self.picks))
            self.descriptions[i][0].setVisible(i == self.expanded_pick)
        self.recommendations_list.setGeometry(width - 290, 155, 250, available)
        for widget, y in ((self.empty_title, -28), (self.empty_caption, 13)):
            widget.setGeometry(mid - 330, self.height() // 2 + y, 660, 35)
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info_y = self._cover_height() + 144
        self.author.setGeometry(mid - 280, info_y, 560, 25)
        self.details.setGeometry(mid - 280, info_y + 27, 560, 42)
        self.progress.setGeometry(mid - 315, info_y + 65, 630, 25)
        self.progress_bar.setGeometry(mid - 116, info_y + 91, 232, 5)
        self.read_book.setGeometry(mid - 84, info_y + 110, 168, 42)

    def _cover_height(self):
        return max(105, min(480, self.height() - 310, round(self.width() * 0.255)))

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

        self.cover_rects.clear()
        colors = ("#791b3a", "#155e75", "#44306b", "#284d58", "#532867")
        visual = (
            self.motion.currentValue() if self.motion.state() == QVariantAnimation.Running else self.selected
        )
        for i in range(max(0, int(visual) - 2), min(len(self.books), int(visual) + 4)):
            offset = i - visual
            scale = 1 - 0.19 * min(abs(offset), 1) - 0.11 * max(0, abs(offset) - 1)
            w = round(self._cover_height() * scale * 2 / 3)
            h = w * 3 // 2
            spacing = min(width * 0.168, 330)
            x = round(center + offset * spacing - w / 2)
            y = 108 + (self._cover_height() - h) // 2
            self.cover_rects.append((QRect(x, y, w, h), i))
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

        painter.setPen(QColor(135, 150, 175, 54))
        painter.drawLine(30, 88, width - 30, 88)
        for x, direction in ((0, 1), (width, -1)):
            span = round(width * 0.296)
            fade = QLinearGradient(x, 0, x + direction * span, 0)
            edge = QColor(palette["bg"])
            fade.setColorAt(0, edge)
            fade.setColorAt(0.39, edge)
            edge.setAlpha(234)
            fade.setColorAt(0.50, edge)
            edge.setAlpha(132)
            fade.setColorAt(0.65, edge)
            edge.setAlpha(28)
            fade.setColorAt(0.84, edge)
            edge.setAlpha(0)
            fade.setColorAt(1, edge)
            painter.fillRect(x if direction == 1 else x - span, 90, span, height - 90, fade)
