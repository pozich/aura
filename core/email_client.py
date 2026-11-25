from __future__ import annotations

import smtplib
from email.message import EmailMessage

from data.email_config import load_email_config


class EmailError(Exception):
    pass


def is_email_configured() -> bool:
    return load_email_config() is not None


def send_email(to_email: str, subject: str, body: str) -> None:
    config = load_email_config()
    if config is None:
        raise EmailError(
            "Почта не настроена: заполните email_config.json (смотрите email_config.example.json)."
        )

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = config["sender_email"]
    message["To"] = to_email
    message.set_content(body)

    try:
        with smtplib.SMTP(config["smtp_host"], int(config["smtp_port"]), timeout=15) as server:
            server.starttls()
            server.login(config["sender_email"], config["app_password"])
            server.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        raise EmailError("Не удалось войти в почтовый аккаунт — проверьте app_password.") from exc
    except OSError as exc:
        raise EmailError(f"Не удалось отправить письмо: {exc}") from exc
