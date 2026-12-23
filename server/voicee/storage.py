"""SQLite storage. Calls are short and local, so they run directly on the event loop."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

# Append only. Each entry upgrades the database by one version.
MIGRATIONS = [
    """
    CREATE TABLE generations (
        id TEXT PRIMARY KEY, title TEXT NOT NULL, text TEXT NOT NULL, engine TEXT NOT NULL,
        voice TEXT NOT NULL, settings TEXT NOT NULL, format TEXT NOT NULL, duration REAL NOT NULL,
        size INTEGER NOT NULL, peaks TEXT NOT NULL, file TEXT NOT NULL, created REAL NOT NULL
    );
    CREATE INDEX generations_created ON generations(created DESC);
    CREATE TABLE jobs (
        id TEXT PRIMARY KEY, batch_id TEXT, title TEXT NOT NULL, text TEXT NOT NULL,
        settings TEXT NOT NULL, status TEXT NOT NULL, chunks_total INTEGER NOT NULL DEFAULT 0,
        chunks_done INTEGER NOT NULL DEFAULT 0, error TEXT, generation_id TEXT,
        created REAL NOT NULL, finished REAL, seq INTEGER NOT NULL
    );
    CREATE INDEX jobs_status ON jobs(status, seq);
    CREATE INDEX jobs_batch ON jobs(batch_id);
    CREATE TABLE job_chunks (
        job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE, position INTEGER NOT NULL,
        text TEXT NOT NULL, pause REAL NOT NULL, done INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (job_id, position)
    );
    CREATE TABLE presets (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, settings TEXT NOT NULL, created REAL NOT NULL
    );
    CREATE TABLE dictionary (
        id TEXT PRIMARY KEY, term TEXT NOT NULL COLLATE NOCASE UNIQUE,
        pronunciation TEXT NOT NULL, created REAL NOT NULL
    );
    CREATE TABLE api_keys (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL, hash TEXT NOT NULL UNIQUE,
        prefix TEXT NOT NULL, created REAL NOT NULL, last_used REAL
    );
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """,
    # Older single voiceovers get their total time. In a batch that would be mostly waiting.
    """
    ALTER TABLE jobs ADD COLUMN generation_seconds REAL NOT NULL DEFAULT 0;
    ALTER TABLE generations ADD COLUMN generation_seconds REAL;
    UPDATE jobs SET generation_seconds = MAX(finished - created, 0)
        WHERE status = 'completed' AND batch_id IS NULL AND finished IS NOT NULL;
    UPDATE generations SET generation_seconds = (
        SELECT j.generation_seconds FROM jobs j
        WHERE j.generation_id = generations.id AND j.batch_id IS NULL AND j.finished IS NOT NULL
    );
    """,
]


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:20]}"


class Storage:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.audio_dir = data_dir / "audio"
        self.jobs_dir = data_dir / "jobs"
        for folder in (self.audio_dir, self.jobs_dir):
            folder.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(data_dir / "voicee.db", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.execute("PRAGMA busy_timeout=5000")
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError("This data folder was created by a newer version of Voicee.")
        for number, script in enumerate(MIGRATIONS[version:], version + 1):
            self._db.executescript(f"BEGIN;{script};PRAGMA user_version={number};COMMIT;")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def rows(self, sql: str, *args: Any) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._db.execute(sql, args)]

    def row(self, sql: str, *args: Any) -> dict | None:
        found = self.rows(sql, *args)
        return found[0] if found else None

    def run(self, sql: str, *args: Any) -> int:
        with self._lock, self._db:
            return self._db.execute(sql, args).rowcount

    def insert(self, table: str, **values: Any) -> None:
        names = ", ".join(values)
        marks = ", ".join("?" * len(values))
        self.run(f"INSERT INTO {table} ({names}) VALUES ({marks})", *values.values())

    def insert_many(self, table: str, items: list[dict]) -> None:
        if not items:
            return
        names = ", ".join(items[0])
        marks = ", ".join("?" * len(items[0]))
        with self._lock, self._db:
            self._db.executemany(
                f"INSERT INTO {table} ({names}) VALUES ({marks})",
                [tuple(item.values()) for item in items],
            )

    # Saved settings

    def get_settings(self) -> dict:
        saved = self.rows("SELECT key, value FROM settings")
        return {row["key"]: json.loads(row["value"]) for row in saved}

    def save_setting(self, key: str, value: Any) -> None:
        self.run(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", key, json.dumps(value)
        )

    # History

    def delete_generation(self, generation_id: str) -> bool:
        found = self.row("SELECT file FROM generations WHERE id = ?", generation_id)
        if not found:
            return False
        (self.audio_dir / found["file"]).unlink(missing_ok=True)
        self.run("DELETE FROM generations WHERE id = ?", generation_id)
        self.run("UPDATE jobs SET generation_id = NULL WHERE generation_id = ?", generation_id)
        return True

    def purge_history(self, days: int) -> int:
        if days <= 0:
            return 0
        old = self.rows("SELECT id FROM generations WHERE created < ?", time.time() - days * 86_400)
        return sum(self.delete_generation(item["id"]) for item in old)
