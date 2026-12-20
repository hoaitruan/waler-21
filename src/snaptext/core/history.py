"""Portable SQLite capture history stored inside ./data/history.db."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class HistoryItem:
    id: int
    created_at: str
    text: str
    engine: str
    mode: str
    confidence: float
    elapsed_ms: float


class HistoryStore:
    """Lightweight searchable history store in ./data/history.db."""

    def __init__(self, db_path: Path, limit: int = 200) -> None:
        self.db_path = db_path
        self.limit = max(1, limit)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS captures (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    text TEXT NOT NULL,
                    engine TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    elapsed_ms REAL NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_captures_created ON captures(created_at DESC)"
            )

    def add(
        self,
        *,
        text: str,
        engine: str,
        mode: str,
        confidence: float,
        elapsed_ms: float,
    ) -> int:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO captures (created_at, text, engine, mode, confidence, elapsed_ms)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (now, text, engine, mode, float(confidence), float(elapsed_ms)),
            )
            row_id = int(cur.lastrowid or 0)
            # Prune old rows beyond self.limit
            conn.execute(
                """
                DELETE FROM captures
                WHERE id NOT IN (
                    SELECT id FROM captures ORDER BY id DESC LIMIT ?
                )
                """,
                (self.limit,),
            )
            return row_id

    def recent(self, n: int = 20) -> list[HistoryItem]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM captures ORDER BY id DESC LIMIT ?", (n,)
            ).fetchall()
        return [self._row_to_item(r) for r in rows]

    def search(self, query: str, n: int = 50) -> list[HistoryItem]:
        q = query.strip()
        if not q:
            return self.recent(n)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM captures WHERE text LIKE ? ORDER BY id DESC LIMIT ?",
                (f"%{q}%", n),
            ).fetchall()
        return [self._row_to_item(r) for r in rows]

    def delete(self, item_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM captures WHERE id = ?", (item_id,))

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM captures")

    @staticmethod
    def _row_to_item(row: sqlite3.Row) -> HistoryItem:
        return HistoryItem(
            id=int(row["id"]),
            created_at=str(row["created_at"]),
            text=str(row["text"]),
            engine=str(row["engine"]),
            mode=str(row["mode"]),
            confidence=float(row["confidence"]),
            elapsed_ms=float(row["elapsed_ms"]),
        )
