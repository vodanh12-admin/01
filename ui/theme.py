"""
Theme system — token màu tập trung + preset + persist + apply ttk.

Modules nên dùng:
    from ui.theme import get_theme, ThemeTokens
    t = get_theme()
    frame = tk.Frame(parent, bg=t.bg_main)
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    import tkinter as tk

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_THEME_FILE = _PROJECT_ROOT / "data" / "theme.json"


@dataclass(frozen=True)
class ThemeTokens:
    """Bộ token màu/font dùng chung toàn app."""

    name: str
    # Surfaces
    bg_main: str          # nền chính cửa sổ / tab
    bg_sidebar: str       # sidebar / panel phụ
    bg_card: str          # card / form panel
    bg_input: str         # Entry / Text background
    bg_hover: str
    bg_active: str
    bg_code: str
    bg_user_bubble: str
    # Text
    fg_text: str
    fg_muted: str
    fg_on_accent: str     # chữ trên nút accent
    # Accents
    accent: str
    accent_hover: str
    accent_secondary: str
    danger: str
    success: str
    warning: str
    # Borders
    border: str
    # Fonts (family, size[, weight])
    font_main: tuple
    font_bold: tuple
    font_title: tuple
    font_code: tuple


# ---------------------------------------------------------------------------
# Built-in presets
# ---------------------------------------------------------------------------

DARK = ThemeTokens(
    name="Dark",
    bg_main="#131314",
    bg_sidebar="#1E1F20",
    bg_card="#1E1E1F",
    bg_input="#2D2D2E",
    bg_hover="#2A2B2E",
    bg_active="#282A2C",
    bg_code="#18191A",
    bg_user_bubble="#282A2C",
    fg_text="#E3E3E3",
    fg_muted="#8E918F",
    fg_on_accent="#FFFFFF",
    accent="#7CACF8",
    accent_hover="#5B9BF0",
    accent_secondary="#A78BFA",
    danger="#F87171",
    success="#34D399",
    warning="#FBBF24",
    border="#2D2D2E",
    font_main=("Segoe UI", 10),
    font_bold=("Segoe UI", 10, "bold"),
    font_title=("Segoe UI", 14, "bold"),
    font_code=("Consolas", 10),
)

DARK_BLUE = ThemeTokens(
    name="Dark Blue",
    bg_main="#0F172A",
    bg_sidebar="#1E293B",
    bg_card="#1E293B",
    bg_input="#334155",
    bg_hover="#334155",
    bg_active="#475569",
    bg_code="#0F172A",
    bg_user_bubble="#1E3A5F",
    fg_text="#F1F5F9",
    fg_muted="#94A3B8",
    fg_on_accent="#FFFFFF",
    accent="#38BDF8",
    accent_hover="#0EA5E9",
    accent_secondary="#818CF8",
    danger="#F87171",
    success="#4ADE80",
    warning="#FBBF24",
    border="#334155",
    font_main=("Segoe UI", 10),
    font_bold=("Segoe UI", 10, "bold"),
    font_title=("Segoe UI", 14, "bold"),
    font_code=("Consolas", 10),
)

PURPLE = ThemeTokens(
    name="Purple Night",
    bg_main="#1A1025",
    bg_sidebar="#241535",
    bg_card="#2A1A3D",
    bg_input="#3B2554",
    bg_hover="#3B2554",
    bg_active="#4C2F6B",
    bg_code="#160E20",
    bg_user_bubble="#3B2554",
    fg_text="#F3E8FF",
    fg_muted="#C4B5FD",
    fg_on_accent="#FFFFFF",
    accent="#C084FC",
    accent_hover="#A855F7",
    accent_secondary="#F472B6",
    danger="#FB7185",
    success="#34D399",
    warning="#FBBF24",
    border="#3B2554",
    font_main=("Segoe UI", 10),
    font_bold=("Segoe UI", 10, "bold"),
    font_title=("Segoe UI", 14, "bold"),
    font_code=("Consolas", 10),
)

EMERALD = ThemeTokens(
    name="Emerald",
    bg_main="#0A1F1A",
    bg_sidebar="#122E27",
    bg_card="#163B32",
    bg_input="#1F4D42",
    bg_hover="#1F4D42",
    bg_active="#2A6355",
    bg_code="#081A16",
    bg_user_bubble="#1F4D42",
    fg_text="#ECFDF5",
    fg_muted="#6EE7B7",
    fg_on_accent="#052E26",
    accent="#34D399",
    accent_hover="#10B981",
    accent_secondary="#2DD4BF",
    danger="#F87171",
    success="#6EE7B7",
    warning="#FBBF24",
    border="#1F4D42",
    font_main=("Segoe UI", 10),
    font_bold=("Segoe UI", 10, "bold"),
    font_title=("Segoe UI", 14, "bold"),
    font_code=("Consolas", 10),
)

LIGHT = ThemeTokens(
    name="Light",
    bg_main="#F4F7FB",
    bg_sidebar="#FFFFFF",
    bg_card="#FFFFFF",
    bg_input="#F1F5F9",
    bg_hover="#E2E8F0",
    bg_active="#E2E8F0",
    bg_code="#F8FAFC",
    bg_user_bubble="#DBEAFE",
    fg_text="#1F2937",
    fg_muted="#6B7280",
    fg_on_accent="#FFFFFF",
    accent="#2563EB",
    accent_hover="#1D4ED8",
    accent_secondary="#7C3AED",
    danger="#DC2626",
    success="#059669",
    warning="#D97706",
    border="#D9E1EC",
    font_main=("Segoe UI", 10),
    font_bold=("Segoe UI", 10, "bold"),
    font_title=("Segoe UI", 14, "bold"),
    font_code=("Consolas", 10),
)

PRESETS: dict[str, ThemeTokens] = {
    DARK.name: DARK,
    DARK_BLUE.name: DARK_BLUE,
    PURPLE.name: PURPLE,
    EMERALD.name: EMERALD,
    LIGHT.name: LIGHT,
}

# ---------------------------------------------------------------------------
# Runtime state
# ---------------------------------------------------------------------------

_current: ThemeTokens = DARK
_listeners: list[Callable[[ThemeTokens], None]] = []


def get_theme() -> ThemeTokens:
    return _current


def list_presets() -> list[str]:
    return list(PRESETS.keys())


def on_theme_change(callback: Callable[[ThemeTokens], None]) -> None:
    """Đăng ký callback khi theme đổi (module có thể re-color widget)."""
    if callback not in _listeners:
        _listeners.append(callback)


def _notify(theme: ThemeTokens) -> None:
    for cb in list(_listeners):
        try:
            cb(theme)
        except Exception as exc:  # noqa: BLE001 — listener isolation
            logger.debug("theme listener failed: %s", exc)


def load_saved_theme() -> ThemeTokens:
    """Đọc theme đã lưu; fallback Dark nếu lỗi / thiếu file."""
    try:
        if _THEME_FILE.is_file():
            data = json.loads(_THEME_FILE.read_text(encoding="utf-8"))
            name = data.get("name", DARK.name)
            if name in PRESETS:
                return PRESETS[name]
            # Custom partial override on top of Dark
            base = asdict(DARK)
            for f in fields(ThemeTokens):
                if f.name in data and f.name != "name":
                    base[f.name] = data[f.name]
            base["name"] = data.get("name", "Custom")
            return ThemeTokens(**base)
    except (OSError, json.JSONDecodeError, TypeError, KeyError) as exc:
        logger.warning("Không đọc được theme.json: %s — dùng Dark", exc)
    return DARK


def save_theme(theme: ThemeTokens) -> None:
    try:
        _THEME_FILE.parent.mkdir(parents=True, exist_ok=True)
        _THEME_FILE.write_text(
            json.dumps({"name": theme.name}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        logger.warning("Không lưu được theme: %s", exc)


def set_theme(name_or_tokens: str | ThemeTokens, *, persist: bool = True) -> ThemeTokens:
    """Đổi theme runtime. Trả về theme đang active."""
    global _current
    if isinstance(name_or_tokens, ThemeTokens):
        theme = name_or_tokens
    else:
        theme = PRESETS.get(name_or_tokens, DARK)
    _current = theme
    if persist:
        save_theme(theme)
    _notify(theme)
    return theme


def apply_ttk_style(root=None) -> None:
    """Áp token hiện tại lên ttk.Style (Notebook, Button, Frame, Entry…)."""
    import tkinter as tk
    from tkinter import ttk

    t = _current
    style = ttk.Style(root)
    try:
        style.theme_use("default")
    except tk.TclError:
        pass

    style.configure("TFrame", background=t.bg_main)
    style.configure("Card.TFrame", background=t.bg_card)
    style.configure(
        "TLabel",
        background=t.bg_main,
        foreground=t.fg_text,
        font=t.font_main,
    )
    style.configure(
        "Muted.TLabel",
        background=t.bg_main,
        foreground=t.fg_muted,
        font=t.font_main,
    )
    style.configure(
        "Title.TLabel",
        background=t.bg_main,
        foreground=t.accent,
        font=t.font_title,
    )
    style.configure(
        "TButton",
        background=t.bg_card,
        foreground=t.fg_text,
        font=t.font_bold,
        padding=(12, 6),
    )
    style.map(
        "TButton",
        background=[("active", t.bg_hover), ("pressed", t.bg_active)],
        foreground=[("active", t.fg_text)],
    )
    style.configure(
        "Accent.TButton",
        background=t.accent,
        foreground=t.fg_on_accent,
        font=t.font_bold,
        padding=(14, 7),
    )
    style.map(
        "Accent.TButton",
        background=[("active", t.accent_hover), ("pressed", t.accent_hover)],
        foreground=[("active", t.fg_on_accent)],
    )
    style.configure(
        "TEntry",
        fieldbackground=t.bg_input,
        foreground=t.fg_text,
        insertcolor=t.fg_text,
        bordercolor=t.border,
        lightcolor=t.border,
        darkcolor=t.border,
    )
    style.configure(
        "TCombobox",
        fieldbackground=t.bg_input,
        foreground=t.fg_text,
        background=t.bg_input,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", t.bg_input)],
        foreground=[("readonly", t.fg_text)],
    )
    style.configure(
        "TNotebook",
        background=t.bg_main,
        borderwidth=0,
        tabmargins=(4, 4, 4, 0),
    )
    style.configure(
        "TNotebook.Tab",
        background=t.bg_card,
        foreground=t.fg_text,
        padding=(14, 7),
        font=t.font_main,
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", t.bg_active), ("active", t.bg_hover)],
        foreground=[("selected", t.fg_text), ("active", t.fg_text)],
    )
    style.configure(
        "Horizontal.TProgressbar",
        troughcolor=t.bg_input,
        background=t.accent,
        bordercolor=t.border,
        lightcolor=t.accent,
        darkcolor=t.accent,
    )
    style.configure(
        "TLabelframe",
        background=t.bg_main,
        foreground=t.fg_muted,
    )
    style.configure(
        "TLabelframe.Label",
        background=t.bg_main,
        foreground=t.fg_muted,
        font=t.font_main,
    )


def apply_to_root(root) -> None:
    """Cấu hình nền cửa sổ + ttk theo theme hiện tại."""
    import tkinter as tk

    t = _current
    try:
        root.configure(bg=t.bg_main)
    except tk.TclError:
        pass
    apply_ttk_style(root)


# Load persisted theme at import time (safe fallback)
_current = load_saved_theme()
