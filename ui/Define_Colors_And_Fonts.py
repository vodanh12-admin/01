"""
Backward-compatible color/font constants.

New code should use:
    from ui.theme import get_theme
    t = get_theme()
"""

from __future__ import annotations

from ui.theme import get_theme

_t = get_theme()

BG_SIDEBAR = _t.bg_sidebar
BG_MAIN = _t.bg_main
BG_CARD = _t.bg_card
BG_CODE = _t.bg_code
BG_USER_BUBBLE = _t.bg_user_bubble
BG_HOVER = _t.bg_hover
BG_ACTIVE_ITEM = _t.bg_active
COLOR_TEXT = _t.fg_text
COLOR_MUTED = _t.fg_muted
COLOR_BLUE = _t.accent
COLOR_ACCENT = _t.accent

FONT_MAIN = _t.font_main
FONT_BOLD = _t.font_bold
FONT_TITLE = _t.font_title
FONT_CODE = _t.font_code


def refresh() -> None:
    """Gọi sau khi set_theme() nếu module import constants ở top-level."""
    global BG_SIDEBAR, BG_MAIN, BG_CARD, BG_CODE, BG_USER_BUBBLE
    global BG_HOVER, BG_ACTIVE_ITEM, COLOR_TEXT, COLOR_MUTED, COLOR_BLUE, COLOR_ACCENT
    global FONT_MAIN, FONT_BOLD, FONT_TITLE, FONT_CODE
    t = get_theme()
    BG_SIDEBAR = t.bg_sidebar
    BG_MAIN = t.bg_main
    BG_CARD = t.bg_card
    BG_CODE = t.bg_code
    BG_USER_BUBBLE = t.bg_user_bubble
    BG_HOVER = t.bg_hover
    BG_ACTIVE_ITEM = t.bg_active
    COLOR_TEXT = t.fg_text
    COLOR_MUTED = t.fg_muted
    COLOR_BLUE = t.accent
    COLOR_ACCENT = t.accent
    FONT_MAIN = t.font_main
    FONT_BOLD = t.font_bold
    FONT_TITLE = t.font_title
    FONT_CODE = t.font_code
