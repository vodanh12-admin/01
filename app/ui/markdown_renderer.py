"""Minimal markdown → Tkinter tag tokens for the chatbot view."""

from __future__ import annotations

import re

CODE_FENCE_RE = re.compile(r"```(?:\w+)?\n?(.*?)```", re.DOTALL)
INLINE_MARKDOWN_RE = re.compile(r"(\*\*.+?\*\*|`[^`]+`|\*(?!\*).+?(?<!\*)\*)")
WORD_SPLIT_RE = re.compile(r"\S+\s*|\s+")


def split_code_blocks(text: str) -> list[tuple[bool, str]]:
    segments: list[tuple[bool, str]] = []
    last_end = 0
    for match in CODE_FENCE_RE.finditer(text):
        if match.start() > last_end:
            segments.append((False, text[last_end : match.start()]))
        segments.append((True, match.group(1)))
        last_end = match.end()
    if last_end < len(text):
        segments.append((False, text[last_end:]))
    return segments


def tokenize_inline_markdown(text: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    for match in INLINE_MARKDOWN_RE.finditer(text):
        if match.start() > pos:
            tokens.append((text[pos : match.start()], "plain"))
        token = match.group(0)
        if token.startswith("**"):
            tokens.append((token[2:-2], "bold"))
        elif token.startswith("`"):
            tokens.append((token[1:-1], "code"))
        else:
            tokens.append((token[1:-1], "italic"))
        pos = match.end()
    if pos < len(text):
        tokens.append((text[pos:], "plain"))
    return tokens


def build_reveal_tokens(text: str, role_tag: str) -> list[tuple[str, tuple[str, ...] | str]]:
    style_to_tag = {
        "bold": f"{role_tag}_bold",
        "italic": f"{role_tag}_italic",
        "code": "inline_code",
        "plain": role_tag,
    }

    reveal: list[tuple[str, tuple[str, ...] | str]] = []
    for is_code, content in split_code_blocks(text):
        if is_code:
            for line in content.split("\n"):
                reveal.append((line + "\n", (role_tag, "code_block")))
        else:
            for chunk, style in tokenize_inline_markdown(content):
                tag = style_to_tag[style]
                if style == "code":
                    reveal.append((chunk, (tag,)))
                else:
                    for word_piece in WORD_SPLIT_RE.findall(chunk):
                        if word_piece:
                            reveal.append((word_piece, (tag,)))
    return reveal
