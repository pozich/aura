import pytest

import data.db as db
from core.activity_log import build_activity_timeline
from data.db import add_book, add_chat_message
from data.expert_db import create_session
from data.users_db import create_user


@pytest.fixture
def activity_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test_aura.db")
    db.init_db()
    return db


def test_timeline_includes_books_chat_and_sessions(activity_db):
    user_id = create_user("Тест", "timeline@example.com", "password123")
    add_book(user_id, "Дюна", "Фрэнк Герберт")
    add_chat_message(user_id, "user", "Что почитать?")
    add_chat_message(user_id, "assistant", "Вот подборка")
    create_session(user_id, "Выбор книги", "Что читать дальше")

    events = build_activity_timeline(user_id)

    kinds = {e["kind"] for e in events}
    assert kinds == {"Книга", "Чат", "Экспертная оценка"}
    assert sum(1 for e in events if e["kind"] == "Чат") == 1  # only the user's own message


def test_timeline_only_shows_own_user_events(activity_db):
    user_a = create_user("A", "a@example.com", "password123")
    user_b = create_user("B", "b@example.com", "password123")
    add_book(user_a, "Книга А", None)
    add_book(user_b, "Книга Б", None)

    events_a = build_activity_timeline(user_a)
    events_b = build_activity_timeline(user_b)

    assert [e["label"] for e in events_a] == ["Добавлена книга «Книга А»"]
    assert [e["label"] for e in events_b] == ["Добавлена книга «Книга Б»"]


def test_timeline_is_sorted_newest_first(activity_db):
    user_id = create_user("Тест", "sorted@example.com", "password123")
    add_book(user_id, "Первая", None)
    add_book(user_id, "Вторая", None)

    events = build_activity_timeline(user_id)

    timestamps = [e["timestamp"] for e in events]
    assert timestamps == sorted(timestamps, reverse=True)
