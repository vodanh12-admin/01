"""Conversation domain model."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.models.message import Message


@dataclass
class ConversationMeta:
    id: str
    title: str
    updated_at: str  # ISO format for JSON compatibility

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ConversationMeta:
        return cls(
            id=str(data.get("id", "")),
            title=str(data.get("title", "Cuộc trò chuyện mới")),
            updated_at=str(data.get("updated_at", "")),
        )


@dataclass
class Conversation:
    id: str
    title: str = "Cuộc trò chuyện mới"
    messages: list[Message] = field(default_factory=list)
    updated_at: datetime | None = None
