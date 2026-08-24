"""Pokemon search orchestration — no UI."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PIL import Image

from app.core.logging_config import get_logger
from modules.pokemon.api import PokemonAPI
from modules.pokemon.cache import CardsCache
from modules.pokemon.translator import format_card_info

logger = get_logger(__name__)


@dataclass
class SearchResult:
    ok: bool
    card: Any | None = None
    image: Image.Image | None = None
    info_text: str = ""
    error: str | None = None


class PokemonService:
    def __init__(self, api: PokemonAPI | None = None) -> None:
        self.api = api or PokemonAPI()
        self.cache = CardsCache(loader=self.api.list_all)

    def ensure_cache(self) -> None:
        self.cache.ensure_async()

    def suggest(self, query: str) -> list[str]:
        return self.cache.suggest(query)

    def search_sync(self, query: str) -> SearchResult:
        query = (query or "").strip()
        if not query:
            return SearchResult(ok=False, error="Vui lòng nhập Tên hoặc Mã thẻ!")

        card = self.api.get_card(query)
        if card is None:
            cards = self.api.list_by_name(query)
            if cards:
                card = self.api.get_card(cards[0].id)

        if card is None:
            return SearchResult(ok=False, error=f"Không tìm thấy dữ liệu cho: '{query}'")

        image = self.api.download_image(card)
        return SearchResult(
            ok=True,
            card=card,
            image=image,
            info_text=format_card_info(card),
        )

    def search_async(
        self,
        query: str,
        on_success: Callable[[SearchResult], None],
        on_error: Callable[[str], None],
    ) -> None:
        def worker() -> None:
            try:
                result = self.search_sync(query)
                if result.ok:
                    on_success(result)
                else:
                    on_error(result.error or "Không tìm thấy.")
            except Exception as exc:
                logger.error("Pokemon search failed: %s", exc, exc_info=True)
                on_error(f"Lỗi khi tìm kiếm:\n{exc}")

        threading.Thread(target=worker, daemon=True, name="pokemon-search").start()
