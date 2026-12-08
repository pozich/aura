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
