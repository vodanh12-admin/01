"""
SQLite connection helpers.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.core.constants import DATABASE_PATH
from app.core.logging_config import get_logger

logger = get_logger(__name__)

# Minimal schema — avoid too many objects on constrained filesystems.
_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS conversations (
        id          TEXT PRIMARY KEY,
        title       TEXT NOT NULL DEFAULT 'Cuộc trò chuyện mới',
        updated_at  TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS messages (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        conversation_id  TEXT NOT NULL,
        position         INTEGER NOT NULL,
        role             TEXT NOT NULL,
        content          TEXT NOT NULL,
        created_at       TEXT
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_messages_conversation
        ON messages (conversation_id, position)
    """,
    """
    CREATE TABLE IF NOT EXISTS memories (
        id           TEXT PRIMARY KEY,
        category     TEXT NOT NULL DEFAULT 'general',
        content      TEXT NOT NULL,
        importance   REAL NOT NULL DEFAULT 0.5,
        created_at   TEXT NOT NULL,
        updated_at   TEXT NOT NULL
    )
    """,
)


def _configure_connection(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row


def init_database(db_path: Path | None = None) -> Path:
    path = db_path or DATABASE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30)
    try:
        _configure_connection(conn)
        for stmt in _SCHEMA_STATEMENTS:
            conn.execute(stmt)
        conn.commit()
    finally:
        conn.close()
    return path


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    path = db_path or DATABASE_PATH
    if not path.exists():
        init_database(path)
    conn = sqlite3.connect(str(path), timeout=30)
    try:
        _configure_connection(conn)
        yield conn
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception as rollback_exc:
            logger.debug("Rollback failed after error: %s", rollback_exc, exc_info=True)
        raise
    finally:
        conn.close()
