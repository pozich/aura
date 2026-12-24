from db.models import Notebook
from db.validation import required_text


class NotebookRepository:
    def __init__(self, db, user_id):
        if user_id is None:
            raise ValueError("Нужно войти в аккаунт")
        self.db = db
        self.user_id = user_id

    def add(self, title, body, book_id=None, anchor=None):
        title = required_text(title, "Название")
        with self.db:
            cursor = self.db.execute(
                "INSERT INTO notebooks(user_id, title, body) VALUES (?, ?, ?)",
                (self.user_id, title, body),
            )
            if book_id is not None:
                linked = self.db.execute(
                    """
                    INSERT INTO book_notes(note_id,book_id,section,char_offset,quote)
                    SELECT ?, id, ?, ?, ? FROM books WHERE user_id = ? AND id = ?
                """,
                    (cursor.lastrowid, *(anchor or (None, None, None)), self.user_id, book_id),
                )
                if not linked.rowcount:
                    raise ValueError("Книга недоступна.")
        return cursor.lastrowid

    def update(self, notebook_id, title, body):
        title = required_text(title, "Название")
        with self.db:
            cursor = self.db.execute(
                "UPDATE notebooks SET title = ?, body = ? WHERE id = ? AND user_id = ?",
                (title, body, notebook_id, self.user_id),
            )
        return cursor.rowcount == 1

    def list(self):
        rows = self.db.execute(
            "SELECT id, title, body FROM notebooks WHERE user_id = ? ORDER BY id DESC",
            (self.user_id,),
        )
        return [Notebook(*row) for row in rows]

    def get(self, notebook_id):
        row = self.db.execute(
            "SELECT id, title, body FROM notebooks WHERE id = ? AND user_id = ?",
            (notebook_id, self.user_id),
        ).fetchone()
        return Notebook(*row) if row is not None else None

    def links(self):
        return {
            row[0]: tuple(row[1:])
            for row in self.db.execute(
                """
            SELECT note_id, book_id, section, char_offset, quote FROM book_notes
            JOIN notebooks n ON n.id = note_id JOIN books b ON b.id = book_id
            WHERE n.user_id = ? AND b.user_id = ?
        """,
                (self.user_id, self.user_id),
            )
        }

    def delete_bookmark(self, note_id):
        with self.db:
            return bool(
                self.db.execute(
                    """
                DELETE FROM notebooks WHERE id = ? AND user_id = ? AND EXISTS (
                    SELECT 1 FROM book_notes WHERE note_id = notebooks.id AND section IS NOT NULL
                )
            """,
                    (note_id, self.user_id),
                ).rowcount
            )

    def topics(self, book_id):
        prefix = "Размышления · "
        rows = self.db.execute(
            """
            SELECT n.title FROM notebooks n LEFT JOIN book_notes l ON n.id = l.note_id
            WHERE n.user_id = ? AND l.book_id IS ? AND l.section IS NULL AND n.title LIKE ?
            ORDER BY n.id DESC LIMIT 32
        """,
            (self.user_id, book_id, prefix + "%"),
        )
        return [row[0][len(prefix) :] for row in rows]

    def reflect(self, title, body, book_id):
        title = "Размышления · " + required_text(title, "Тема")[:50]
        rows = self.db.execute(
            """
            SELECT n.id, n.title, n.body FROM notebooks n LEFT JOIN book_notes l ON n.id = l.note_id
            WHERE n.user_id = ? AND l.book_id IS ? AND l.section IS NULL AND n.title LIKE 'Размышления · %'
        """,
            (self.user_id, book_id),
        )
        for row in rows:
            note = Notebook(*row)
            if note.title.casefold() == title.casefold():
                if body not in note.body:
                    self.update(note.id, note.title, note.body + "\n\n" + body)
                return note.id
        return self.add(title, body, book_id)
