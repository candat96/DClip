"""Cắt lời đọc thành các phần không quá giới hạn ký tự của API giọng.

Chuyển từ DVideoPro `narration.py` (`split_text`, `_split_once`, `_ends_sentence`) và `voice.py`
(`_PART_LIMIT`), giữ nguyên cách cắt: ưu tiên cuối câu, rồi dấu phẩy/chấm phẩy, rồi khoảng trắng.
"""

from __future__ import annotations

import re

PART_LIMIT = 3000

_CLOSERS = "\"'”’)]}»"
_OPENERS = "\"'“‘([{«"
_INITIALS = re.compile(r"(?:[a-z]\.)+")
_TITLES = frozenset(
    "mr. mrs. ms. dr. st. lt. sgt. det. capt. gen. col. prof. rev. "
    "mt. ft. vs. approx. ave. blvd. rd.".split()
)
_SUFFIXES = frozenset("a.m. p.m. jr. sr. inc. etc.".split())

_SENTENCE_BREAK = re.compile(r'[.!?…]["\'”’)\]}»]*(?=\s)')
_COMMA_BREAK = re.compile(r',["\'”’)\]}»]*(?=\s)')
_SEMICOLON_BREAK = re.compile(r';["\'”’)\]}»]*(?=\s)')
_SPACE_BREAK = re.compile(r"\s+")


def _ends_sentence(text: str, following: str) -> bool:
    core = text.rstrip(_CLOSERS)
    if core.endswith(("!", "?", "…")):
        return True
    if not core.endswith("."):
        return False
    low = core.lower().lstrip(_OPENERS)
    if low in _SUFFIXES:
        return following.lstrip(_OPENERS)[:1].isupper()
    return low not in _TITLES and not _INITIALS.fullmatch(low)


def _split_once(remaining: str, limit: int) -> tuple[str, str]:
    window = remaining[: limit + 1]

    # 1. Cắt ở cuối câu
    for match in reversed(list(_SENTENCE_BREAK.finditer(window))):
        pos = match.end()
        if not (0 < pos <= limit):
            continue
        token = remaining[:pos].rsplit(None, 1)[-1]
        rest = remaining[pos:].lstrip()
        following = rest.split(None, 1)[0] if rest else ""
        if _ends_sentence(token, following):
            return remaining[:pos].rstrip(), rest

    # 2. Câu quá dài: cắt ở dấu phẩy (rồi dấu chấm phẩy)
    for pattern in (_COMMA_BREAK, _SEMICOLON_BREAK):
        for match in reversed(list(pattern.finditer(window))):
            pos = match.end()
            if 0 < pos <= limit:
                return remaining[:pos].rstrip(), remaining[pos:].lstrip()

    # 3. Cắt ở khoảng trắng
    for match in reversed(list(_SPACE_BREAK.finditer(window))):
        if 0 < match.start() <= limit:
            return remaining[: match.start()].rstrip(), remaining[match.end() :].lstrip()

    # 4. Không có khoảng trắng nào trong đoạn dài quá limit: cắt cứng
    return remaining[:limit], remaining[limit:].lstrip()


def split_text(text: str, limit: int = PART_LIMIT) -> list[str]:
    """Cắt một đoạn chữ thành các mảnh không quá `limit` ký tự, ưu tiên cuối câu rồi dấu phẩy rồi khoảng trắng."""
    if limit <= 0:
        raise ValueError("limit phải là số dương.")
    remaining = text.strip()
    if not remaining:
        return []
    pieces: list[str] = []
    while remaining:
        if len(remaining) <= limit:
            pieces.append(remaining)
            break
        piece, remaining = _split_once(remaining, limit)
        if piece:
            pieces.append(piece)
    return pieces
