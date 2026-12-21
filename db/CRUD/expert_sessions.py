import json

from db.validation import required_text


class ExpertSessionRepository:
    def __init__(self, db, user_id):
        self.db = db
        self.user_id = user_id

    def list(self):
        return self.db.execute(
            "SELECT id, title FROM expert_sessions WHERE user_id = ? ORDER BY id DESC",
            (self.user_id,),
        ).fetchall()

    def get(self, session_id):
        row = self.db.execute(
            "SELECT title, inputs, result FROM expert_sessions WHERE id = ? AND user_id = ?",
            (session_id, self.user_id),
        ).fetchone()
        if row is None:
            raise ValueError("Сессия больше недоступна.")
        return row[0], json.loads(row[1]), json.loads(row[2]) if row[2] is not None else None

    def delete(self, session_id):
        with self.db:
            self.db.execute(
                "DELETE FROM expert_sessions WHERE id = ? AND user_id = ?", (session_id, self.user_id)
            )

    def save(self, session_id, title, inputs, result):
        title = required_text(title, "Название сессии")
        inputs_json = json.dumps(inputs, ensure_ascii=False)
        result_json = json.dumps(result, ensure_ascii=False) if result is not None else None
        with self.db:
            if session_id is None:
                return self.db.execute(
                    "INSERT INTO expert_sessions(user_id, title, inputs, result) VALUES (?, ?, ?, ?)",
                    (self.user_id, title, inputs_json, result_json),
                ).lastrowid
            cursor = self.db.execute(
                "UPDATE expert_sessions SET title = ?, inputs = ?, result = ? WHERE id = ? AND user_id = ?",
                (title, inputs_json, result_json, session_id, self.user_id),
            )
            if not cursor.rowcount:
                raise ValueError("Сессия больше недоступна.")
        return session_id
