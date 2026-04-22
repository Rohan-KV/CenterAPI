from pathlib import Path

from PyQt6.QtWidgets import QApplication

from .store import ApiKeyStore
from .ui.main_window import MainWindow


def run() -> None:
    db_path = Path(__file__).resolve().parent.parent / "centerapi.db"
    store = ApiKeyStore(db_path)
    app = QApplication([])
    window = MainWindow(store, db_path)
    window.show()
    app.exec()
