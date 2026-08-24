"""Fake Pokémon API — no network."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class FakeCard:
    id: str
    name: str
    localId: str = "1"
    illustrator: str = "Test"
    rarity: str = "Rare"
    hp: int = 60
    stage: str = "Basic"
    types: list[str] = field(default_factory=lambda: ["Fire"])
    set: Any = None
    attacks: list = field(default_factory=list)
    abilities: list = field(default_factory=list)
    weaknesses: list = field(default_factory=list)
    resistances: list = field(default_factory=list)
    retreat: int = 1

    def get_image_url(self, quality=None, extension=None) -> str:
        return f"https://example.test/{self.id}.png"


class FakePokemonAPI:
    def __init__(self, cards: list[FakeCard] | None = None) -> None:
        self.cards = {c.id: c for c in (cards or [])}
        self.by_name: dict[str, list[FakeCard]] = {}
        for c in self.cards.values():
            self.by_name.setdefault(c.name.lower(), []).append(c)
        self.fail: Exception | None = None

    def get_card(self, card_id: str) -> FakeCard | None:
        if self.fail:
            raise self.fail
        return self.cards.get(card_id)

    def list_by_name(self, name: str) -> list[FakeCard]:
        if self.fail:
            raise self.fail
        return list(self.by_name.get(name.lower(), []))

    def list_all(self) -> list[FakeCard]:
        return list(self.cards.values())

    def download_image(self, card: Any, **kwargs: Any) -> None:
        return None
