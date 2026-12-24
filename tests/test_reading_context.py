import json
import sqlite3

import pytest

from data import chat, gemini_client
from data.reading_context import narrative_start, reading_context
from db.connection import init_db
from db.CRUD.ai_history import AiHistoryRepository
from db.CRUD.books import BookRepository


def database():
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    init_db(db)
    db.executemany("INSERT INTO users VALUES (?, ?, 'Имя', 'hash')", [(1, "a@b.org"), (2, "c@d.org")])
    return db


def test_duplicates_by_path_or_metadata_are_private(tmp_path):
    db = database()
    repo = BookRepository(db, 1)
    path = str(tmp_path / "book.epub")
    repo.add("Мой дом", "Автор", file_path=path)
    with pytest.raises(ValueError):
        repo.add("Другая", "Другой", file_path=path)
    with pytest.raises(ValueError):
        repo.add("МОЙ   дом", "автор")
    BookRepository(db, 2).add("Мой дом", "Автор", file_path=path)
    db.close()


def test_reader_skips_front_matter_but_keeps_exact_bookmarks():
    parts = ["Название", "Серия", "Очерк" * 800, "Часть первая\n" + "Текст " * 120]
    assert narrative_start(parts) == 3
    assert narrative_start([]) == 0
    db = database()
    repo = BookRepository(db, 1)
    book = repo.add("Книга", "Автор")
    assert repo.reading_position(book, default=None) is None
    repo.save_reading_position(book, 0)
    assert repo.reading_position(book, default=None) == 0
    db.close()


def test_question_and_illustration_use_selected_scene(monkeypatch):
    parts = ["Холодный огарок", "Здесь огарок свечи.", "Секрет развязки"]
    source = ("Маяк", "Автор", 2, parts, 1, 6, 12)
    context = reading_context(parts, 1, 6, 12, "Что это?")
    assert context["selection"] == "огарок"
    assert context["related"] == [parts[0]]
    monkeypatch.setattr(chat, "generate_text", lambda key, payload: payload)
    prompt = chat.reply("Что это?", [], [], "key", source)
    book = json.loads(prompt["contents"][-1]["parts"][0]["text"])["book"]
    assert book["nearby"] == parts[1] and book["title"] == "Маяк"
    monkeypatch.setattr(chat, "generate_image", lambda key, prompt: prompt)
    illustration = chat.reply("Нарисуй сцену", [], [], "key", source)
    assert "огарок" in illustration and parts[2] not in illustration


def test_image_model_and_history_isolation(monkeypatch):
    def request(url, key, deadline, payload=None, **kwargs):
        if payload is None:
            return {
                "models": [
                    {"name": "models/gemini-flash-image", "supportedGenerationMethods": ["generateContent"]}
                ]
            }
        assert "IMAGE" in payload["generationConfig"]["responseModalities"]
        return {
            "candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": "YWJj"}}]}}]
        }

    monkeypatch.setattr(gemini_client, "_request", request)
    _, _, image = gemini_client.generate_image("key", "Сцена")
    db = database()
    repo = BookRepository(db, 1)
    book_id = repo.add("Книга", "Автор")
    history = AiHistoryRepository(db, 1)
    history.add("chat", "Сцена", "Ответ", book_id=book_id, image=image)
    assert not history.messages()
    assert not AiHistoryRepository(db, 2).messages(all_books=True)
    assert history.messages(all_books=True)[0][4] == b"abc"
    assert history.messages(book_id)[0][4] is None
    repo.delete(book_id)
    assert not history.messages()
    db.close()


def test_discovery_excludes_library_and_repeats(monkeypatch):
    from data import discovery
    from db.models import Book

    books = [Book(1, "Идиот", "Достоевский", "Роман")]
    assert "Идиот" not in [title for title, *_ in discovery.suggestions(books, {})]
    results = [dict(title=title, author="Автор", reason="Общая тема") for title in ("«идиот»", "Дом", "ДОМ")]
    monkeypatch.setattr(discovery, "ask_for_json", lambda *args: (results, "mock"))
    assert discovery.discover(books, {}, "mock") == [("Дом", "Автор", "Общая тема")]


def test_book_note_is_linked_only_to_own_book():
    from db.CRUD.notebooks import NotebookRepository

    db = database()
    book_id = BookRepository(db, 1).add("Маяк", "Автор")
    notes = NotebookRepository(db, 1)
    other = NotebookRepository(db, 2)
    note = notes.add("Мысль", "Цитата", book_id, (1, 23, "Цитата"))
    assert notes.links()[note] == (book_id, 1, 23, "Цитата")
    assert not other.links()
    with pytest.raises(ValueError):
        other.add("Чужая", "Текст", book_id)
    assert not other.list()
    db.close()


def test_edition_matches_both_author_and_text_format(monkeypatch):
    from data import litres_cover

    html = "".join(
        f'<div data-art-id="1"><a data-testid="art__title" href="{path}">Остров</a>'
        f'<a data-testid="art__authorName--link">{author}</a></div>'
        for path, author in [
            ("/audiobook/one/audio-1/", "Павел Иванов"),
            ("/book/two/other-2/", "Иван Смирнов"),
            ("/book/three/edition-3/", "Павел Иванов"),
        ]
    )
    monkeypatch.setattr(litres_cover, "_read_litres", lambda *_: html)
    resolve = litres_cover.resolve_edition.__wrapped__
    assert resolve("Остров", "Павел Иванов").endswith("/book/three/edition-3/")
    assert "/search/" in resolve("Остров", "Игорь Петров")


def test_reading_threshold_and_gaps_across_relaunch():
    from db.CRUD.reading_sessions import ReadingSessionRepository

    db = database()
    books = BookRepository(db, 1)
    book = books.add("Солярис", "С. Лем")
    sessions = ReadingSessionRepository(db, 1)
    sessions.add(book, 100, 70, 3)
    assert not sessions.list()
    init_db(db)
    sessions = ReadingSessionRepository(db, 1)
    sessions.add(book, 230, 50, 1)
    sessions.add(book, 355, 15, 1)
    assert [(s.started_at, s.seconds) for s in sessions.list()] == [(100, 135)]
    sessions.add(book, 491, 121, 1)
    assert [s.seconds for s in sessions.list()] == [121, 135]
    assert not ReadingSessionRepository(db, 2).list()


def test_translation_keeps_exact_quotes(monkeypatch):
    from data import book_analysis

    profile = dict(
        summary="The novel is about guilt.",
        topics=["Guilt"],
        difficulty="High",
        limitations="Limited sample",
        evidence=[dict(quote="Original", reason="A confession")],
    )
    monkeypatch.setattr(
        book_analysis,
        "ask_for_json",
        lambda *_: (["Роман о вине.", "Сложная книга", "Отрывок", "Вина", "Признание"], "mock"),
    )
    translated = book_analysis.russian_profile(profile, "test")
    assert translated["evidence"] == [{"quote": "Original", "reason": "Признание"}]
    assert not book_analysis.needs_translation(translated)


def test_reflections_are_grouped_by_book_and_topic():
    from db.CRUD.notebooks import NotebookRepository

    db = database()
    notes = NotebookRepository(db, 1)
    books = BookRepository(db, 1)
    a, b = books.add("А", "Автор"), books.add("Б", "Автор")
    note = notes.reflect("Совесть", "Один", a)
    assert notes.reflect("совесть", "Два", a) == note
    assert notes.reflect("Совесть", "Три", b) != note
    assert notes.get(note).body == "Один\n\nДва"
    assert not notes.delete_bookmark(note)
    assert not NotebookRepository(db, 2).list()
