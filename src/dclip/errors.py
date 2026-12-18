"""Các lỗi chủ kênh cần biết và hàm che khoá trong chuỗi."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from dclip.config import Config


class UserError(Exception):
    """Lỗi chủ kênh cần biết; câu báo bằng tiếng Việt, có cách sửa."""


class MissingKey(UserError):
    """Thiếu khoá dịch vụ trong .env."""


class QuotaHit(UserError):
    """AI hết hạn mức."""


class CapCutOpen(UserError):
    """CapCut đang mở nên không ghi bản nháp."""


class Stopped(Exception):
    """Chủ kênh bấm Tạm dừng."""


def scrub(text: str, cfg: Config | None) -> str:
    """Thay mọi giá trị khoá (dài ≥ 4 ký tự) trong `text` bằng ***."""
    if not text or cfg is None:
        return text
    out = text
    for value in sorted(cfg.env.values(), key=len, reverse=True):
        if value and len(value) >= 4:
            out = out.replace(value, "***")
    return out
