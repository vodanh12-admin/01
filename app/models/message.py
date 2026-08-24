"""Chat message domain model."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class Message:
    role: str  # "user" | "model"
    text: str
    created_at: datetime | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"role": self.role, "text": self.text}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Message:
        return cls(
            role=str(data.get("role", "user")),
            text=str(data.get("text", "")),
        )


@dataclass
class ChatResponse:
    ok: bool
    answer: str = ""
    error: str | None = None
    compressed: bool = False

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"ok": self.ok}
        if self.ok:
            result["answer"] = self.answer
            result["compressed"] = self.compressed
        else:
            result["error"] = self.error or "Unknown error"
        return result
