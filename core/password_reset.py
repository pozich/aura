from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

from data.users_db import (
    create_password_reset,
    get_active_password_reset,
    get_user_by_email,
    mark_password_reset_used,
    update_password,
)

RESET_CODE_TTL_MINUTES = 15


def generate_reset_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def request_password_reset(email: str) -> tuple[int, str] | None:
    user = get_user_by_email(email)
    if user is None:
        return None
    code = generate_reset_code()
    expires_at = (datetime.now(UTC) + timedelta(minutes=RESET_CODE_TTL_MINUTES)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    create_password_reset(user["id"], code, expires_at)
    return user["id"], code


def confirm_password_reset(email: str, code: str, new_password: str) -> bool:
    user = get_user_by_email(email)
    if user is None:
        return False
    reset_row = get_active_password_reset(user["id"], code)
    if reset_row is None:
        return False
    update_password(user["id"], new_password)
    mark_password_reset_used(reset_row["id"])
    return True
