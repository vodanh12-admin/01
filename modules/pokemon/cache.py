"""In-memory card list cache for autocomplete."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from app.core.logging_config import get_logger

logger = get_logger(__name__)


class CardsCache:
    def __init__(self, loader: Callable[[], list[Any]]) -> None:
        self._loader = loader
        self._cards: list[Any] = []
        self._loading = False
        self._lock = threading.Lock()

    @property
    def cards(self) -> list[Any]:
        return self._cards

    @property
    def is_ready(self) -> bool:
        return bool(self._cards)

    @property
    def is_loading(self) -> bool:
        return self._loading

    def ensure_async(self) -> None:
        with self._lock:
            if self._cards or self._loading:
                return
            self._loading = True

        def worker() -> None:
            try:
                result = self._loader()
                with self._lock:
                    self._cards = result or []
            except Exception as exc:
                logger.warning("Cards cache load failed: %s", exc)
            finally:
                with self._lock:
                    self._loading = False

        threading.Thread(target=worker, daemon=True, name="pokemon-cache").start()

    def suggest(self, query: str, limit: int = 8) -> list[str]:
        q = query.strip().lower()
        if not q or not self._cards:
            return []
        matches = [
            f"{card.name} ({card.id})"
            for card in self._cards
            if q in str(getattr(card, "name", "")).lower()
            or q in str(getattr(card, "id", "")).lower()
        ]
        return matches[:limit]
