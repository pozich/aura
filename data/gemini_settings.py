import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography.fernet import Fernet, InvalidToken


LEGACY_KEY_PATH = Path(__file__).resolve().parent.parent / "gemini.key"

config_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
ENCRYPTION_KEY_PATH = config_home / "aura" / "gemini-encryption.key"


def _encryption_key():
    try:
        return ENCRYPTION_KEY_PATH.read_bytes()
    except FileNotFoundError:
        ENCRYPTION_KEY_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = NamedTemporaryFile(dir=ENCRYPTION_KEY_PATH.parent, delete=False)
        path = Path(temporary.name)
        try:
            with temporary:
                temporary.write(Fernet.generate_key())
            try:
                os.link(path, ENCRYPTION_KEY_PATH)
            except FileExistsError:
                pass
        finally:
            path.unlink(missing_ok=True)
        return ENCRYPTION_KEY_PATH.read_bytes()


def load_gemini_key(db):
    row = db.execute(
        "SELECT encrypted_key FROM api_credentials WHERE service = 'gemini'"
    ).fetchone()
    if row is None:
        return None
    try:
        cipher = Fernet(ENCRYPTION_KEY_PATH.read_bytes())
        return cipher.decrypt(row[0]).decode("utf-8")
    except (InvalidToken, FileNotFoundError, ValueError) as error:
        raise ValueError("Не удалось расшифровать ключ Gemini. Добавьте ключ заново.") from error


def save_gemini_key(db, key):
    key = key.strip()
    if not key or any(char.isspace() for char in key):
        raise ValueError("Введите ключ Gemini без пробелов.")
    encrypted = Fernet(_encryption_key()).encrypt(key.encode("utf-8"))
    with db:
        db.execute(
            """
            INSERT INTO api_credentials(service, encrypted_key) VALUES ('gemini', ?)
            ON CONFLICT(service) DO UPDATE SET encrypted_key = excluded.encrypted_key
            """,
            (encrypted,),
        )


def migrate_gemini_key(db):
    try:
        key = LEGACY_KEY_PATH.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return
    if key and load_gemini_key(db) is None:
        save_gemini_key(db, key)
    LEGACY_KEY_PATH.unlink(missing_ok=True)


def delete_gemini_key(db):
    LEGACY_KEY_PATH.unlink(missing_ok=True)
    with db:
        db.execute("DELETE FROM api_credentials WHERE service = 'gemini'")
