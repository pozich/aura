from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLineEdit, QTextBrowser, QVBoxLayout

from data.mail import load_mail_config, parse_recipient, send_mail
from ui.catalog.widgets import button, label


class MailSignals(QObject):
    finished = Signal(str)


class MailTask(QRunnable):
    def __init__(self, config, recipient, subject, body, *, attachment=None):
        super().__init__()
        self.args = config, recipient, subject, body
        self.attachment = attachment
        self.signals = MailSignals()

    def run(self):
        try:
            send_mail(*self.args, attachment=self.attachment)
        except ValueError as error:
            self.signals.finished.emit(str(error))
        else:
            self.signals.finished.emit("")


class ReportDialog(QDialog):
    def __init__(self, parent, report, recipient=""):
        super().__init__(parent)
        self.report = report
        self.setWindowTitle("Отчёт Aura")
        self.resize(760, 580)
        preview = QTextBrowser()
        preview.setPlainText(report)
        self.recipient = QLineEdit(recipient, placeholderText="Почта получателя", accessibleName="Почта получателя")
        self.send = button("Отправить по почте", self._send)
        self.status = label("", muted=True)
        self.status.setWordWrap(True)
        actions = QHBoxLayout()
        actions.addWidget(self.recipient, 1)
        actions.addWidget(button("Сохранить TXT", self._export))
        actions.addWidget(self.send)
        layout = QVBoxLayout(self)
        layout.addWidget(preview, 1)
        layout.addLayout(actions)
        layout.addWidget(self.status)

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить отчёт", "aura-report.txt", "Текст (*.txt)")
        if path:
            try:
                Path(path).write_text(self.report, encoding="utf-8")
            except OSError:
                self.status.setText("Не удалось записать отчёт.")
            else:
                self.status.setText("Отчёт сохранён.")

    def _send(self):
        try:
            recipient = str(parse_recipient(self.recipient.text()))
            config = load_mail_config()
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.send.setEnabled(False)
        self.status.setText("Отправляем отчёт…")
        task = MailTask(config, recipient, "Отчёт Aura", "Отчёт приложен к письму.",
                        attachment=("aura-report.txt", self.report))
        task.signals.finished.connect(self._sent)
        QThreadPool.globalInstance().start(task)

    @Slot(str)
    def _sent(self, error):
        self.send.setEnabled(True)
        self.status.setText(error or "Сервер принял письмо с отчётом.")
