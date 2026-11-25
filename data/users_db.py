from __future__ import annotations

import hashlib
import os
import sqlite3

from data.db import get_connection

PBKDF2_ITERATIONS = 200_000


def _hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return digest.hex(), salt.hex()


def email_exists(email: str) -> bool:
    return get_user_by_email(email) is not None


def create_user(name: str, email: str, password: str) -> int:
    password_hash, salt_hex = _hash_password(password)
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO users (name, email, password_hash, password_salt) VALUES (?, ?, ?, ?)",
        (name, email, password_hash, salt_hex),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return new_id


def get_user_by_email(email: str) -> sqlite3.Row | None:
    conn = get_connection()
    row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    conn.close()
    return row


def get_user_by_id(user_id: int) -> sqlite3.Row | None:
    conn = get_connection()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return row


def verify_credentials(email: str, password: str) -> int | None:
    row = get_user_by_email(email)
    if row is None:
        return None
    digest, _ = _hash_password(password, bytes.fromhex(row["password_salt"]))
    if digest == row["password_hash"]:
        return row["id"]
    return None


def verify_password(user_id: int, password: str) -> bool:
    row = get_user_by_id(user_id)
    if row is None:
        return False
    digest, _ = _hash_password(password, bytes.fromhex(row["password_salt"]))
    return digest == row["password_hash"]


def update_profile(user_id: int, name: str, email: str) -> None:
    conn = get_connection()
    conn.execute("UPDATE users SET name = ?, email = ? WHERE id = ?", (name, email, user_id))
    conn.commit()
    conn.close()


def update_password(user_id: int, new_password: str) -> None:
    password_hash, salt_hex = _hash_password(new_password)
    conn = get_connection()
    conn.execute(
        "UPDATE users SET password_hash = ?, password_salt = ? WHERE id = ?",
        (password_hash, salt_hex, user_id),
    )
    conn.commit()
    conn.close()


def create_password_reset(user_id: int, code: str, expires_at: str) -> int:
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO password_resets (user_id, code, expires_at) VALUES (?, ?, ?)",
        (user_id, code, expires_at),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return new_id


def get_active_password_reset(user_id: int, code: str) -> sqlite3.Row | None:
    conn = get_connection()
    row = conn.execute(
        """
        SELECT * FROM password_resets
        WHERE user_id = ? AND code = ? AND used = 0 AND expires_at > CURRENT_TIMESTAMP
        ORDER BY id DESC LIMIT 1
        """,
        (user_id, code),
    ).fetchone()
    conn.close()
    return row


def mark_password_reset_used(reset_id: int) -> None:
    conn = get_connection()
    conn.execute("UPDATE password_resets SET used = 1 WHERE id = ?", (reset_id,))
    conn.commit()
    conn.close()
