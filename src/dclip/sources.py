"""Nguồn clip: lấy @tên từ link gốc (oEmbed TikTok/YouTube), đoán mã video trong tên file."""

from __future__ import annotations

import re

import httpx

from dclip.log import get_logger

log = get_logger("sources")
_ID = re.compile(r"(?<!\d)(\d{17,20})(?!\d)")
_YT_HANDLE = re.compile(r"youtube\.com/(@[\w.\-]+)")


def id_from_filename(name: str) -> str | None:
    m = _ID.search(name)
    return m.group(1) if m else None


def handle_from_url(url: str, *, http: httpx.Client) -> tuple[str, str]:
    """(`@tên`, `link`) nếu lấy được; ("", "") nếu không."""
    url = (url or "").strip()
    try:
        if "tiktok.com" in url:
            r = http.get("https://www.tiktok.com/oembed", params={"url": url}, timeout=15)
            r.raise_for_status()
            uid = (r.json() or {}).get("author_unique_id") or ""
            return (f"@{uid}", "link") if uid else ("", "")
        if "youtube.com" in url or "youtu.be" in url:
            r = http.get("https://www.youtube.com/oembed", params={"url": url, "format": "json"}, timeout=15)
            r.raise_for_status()
            data = r.json() or {}
            m = _YT_HANDLE.search(data.get("author_url") or "")
            if m:
                return m.group(1), "link"
            name = (data.get("author_name") or "").strip()
            return (name, "link") if name else ("", "")
    except (httpx.HTTPError, ValueError) as exc:
        log.info("Không lấy được @tên từ %s: %s", url, exc)
    return "", ""
