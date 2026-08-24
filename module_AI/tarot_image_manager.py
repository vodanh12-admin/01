"""
Tarot Image Manager — load / resize / rotate (reversed) / cache ảnh lá bài.

Không crash khi thiếu file; trả placeholder vẽ bằng Pillow.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.core.logging_config import get_logger

logger = get_logger(__name__)

try:
    from PIL import Image, ImageDraw, ImageFont

    HAS_PIL = True
except ImportError:  # pragma: no cover
    HAS_PIL = False
    Image = None  # type: ignore[assignment,misc]
    ImageDraw = None  # type: ignore[assignment,misc]
    ImageFont = None  # type: ignore[assignment,misc]

try:
    from PIL import ImageTk  # requires tkinter
except ImportError:  # pragma: no cover
    ImageTk = None  # type: ignore[assignment,misc]

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_TAROT_DIR = _PROJECT_ROOT / "assets" / "tarot"


def slugify_card_name(name: str) -> str:
    """The Fool → the_fool; Ace of Cups → ace_of_cups."""
    s = name.strip().lower()
    s = re.sub(r"[^\w\s-]", "", s)
    s = re.sub(r"[\s-]+", "_", s)
    return s


class TarotImageManager:
    """Quản lý ảnh 78 lá — cache theo (name, orientation, w, h)."""

    DEFAULT_SIZE = (120, 192)

    def __init__(self, tarot_dir: Path | None = None) -> None:
        self.tarot_dir = Path(tarot_dir) if tarot_dir else _DEFAULT_TAROT_DIR
        self.tarot_dir.mkdir(parents=True, exist_ok=True)
        self._photo_cache: dict[tuple[str, str, int, int], Any] = {}
        if not HAS_PIL:
            logger.warning("Pillow chưa cài — ảnh Tarot sẽ dùng placeholder text.")

    def get_image_path(self, card: dict[str, Any]) -> Path | None:
        """Trả Path nếu file tồn tại, else None."""
        img_rel = card.get("image")
        if img_rel:
            p = Path(str(img_rel))
            if not p.is_absolute():
                p = _PROJECT_ROOT / p
            if p.is_file():
                return p

        name = str(card.get("name") or "")
        if not name:
            return None
        slug = slugify_card_name(name)
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            candidate = self.tarot_dir / f"{slug}{ext}"
            if candidate.is_file():
                return candidate
        return None

    def get_placeholder(self, size: tuple[int, int], card_name: str = "?") -> Any | None:
        if not HAS_PIL or ImageTk is None:
            return None
        w, h = size
        img = Image.new("RGB", (w, h), (36, 26, 53))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([4, 4, w - 5, h - 5], radius=10, outline=(192, 132, 252), width=2)
        try:
            font = ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", max(10, w // 12)
            )
        except OSError:
            font = ImageFont.load_default()
        # wrap name
        words = str(card_name).split()
        lines: list[str] = []
        cur = ""
        for word in words:
            test = (cur + " " + word).strip()
            if draw.textbbox((0, 0), test, font=font)[2] > w - 16:
                if cur:
                    lines.append(cur)
                cur = word
            else:
                cur = test
        if cur:
            lines.append(cur)
        y = h // 2 - 10 * len(lines)
        for line in lines[:4]:
            bbox = draw.textbbox((0, 0), line, font=font)
            tw = bbox[2] - bbox[0]
            draw.text(((w - tw) // 2, y), line, fill=(243, 232, 255), font=font)
            y += 16
        return ImageTk.PhotoImage(img)

    def get_photo(
        self,
        card: dict[str, Any],
        size: tuple[int, int] | None = None,
    ) -> Any | None:
        """Trả ImageTk.PhotoImage (đã rotate nếu reversed). Cache theo key."""
        if not HAS_PIL or ImageTk is None:
            return None
        name = str(card.get("name") or "unknown")
        orientation = str(card.get("orientation") or "upright")
        w, h = size or self.DEFAULT_SIZE
        cache_key = (name, orientation, w, h)
        if cache_key in self._photo_cache:
            return self._photo_cache[cache_key]

        path = self.get_image_path(card)
        if path is None:
            photo = self.get_placeholder((w, h), card_name=name)
            if photo is not None:
                self._photo_cache[cache_key] = photo
            return photo

        try:
            img = Image.open(path).convert("RGB")
            img = img.resize((w, h), Image.Resampling.LANCZOS)
            if orientation == "reversed":
                img = img.rotate(180, expand=True)
                if img.size != (w, h):
                    img = img.resize((w, h), Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(img)
            self._photo_cache[cache_key] = photo
            return photo
        except OSError as exc:
            logger.warning("Failed to load %s: %s", path, exc)
            photo = self.get_placeholder((w, h), card_name=name)
            if photo is not None:
                self._photo_cache[cache_key] = photo
            return photo

    def clear_cache(self) -> None:
        self._photo_cache.clear()

    def check_assets(self, cards: list[dict[str, Any]]) -> dict[str, Any]:
        found, missing = [], []
        for c in cards:
            if self.get_image_path(c):
                found.append(c.get("name"))
            else:
                missing.append(c.get("name"))
        return {
            "total": len(cards),
            "found": len(found),
            "missing": len(missing),
            "missing_names": missing,
        }


# Singleton tiện dụng
_default_manager: TarotImageManager | None = None


def get_tarot_image_manager() -> TarotImageManager:
    global _default_manager
    if _default_manager is None:
        _default_manager = TarotImageManager()
    return _default_manager
