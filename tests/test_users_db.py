import pytest

import data.db as db
from data.users_db import (
    create_user,
    email_exists,
    get_user_by_email,
    update_password,
    update_profile,
    verify_credentials,
    verify_password,
)


@pytest.fixture
def users_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test_aura.db")
    db.init_db()
    return db


def test_create_user_then_verify_credentials(users_db):
    user_id = create_user("Богдан", "bogdan@example.com", "secret123")

    assert verify_credentials("bogdan@example.com", "secret123") == user_id
    assert verify_credentials("bogdan@example.com", "wrong") is None
    assert verify_credentials("nobody@example.com", "secret123") is None


def test_email_exists(users_db):
    assert email_exists("taken@example.com") is False
    create_user("Кто-то", "taken@example.com", "secret123")
    assert email_exists("taken@example.com") is True


def test_password_hash_uses_per_user_salt(users_db):
    create_user("A", "a@example.com", "samepassword")
    create_user("B", "b@example.com", "samepassword")

    row_a = get_user_by_email("a@example.com")
    row_b = get_user_by_email("b@example.com")

    assert row_a["password_salt"] != row_b["password_salt"]
    assert row_a["password_hash"] != row_b["password_hash"]


def test_update_profile_changes_name_and_email(users_db):
    user_id = create_user("Старое Имя", "old@example.com", "secret123")

    update_profile(user_id, "Новое Имя", "new@example.com")

    assert verify_credentials("new@example.com", "secret123") == user_id
    assert verify_credentials("old@example.com", "secret123") is None


def test_update_password_changes_hash_and_salt(users_db):
    user_id = create_user("Тест", "pass@example.com", "oldpassword")

    assert verify_password(user_id, "oldpassword") is True
    update_password(user_id, "newpassword123")

    assert verify_password(user_id, "oldpassword") is False
    assert verify_password(user_id, "newpassword123") is True
