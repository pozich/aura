from __future__ import annotations

import json
from pathlib import Path

CONFIG_PATH = Path(__file__).parent.parent / "email_config.json"

REQUIRED_KEYS = ("smtp_host", "smtp_port", "sender_email", "app_password")


def load_email_config() -> dict | None:
    if not CONFIG_PATH.exists():
        return None
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if not all(config.get(key) for key in REQUIRED_KEYS):
        return None
    return config
