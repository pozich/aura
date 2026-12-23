import json
import sqlite3

from data import chat
from db.connection import init_db
from db.CRUD.ai_history import AiHistoryRepository
from db.CRUD.books import BookRepository
from db.models import Book


def test_history_survives_migration_and_filters_by_owner_kind_and_text(tmp_path):
    path = tmp_path / "aura.db"
    db = sqlite3.connect(path)
    init_db(db)
    db.execute("DROP TABLE ai_history")
    db.executemany("INSERT INTO users VALUES (?, ?, 'Имя', 'hash')", [(1, "a@b.org"), (2, "c@d.org")])
    db.commit()
    init_db(db)
    history = AiHistoryRepository(db, 1)
    history.add("chat", "Космос", "Станция на орбите")
    history.add("analysis", "Сад", "Природа")
    AiHistoryRepository(db, 2).add("chat", "Космос", "Личная запись")
    db.close()
    db = sqlite3.connect(path)
    init_db(db)
    history = AiHistoryRepository(db, 1)
    assert [row[1] for row in history.list()] == ["Сад", "Космос"]
    assert [row[2] for row in history.list("chat", "орБИте")] == ["Станция на орбите"]
    assert history.list("analysis", "космос") == []
    db.close()


def test_chat_uses_ordered_context_and_only_catalog_metadata(monkeypatch):
    book = Book(1, "Маяк", "Автор", "Роман", b"cover", "/private/path")
    previous = [("chat", "Второй", "Два", ""), ("chat", "Первый", "Один", "")]

    def generate(key, payload):
        messages = payload["contents"]
        assert [item["parts"][0]["text"] for item in messages[:-1]] == ["Первый", "Один", "Второй", "Два"]
        content = json.loads(messages[-1]["parts"][0]["text"])
        assert content["catalog"] == [{"title": "Маяк", "author": "Автор", "category": "Роман"}]
        assert content["question"] == "Что дальше?"
        return "Ответ", "model"

    monkeypatch.setattr(chat, "generate_text", generate)
    assert chat.reply("Что дальше?", [book], previous, "test") == ("Ответ", "model")


def test_metadata_edit_preserves_reading_progress_and_ownership():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    init_db(db)
    db.execute("INSERT INTO users VALUES (1, 'a@b.org', 'Имя', 'hash')")
    repo = BookRepository(db, 1)
    book_id = repo.add("Книга", "Автор", category_title="Проза", file_path="book.fb2", cover_data=b"cover")
    repo.save_reading_position(book_id, 2)
    assert not BookRepository(db, 2).update(book_id, "Другая", "Другой")
    assert repo.update(book_id, "  Маяк ", " Писатель ")
    assert repo.list() == [Book(book_id, "Маяк", "Писатель", "Проза", b"cover", "book.fb2")]
    assert repo.reading_position(book_id) == 2
    db.close()
