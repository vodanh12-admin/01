"""
Quản lý nhiều Gemini API key: load/save, rotate khi hết quota.

Ưu tiên nguồn:
  1. Keys do người dùng nhập trên UI (lưu tại data/user_api_keys.json)
  2. GEMINI_API_KEY / GEMINI_API_KEYS từ môi trường / .env
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Sequence

from app.core.constants import DATA_DIR
from app.core.logging_config import get_logger

logger = get_logger(__name__)

USER_KEYS_FILE = DATA_DIR / "user_api_keys.json"

# Các dấu hiệu lỗi cần chuyển key (quota / rate limit / auth tạm thời)
_QUOTA_MARKERS = (
    "429",
    "resource_exhausted",
    "resource exhausted",
    "quota",
    "rate limit",
    "rate_limit",
    "too many requests",
    "exceeded your current quota",
    "limit: 0",
    "billing",
    "permission_denied",  # đôi khi key bị disable
    "api key not valid",
    "api_key_invalid",
    "invalid api key",
    "unauthenticated",
)


class ApiKeyManager:
    """Thread-safe manager cho danh sách API key + chỉ số hiện tại."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._keys: list[str] = []
        self._index: int = 0
        self._reload()

    # ------------------------------------------------------------------
    # Load / Save
    # ------------------------------------------------------------------

    def _reload(self) -> None:
        """Gộp key từ file người dùng + môi trường (không trùng)."""
        keys: list[str] = []

        # 1. File do UI lưu
        if USER_KEYS_FILE.is_file():
            try:
                raw = json.loads(USER_KEYS_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    items = raw.get("keys", [])
                elif isinstance(raw, list):
                    items = raw
                else:
                    items = []
                for item in items:
                    k = str(item).strip()
                    if k and k not in keys:
                        keys.append(k)
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("Không đọc được %s: %s", USER_KEYS_FILE, exc)

        # 2. Biến môi trường
        single = os.getenv("GEMINI_API_KEY", "").strip()
        if single and single not in keys:
            keys.append(single)

        multi = os.getenv("GEMINI_API_KEYS", "").strip()
        if multi:
            for part in multi.split(","):
                part = part.strip()
                if part and part not in keys:
                    keys.append(part)

        with self._lock:
            self._keys = keys
            if self._index >= len(self._keys):
                self._index = 0

    def set_keys(self, keys: Sequence[str], persist: bool = True) -> list[str]:
        """
        Đặt danh sách key mới (thường từ UI).

        Args:
            keys: danh sách key (có thể chứa khoảng trắng / dòng trống).
            persist: ghi xuống data/user_api_keys.json.

        Returns:
            Danh sách key đã chuẩn hóa.
        """
        cleaned: list[str] = []
        for raw in keys:
            k = str(raw).strip()
            if k and k not in cleaned:
                cleaned.append(k)

        with self._lock:
            self._keys = cleaned
            self._index = 0

        if persist:
            self._persist(cleaned)

        logger.info("Đã cập nhật %d API key(s)", len(cleaned))
        return list(cleaned)

    def _persist(self, keys: list[str]) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        payload = {"keys": keys}
        try:
            USER_KEYS_FILE.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.error("Không ghi được user_api_keys.json: %s", exc)

    def clear_user_keys(self, persist: bool = True) -> None:
        """Xóa key do người dùng lưu; vẫn giữ key từ môi trường."""
        if USER_KEYS_FILE.is_file():
            try:
                USER_KEYS_FILE.unlink()
            except OSError as exc:
                logger.warning("Không xóa được %s: %s", USER_KEYS_FILE, exc)
        self._reload()
        if not persist:
            return
        # Giữ file trống để người dùng biết đã xóa
        self._persist([])

    # ------------------------------------------------------------------
    # Query / Rotate
    # ------------------------------------------------------------------

    def get_keys(self) -> list[str]:
        with self._lock:
            return list(self._keys)

    def has_keys(self) -> bool:
        with self._lock:
            return bool(self._keys)

    def current_key(self) -> str | None:
        with self._lock:
            if not self._keys:
                return None
            return self._keys[self._index]

    def current_index(self) -> int:
        with self._lock:
            return self._index

    def key_count(self) -> int:
        with self._lock:
            return len(self._keys)

    def rotate(self) -> str | None:
        """
        Chuyển sang key tiếp theo (circular).

        Returns:
            Key mới, hoặc None nếu không còn key nào.
        """
        with self._lock:
            if not self._keys:
                return None
            if len(self._keys) == 1:
                return self._keys[0]
            self._index = (self._index + 1) % len(self._keys)
            new_key = self._keys[self._index]
            logger.info(
                "Đã chuyển sang API key #%d/%d (masked=%s...)",
                self._index + 1,
                len(self._keys),
                new_key[:6] if len(new_key) >= 6 else "***",
            )
            return new_key

    def mask_key(self, key: str | None = None) -> str:
        k = key if key is not None else self.current_key()
        if not k:
            return "(chưa có)"
        if len(k) <= 10:
            return k[:3] + "…" + k[-2:]
        return k[:6] + "…" + k[-4:]

    # ------------------------------------------------------------------
    # Error detection
    # ------------------------------------------------------------------

    @staticmethod
    def is_quota_or_auth_error(exc: BaseException) -> bool:
        """True nếu nên thử key khác."""
        msg = str(exc).lower()
        name = type(exc).__name__.lower()
        if any(m in msg for m in _QUOTA_MARKERS):
            return True
        if any(m in name for m in ("resourceexhausted", "permissiondenied", "unauthenticated")):
            return True
        # google.genai / grpc đôi khi bọc trong ClientError
        code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
        return code in (429, 403, 401)


# Singleton dùng chung toàn app
_manager: ApiKeyManager | None = None
_manager_lock = threading.Lock()


def get_api_key_manager() -> ApiKeyManager:
    global _manager
    if _manager is None:
        with _manager_lock:
            if _manager is None:
                _manager = ApiKeyManager()
    return _manager
