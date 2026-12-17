import sqlite3
from contextlib import closing

import pytest

from db.catalog_ownership import claim_unassigned_catalog, has_unassigned_catalog
from db.connection import init_db
from db.CRUD.books import BookRepository
from db.CRUD.categories import CategoryRepository


def add_user(db, email):
    with db:
        return db.execute(
            "INSERT INTO users(email, name, password_hash) VALUES (?, 'Reader', 'unused')",
            (email,),
        ).lastrowid


def test_catalog_operations_stay_in_the_current_account():
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        init_db(db)
        first_user = add_user(db, "first@example.org")
        second_user = add_user(db, "second@example.org")
        first_books = BookRepository(db, first_user)
        second_books = BookRepository(db, second_user)
        first_categories = CategoryRepository(db, first_user)
        second_categories = CategoryRepository(db, second_user)

        first_category = first_categories.add("Фантастика")
        second_category = second_categories.add("Фантастика")
        first_book = first_books.add(
            "Дюна", "Фрэнк Герберт", category_title="Фантастика", file_path="/books/dune.epub"
        )
        second_book = second_books.add("Солярис", "Станислав Лем", category_title="Фантастика")

        assert [book.id for book in first_books.list()] == [first_book]
        assert [book.id for book in second_books.list()] == [second_book]
        assert second_books.search("Дюна") == []
        assert [category.id for category in second_categories.search("Фантастика")] == [second_category]
        assert not second_books.update(first_book, "Other title", "Other author")
        assert not second_books.delete(first_book)
        assert not second_books.set_file_path(first_book, "/other/dune.epub")
        assert first_books.search("Дюна")[0].file_path == "/books/dune.epub"
        assert first_books.set_file_path(first_book, "/moved/dune.epub")
        assert first_books.list()[0].file_path == "/moved/dune.epub"
        assert not second_books.set_category(first_book, second_category)
        assert not second_books.set_category(second_book, first_category)
        assert not second_categories.update(first_category, "Other category")
        assert not second_categories.delete(first_category)
        with pytest.raises(sqlite3.IntegrityError), db:
            db.execute("UPDATE books SET category_id = ? WHERE id = ?", (first_category, second_book))

        assert second_categories.delete(second_category)
        assert second_books.list()[0].category_title is None
        assert first_books.list()[0].category_title == "Фантастика"


@pytest.mark.parametrize("has_cover_column", [True, False])
def test_legacy_catalog_is_preserved_until_claimed(has_cover_column):
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE categories (id INTEGER PRIMARY KEY, title TEXT NOT NULL UNIQUE);
            CREATE TABLE books (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL
            );
            INSERT INTO categories VALUES (5, 'Роман'), (6, 'Другое');
            INSERT INTO books VALUES (11, 'Книга', 'Автор', 'Аннотация', 5);
        """)
        if has_cover_column:
            with db:
                db.execute("ALTER TABLE books ADD COLUMN cover_data BLOB")
                db.execute("UPDATE books SET cover_data = ?", (b"cover",))

        init_db(db)
        init_db(db)
        first_user = add_user(db, "first@example.org")
        second_user = add_user(db, "second@example.org")
        first_books = BookRepository(db, first_user)
        second_books = BookRepository(db, second_user)
        first_categories = CategoryRepository(db, first_user)
        second_categories = CategoryRepository(db, second_user)
        duplicate = first_categories.add("Роман")

        assert has_unassigned_catalog(db)
        assert first_books.list() == second_books.list() == second_categories.list() == []
        claim_unassigned_catalog(db, first_user)
        claim_unassigned_catalog(db, second_user)

        assert not has_unassigned_catalog(db)
        assert second_books.list() == second_categories.list() == []
        old_book, = first_books.list()
        assert old_book.id == 11
        assert old_book.file_path is None
        assert old_book.category_title == "Роман"
        assert old_book.cover_data == (b"cover" if has_cover_column else None)
        assert tuple(db.execute("SELECT description, category_id FROM books").fetchone()) == ("Аннотация", duplicate)
        assert {category.title for category in first_categories.list()} == {"Роман", "Другое"}
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
