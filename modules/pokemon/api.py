"""TCGdex API + image download. No UI."""

from __future__ import annotations

import urllib.error
import urllib.request
from io import BytesIO
from typing import Any
from urllib.parse import urlparse

from app.core.logging_config import get_logger

logger = get_logger(__name__)


class PokemonAPI:
    def __init__(self, language: Any = None) -> None:
        from tcgdexsdk import Language, TCGdex

        lang = language if language is not None else Language.EN
        self._client = TCGdex(lang)

    def get_card(self, card_id: str) -> Any | None:
        try:
            return self._client.card.getSync(card_id)
        except (OSError, ConnectionError, TimeoutError, ValueError, TypeError, KeyError) as exc:
            logger.debug("get_card(%s) failed: %s", card_id, exc)
            return None

    def list_by_name(self, name: str) -> list[Any]:
        try:
            result = self._client.card.listSync({"name": name})
            return list(result) if result else []
        except (OSError, ConnectionError, TimeoutError, ValueError, TypeError, KeyError) as exc:
            logger.debug("list_by_name(%s) failed: %s", name, exc)
            return []

    def list_all(self) -> list[Any]:
        try:
            result = self._client.card.listSync()
            return list(result) if result else []
        except (OSError, ConnectionError, TimeoutError, ValueError, TypeError, KeyError) as exc:
            logger.warning("list_all failed: %s", exc)
            return []

    def download_image(
        self,
        card: Any,
        *,
        max_size: tuple[int, int] = (500, 700),
        timeout: int = 15,
    ) -> Any | None:
        try:
            from PIL import Image
            from tcgdexsdk.enums import Extension, Quality

            img_url = card.get_image_url(quality=Quality.HIGH, extension=Extension.PNG)
            parsed = urlparse(img_url)
            if parsed.scheme not in ("http", "https"):
                logger.warning("Bỏ qua URL ảnh không hợp lệ: %s", img_url)
                return None
            request = urllib.request.Request(img_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                image_data = response.read()
            image = Image.open(BytesIO(image_data)).convert("RGB")
            image.thumbnail(max_size, Image.Resampling.LANCZOS)
            return image
        except (
            urllib.error.URLError,
            urllib.error.HTTPError,
            OSError,
            TimeoutError,
            ValueError,
            TypeError,
            AttributeError,
        ) as exc:
            logger.warning("Image download failed: %s", exc)
            return None
