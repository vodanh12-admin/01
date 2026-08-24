"""Token estimation utilities."""

from __future__ import annotations

from typing import Any

from app.core.constants import CHARS_PER_TOKEN


class TokenCounter:
    """
    Estimate tokens from text.

    Current strategy: character heuristic (len // 4).
    Future: plug exact tokenizer without changing callers.
    """

    def __init__(self, chars_per_token: int = CHARS_PER_TOKEN) -> None:
        self.chars_per_token = max(1, chars_per_token)

    def estimate(self, text: str | None) -> int:
        if not text:
            return 0
        return max(1, len(text) // self.chars_per_token)

    def estimate_history(self, history: list[dict[str, Any]]) -> int:
        return sum(self.estimate(message.get("text", "")) for message in history)
