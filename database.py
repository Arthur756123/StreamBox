"""SQLite persistence for settings, favourites and playback progress."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import sqlite3
import time


def default_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    folder = base / "StreamBox"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


@dataclass
class Progress:
    media_id: str
    path: str
    position_ms: int
    duration_ms: int
    completed: bool
    updated_at: float

    @property
    def fraction(self) -> float:
        return min(1.0, max(0.0, self.position_ms / self.duration_ms)) if self.duration_ms > 0 else 0.0


class Database:
    def __init__(self, db_path: str | Path | None = None):
        self.path = Path(db_path) if db_path else default_data_dir() / "streambox.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA foreign_keys=ON")
        self._create_schema()

    def _create_schema(self) -> None:
        with self._connection:
            self._connection.executescript("""
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS progress (
                    media_id TEXT PRIMARY KEY,
                    path TEXT NOT NULL,
                    position_ms INTEGER NOT NULL DEFAULT 0,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    completed INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS favourites (
                    media_id TEXT PRIMARY KEY,
                    added_at REAL NOT NULL
                );
            """)

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self._connection.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._connection:
            self._connection.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def save_progress(self, media_id: str, path: str | Path, position_ms: int, duration_ms: int) -> None:
        position_ms = max(0, int(position_ms))
        duration_ms = max(0, int(duration_ms))
        completed = int(duration_ms > 0 and position_ms >= duration_ms * 0.92)
        now = time.time()
        with self._connection:
            self._connection.execute("""
                INSERT INTO progress(media_id,path,position_ms,duration_ms,completed,updated_at)
                VALUES(?,?,?,?,?,?)
                ON CONFLICT(media_id) DO UPDATE SET
                    path=excluded.path,
                    position_ms=excluded.position_ms,
                    duration_ms=MAX(progress.duration_ms, excluded.duration_ms),
                    completed=excluded.completed,
                    updated_at=excluded.updated_at
            """, (media_id, str(path), position_ms, duration_ms, completed, now))

    def mark_watched(self, media_id: str, path: str) -> None:
        now = time.time()
        with self._connection:
            self._connection.execute("""
                INSERT INTO progress(media_id,path,position_ms,duration_ms,completed,updated_at)
                VALUES(?,?,0,0,1,?)
                ON CONFLICT(media_id) DO UPDATE SET completed=1, updated_at=excluded.updated_at
            """, (media_id, path, now))

    def get_progress(self, media_id: str) -> Progress | None:
        row = self._connection.execute("SELECT * FROM progress WHERE media_id=?", (media_id,)).fetchone()
        return self._row_to_progress(row) if row else None

    def all_progress(self) -> list[Progress]:
        rows = self._connection.execute("SELECT * FROM progress ORDER BY updated_at DESC").fetchall()
        return [self._row_to_progress(row) for row in rows]

    def continue_watching(self, limit: int = 30) -> list[Progress]:
        rows = self._connection.execute(
            "SELECT * FROM progress WHERE completed=0 AND position_ms>30000 ORDER BY updated_at DESC LIMIT ?",
            (max(1, limit),),
        ).fetchall()
        return [self._row_to_progress(row) for row in rows]

    @staticmethod
    def _row_to_progress(row: sqlite3.Row) -> Progress:
        return Progress(row["media_id"], row["path"], row["position_ms"], row["duration_ms"], bool(row["completed"]), row["updated_at"])

    def is_watched(self, media_id: str) -> bool:
        row = self._connection.execute("SELECT completed FROM progress WHERE media_id=?", (media_id,)).fetchone()
        return bool(row and row["completed"])

    def toggle_favourite(self, media_id: str) -> bool:
        """Toggle a favourite and return its new enabled state."""
        exists = self.is_favourite(media_id)
        with self._connection:
            if exists:
                self._connection.execute("DELETE FROM favourites WHERE media_id=?", (media_id,))
                return False
            self._connection.execute("INSERT INTO favourites(media_id,added_at) VALUES(?,?)", (media_id, time.time()))
            return True

    def is_favourite(self, media_id: str) -> bool:
        return self._connection.execute("SELECT 1 FROM favourites WHERE media_id=?", (media_id,)).fetchone() is not None

    def favourites(self) -> set[str]:
        return {row[0] for row in self._connection.execute("SELECT media_id FROM favourites")}

    def close(self) -> None:
        self._connection.close()
