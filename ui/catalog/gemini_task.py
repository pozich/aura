from PySide6.QtCore import QObject, QRunnable, Signal


class GeminiSignals(QObject):
    finished = Signal(object, str)


class GeminiTask(QRunnable):
    def __init__(self, action, *args):
        super().__init__()
        self.action = action
        self.args = args
        self.signals = GeminiSignals()

    def run(self):
        try:
            result = self.action(*self.args)
        except ValueError as error:
            self.signals.finished.emit(None, str(error))
        else:
            self.signals.finished.emit(result, "")
