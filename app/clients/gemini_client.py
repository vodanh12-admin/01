"""
Gemini API client wrapper.

Only responsible for talking to the Google GenAI SDK.
Supports multi-key rotation via ApiKeyManager.
No UI, no persistence, no memory compression.
"""

from __future__ import annotations

from typing import Any

from app.core.api_key_manager import ApiKeyManager, get_api_key_manager
from app.core.constants import SYSTEM_INSTRUCTION
from app.core.exceptions import ConfigurationError
from app.core.logging_config import get_logger

logger = get_logger(__name__)


def get_api_keys() -> list[str]:
    """Tương thích ngược: trả về danh sách key hiện có."""
    return get_api_key_manager().get_keys()


def build_content_history(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Format history for Gemini chat.create.

    Enforces alternating user/model and user-first to avoid API rejection.
    """
    formatted: list[dict[str, Any]] = []
    last_role = None
    for message in history:
        role = message.get("role")
        text = message.get("text", "")
        if role not in {"user", "model"} or not text:
            continue
        if role == last_role:
            continue
        if last_role is None and role == "model":
            formatted.append({"role": "user", "parts": [{"text": "[Bắt đầu lại ngữ cảnh]"}]})
        formatted.append({"role": role, "parts": [{"text": text}]})
        last_role = role
    return formatted


class GeminiClient:
    """Thin wrapper around google.genai Client với hỗ trợ multi-key."""

    def __init__(
        self,
        api_key: str | None = None,
        key_manager: ApiKeyManager | None = None,
    ) -> None:
        self._manager = key_manager or get_api_key_manager()

        if api_key:
            # Một key tường minh (không đụng manager)
            self.api_keys = [api_key]
            self.key_index = 0
            self._uses_manager = False
            self._client = self._create_sdk_client(api_key)
        else:
            keys = self._manager.get_keys()
            if not keys:
                raise ConfigurationError(
                    "GEMINI_API_KEY chưa được cấu hình. "
                    "Hãy mở mục «API Keys» trên giao diện hoặc tạo file .env "
                    "từ .env.example và điền khóa API."
                )
            self.api_keys = keys
            self.key_index = self._manager.current_index()
            self._uses_manager = True
            current = self._manager.current_key() or keys[0]
            self._client = self._create_sdk_client(current)

    @staticmethod
    def _create_sdk_client(api_key: str) -> Any:
        from google import genai

        return genai.Client(api_key=api_key)

    @property
    def raw(self) -> Any:
        return self._client

    def current_key_masked(self) -> str:
        if self._uses_manager:
            return self._manager.mask_key()
        if self.api_keys:
            return self._manager.mask_key(self.api_keys[0])
        return "(chưa có)"

    def rotate_key(self) -> bool:
        """
        Chuyển sang key tiếp theo và tạo lại SDK client.

        Returns:
            True nếu đã chuyển (hoặc chỉ có 1 key nhưng vẫn giữ nguyên).
            False nếu không còn key nào.
        """
        if self._uses_manager:
            new_key = self._manager.rotate()
            if not new_key:
                return False
            self.api_keys = self._manager.get_keys()
            self.key_index = self._manager.current_index()
            self._client = self._create_sdk_client(new_key)
            return True

        # Trường hợp khởi tạo bằng 1 key tường minh: không rotate được
        if len(self.api_keys) <= 1:
            return False
        self.key_index = (self.key_index + 1) % len(self.api_keys)
        self._client = self._create_sdk_client(self.api_keys[self.key_index])
        return True

    def recreate_with_current_key(self) -> None:
        """Tạo lại SDK client với key hiện tại (sau khi manager đổi key bên ngoài)."""
        if self._uses_manager:
            key = self._manager.current_key()
            if key:
                self.api_keys = self._manager.get_keys()
                self.key_index = self._manager.current_index()
                self._client = self._create_sdk_client(key)
        elif self.api_keys:
            self._client = self._create_sdk_client(self.api_keys[self.key_index])

    def create_chat(self, model: str, history: list[dict[str, Any]] | None = None) -> Any:
        from google.genai import types

        formatted = build_content_history(history or [])
        config = types.GenerateContentConfig(system_instruction=SYSTEM_INSTRUCTION)
        return self._client.chats.create(
            model=model,
            config=config,
            history=formatted or None,
        )

    def generate_content(self, model: str, contents: str) -> Any:
        return self._client.models.generate_content(model=model, contents=contents)

    def upload_file(self, path: str) -> Any:
        return self._client.files.upload(file=path)
