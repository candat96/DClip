"""Kiểm số liệu: mở trang nguồn, tìm câu trích (nguyên văn hoặc gần đủ chữ, đúng thứ tự)."""

from __future__ import annotations

import html as html_lib
import math
import re

import httpx

from dclip.log import get_logger

log = get_logger("factcheck")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
MATCH_SHARE = 0.8
_DROP = re.compile(r"<(script|style|noscript|svg)\b.*?</\1\s*>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
_TRANS = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-",
                        "\u00a0": " ", "\u2026": "..."})
_WORD = re.compile(r"[a-z0-9]+(?:'[a-z0-9]+)?")


def page_text(raw_html: str) -> str:
    text = _DROP.sub(" ", raw_html)
    text = _TAG.sub(" ", text)
    return html_lib.unescape(text)


def words(text: str) -> list[str]:
    return _WORD.findall(text.translate(_TRANS).lower())


def _lcs(a: list[str], b: list[str]) -> int:
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b):
            cur.append(prev[j] + 1 if x == y else max(prev[j + 1], cur[j]))
        prev = cur
    return prev[-1]


def quote_found(quote: str, text: str) -> bool:
    """Câu trích có trong văn bản: nguyên chuỗi từ, hoặc ≥ 80% từ theo thứ tự trong cửa sổ dài gấp 1,5."""
    q, p = words(quote), words(text)
    if not q:
        return False
    if " ".join(q) in " ".join(p):
        return True
    need = math.ceil(MATCH_SHARE * len(q))
    width = math.ceil(1.5 * len(q))
    heads = set(q[: max(3, len(q) // 5 + 1)])
    for i, w in enumerate(p):
        if w in heads and _lcs(q, p[i : i + width]) >= need:
            return True
    return False


def check_fact(fact: dict, *, http: httpx.Client) -> str:
    """`da-kiem` | `chua-khop` | `khong-mo-duoc`."""
    url = (fact.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return "khong-mo-duoc"
    try:
        resp = http.get(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}, timeout=20,
                        follow_redirects=True)
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        log.info("Không mở được %s: %s", url, exc)
        return "khong-mo-duoc"
    return "da-kiem" if quote_found(fact.get("quote") or "", page_text(resp.text)) else "chua-khop"
