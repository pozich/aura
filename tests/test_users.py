import sqlite3
from contextlib import closing

import pytest

from db.connection import init_db
from db.CRUD.users import UserRepository


def test_registration_normalizes_email_and_rejects_duplicate():
    with closing(sqlite3.connect(":memory:")) as db:
        init_db(db)
        users = UserRepository(db)

        user_id = users.register(" Reader@example.com ", " Reader ", "sample password")
        with pytest.raises(ValueError, match="уже существует"):
            users.register("reader@EXAMPLE.com", "Duplicate", "other password")

        rows = db.execute("SELECT id, email, name FROM users").fetchall()
        assert rows == [(user_id, "reader@example.com", "Reader")]


def test_authentication_verifies_salted_hash_and_preserves_password_spaces():
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        init_db(db)
        users = UserRepository(db)
        password = " sample password "

        first_id = users.register("first@example.com", "First", password)
        second_id = users.register("second@example.com", "Second", password)
        first_hash, second_hash = [
            row[0] for row in db.execute("SELECT password_hash FROM users ORDER BY id")
        ]
        assert first_hash.startswith("$argon2id$")
        assert second_hash.startswith("$argon2id$")
        assert first_hash != second_hash
        assert users.authenticate(" FIRST@example.com ", password) == first_id
        assert users.authenticate("second@example.com", password) == second_id
        assert users.authenticate("first@example.com", password.strip()) is None
        assert users.authenticate("missing@example.com", password) is None


def test_profile_rename_persists_and_only_changes_selected_account(tmp_path):
    db_path = tmp_path / "aura.db"
    with closing(sqlite3.connect(db_path)) as db:
        init_db(db)
        users = UserRepository(db)
        first_id = users.register("first@example.com", "First", "sample password")
        second_id = users.register("second@example.com", "Second", "sample password")

        with pytest.raises(ValueError, match="Имя"):
            users.update_name(first_id, " ")
        assert users.get_profile(first_id).name == "First"
        assert users.update_name(first_id, "  New name  ") == "New name"
        assert users.update_name(second_id + 1, "Missing") is None

    with closing(sqlite3.connect(db_path)) as db:
        users = UserRepository(db)
        logged_in = users.authenticate("first@example.com", "sample password")
        profile = users.get_profile(logged_in)
        assert profile.id == first_id
        assert profile.email == "first@example.com"
        assert profile.name == "New name"
        assert users.get_profile(second_id).name == "Second"


def test_password_change_requires_current_password_and_persists(tmp_path):
    db_path = tmp_path / "aura.db"
    with closing(sqlite3.connect(db_path)) as db:
        init_db(db)
        users = UserRepository(db)
        user_id = users.register("first@example.com", "First", "old password")
        second_id = users.register("second@example.com", "Second", "old password")
        assert not users.change_password(user_id, "wrong password", " new password ")
        assert users.authenticate("first@example.com", "old password") == user_id
        with pytest.raises(ValueError, match="новый пароль"):
            users.change_password(user_id, "old password", " ")
        assert users.change_password(user_id, "old password", " new password ")
        assert not users.change_password(user_id, "old password", "different password")

    with closing(sqlite3.connect(db_path)) as db:
        users = UserRepository(db)
        assert users.authenticate("first@example.com", "old password") is None
        assert users.authenticate("first@example.com", "new password") is None
        assert users.authenticate("first@example.com", " new password ") == user_id
        assert users.authenticate("second@example.com", "old password") == second_id
