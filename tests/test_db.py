import sqlite3

from db.connection import init_db
from db.CRUD.books import BookRepository


def test_search_finds_added_book():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row

    try:
        init_db(db)
        user_id = db.execute(
            "INSERT INTO users(email, name, password_hash) VALUES (?, ?, ?)",
            ("test@example.org", "Test", "unused"),
        ).lastrowid
        db.commit()
        books = BookRepository(db, user_id)

        book_id = books.add("Солярис", "Станислав Лем")
        found = books.search("ляр")

        assert [book.id for book in found] == [book_id]
        assert books.search("океан") == []
    finally:
        db.close()
