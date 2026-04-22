import sqlite3
from pathlib import Path
from typing import List, Optional

from .models import ApiEntry


class ApiKeyStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS api_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    endpoint TEXT NOT NULL,
                    api_key TEXT NOT NULL
                )
                """
            )

    def list_entries(self, search: str = "") -> List[ApiEntry]:
        with self._connect() as conn:
            if search.strip():
                needle = f"%{search.strip()}%"
                rows = conn.execute(
                    """
                    SELECT id, name, endpoint, api_key
                    FROM api_entries
                    WHERE name LIKE ? OR endpoint LIKE ?
                    ORDER BY name
                    """,
                    (needle, needle),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, name, endpoint, api_key
                    FROM api_entries
                    ORDER BY name
                    """
                ).fetchall()
        return [ApiEntry(*row) for row in rows]

    def get_by_name(self, name: str) -> Optional[ApiEntry]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, name, endpoint, api_key FROM api_entries WHERE name = ?",
                (name,),
            ).fetchone()
        return ApiEntry(*row) if row else None

    def add_entry(self, name: str, endpoint: str, api_key: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO api_entries(name, endpoint, api_key) VALUES (?, ?, ?)",
                (name.strip(), endpoint.strip(), api_key.strip()),
            )

    def update_entry(self, row_id: int, name: str, endpoint: str, api_key: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE api_entries
                SET name = ?, endpoint = ?, api_key = ?
                WHERE id = ?
                """,
                (name.strip(), endpoint.strip(), api_key.strip(), row_id),
            )

    def delete_entry(self, row_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM api_entries WHERE id = ?", (row_id,))
