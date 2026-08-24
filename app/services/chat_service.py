"""
ChatService — orchestrates Gemini client, memory compression, and persistence.

UI / controllers call this; they never talk to Gemini or JSON files directly.
"""

from __future__ import annotations

import asyncio
import functools
from typing import Any

from app.ai.retry_policy import RetryPolicy, default_retry_policy
from app.ai.token_counter import TokenCounter
from app.clients.gemini_client import GeminiClient
from app.core.api_key_manager import ApiKeyManager, get_api_key_manager
from app.core.constants import (
    DEFAULT_MODEL,
    KEEP_RECENT_MESSAGES,
    MAX_HISTORY_TOKENS,
    SUMMARY_PROMPT_TEMPLATE,
)
from app.core.exceptions import ValidationError
from app.core.file_validation import validate_upload_file
from app.core.logging_config import get_logger
from app.models.message import ChatResponse
from app.repositories.conversation_repository import (
    ConversationRepository,
    get_conversation_repository,
)

logger = get_logger(__name__)


class ChatService:
    def __init__(
        self,
        repository: ConversationRepository | None = None,
        token_counter: TokenCounter | None = None,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        self.repo = repository or get_conversation_repository()
        self.tokens = token_counter or TokenCounter()
        self.retry = retry_policy or default_retry_policy

    # ----- session state (dict kept for compatibility with UI / Waifu) -----

    def init_bot_state(
        self,
        model: str = DEFAULT_MODEL,
        conv_id: str | None = None,
    ) -> dict[str, Any]:
        if not conv_id:
            raise RuntimeError("Thiếu mã cuộc trò chuyện (conversation id).")

        client = GeminiClient()
        history = self.repo.load_history(conv_id)
        chat = client.create_chat(model, history)

        return {
            "api_keys": client.api_keys,
            "key_index": client.key_index,
            "client": client.raw,
            "gemini": client,
            "model": model,
            "chat": chat,
            "conv_id": conv_id,
            "_service": self,
        }

    async def init_bot_async(self, model: str, conv_id: str) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            functools.partial(self.init_bot_state, model=model, conv_id=conv_id),
        )

    async def change_model_async(self, state: dict[str, Any], new_model: str) -> str:
        history = self.repo.load_history(state["conv_id"])
        gemini: GeminiClient = state.get("gemini") or GeminiClient()
        if "gemini" not in state:
            state["gemini"] = gemini
        new_chat = gemini.create_chat(new_model, history)
        state["model"] = new_model
        state["chat"] = new_chat
        state["client"] = gemini.raw
        return new_model

    # ----- messaging -----

    async def send_message_async(
        self,
        state: dict[str, Any],
        user_input: str,
        file_path: str | None = None,
    ) -> dict[str, Any]:
        contents: list[Any] = []

        if file_path:
            try:
                validated = validate_upload_file(file_path)
                uploaded = await self.retry.run(state["client"].files.upload, file=str(validated))
                contents.append(uploaded)
            except ValidationError as exc:
                return ChatResponse(ok=False, error=str(exc)).to_dict()
            except Exception as exc:
                logger.error("File upload failed: %s", exc, exc_info=True)
                return ChatResponse(ok=False, error=f"Lỗi tải tệp lên: {exc}").to_dict()

        if user_input and user_input.strip():
            contents.append(user_input)

        if not contents:
            return ChatResponse(ok=False, error="Không có nội dung để gửi.").to_dict()

        raw_history = self._raw_history(state["chat"])
        is_new = len(raw_history) == 0

        try:
            response = await self._send_with_key_failover(state, contents)
        except Exception as exc:
            logger.error("send_message failed: %s", exc, exc_info=True)
            return ChatResponse(ok=False, error=str(exc)).to_dict()

        # Quan trọng: đọc lại state["chat"] SAU khi failover — có thể đã bị
        # thay thế bởi một session mới nếu key đã được xoay vòng (BUG-001).
        history = self._extract_history(state["chat"])
        compressed = await self._maybe_compress(state, history)
        was_compressed = len(compressed) < len(history)
        self.repo.save_history(state["conv_id"], compressed)

        if was_compressed:
            gemini: GeminiClient = state.get("gemini") or GeminiClient()
            state["gemini"] = gemini
            state["chat"] = gemini.create_chat(state["model"], compressed)
            state["client"] = gemini.raw

        title = None
        if is_new:
            title = self.repo.make_title(user_input)
        await self._touch_async(state["conv_id"], title=title)

        answer = getattr(response, "text", None) or "Gemini không trả về nội dung nào."
        return ChatResponse(ok=True, answer=answer, compressed=was_compressed).to_dict()


    async def _send_with_key_failover(
        self,
        state: dict[str, Any],
        contents: list[Any],
    ) -> Any:
        """
        Gửi tin nhắn; nếu gặp lỗi quota/auth thì rotate API key và thử lại.
        Số lần thử tối đa = số key hiện có (ít nhất 1).
        """
        gemini: GeminiClient = state.get("gemini") or GeminiClient()
        state["gemini"] = gemini
        manager = get_api_key_manager()
        max_attempts = max(1, manager.key_count() or 1)
        last_exc: BaseException | None = None

        for attempt in range(max_attempts):
            try:
                return await self.retry.run(state["chat"].send_message, contents)
            except Exception as exc:
                last_exc = exc
                if not ApiKeyManager.is_quota_or_auth_error(exc):
                    raise
                if attempt >= max_attempts - 1:
                    logger.warning(
                        "Tất cả API key đều lỗi quota/auth (attempt %s/%s): %s",
                        attempt + 1,
                        max_attempts,
                        exc,
                    )
                    raise
                logger.info(
                    "API key hết quota/auth, chuyển key (attempt %s/%s): %s",
                    attempt + 1,
                    max_attempts,
                    type(exc).__name__,
                )
                if not gemini.rotate_key():
                    raise
                # Tạo lại chat session với history hiện tại để giữ ngữ cảnh
                history = self.repo.load_history(state["conv_id"])
                state["chat"] = gemini.create_chat(state["model"], history)
                state["client"] = gemini.raw
                state["api_keys"] = gemini.api_keys
                state["key_index"] = gemini.key_index

        assert last_exc is not None
        raise last_exc

    # ----- memory compression -----

    async def _maybe_compress(
        self, state: dict[str, Any], history: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        total = self.tokens.estimate_history(history)
        if total <= MAX_HISTORY_TOKENS or len(history) <= KEEP_RECENT_MESSAGES:
            return history

        old_part = history[:-KEEP_RECENT_MESSAGES]
        recent_part = history[-KEEP_RECENT_MESSAGES:]
        summary = await self._summarize(state, old_part)

        return [
            {
                "role": "user",
                "text": "[Đây là tóm tắt các cuộc hội thoại trước đó, hãy ghi nhớ nhé]",
            },
            {
                "role": "model",
                "text": f"Đã rõ, tôi sẽ ghi nhớ:\n{summary}",
            },
        ] + recent_part

    async def _summarize(self, state: dict[str, Any], messages: list[dict[str, Any]]) -> str:
        joined = "\n".join(f"{m['role']}: {m['text']}" for m in messages)
        prompt = SUMMARY_PROMPT_TEMPLATE.format(content=joined)
        response = await self.retry.run(
            state["client"].models.generate_content,
            model=state["model"],
            contents=prompt,
        )
        return getattr(response, "text", None) or ""

    async def _touch_async(self, conv_id: str, title: str | None = None) -> None:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, functools.partial(self.repo.touch, conv_id, title=title))

    # ----- history helpers -----

    @staticmethod
    def _raw_history(chat_obj: Any) -> list[Any]:
        if callable(getattr(chat_obj, "get_history", None)):
            return chat_obj.get_history() or []
        return getattr(chat_obj, "history", None) or []

    def _extract_history(self, chat_obj: Any) -> list[dict[str, Any]]:
        raw = self._raw_history(chat_obj)
        history: list[dict[str, Any]] = []
        for message in raw:
            text_parts: list[str] = []
            for part in getattr(message, "parts", []) or []:
                txt = getattr(part, "text", "")
                if txt:
                    text_parts.append(txt)
                else:
                    text_parts.append("[Tệp đính kèm]")
            text = "".join(text_parts)
            role = getattr(message, "role", "user")
            if text.strip():
                history.append({"role": role, "text": text})
        return history


# Default singleton for compatibility layer
_default_service: ChatService | None = None


def get_chat_service() -> ChatService:
    global _default_service
    if _default_service is None:
        _default_service = ChatService()
    return _default_service
