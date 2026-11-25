import sys
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from data.app_settings import load_settings
from data.db import init_db
from ui.main_window import MainWindow
from ui.screens.auth_screen import AuthWindow
from ui.styles import apply_theme

def main():
    init_db()
    app = QApplication(sys.argv)

    settings = load_settings()
    for font in settings["custom_fonts"]:
        QFontDatabase.addApplicationFont(font["path"])
    family = None if settings["font_family"] == "system" else settings["font_family"]
    apply_theme(app, settings["theme"], settings["font_size"], family)

    state = {"window": None}

    def show_auth_window():
        auth_window = AuthWindow()
        auth_window.proceed_handler = on_authenticated
        state["window"] = auth_window
        auth_window.show()

    def on_authenticated(user_id: int):
        auth_window = state["window"]
        main_window = MainWindow(user_id)
        main_window.logged_out.connect(on_logged_out)
        state["window"] = main_window
        main_window.show()
        auth_window.close()

    def on_logged_out():
        main_window = state["window"]
        show_auth_window()
        main_window.close()

    show_auth_window()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
