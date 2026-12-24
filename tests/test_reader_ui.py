import os
import sqlite3

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtGui import QPainter, QPdfWriter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from data import app_settings, gemini_settings
from db.connection import init_db
from db.CRUD.books import BookRepository
from db.CRUD.users import UserRepository
from ui.catalog import chat
from ui.catalog.reader import BookReader
from ui.main_window import _create_catalog_window


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("ui.catalog.library.recommendation_cover", lambda *_: None)
    monkeypatch.setattr(gemini_settings, "LEGACY_KEY_PATH", tmp_path / "absent")
    monkeypatch.setattr(app_settings, "SETTINGS_PATH", tmp_path / "settings.json")
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    init_db(db)
    db.execute("INSERT INTO users VALUES (1, 'test@example.org', 'Имя', 'hash')")
    repo = BookRepository(db, 1)
    path = tmp_path / "book.fb2"
    path.write_text(
        "<FictionBook><body><section><p>Титул</p></section>"
        "<section><p>Часть первая</p><p>"
        + "Маяк у моря. " * 100
        + "</p></section><section><p>Финал</p></section></body></FictionBook>",
        encoding="utf-8",
    )
    repo.add("Маяк", "Автор", category_title="Роман", file_path=str(path))
    repo.add("Порт", "Другой автор", category_title="Роман")
    window = _create_catalog_window(db, "amoled", UserRepository(db), 1)
    window.show()
    app.processEvents()
    yield window
    window.close()
    window.deleteLater()
    app.processEvents()
    db.close()


def test_library_keys_reader_chat_and_resume(catalog, monkeypatch):
    w = catalog
    w.library.setFocus()
    QTest.keyClick(w.library, Qt.Key_D)
    assert w.library.selected == 1
    QTest.keyClick(w.library, Qt.Key_S)
    assert w.library.category_id is not None
    QApplication.processEvents()
    QTest.mouseClick(w.library, Qt.LeftButton, pos=w.library.cover_rects[1][0].center())
    assert w.library.selected == 1
    assert not {"Порт", "Маяк"}.intersection(row[0] for row in w.library.picks)
    w.library._step(-1)
    assert w.library.selected == 0
    w.library._read_selected()
    assert w.reader.index == 1 and w.reader.text.find("Маяк")
    w.chat.key_loader = lambda: "mock"
    received = []

    def reply(question, books, previous, key, source):
        _, _, _, parts, index, start, end = source
        received.append(parts[index][start:end])
        return "Объяснение", "mock"

    monkeypatch.setattr(chat, "reply", reply)
    w.message.setText("Объясни")
    w.send.click()
    QThreadPool.globalInstance().waitForDone()
    QApplication.processEvents()
    assert received == ["Маяк"]
    assert w.panel.isVisible() and w.stack.currentWidget() == w.reader
    assert w.chat.history.messages(1)[0][2] == "Объяснение"
    w.reader._move(1)
    w.close_reader()
    w.library._read_selected()
    assert w.reader.index == 2


def test_pdf_text_and_long_chat(catalog, tmp_path):
    path = tmp_path / "sample.pdf"
    pdf = QPdfWriter(str(path))
    painter = QPainter(pdf)
    painter.drawText(200, 500, "Test PDF")
    painter.end()
    del pdf
    reader = BookReader(catalog, "PDF")
    reader.load(path)
    reader._toggle()
    assert reader.text.find("Test")
    reader.release()
    for i in range(63):
        catalog.chat._append(f"Запрос {i}", "Ответ " * 50)
    catalog.set_panel(True)
    QApplication.processEvents()
    assert catalog.stack.currentWidget() == catalog.library
    assert catalog.chat.thread.verticalScrollBar().maximum() > 0
    catalog.show_screen("Чат")
    assert catalog.chat.parentWidget() == catalog.screens["Чат"]


def test_keys_theme_slider_and_quote(catalog):
    from PySide6.QtCore import QPoint

    from ui.catalog.shortcuts import JumpSlider

    w = catalog
    w.show_screen("Настройки")
    settings = w.screens["Настройки"]
    key = settings.key_buttons["next_book"]
    key.click()
    QTest.keyClick(key, Qt.Key_K, Qt.ControlModifier)
    assert app_settings.load_settings()["shortcuts"]["next_book"] == "Ctrl+K"
    slider = settings.findChild(JumpSlider)
    QTest.mouseClick(slider, Qt.LeftButton, pos=QPoint(slider.width() - 3, 6))
    assert app_settings.load_settings()["font_size"] == 20
    settings.theme_buttons.buttons()[6].click()
    assert w.theme == "cream" and w.library.theme == "cream"
    w.show_library()
    QTest.keyClick(w.library, Qt.Key_K, Qt.ControlModifier)
    assert w.library.selected == 1
    w.library._step(-1)
    w.library._read_selected()
    assert not w.reader.previous.isEnabled()
    assert w.reader.text.find("Маяк")
    assert w.quote.isVisible() and "Маяк" in w.quote.text()
    QTest.keyClick(w.reader.text, Qt.Key_Right)
    assert w.reader.index == 2 and not w.quote.isVisible()


def test_custom_criteria_and_expert_workflow(catalog):
    from PySide6.QtWidgets import QTableWidgetItem

    w = catalog
    w.show_screen("Экспертная оценка")
    page = w.comparison

    def assert_summary_rows():
        grid = page.result_grid
        cells = [grid.getItemPosition(i)[:2] for i in range(grid.count())]
        assert len(cells) == len(set(cells))
        total_row = max(page.lines.values())
        assert grid.itemAtPosition(total_row, 0).widget() is page.total_label
        for column, (total, bar) in enumerate(zip(page.totals, page.bars), start=1):
            assert grid.itemAtPosition(total_row, column).widget() is total
            assert grid.itemAtPosition(total_row + 1, column).widget() is bar

    assert_summary_rows()
    page.custom.setText("Атмосфера")
    page._custom()
    assert_summary_rows()
    page.weights["Тема"].setValue(50)
    assert page.weights["Лёгкость"].value() == 25
    for index, row in enumerate(page.scores):
        for score in row.values():
            score.setValue(6 + index)
    assert "Порт" in page.result.text()
    page._remove("Атмосфера")
    assert len(page.weights) == 2
    assert_summary_rows()
    e = w.evaluation.widget(1)
    e.title.setText("Моя сессия")
    e._pick(1)
    e._pick(2)
    e.lists["alternatives"].appendPlainText("Дюна")
    e.next.click()
    assert e.step == 1
    e.equal.click()
    assert e.step == 2
    for i in range(3):
        for j in range(12):
            e.scores.setItem(j, i, QTableWidgetItem(str(9 - j // 4)))
    e.next.click()
    assert e.step == 3 and e.result["leaders"] == ["Маяк"]
    e.save.click()
    assert e.session_id
    e._new()
    e.sessions.setCurrentIndex(1)
    e._load()
    assert e.step == 3 and e.result["leaders"] == ["Маяк"]


def test_bookmarks_notes_overlay_and_pagination(catalog, tmp_path):
    w = catalog
    path = tmp_path / "book.fb2"
    path.write_text(
        "<FictionBook><body><section><p>Титул</p></section>"
        "<section><p>Часть первая</p><p>"
        + "Маяк у моря. " * 1800
        + "</p></section></body><body name='notes'><section><p>Сноска</p></section></body></FictionBook>",
        encoding="utf-8",
    )
    w.library._read_selected()
    QApplication.processEvents()
    r = w.reader
    assert r.parts[-1].endswith("моря.") and len(r.breakpoints) > 3
    r.jump(2)
    assert r.text.find("Маяк")
    QTest.keyClick(r.text, Qt.Key_B, Qt.ControlModifier)
    assert len(r.bookmarks) == 1
    position = r.index, r.offset
    notes = w.screens["Блокноты"]
    assert notes.preview.toPlainText() == "Маяк"
    before = r.size(), r.number, r.text.toPlainText()
    w.message.setText("Добавь в блокнот")
    w.send.click()
    QApplication.processEvents()
    assert w.panel.isVisible() and (r.size(), r.number, r.text.toPlainText()) == before
    assert len(notes.repository.links()) == 2
    assert w.panel.geometry().intersects(w.stack.geometry())
    w.close_reader()
    w.library._read_selected()
    assert len(w.reader.bookmarks) == 1
    assert (w.reader.index, w.reader.offset) == position
    w.resize(1920, 1080)
    QApplication.processEvents()
    w.reader.reflow()
    assert w.reader.page_for(*position) == w.reader.number
    assert w.reader.text.verticalScrollBar().maximum() == 0


def test_automatic_analysis_and_personal_response(catalog, monkeypatch):
    from ui.catalog import book_analysis

    w = catalog
    analysis = w.screens["ИИ"].widget(0)
    analysis.key_loader = lambda: "mock"
    monkeypatch.setattr(
        book_analysis,
        "analyze_book",
        lambda *_: {
            "summary": "История маяка.",
            "topics": ["Память"],
            "difficulty": "Легко",
            "evidence": [],
            "fragment_count": 1,
            "model": "test",
            "limitations": "",
            "length": "1000",
        },
    )
    analysis.enqueue(1)
    QThreadPool.globalInstance().waitForDone()
    QApplication.processEvents()
    assert "История маяка." in analysis.output.toPlainText()
    w.chat.history.add("chat", "Мне нравится образ моря", "Ответ", book_id=1)
    w.chat.saved.emit()
    assert "Мне нравится образ моря" in analysis.output.toPlainText()
    analysis.choice.setCurrentIndex(1)
    assert "образ моря" not in analysis.output.toPlainText()


def test_prefetch_preserves_order_and_edits(catalog, monkeypatch):
    from data.book_import import BookPreview
    from ui.catalog import storage

    calls = []

    def suggest(preview, *_):
        calls.append(preview.title)
        return {"title": preview.title + "!", "author": "Автор", "genre": preview.title}

    monkeypatch.setattr(storage, "read_book_preview", lambda path: BookPreview(path.stem, "Автор"))
    monkeypatch.setattr(storage, "find_litres_cover", lambda *_: None)
    monkeypatch.setattr(storage, "suggest_book_details", suggest)
    dialog = storage.AddBookDialog(catalog, lambda: "test")
    dialog.load_batch(["1.fb2", "2.epub", "3.pdf", "2.epub"])
    dialog.title_input.selectAll()
    QTest.keyClicks(dialog.title_input, "manual")
    for _ in range(50):
        if not dialog.pending_files:
            break
        QTest.qWait(10)
    assert dialog.pool.waitForDone(3000)
    QApplication.processEvents()
    assert sorted(calls) == ["1", "2", "3"]
    assert dialog.title_input.text() == "manual"
    for title in ("2", "3"):
        dialog.next_file()
        assert dialog.title_input.text() == title + "!"
        assert dialog.category_input.currentText() == title
        assert dialog.submit.isEnabled()
    assert not dialog.queue and len(calls) == 3
    dialog.reject()


def test_count_before_reading_and_reopen_quote(catalog):
    w = catalog
    w.library._measure()
    QThreadPool.globalInstance().waitForDone()
    QApplication.processEvents()
    count = w.library.counts[w.library._identity(w.library.books[0])]
    assert count and "0%" in w.library.progress.text()
    w.library._read_selected()
    QApplication.processEvents()
    r = w.reader
    assert count == len(r.breakpoints)
    assert r.text.find("моря")
    r.save_quote.click()
    number = r.number
    r.jump(len(r.breakpoints) - 1)
    w.close_reader()
    w.show_screen("Блокноты")
    w.screens["Блокноты"].go_to.click()
    QApplication.processEvents()
    assert w.reader.number == number
    assert w.reader.text.textCursor().selectedText() == "моря"


def test_week_only_shows_reading_days(catalog, monkeypatch):
    from datetime import date, timedelta

    from ui.catalog import reading_activity

    page = catalog.screens["Статистика"]
    today = date.today()
    days = [(today - timedelta(days=i), 180 if i in (0, 4) else 0) for i in range(30)]
    monkeypatch.setattr(reading_activity, "daily_reading", lambda *_: days)
    page.refresh()
    assert [cell[2].text() for cell in page.bars] == [
        days[4][0].strftime("%d.%m"),
        today.strftime("%d.%m"),
        "",
        "",
        "",
        "",
        "",
    ]


def test_chat_shows_question_once_and_resets_selection(catalog, monkeypatch):
    from json import dumps

    w = catalog
    w.library._read_selected()
    QApplication.processEvents()
    assert w.reader.text.find("Маяк")
    assert w.quote.y() >= w.stack.geometry().bottom()
    w.chat.key_loader = lambda: "mock"
    selected = []

    def answer(question, books, previous, key, source, *, topics=()):
        assert list(topics) == (["Долг"] if selected else [])
        _, _, _, parts, index, start, end = source
        selected.append(parts[index][start:end])
        return dumps(dict(answer="Мысль " * 500, topic="Долг", reflection="Размышление о долге")), "fake"

    monkeypatch.setattr(chat, "reply", answer)
    for question in ("В чём смысл?", "Что дальше?"):
        w.message.setText(question)
        w.send.click()
        assert w.chat.bubbles[-1].toPlainText().endswith(question)
        assert not w.quote.isVisible()
        QThreadPool.globalInstance().waitForDone()
        QTest.qWait(220)
        bar = w.chat.thread.verticalScrollBar()
        assert bar.value() == bar.maximum()
        assert not w.chat.bubbles[-1].verticalScrollBar().maximum()
    assert selected == ["Маяк", ""]
    assert len(w.chat.bubbles) == 4
    assert w.chat.bubbles[2].toPlainText() == "Что дальше?"
    assert len(w.screens["Блокноты"].repository.list()) == 1


def test_click_covers_and_remove_bookmark(catalog, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from ui.catalog.storage import BookCard

    w = catalog
    w.show_storage()
    QApplication.processEvents()
    card = next(c for c in w.storage.findChildren(BookCard) if c.book.id == 1 and c.isVisible())
    QTest.mouseClick(card, Qt.LeftButton)
    assert w.reader.text.find("Маяк")
    w.reader.save_quote.click()
    assert w.reader.text.extraSelections()
    w.show_screen("Блокноты")
    notes = w.screens["Блокноты"]
    assert notes.isVisible() and w.navigation_buttons["Хранилище"].isChecked()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    notes.remove.click()
    assert not w.reader.bookmarks and not w.reader.text.extraSelections()
    w.close_reader()
    w.show_library()
    QTest.qWait(220)
    rect = next(rect for rect, i in w.library.cover_rects if i == w.library.selected)
    QTest.mouseClick(w.library, Qt.LeftButton, pos=rect.center())
    assert w.reader and not w.reader.bookmarks


def test_icon_and_generated_note_title(catalog, monkeypatch):
    from ui.catalog import notebooks
    from ui.catalog.icons import app_icon

    image = app_icon().pixmap(64, 64).toImage()
    assert not image.isNull() and image.pixelColor(32, 32).alpha() > 0
    notes = catalog.screens["Блокноты"]
    notes.key_loader = lambda: "mock"
    monkeypatch.setattr(notebooks, "short_title", lambda *_: "Выбор героя")
    notes.store("Исходное название", "Цитата", 1, (1, 0, "Цитата"))
    QThreadPool.globalInstance().waitForDone()
    QApplication.processEvents()
    assert notes.preview_title.text() == "Выбор героя"
    assert notes.preview.toPlainText() == "Цитата"
    assert notes.link == (1, 1, 0, "Цитата")


def test_storage_graph_and_links(catalog):
    w = catalog
    notes = w.screens["Блокноты"]
    first = notes.repository.add("Выбор", "Заметка о герое", 1)
    second = notes.repository.add("Финал", "См. [[Выбор]]", 2)
    notes._refresh()
    w.show_storage()
    row = w.storage.category_row
    assert [row.itemAt(i).widget().text() for i in range(2)] == ["Блокноты", "Все книги"]
    row.itemAt(0).widget().click()
    QApplication.processEvents()
    graph = notes.graph
    assert graph.isVisible() and not w.storage.scroll.isVisible()
    assert (second, first) in graph.edges
    assert (("book", 1), first) in graph.edges
    QTest.mouseClick(graph, Qt.LeftButton, pos=graph.point(first).toPoint())
    assert notes.preview.toPlainText() == "Заметка о герое"
    notes.switch.click()
    assert notes.notes.isVisible() and not graph.isVisible()
    notes.switch.click()
    notes.group.setCurrentIndex(notes.group.findData(2))
    assert first not in graph.nodes and second in graph.nodes
    row.itemAt(1).widget().click()
    assert not graph.isVisible() and w.storage.scroll.isVisible()


def test_recommendations_scroll_and_expand(catalog):
    library = catalog.library
    for size in [(1600, 900), (1920, 1080)]:
        catalog.resize(*size)
        QTest.qWait(60)
        area = library.recommendations_list
        bar = area.verticalScrollBar()
        assert bar.maximum() > 0
        assert len(library.suggestions) == 4
        assert all(not b.icon().isNull() and b.iconSize().height() >= 220 for b in library.suggestions)
        bar.setValue(bar.maximum())
        last = library.suggestions[-1]
        assert area.viewport().rect().contains(last.mapTo(area.viewport(), last.rect().center()))
        last.click()
        QTest.qWait(60)
        assert library.descriptions[-1][0].isVisible()
        last.click()


def test_storage_labels_fit_when_selected_and_scrolled(catalog):
    from types import SimpleNamespace

    from ui.styles import apply_theme

    app = QApplication.instance()
    old_style, old_palette = app.styleSheet(), app.palette()
    storage = catalog.storage
    catalog.show_storage()
    storage.set_categories([SimpleNamespace(id=i, title=f"Категория книг №{i} & рассказы") for i in range(12)])
    try:
        for size in (14, 16, 18, 20):
            apply_theme(app, "navy", size, "Roboto")
            for current in ("notes", "all", None, 4):
                storage.select(current)
                QTest.qWait(25)
                tab = storage.category_buttons.checkedButton()
                assert tab.category_id == current
                assert tab.width() >= tab.fontMetrics().horizontalAdvance(tab.accessibleName()) + 34
                assert tab.height() >= tab.fontMetrics().height() + 14
                view = storage.category_scroll.viewport()
                assert view.rect().contains(tab.mapTo(view, tab.rect().topLeft()))
                assert view.rect().contains(tab.mapTo(view, tab.rect().bottomRight()))
    finally:
        app.setPalette(old_palette)
        app.setStyleSheet(old_style)
