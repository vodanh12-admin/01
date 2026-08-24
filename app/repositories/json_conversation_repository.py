"""JSON-backed conversation persistence (legacy / migration source)."""

from __future__ import annotations

import json
import secrets
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.constants import (
    CONVERSATIONS_DIR,
    CONVERSATIONS_INDEX_FILE,
    DATA_DIR,
    LEGACY_MEMORY_FILE,
    TITLE_MAX_LEN,
)
from app.core.exceptions import StorageError
from app.core.logging_config import get_logger

logger = get_logger(__name__)


class JsonConversationRepository:
    def __init__(
        self,
        data_dir: Path | None = None,
        conversations_dir: Path | None = None,
        index_file: Path | None = None,
        legacy_file: Path | None = None,
    ) -> None:
        self.data_dir = data_dir or DATA_DIR
        self.conversations_dir = conversations_dir or CONVERSATIONS_DIR
        self.index_file = index_file or CONVERSATIONS_INDEX_FILE
        self.legacy_file = legacy_file or LEGACY_MEMORY_FILE

    def _ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.conversations_dir.mkdir(parents=True, exist_ok=True)

    def conversation_path(self, conv_id: str) -> Path:
        return self.conversations_dir / f"{conv_id}.json"

    def load_index(self) -> list[dict[str, Any]]:
        if not self.index_file.exists():
            return []
        try:
            with self.index_file.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed to load conversation index: %s", exc)
            return []

    def save_index(self, index: list[dict[str, Any]]) -> None:
        try:
            self._ensure_dirs()
            with self.index_file.open("w", encoding="utf-8") as f:
                json.dump(index, f, ensure_ascii=False, indent=2)
        except OSError as exc:
            logger.error("Cannot save conversation index: %s", exc, exc_info=True)
            raise StorageError(f"Không lưu được danh sách hội thoại: {exc}") from exc

    def load_history(self, conv_id: str) -> list[dict[str, Any]]:
        path = self.conversation_path(conv_id)
        if not path.exists():
            return []
        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed to load conversation %s: %s", conv_id, exc)
            return []

    def save_history(self, conv_id: str, history: list[dict[str, Any]]) -> None:
        try:
            self._ensure_dirs()
            with self.conversation_path(conv_id).open("w", encoding="utf-8") as f:
                json.dump(history, f, ensure_ascii=False, indent=2)
        except OSError as exc:
            logger.error("Cannot save conversation %s: %s", conv_id, exc, exc_info=True)
            raise StorageError(f"Không lưu được hội thoại: {exc}") from exc

    def delete_conversation(self, conv_id: str) -> None:
        index = [e for e in self.load_index() if e.get("id") != conv_id]
        self.save_index(index)
        path = self.conversation_path(conv_id)
        if path.exists():
            try:
                path.unlink()
            except OSError as exc:
                logger.warning("Could not delete conversation file %s: %s", conv_id, exc)

    @staticmethod
    def generate_id() -> str:
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S%f")
        return f"{timestamp}{secrets.token_hex(4)}"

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
        entry = {
            "id": conv_id,
            "title": title or "Cuộc trò chuyện mới",
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        index = self.load_index()
        index.insert(0, entry)
        self.save_index(index)
        self.save_history(conv_id, [])
        return entry

    def touch(self, conv_id: str, title: str | None = None) -> None:
        index = self.load_index()
        found = False
        now = datetime.now().isoformat(timespec="seconds")
        for entry in index:
            if entry.get("id") == conv_id:
                entry["updated_at"] = now
                if title:
                    entry["title"] = title
                found = True
                break
        if not found:
            index.insert(
                0,
                {
                    "id": conv_id,
                    "title": title or "Cuộc trò chuyện mới",
                    "updated_at": now,
                },
            )
        index.sort(key=lambda e: e.get("updated_at", ""), reverse=True)
        self.save_index(index)

    def migrate_legacy_if_needed(self) -> None:
        if self.load_index():
            return
        legacy_history: list[dict[str, Any]] = []
        if self.legacy_file.exists():
            try:
                with self.legacy_file.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    legacy_history = data
            except (OSError, json.JSONDecodeError):
                legacy_history = []
        title = None
        if legacy_history:
            first_user = next(
                (m.get("text", "") for m in legacy_history if m.get("role") == "user"),
                "",
            )
            title = self.make_title(first_user)
        entry = self.create(title=title)
        if legacy_history:
            self.save_history(entry["id"], legacy_history)

    def has_data(self) -> bool:
        if self.load_index():
            return True
        if self.legacy_file.exists():
            return True
        return self.conversations_dir.exists() and any(self.conversations_dir.glob("*.json"))
