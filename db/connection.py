import sqlite3
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
DB_PATH = PACKAGE_DIR.parent / "aura.db"
SCHEMA_PATH = PACKAGE_DIR / "schema.sql"


def connect():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db(db):
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    with db:
        db.execute("BEGIN IMMEDIATE")
        book_columns = {row[1] for row in db.execute("PRAGMA table_info(books)")}
        category_columns = {row[1] for row in db.execute("PRAGMA table_info(categories)")}
        old_books = bool(book_columns) and "user_id" not in book_columns
        old_categories = bool(category_columns) and "user_id" not in category_columns
        if old_books:
            db.execute("ALTER TABLE books RENAME TO legacy_books")
        if old_categories:
            db.execute("ALTER TABLE categories RENAME TO legacy_categories")

        statement = ""
        for line in schema.splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                db.execute(statement)
                statement = ""

        if old_categories:
            db.execute("INSERT INTO categories(id, title) SELECT id, title FROM legacy_categories")
        if old_books:
            cover = "cover_data" if "cover_data" in book_columns else "NULL"
            file_path = "file_path" if "file_path" in book_columns else "NULL"
            db.execute(f"""
                INSERT INTO books(id, title, author, description, category_id, cover_data, file_path)
                SELECT id, title, author, description, category_id, {cover}, {file_path} FROM legacy_books
                """)
            db.execute("DROP TABLE legacy_books")
        if old_categories:
            db.execute("DROP TABLE legacy_categories")
        if book_columns and not old_books and "file_path" not in book_columns:
            db.execute("ALTER TABLE books ADD COLUMN file_path TEXT")

        if "ended_at" not in {row[1] for row in db.execute("PRAGMA table_info(reading_sessions)")}:
            db.execute("ALTER TABLE reading_sessions ADD COLUMN ended_at INTEGER")
