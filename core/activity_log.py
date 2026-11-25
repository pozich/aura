from __future__ import annotations

from data.db import list_books, list_chat_messages
from data.expert_db import list_sessions


def build_activity_timeline(user_id: int) -> list[dict]:
    events: list[dict] = []

    for book in list_books(user_id):
        events.append(
            {
                "kind": "Книга",
                "label": f"Добавлена книга «{book['title']}»",
                "timestamp": book["added_at"],
            }
        )

    for message in list_chat_messages(user_id):
        if message["role"] != "user":
            continue
        text = message["content"].strip().replace("\n", " ")
        preview = text if len(text) <= 80 else text[:77] + "…"
        events.append(
            {
                "kind": "Чат",
                "label": f"Вопрос в чате: «{preview}»",
                "timestamp": message["created_at"],
            }
        )

    for session in list_sessions(user_id):
        events.append(
            {
                "kind": "Экспертная оценка",
                "label": f"Создана сессия «{session['title']}»",
                "timestamp": session["created_at"],
            }
        )

    events.sort(key=lambda e: e["timestamp"] or "", reverse=True)
    return events
