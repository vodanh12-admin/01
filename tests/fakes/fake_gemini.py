"""Fake Gemini client for unit tests — no network."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class FakePart:
    text: str = ""


@dataclass
class FakeMessage:
    role: str
    parts: list[FakePart] = field(default_factory=list)


@dataclass
class FakeResponse:
    text: str = ""


class FakeChat:
    def __init__(self, history: list[dict[str, Any]] | None = None) -> None:
        self._history: list[FakeMessage] = []
        for item in history or []:
            self._history.append(
                FakeMessage(
                    role=item.get("role", "user"),
                    parts=[FakePart(text=item.get("text", ""))],
                )
            )
        self.fail_with: Exception | None = None
        self.responses: list[str] = ["Fake Gemini reply"]

    def get_history(self) -> list[FakeMessage]:
        return list(self._history)

    def send_message(self, contents: Any) -> FakeResponse:
        if self.fail_with:
            raise self.fail_with
        text = ""
        if isinstance(contents, str):
            text = contents
        elif isinstance(contents, list):
            parts = []
            for item in contents:
                if isinstance(item, str):
                    parts.append(item)
                else:
                    parts.append("[file]")
            text = "\n".join(parts)
        self._history.append(FakeMessage(role="user", parts=[FakePart(text=text)]))
        answer = self.responses.pop(0) if self.responses else "OK"
        self._history.append(FakeMessage(role="model", parts=[FakePart(text=answer)]))
        return FakeResponse(text=answer)


class FakeModels:
    def __init__(self, parent: FakeGeminiClient) -> None:
        self._parent = parent

    def generate_content(self, model: str, contents: str) -> FakeResponse:
        if self._parent.fail_generate:
            raise self._parent.fail_generate
        return FakeResponse(text=self._parent.summary_text)


class FakeFiles:
    def upload(self, file: str) -> str:
        return f"uploaded:{file}"


class FakeGeminiClient:
    """Duck-types the pieces ChatService expects on state['client']."""

    def __init__(self) -> None:
        self.api_keys = ["fake-key"]
        self.key_index = 0
        self.fail_generate: Exception | None = None
        self.summary_text = "Tóm tắt giả"
        self.models = FakeModels(self)
        self.files = FakeFiles()
        self._chats: list[FakeChat] = []

    @property
    def raw(self) -> FakeGeminiClient:
        return self

    def create_chat(self, model: str, history: list[dict[str, Any]] | None = None) -> FakeChat:
        chat = FakeChat(history)
        self._chats.append(chat)
        return chat

    def rotate_key(self) -> bool:
        """Simulates rotating to a new API key (used by BUG-001 regression test)."""
        self.key_index += 1
        return True
