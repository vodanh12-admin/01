"""Pokémon TCG module — public API: show_ui (lazy import)."""

from __future__ import annotations

from typing import Any

__all__ = ["show_ui"]


def __getattr__(name: str) -> Any:
    if name == "show_ui":
        from modules.pokemon.ui import show_ui as _show_ui

        return _show_ui
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
