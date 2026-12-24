from __future__ import annotations

import json
from pathlib import Path

SETTINGS_PATH = Path.home() / ".config" / "aura" / "settings.json"
DEFAULT_PATH = Path(__file__).parent.parent / "app_settings.json"

DEFAULT_SETTINGS: dict = {
    "theme": "navy",
    "font_size": 16,
    "font_family": "Roboto",
    "custom_fonts": [],
}


def load_settings() -> dict:
    stored: dict = {}
    path = SETTINGS_PATH if SETTINGS_PATH.exists() else DEFAULT_PATH
    if path.exists():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            stored = {}
    return {**DEFAULT_SETTINGS, **stored}


def save_settings(settings: dict) -> None:
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
