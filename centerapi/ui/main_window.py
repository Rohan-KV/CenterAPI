import json
import sqlite3
from datetime import datetime
from pathlib import Path
from queue import Empty, Queue
from typing import Optional
from urllib.parse import urlparse

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..proxy import ProxyController
from ..store import ApiKeyStore


class MainWindow(QMainWindow):
    def __init__(self, store: ApiKeyStore, db_path: Path) -> None:
        super().__init__()
        self.store = store
        self.db_path = db_path
        self.selected_id: Optional[int] = None
        self.log_queue: Queue[str] = Queue()
        self.proxy = ProxyController(store, self.log_queue.put)
        self.setWindowTitle("CenterAPI")
        self.resize(980, 700)
        self._build_ui()
        self._refresh_table()

        self.log_timer = QTimer(self)
        self.log_timer.timeout.connect(self._flush_logs)
        self.log_timer.start(200)

    def _build_ui(self) -> None:
        root = QWidget(self)
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        form = QGridLayout()
        self.name_input = QLineEdit()
        self.endpoint_input = QLineEdit()
        self.endpoint_input.setPlaceholderText("https://api.example.com/v1/")
        self.key_input = QLineEdit()
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.toggle_key_btn = QPushButton("Show Key")
        self.toggle_key_btn.clicked.connect(self._toggle_key)

        form.addWidget(QLabel("Name"), 0, 0)
        form.addWidget(self.name_input, 0, 1)
        form.addWidget(QLabel("URL endpoint"), 1, 0)
        form.addWidget(self.endpoint_input, 1, 1)
        form.addWidget(QLabel("Key"), 2, 0)

        key_row = QHBoxLayout()
        key_row.addWidget(self.key_input)
        key_row.addWidget(self.toggle_key_btn)
        form.addLayout(key_row, 2, 1)
        layout.addLayout(form)

        action_row = QHBoxLayout()
        self.add_btn = QPushButton("Add")
        self.update_btn = QPushButton("Update")
        self.delete_btn = QPushButton("Delete")
        self.clear_btn = QPushButton("Clear")
        self.export_btn = QPushButton("Export JSON")
        self.import_btn = QPushButton("Import JSON")

        self.add_btn.clicked.connect(self.add_entry)
        self.update_btn.clicked.connect(self.update_entry)
        self.delete_btn.clicked.connect(self.delete_entry)
        self.clear_btn.clicked.connect(self.clear_form)
        self.export_btn.clicked.connect(self.export_json)
        self.import_btn.clicked.connect(self.import_json)

        action_row.addWidget(self.add_btn)
        action_row.addWidget(self.update_btn)
        action_row.addWidget(self.delete_btn)
        action_row.addWidget(self.clear_btn)
        action_row.addStretch(1)
        action_row.addWidget(self.export_btn)
        action_row.addWidget(self.import_btn)
        layout.addLayout(action_row)

        search_row = QHBoxLayout()
        search_row.addWidget(QLabel("Search"))
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter by name or endpoint")
        self.search_input.textChanged.connect(self._refresh_table)
        search_row.addWidget(self.search_input)
        layout.addLayout(search_row)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["ID", "Name", "URL endpoint", "Key"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setColumnHidden(0, True)
        self.table.itemSelectionChanged.connect(self.on_select)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)

        proxy_row = QHBoxLayout()
        proxy_row.addWidget(QLabel("Proxy Port"))
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(8080)
        proxy_row.addWidget(self.port_spin)
        self.start_btn = QPushButton("Start Proxy")
        self.stop_btn = QPushButton("Stop Proxy")
        self.start_btn.clicked.connect(self.start_proxy)
        self.stop_btn.clicked.connect(self.stop_proxy)
        proxy_row.addWidget(self.start_btn)
        proxy_row.addWidget(self.stop_btn)
        self.proxy_status = QLabel("Stopped")
        self.proxy_status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        proxy_row.addWidget(self.proxy_status, stretch=1)
        layout.addLayout(proxy_row)
        self._update_proxy_status()

        self.logs = QTextEdit()
        self.logs.setReadOnly(True)
        self.logs.setPlaceholderText("Proxy activity log")
        layout.addWidget(self.logs)

    def _toggle_key(self) -> None:
        hidden = self.key_input.echoMode() == QLineEdit.EchoMode.Password
        if hidden:
            self.key_input.setEchoMode(QLineEdit.EchoMode.Normal)
            self.toggle_key_btn.setText("Hide Key")
        else:
            self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.toggle_key_btn.setText("Show Key")

    def _refresh_table(self) -> None:
        entries = self.store.list_entries(self.search_input.text() if hasattr(self, "search_input") else "")
        self.table.setRowCount(len(entries))
        for i, entry in enumerate(entries):
            self.table.setItem(i, 0, QTableWidgetItem(str(entry.id)))
            self.table.setItem(i, 1, QTableWidgetItem(entry.name))
            self.table.setItem(i, 2, QTableWidgetItem(entry.endpoint))
            self.table.setItem(i, 3, QTableWidgetItem("*" * min(16, len(entry.api_key))))

    def _valid_inputs(self) -> bool:
        name = self.name_input.text().strip()
        endpoint = self.endpoint_input.text().strip()
        key = self.key_input.text().strip()
        if not name or not endpoint or not key:
            self._warn("All fields are required.")
            return False
        parsed = urlparse(endpoint)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            self._warn("URL endpoint must be a valid http/https URL.")
            return False
        return True

    def add_entry(self) -> None:
        if not self._valid_inputs():
            return
        try:
            self.store.add_entry(
                self.name_input.text(),
                self.endpoint_input.text(),
                self.key_input.text(),
            )
        except sqlite3.IntegrityError:
            self._warn("Name must be unique.")
            return
        self.clear_form()
        self._refresh_table()

    def update_entry(self) -> None:
        if self.selected_id is None:
            self._warn("Select a row to update.")
            return
        if not self._valid_inputs():
            return
        try:
            self.store.update_entry(
                self.selected_id,
                self.name_input.text(),
                self.endpoint_input.text(),
                self.key_input.text(),
            )
        except sqlite3.IntegrityError:
            self._warn("Name must be unique.")
            return
        self.clear_form()
        self._refresh_table()

    def delete_entry(self) -> None:
        if self.selected_id is None:
            self._warn("Select a row to delete.")
            return
        self.store.delete_entry(self.selected_id)
        self.clear_form()
        self._refresh_table()

    def clear_form(self) -> None:
        self.selected_id = None
        self.name_input.clear()
        self.endpoint_input.clear()
        self.key_input.clear()
        self.table.clearSelection()

    def on_select(self) -> None:
        selected = self.table.selectedItems()
        if not selected:
            return
        row = selected[0].row()
        row_id = int(self.table.item(row, 0).text())
        name = self.table.item(row, 1).text()
        entry = self.store.get_by_name(name)
        if entry is None:
            return
        self.selected_id = row_id
        self.name_input.setText(entry.name)
        self.endpoint_input.setText(entry.endpoint)
        self.key_input.setText(entry.api_key)

    def export_json(self) -> None:
        output, _ = QFileDialog.getSaveFileName(self, "Export API Keys", "centerapi_keys.json", "JSON (*.json)")
        if not output:
            return
        data = [
            {"name": e.name, "endpoint": e.endpoint, "key": e.api_key}
            for e in self.store.list_entries()
        ]
        Path(output).write_text(json.dumps(data, indent=2), encoding="utf-8")
        self._info(f"Exported {len(data)} entries.")

    def import_json(self) -> None:
        source, _ = QFileDialog.getOpenFileName(self, "Import API Keys", "", "JSON (*.json)")
        if not source:
            return
        try:
            payload = json.loads(Path(source).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            self._warn(f"Invalid JSON file: {exc}")
            return
        if not isinstance(payload, list):
            self._warn("JSON must be an array of objects.")
            return

        added = 0
        for item in payload:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            endpoint = str(item.get("endpoint", "")).strip()
            key = str(item.get("key", "")).strip()
            if not (name and endpoint and key):
                continue
            try:
                self.store.add_entry(name, endpoint, key)
                added += 1
            except sqlite3.IntegrityError:
                continue

        self._refresh_table()
        self._info(f"Imported {added} entries.")

    def _update_proxy_status(self) -> None:
        if self.proxy.running and self.proxy.port is not None:
            self.proxy_status.setText(f"Running on http://127.0.0.1:{self.proxy.port}")
            self.start_btn.setEnabled(False)
            self.stop_btn.setEnabled(True)
        else:
            self.proxy_status.setText("Stopped")
            self.start_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)

    def start_proxy(self) -> None:
        try:
            self.proxy.start(int(self.port_spin.value()))
        except OSError as exc:
            self._warn(f"Proxy start failed: {exc}")
            return
        except RuntimeError as exc:
            self._warn(str(exc))
            return
        self._update_proxy_status()
        self._info(
            "Proxy route:\n"
            f"http://127.0.0.1:{self.proxy.port}/<name>/<path>\n\n"
            "Stored key is forwarded as Authorization: Bearer <key>."
        )

    def stop_proxy(self) -> None:
        self.proxy.stop()
        self._update_proxy_status()

    def _flush_logs(self) -> None:
        while True:
            try:
                line = self.log_queue.get_nowait()
            except Empty:
                break
            ts = datetime.now().strftime("%H:%M:%S")
            self.logs.append(f"[{ts}] {line}")

    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, "CenterAPI", text)

    def _info(self, text: str) -> None:
        QMessageBox.information(self, "CenterAPI", text)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.proxy.stop()
        event.accept()
