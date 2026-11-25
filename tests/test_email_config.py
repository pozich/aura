import json

import data.email_config as email_config


def test_load_email_config_returns_none_when_file_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(email_config, "CONFIG_PATH", tmp_path / "missing.json")
    assert email_config.load_email_config() is None


def test_load_email_config_returns_none_when_incomplete(tmp_path, monkeypatch):
    path = tmp_path / "email_config.json"
    path.write_text(json.dumps({"smtp_host": "smtp.gmail.com"}), encoding="utf-8")
    monkeypatch.setattr(email_config, "CONFIG_PATH", path)

    assert email_config.load_email_config() is None


def test_load_email_config_returns_none_when_invalid_json(tmp_path, monkeypatch):
    path = tmp_path / "email_config.json"
    path.write_text("not valid json", encoding="utf-8")
    monkeypatch.setattr(email_config, "CONFIG_PATH", path)

    assert email_config.load_email_config() is None


def test_load_email_config_returns_dict_when_complete(tmp_path, monkeypatch):
    path = tmp_path / "email_config.json"
    config = {
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 587,
        "sender_email": "a@example.com",
        "app_password": "secret",
    }
    path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setattr(email_config, "CONFIG_PATH", path)

    assert email_config.load_email_config() == config
