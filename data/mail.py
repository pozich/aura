import json
import os
import smtplib
import ssl
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage
from pathlib import Path


CONFIG_PATH = Path(__file__).resolve().parent.parent / "email_config.json"


def load_mail_config():
    try:
        stored = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.is_file() else {}
        if not isinstance(stored, dict):
            raise ValueError
        host = os.environ.get("AURA_SMTP_HOST", stored.get("smtp_host", ""))
        port = int(os.environ.get("AURA_SMTP_PORT", stored.get("smtp_port", 587)))
        sender = os.environ.get("AURA_SMTP_SENDER", stored.get("sender_email", ""))
        password = os.environ.get("AURA_SMTP_PASSWORD", stored.get("app_password", ""))
        mode = os.environ.get("AURA_SMTP_MODE", stored.get("smtp_mode", "ssl" if port == 465 else "starttls"))
        if (not isinstance(host, str) or not host or not isinstance(password, str) or not password
                or not 1 <= port <= 65535 or mode not in {"ssl", "starttls"}):
            raise ValueError
        parse_recipient(sender)
    except (OSError, TypeError, ValueError) as error:
        raise ValueError("Настройте SMTP через email_config.json или переменные AURA_SMTP_*.") from error
    return host, port, sender, password, mode


def parse_recipient(value):
    try:
        address = Address(addr_spec=value.strip())
        if not address.username or not address.domain:
            raise ValueError
    except (AttributeError, HeaderParseError, ValueError) as error:
        raise ValueError("Введите корректный адрес получателя.") from error
    return address


def send_mail(config, recipient, subject, body, *, attachment=None):
    host, port, sender, password, mode = config
    message = EmailMessage()
    message["From"] = parse_recipient(sender)
    message["To"] = parse_recipient(recipient)
    message["Subject"] = subject
    message.set_content(body)
    if attachment is not None:
        filename, content = attachment
        message.add_attachment(content, subtype="plain", filename=filename)

    context = ssl.create_default_context()
    try:
        if mode == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=15, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=15)
        with server:
            if mode == "starttls":
                server.starttls(context=context)
            server.login(sender, password)
            server.send_message(message)
    except smtplib.SMTPAuthenticationError as error:
        raise ValueError("Почтовый сервер отклонил вход. Проверьте учётные данные SMTP.") from error
    except OSError as error:
        raise ValueError("Не удалось отправить письмо. Проверьте подключение и настройки SMTP.") from error


def configure_mail():
    from getpass import getpass

    if CONFIG_PATH.exists():
        raise SystemExit("Файл email_config.json уже существует. Для изменения откройте его локально.")
    host = input("Сервер SMTP [smtp.gmail.com]: ").strip() or "smtp.gmail.com"
    port = int(input("Порт [587]: ").strip() or "587")
    if not 1 <= port <= 65535:
        raise ValueError("Допустимый порт от 1 до 65535.")
    sender = str(parse_recipient(input("Адрес отправителя: ")))
    password = getpass("Пароль приложения для SMTP: ")
    if not password.strip():
        raise ValueError("Введите пароль приложения.")
    settings = {
        "smtp_host": host, "smtp_port": port, "smtp_mode": "ssl" if port == 465 else "starttls",
        "sender_email": sender, "app_password": password,
    }
    with open(CONFIG_PATH, "x", encoding="utf-8", opener=lambda path, flags: os.open(path, flags, 0o600)) as file:
        json.dump(settings, file, indent=2)
    print("Настройки отправителя сохранены локально в email_config.json.")


if __name__ == "__main__":
    try:
        configure_mail()
    except (ValueError, OSError) as error:
        raise SystemExit(f"Не удалось настроить отправку. {error}") from error
