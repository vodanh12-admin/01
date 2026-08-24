"""
SQLite-backed conversation persistence.

Same public API as the legacy JSON repository so services need no changes.
"""

from __future__ import annotations

import secrets
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.constants import DATABASE_PATH, TITLE_MAX_LEN
from app.core.exceptions import StorageError
from app.core.logging_config import get_logger
from app.repositories.database import get_connection, init_database

logger = get_logger(__name__)


class SqliteConversationRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or DATABASE_PATH
        init_database(self.db_path)

    # ----- index -----

    def load_index(self) -> list[dict[str, Any]]:
        try:
            with get_connection(self.db_path) as conn:
                rows = conn.execute(
                    "SELECT id, title, updated_at FROM conversations ORDER BY updated_at DESC"
                ).fetchall()
            return [
                {"id": r["id"], "title": r["title"], "updated_at": r["updated_at"]} for r in rows
            ]
        except Exception as exc:
            logger.error("load_index failed: %s", exc, exc_info=True)
            return []

    def save_index(self, index: list[dict[str, Any]]) -> None:
        """Replace conversation metadata from a full index list (compat)."""
        try:
            with get_connection(self.db_path) as conn:
                existing = {
                    r["id"] for r in conn.execute("SELECT id FROM conversations").fetchall()
                }
                incoming = {e["id"] for e in index if e.get("id")}
                for gone in existing - incoming:
                    conn.execute("DELETE FROM conversations WHERE id = ?", (gone,))
                for entry in index:
                    conv_id = entry.get("id")
                    if not conv_id:
                        continue
                    conn.execute(
                        """
                        INSERT INTO conversations (id, title, updated_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(id) DO UPDATE SET
                            title = excluded.title,
                            updated_at = excluded.updated_at
                        """,
                        (
                            conv_id,
                            entry.get("title") or "Cuộc trò chuyện mới",
                            entry.get("updated_at") or datetime.now().isoformat(timespec="seconds"),
                        ),
                    )
        except Exception as exc:
            logger.error("save_index failed: %s", exc, exc_info=True)
            raise StorageError(f"Không lưu được danh sách hội thoại: {exc}") from exc

    # ----- history -----

    def load_history(self, conv_id: str) -> list[dict[str, Any]]:
        try:
            with get_connection(self.db_path) as conn:
                rows = conn.execute(
                    "SELECT role, content FROM messages "
                    "WHERE conversation_id = ? ORDER BY position ASC",
                    (conv_id,),
                ).fetchall()
            return [{"role": r["role"], "text": r["content"]} for r in rows]
        except sqlite3.Error as exc:
            logger.warning("load_history(%s) failed: %s", conv_id, exc)
            return []

    def save_history(self, conv_id: str, history: list[dict[str, Any]]) -> None:
        try:
            with get_connection(self.db_path) as conn:
                # Ensure conversation row exists
                row = conn.execute(
                    "SELECT id FROM conversations WHERE id = ?", (conv_id,)
                ).fetchone()
                now = datetime.now().isoformat(timespec="seconds")
                if not row:
                    conn.execute(
                        "INSERT INTO conversations (id, title, updated_at) VALUES (?, ?, ?)",
                        (conv_id, "Cuộc trò chuyện mới", now),
                    )
                conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conv_id,))
                for pos, message in enumerate(history):
                    role = str(message.get("role") or "user")
                    content = str(message.get("text") or "")
                    conn.execute(
                        """
                        INSERT INTO messages
                            (conversation_id, position, role, content, created_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (conv_id, pos, role, content, now),
                    )
                conn.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (now, conv_id),
                )
        except Exception as exc:
            logger.error("save_history(%s) failed: %s", conv_id, exc, exc_info=True)
            raise StorageError(f"Không lưu được hội thoại: {exc}") from exc

    def delete_conversation(self, conv_id: str) -> None:
        try:
            with get_connection(self.db_path) as conn:
                conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conv_id,))
                conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
        except Exception as exc:
            logger.error("delete_conversation(%s) failed: %s", conv_id, exc, exc_info=True)
            raise StorageError(f"Không xóa được hội thoại: {exc}") from exc

    def conversation_path(self, conv_id: str) -> Path:
        """Compat: no per-file path; return a synthetic path under data/."""
        return self.db_path.parent / "conversations" / f"{conv_id}.json"

    @staticmethod
    def generate_id() -> str:
        # BUG-009: thêm hậu tố random ngắn để tránh trùng ID nếu 2 conversation
        # được tạo trong cùng 1 microsecond (hiếm nhưng có thể xảy ra trên máy
        # nhanh hoặc trong vòng lặp test).
        ts = datetime.now().strftime("%Y%m%d%H%M%S%f")
        return f"{ts}{secrets.token_hex(2)}"

    @staticmethod
    def make_title(first_message: str | None, max_len: int = TITLE_MAX_LEN) -> str:
        text = (first_message or "Cuộc trò chuyện mới").strip().replace("\n", " ")
        if not text:
            text = "Cuộc trò chuyện mới"
        if len(text) > max_len:
            text = text[:max_len].rstrip() + "..."
        return text

    def create(self, title: str | None = None) -> dict[str, Any]:
        conv_id = self.generate_id()
        now = datetime.now().isoformat(timespec="seconds")
        entry = {
            "id": conv_id,
            "title": title or "Cuộc trò chuyện mới",
            "updated_at": now,
        }
        try:
            with get_connection(self.db_path) as conn:
                conn.execute(
                    "INSERT INTO conversations (id, title, updated_at) VALUES (?, ?, ?)",
                    (entry["id"], entry["title"], entry["updated_at"]),
                )
        except Exception as exc:
            logger.error("create conversation failed: %s", exc, exc_info=True)
            raise StorageError(f"Không tạo được hội thoại: {exc}") from exc
        return entry

    def touch(self, conv_id: str, title: str | None = None) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        try:
            with get_connection(self.db_path) as conn:
                row = conn.execute(
                    "SELECT id FROM conversations WHERE id = ?", (conv_id,)
                ).fetchone()
                if row:
                    if title:
                        conn.execute(
                            "UPDATE conversations SET updated_at = ?, title = ? WHERE id = ?",
                            (now, title, conv_id),
                        )
                    else:
                        conn.execute(
                            "UPDATE conversations SET updated_at = ? WHERE id = ?",
                            (now, conv_id),
                        )
                else:
                    conn.execute(
                        "INSERT INTO conversations (id, title, updated_at) VALUES (?, ?, ?)",
                        (conv_id, title or "Cuộc trò chuyện mới", now),
                    )
        except Exception as exc:
            logger.error("touch(%s) failed: %s", conv_id, exc, exc_info=True)
            raise StorageError(f"Không cập nhật hội thoại: {exc}") from exc

    def migrate_legacy_if_needed(self) -> None:
        """No-op for SQLite; JSON→SQLite handled by migration module."""
        if self.load_index():
            return

    def import_conversation(
        self,
        conv_id: str,
        title: str,
        updated_at: str,
        history: list[dict[str, Any]],
    ) -> None:
        """Atomic insert of one conversation + messages (used by migration)."""
        try:
            with get_connection(self.db_path) as conn:
                conn.execute(
                    """
                    INSERT INTO conversations (id, title, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        title = excluded.title,
                        updated_at = excluded.updated_at
                    """,
                    (conv_id, title or "Cuộc trò chuyện mới", updated_at),
                )
                conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conv_id,))
                for pos, message in enumerate(history):
                    conn.execute(
                        """
                        INSERT INTO messages
                            (conversation_id, position, role, content, created_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            conv_id,
                            pos,
                            str(message.get("role") or "user"),
                            str(message.get("text") or ""),
                            updated_at,
                        ),
                    )
        except Exception as exc:
            logger.error("import_conversation(%s) failed: %s", conv_id, exc, exc_info=True)
            raise StorageError(f"Không import được hội thoại: {exc}") from exc

    def count_conversations(self) -> int:
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM conversations").fetchone()
            return int(row["c"]) if row else 0

    def count_messages(self) -> int:
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM messages").fetchone()
            return int(row["c"]) if row else 0
