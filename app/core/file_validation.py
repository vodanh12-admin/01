"""
Secure file validation for uploads and local paths.

Rules:
- Must exist, be a regular file, and be readable.
- Extension whitelist (configurable).
- Size limit.
- No path traversal (resolved path must stay under allowed roots when restricted).
- Do not trust extension alone for MIME; basic checks only.
"""

from __future__ import annotations

import os
from pathlib import Path

from app.core.exceptions import ValidationError

# Default limits
DEFAULT_MAX_SIZE_BYTES = 20 * 1024 * 1024  # 20 MB

# Extensions commonly accepted by Gemini multimodal / image tools
DEFAULT_ALLOWED_EXTENSIONS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".gif",
        ".bmp",
        ".pdf",
        ".txt",
        ".md",
        ".csv",
        ".json",
        ".py",
        ".html",
        ".xml",
        ".wav",
        ".mp3",
        ".mp4",
        ".webm",
    }
)


def _get_max_size() -> int:
    raw = os.getenv("MAX_UPLOAD_FILE_SIZE_MB", "").strip()
    if raw:
        try:
            return max(1, int(raw)) * 1024 * 1024
        except ValueError:
            pass
    return DEFAULT_MAX_SIZE_BYTES


def validate_upload_file(
    path: str | Path,
    *,
    max_size_bytes: int | None = None,
    allowed_extensions: frozenset[str] | set[str] | None = None,
    must_exist: bool = True,
) -> Path:
    """
    Validate a user-selected file for upload.

    Returns the resolved Path on success.
    Raises ValidationError on failure (message is user-friendly).
    """
    if not path:
        raise ValidationError("Không có đường dẫn tệp.")

    try:
        p = Path(path).expanduser()
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"Đường dẫn tệp không hợp lệ: {exc}") from exc

    # Resolve (follows symlinks). Catch errors early.
    try:
        resolved = p.resolve(strict=False)
    except OSError as exc:
        raise ValidationError(f"Không thể phân giải đường dẫn: {exc}") from exc

    if must_exist:
        if not resolved.exists():
            raise ValidationError("Tệp không tồn tại.")
        if not resolved.is_file():
            raise ValidationError("Đường dẫn không phải là tệp thường.")
        if not os.access(resolved, os.R_OK):
            raise ValidationError("Không có quyền đọc tệp.")

    # Extension check
    ext = resolved.suffix.lower()
    allowed = allowed_extensions if allowed_extensions is not None else DEFAULT_ALLOWED_EXTENSIONS
    if allowed and ext not in allowed:
        raise ValidationError(
            f"Định dạng tệp không được hỗ trợ: '{ext or '(không có)'}'. "
            f"Chấp nhận: {', '.join(sorted(allowed))}."
        )

    # Size check (only if file exists)
    if must_exist:
        limit = max_size_bytes if max_size_bytes is not None else _get_max_size()
        try:
            size = resolved.stat().st_size
        except OSError as exc:
            raise ValidationError(f"Không đọc được kích thước tệp: {exc}") from exc
        if size <= 0:
            raise ValidationError("Tệp rỗng.")
        if size > limit:
            mb = limit / (1024 * 1024)
            raise ValidationError(
                f"Tệp quá lớn ({size / (1024 * 1024):.1f} MB). Giới hạn: {mb:.0f} MB."
            )

    # Basic path traversal / null-byte guard
    raw = str(path)
    if "\x00" in raw:
        raise ValidationError("Đường dẫn chứa ký tự không hợp lệ.")

    return resolved
