from pathlib import Path

from db.models import Book
from db.validation import required_text


class BookRepository:
    def __init__(self, db, user_id):
        if user_id is None:
            raise ValueError("Нужно войти в аккаунт")
        self.db = db
        self.user_id = user_id

    def add(self, title, author, *, category_title=None, cover_data=None, file_path=None):
        title = required_text(title, "Название")
        author = required_text(author, "Автор")

        def normalized(value):
            return " ".join(value.casefold().split())

        path = Path(file_path).resolve() if file_path else None
        for old_title, old_author, old_path in self.db.execute(
            "SELECT title, author, file_path FROM books WHERE user_id = ?", (self.user_id,)
        ):
            if path and old_path and path == Path(old_path).resolve():
                raise ValueError("Этот файл уже есть в библиотеке.")
            if normalized(title) == normalized(old_title) and normalized(author) == normalized(old_author):
                raise ValueError("Книга с таким названием и автором уже есть в библиотеке.")

        with self.db:
            category_id = None
            if category_title:
                category_title = required_text(category_title, "Категория")
                self.db.execute(
                    "INSERT INTO categories(user_id, title) VALUES (?, ?) ON CONFLICT(user_id, title) DO NOTHING",
                    (self.user_id, category_title),
                )
                category_id = self.db.execute(
                    "SELECT id FROM categories WHERE user_id = ? AND title = ?",
                    (self.user_id, category_title),
                ).fetchone()[0]
            cursor = self.db.execute(
                """INSERT INTO books(user_id, title, author, category_id, cover_data, file_path)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (self.user_id, title, author, category_id, cover_data, file_path),
            )
        return cursor.lastrowid

    def update(self, id, new_title, new_author):
        title = required_text(new_title, "Новое название")
        author = required_text(new_author, "Новый автор")

        with self.db:
            cursor = self.db.execute(
                "UPDATE books SET title = ?, author = ? WHERE user_id = ? AND id = ?",
                (title, author, self.user_id, id),
            )
        return cursor.rowcount == 1

    def delete(self, id):
        with self.db:
            cursor = self.db.execute("DELETE FROM books WHERE user_id = ? AND id = ?", (self.user_id, id))
        return cursor.rowcount == 1

    def list(self):
        rows = self.db.execute(
            """
                               SELECT b.id, b.title, b.author, c.title AS category_title, b.cover_data, b.file_path
                               FROM books AS b LEFT JOIN categories AS c
                                 ON c.id = b.category_id AND c.user_id = b.user_id
                               WHERE b.user_id = ?
                               ORDER BY b.id
                               """,
            (self.user_id,),
        ).fetchall()
        return [Book(**row) for row in rows]

    def search(self, query):
        pattern = f"%{query.strip()}%"
        rows = self.db.execute(
            """
                               SELECT b.id, b.title, b.author, c.title AS category_title, b.cover_data, b.file_path
                               FROM books AS b LEFT JOIN categories AS c
                                 ON c.id = b.category_id AND c.user_id = b.user_id
                               WHERE b.user_id = ? AND b.title LIKE ? ORDER BY b.title, b.id
                               """,
            (self.user_id, pattern),
        ).fetchall()
        return [Book(**row) for row in rows]

    def set_file_path(self, book_id, file_path):
        with self.db:
            cursor = self.db.execute(
                "UPDATE books SET file_path = ? WHERE id = ? AND user_id = ?",
                (file_path, book_id, self.user_id),
            )
            if cursor.rowcount:
                self.db.execute("DELETE FROM book_analysis WHERE book_id = ?", (book_id,))
        return cursor.rowcount == 1

    def reading_position(self, book_id, default=0):
        row = self.db.execute(
            """
            SELECT progress.position FROM reading_progress AS progress
            JOIN books ON books.id = progress.book_id
            WHERE books.id = ? AND books.user_id = ?
            """,
            (book_id, self.user_id),
        ).fetchone()
        return row[0] if row is not None else default

    def save_reading_position(self, book_id, position):
        with self.db:
            cursor = self.db.execute(
                """
                INSERT INTO reading_progress(book_id, position)
                SELECT id, ? FROM books WHERE id = ? AND user_id = ?
                ON CONFLICT(book_id) DO UPDATE SET position = excluded.position
                """,
                (position, book_id, self.user_id),
            )
        return cursor.rowcount == 1

    def set_category(self, book_id, category_id):
        with self.db:
            cursor = self.db.execute(
                """
                UPDATE books SET category_id = :category_id
                WHERE id = :book_id AND user_id = :user_id
                  AND (:category_id IS NULL OR EXISTS (
                    SELECT 1 FROM categories WHERE id = :category_id AND user_id = :user_id
                  ))
                """,
                {"category_id": category_id, "book_id": book_id, "user_id": self.user_id},
            )
        return cursor.rowcount == 1

    def locations(self):
        rows = self.db.execute(
            """
            SELECT book_id, section, char_offset, page, pages, chapters
            FROM reader_locations JOIN books ON books.id = book_id WHERE user_id = ?
        """,
            (self.user_id,),
        )
        return {row[0]: tuple(row[1:]) for row in rows}

    def remember(self, book_id, section, offset, page, pages, chapters):
        with self.db:
            self.db.execute(
                """
                INSERT OR REPLACE INTO reader_locations
                SELECT id, ?, ?, ?, ?, ? FROM books WHERE user_id = ? AND id = ?
            """,
                (section, offset, page, pages, chapters, self.user_id, book_id),
            )
