"""
Thin controller: maps UI intents to ChatService / ConversationRepository.

Does not own Tk widgets; receives a ui dict and mutates it via callbacks
owned by the view.
"""

from __future__ import annotations

from typing import Any

from app.ai.async_runtime import submit_coroutine
from app.core.logging_config import get_logger
from app.repositories.conversation_repository import (
    ConversationRepository,
    get_conversation_repository,
)
from app.services.chat_service import ChatService, get_chat_service

logger = get_logger(__name__)


class ChatController:
    def __init__(
        self,
        service: ChatService | None = None,
        repository: ConversationRepository | None = None,
    ) -> None:
        self.service = service or get_chat_service()
        self.repo = repository or get_conversation_repository()

    def ensure_active_conversation(self) -> str:
        self.repo.migrate_legacy_if_needed()
        index = self.repo.load_index()
        if index:
            return index[0]["id"]
        return self.repo.create()["id"]

    def list_conversations(self) -> list[dict[str, Any]]:
        return self.repo.load_index()

    def load_history(self, conv_id: str) -> list[dict[str, Any]]:
        return self.repo.load_history(conv_id)

    def create_conversation(self, title: str | None = None) -> dict[str, Any]:
        return self.repo.create(title=title)

    def delete_conversation(self, conv_id: str) -> list[dict[str, Any]]:
        self.repo.delete_conversation(conv_id)
        return self.repo.load_index()

    def submit_init(self, ui: dict[str, Any], model: str, conv_id: str) -> None:
        coro = self.service.init_bot_async(model, conv_id)
        submit_coroutine(ui["async_loop"], coro, ui["result_queue"], tag="init_bot")

    def submit_send(self, ui: dict[str, Any], message: str, file_path: str | None) -> None:
        coro = self.service.send_message_async(ui["bot_state"], message, file_path)
        submit_coroutine(ui["async_loop"], coro, ui["result_queue"], tag="send_message")

    def submit_change_model(self, ui: dict[str, Any], model: str) -> None:
        coro = self.service.change_model_async(ui["bot_state"], model)
        submit_coroutine(ui["async_loop"], coro, ui["result_queue"], tag="change_model")


_default: ChatController | None = None


def get_chat_controller() -> ChatController:
    global _default
    if _default is None:
        _default = ChatController()
    return _default
