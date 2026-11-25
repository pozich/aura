from __future__ import annotations

from PySide6.QtCore import QThread, Signal


class SendEmailThread(QThread):
    succeeded = Signal()
    failed = Signal(str)

    def __init__(self, to_email: str, subject: str, body: str, parent=None):
        super().__init__(parent)
        self._to_email = to_email
        self._subject = subject
        self._body = body

    def run(self):
        from core.email_client import EmailError, send_email

        try:
            send_email(self._to_email, self._subject, self._body)
        except EmailError as exc:
            self.failed.emit(str(exc))
            return
        self.succeeded.emit()


def send_email_async(to_email: str, subject: str, body: str, on_success, on_error, parent=None):
    thread = SendEmailThread(to_email, subject, body, parent)
    thread.succeeded.connect(on_success)
    thread.failed.connect(on_error)
    thread.start()
    return thread
