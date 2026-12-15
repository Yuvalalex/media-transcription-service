"""SQLite connections (ADR 0003): WAL, busy_timeout, one short-lived connection per operation."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id                 TEXT PRIMARY KEY,
    status             TEXT NOT NULL,
    filename           TEXT NOT NULL,
    stored_name        TEXT NOT NULL,
    size_bytes         INTEGER NOT NULL,
    duration_sec       REAL NOT NULL,
    requested_language TEXT,
    hotwords           TEXT,
    content_key        TEXT,
    created_at         TEXT NOT NULL,
    started_at         TEXT,
    finished_at        TEXT,
    progress           REAL NOT NULL DEFAULT 0,
    processing_sec     REAL,
    error_code         TEXT,
    error_message      TEXT,
    result_json        TEXT,
    partial_json       TEXT,
    cached_from        TEXT
);
CREATE INDEX IF NOT EXISTS jobs_status_created ON jobs (status, created_at);
CREATE INDEX IF NOT EXISTS jobs_finished ON jobs (finished_at);
CREATE INDEX IF NOT EXISTS jobs_content_key ON jobs (content_key, status);
"""


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    """A fresh connection per operation, so API threads and workers never share one."""
    connection = sqlite3.connect(path, timeout=5.0, isolation_level=None)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA foreign_keys = ON")
        yield connection
    finally:
        connection.close()


def init_schema(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(SCHEMA)
