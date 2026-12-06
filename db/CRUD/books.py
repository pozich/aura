from db.models import Book
from db.validation import required_text


class BookRepository:
    def __init__(self, db):
        self.db = db

    def add(self, title, author, *, category_title=None, cover_data=None):
        title = required_text(title, "Название")
        author = required_text(author, "Автор")

        with self.db:
            category_id = None
            if category_title:
                category_title = required_text(category_title, "Категория")
                self.db.execute(
                    "INSERT INTO categories(title) VALUES (?) ON CONFLICT(title) DO NOTHING",
                    (category_title,),
                )
                category_id = self.db.execute(
                    "SELECT id FROM categories WHERE title = ?", (category_title,)
                ).fetchone()[0]
            cursor = self.db.execute(
                "INSERT INTO books(title, author, category_id, cover_data) VALUES (?, ?, ?, ?)",
                (title, author, category_id, cover_data),
            )
        return cursor.lastrowid

    def update(self, id, new_title, new_author):
        title = required_text(new_title, "Новое название")
        author = required_text(new_author, "Новый автор")

        with self.db:
            cursor = self.db.execute(
                "UPDATE books SET title = ?, author = ? WHERE id = ?",
                (title, author, id),
            )
        return cursor.rowcount == 1

    def delete(self, id):
        with self.db:
            cursor = self.db.execute("DELETE FROM books WHERE id = ?", (id,))
        return cursor.rowcount == 1

    def list(self):
        rows = self.db.execute("""
                               SELECT b.id, b.title, b.author, c.title AS category_title, b.cover_data
                               FROM books AS b LEFT JOIN categories AS c ON c.id = b.category_id
                               ORDER BY b.id
                               """).fetchall()
        return [Book(**row) for row in rows]

    def search(self, query):
        pattern = f"%{query.strip()}%"
        rows = self.db.execute(
            """
                               SELECT b.id, b.title, b.author, c.title AS category_title, b.cover_data
                               FROM books AS b LEFT JOIN categories AS c ON c.id = b.category_id 
                               WHERE b.title LIKE ? ORDER BY b.title, b.id
                               """,
            (pattern,),
        ).fetchall()
        return [Book(**row) for row in rows]

    def set_category(self, book_id, category_id):
        with self.db:
            cursor = self.db.execute(
                "UPDATE books SET category_id = ? WHERE id = ?",
                (category_id, book_id),
            )
        return cursor.rowcount == 1
