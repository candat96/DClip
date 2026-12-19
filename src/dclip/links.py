"""Link tìm clip theo cụm từ khoá trên 5 nền tảng. Không lưu, tạo lúc hiện."""

from __future__ import annotations

from urllib.parse import quote

TEMPLATES = (
    ("TikTok", "https://www.tiktok.com/search/video?q={q}"),
    ("YouTube Shorts", "https://www.youtube.com/results?search_query={q}&sp=EgIYAQ%253D%253D"),
    ("Instagram", "https://www.instagram.com/explore/search/keyword/?q={q}"),
    ("Reddit", "https://www.reddit.com/search/?q={q}&type=media"),
    ("X", "https://x.com/search?q={q}&f=video"),
)


def search_links(query: str) -> list[dict]:
    q = quote((query or "").strip(), safe="")
    return [{"platform": name, "url": url.format(q=q)} for name, url in TEMPLATES]
