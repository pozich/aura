import pytest

import data.db as db
from core.password_reset import confirm_password_reset, request_password_reset
from data.users_db import create_user, verify_credentials


@pytest.fixture
def reset_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test_aura.db")
    db.init_db()
    return db


def test_request_password_reset_returns_none_for_unknown_email(reset_db):
    assert request_password_reset("nobody@example.com") is None


def test_request_password_reset_returns_code_for_known_email(reset_db):
    user_id = create_user("Тест", "known@example.com", "oldpassword")

    result = request_password_reset("known@example.com")

    assert result is not None
    returned_user_id, code = result
    assert returned_user_id == user_id
    assert len(code) == 6 and code.isdigit()


def test_confirm_password_reset_with_correct_code_changes_password(reset_db):
    create_user("Тест", "confirm@example.com", "oldpassword")
    _user_id, code = request_password_reset("confirm@example.com")

    assert confirm_password_reset("confirm@example.com", code, "brandnewpass123") is True
    assert verify_credentials("confirm@example.com", "brandnewpass123") is not None
    assert verify_credentials("confirm@example.com", "oldpassword") is None


def test_confirm_password_reset_rejects_wrong_code(reset_db):
    create_user("Тест", "wrongcode@example.com", "oldpassword")
    request_password_reset("wrongcode@example.com")

    assert confirm_password_reset("wrongcode@example.com", "000000", "brandnewpass123") is False
    assert verify_credentials("wrongcode@example.com", "oldpassword") is not None


def test_confirm_password_reset_code_cannot_be_reused(reset_db):
    create_user("Тест", "reuse@example.com", "oldpassword")
    _user_id, code = request_password_reset("reuse@example.com")

    assert confirm_password_reset("reuse@example.com", code, "firstnewpass123") is True
    assert confirm_password_reset("reuse@example.com", code, "secondnewpass123") is False
