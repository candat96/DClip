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


class VoiceError(UserError):
    """Không đọc được giọng (khoá, credit, mạng, mã giọng, ffmpeg…)."""


def without_queries(text: str) -> str:
    """Bỏ phần sau dấu hỏi của mọi địa chỉ trong một câu báo lỗi: ở đó có thể có khoá dịch vụ."""
    return " ".join(w.split("?", 1)[0] if "://" in w else w for w in str(text).split(" "))
