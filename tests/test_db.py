import sqlite3
from contextlib import closing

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


def test_reading_positions_survive_reopen_and_belong_to_each_book(tmp_path):
    path = tmp_path / "aura.db"
    with closing(sqlite3.connect(path)) as db:
        init_db(db)
        with db:
            first_user = db.execute(
                "INSERT INTO users(email, name, password_hash) VALUES ('first@example.org', 'First', 'unused')"
            ).lastrowid
            second_user = db.execute(
                "INSERT INTO users(email, name, password_hash) VALUES ('second@example.org', 'Second', 'unused')"
            ).lastrowid
        books = BookRepository(db, first_user)
        first_book = books.add("First book", "Author")
        second_book = books.add("Second book", "Author")
        assert books.save_reading_position(first_book, 2)
        assert books.save_reading_position(first_book, 4)
        assert books.save_reading_position(second_book, 1)

    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        init_db(db)
        books = BookRepository(db, first_user)
        other_books = BookRepository(db, second_user)
        assert books.reading_position(first_book) == 4
        assert books.reading_position(second_book) == 1
        assert other_books.reading_position(first_book) == 0
        assert not other_books.save_reading_position(first_book, 7)
        assert books.reading_position(first_book) == 4
        assert books.delete(first_book)
        assert db.execute("SELECT book_id FROM reading_progress").fetchall() == [(second_book,)]
