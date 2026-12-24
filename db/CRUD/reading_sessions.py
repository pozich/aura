from dataclasses import dataclass


@dataclass(frozen=True)
class ReadingSession:
    book_title: str
    started_at: int
    seconds: int
    sections: int


class ReadingSessionRepository:
    def __init__(self, db, user_id):
        self.db = db
        self.user_id = user_id

    def add(self, book_id, started_at, seconds, sections):
        if seconds < 1:
            return
        end = started_at + seconds
        with self.db:
            last = self.db.execute(
                """
                SELECT id, book_id, COALESCE(ended_at, started_at + seconds)
                FROM reading_sessions WHERE user_id = ?
                ORDER BY started_at DESC, id DESC LIMIT 1
            """,
                (self.user_id,),
            ).fetchone()
            if last and last[1] == book_id and 0 <= started_at - last[2] <= 120:
                self.db.execute(
                    """
                    UPDATE reading_sessions SET seconds = seconds + ?, ended_at = ?,
                    sections = sections + ? WHERE id = ? AND user_id = ?
                """,
                    (seconds, end, sections, last[0], self.user_id),
                )
                return
            self.db.execute(
                """
                INSERT INTO reading_sessions(user_id, book_id, book_title, started_at, seconds, sections, ended_at)
                SELECT user_id, id, title, ?, ?, ?, ? FROM books WHERE id = ? AND user_id = ?
                """,
                (started_at, seconds, sections, end, book_id, self.user_id),
            )

    def list(self):
        rows = self.db.execute(
            """
            SELECT book_title, started_at, seconds, sections FROM reading_sessions
            WHERE user_id = ? AND seconds >= 120 ORDER BY started_at DESC, id DESC
            """,
            (self.user_id,),
        )
        return [ReadingSession(*row) for row in rows]
