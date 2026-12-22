"""Thẻ Đăng: AI viết tiêu đề, chữ thumbnail, mô tả YouTube. App tự thêm câu miễn trừ và nguồn của số liệu đã dùng."""

from __future__ import annotations

from collections.abc import Callable

from dclip import prompts
from dclip.ai import AskFn, ask_step
from dclip.config import Config
from dclip.errors import UserError
from dclip.outline import all_facts
from dclip.store import read_json, write_json_atomic
from dclip.videos import Video

PUBLISH_FILE = "publish.json"
PUBLISH_SCHEMA = {
    "type": "object",
    "properties": {
        "titles": {"type": "array", "items": {"type": "string"}},
        "thumbnail": {"type": "object", "properties": {"texts": {"type": "array", "items": {"type": "string"}},
                                                       "image_prompt": {"type": "string"}},
                      "required": ["texts", "image_prompt"]},
        "description": {"type": "string"},
    },
    "required": ["titles", "thumbnail", "description"],
}


def read_publish(v: Video) -> dict | None:
    return read_json(v.path(PUBLISH_FILE))


def _sources(v: Video, edit: dict) -> list[str]:
    outline = read_json(v.path("outline.json")) or {}
    used = {s.get("fact") for s in edit.get("segments", []) if s.get("fact")}
    out = []
    for f in all_facts(outline):
        if f["id"] in used and f.get("keep") is not False:
            line = f"{f.get('source_name') or 'Source'} — {f.get('url') or ''}".rstrip(" —")
            if line not in out:
                out.append(line)
    return out


def run_publish(v: Video, cfg: Config, *, log: Callable[[str], None], ask: AskFn | None = None) -> dict:
    edit = read_json(v.path("edit.json"))
    if edit is None:
        raise UserError("Chưa có bảng dựng. Chạy bước Bảng dựng trước.")
    outline = read_json(v.path("outline.json")) or {}
    narration = "\n".join(s["text"] for s in edit.get("segments", []) if s.get("kind") == "narration" and s.get("text"))
    system, task = prompts.load("publish")
    prompt = prompts.fill(task, topic=v.topic, angle=outline.get("angle", ""), narration=narration or "(no narration)")
    log("AI đang viết tiêu đề, chữ thumbnail và mô tả…")
    raw = ask_step(cfg, "publish", log=log, ask=ask, prompt=prompt,
                   system=prompts.fill(system, style=v.channel.ai_style()), schema=PUBLISH_SCHEMA)
    titles = [t.strip() for t in raw.get("titles") or [] if str(t).strip()]
    if v.title.strip():  # tiêu đề chủ kênh tự đặt luôn đứng đầu
        titles = [v.title.strip()] + [t for t in titles if t.lower() != v.title.strip().lower()]
    titles = titles[:5]
    thumb = raw.get("thumbnail") or {}
    parts = [str(raw.get("description") or "").strip()]
    sources = _sources(v, edit)
    if sources:
        parts.append("Sources:\n" + "\n".join(f"- {s}" for s in sources))
    if v.channel.disclaimer.strip():
        parts.append(v.channel.disclaimer.strip())
    out = {"titles": titles,
           "thumbnail": {"texts": [t.strip() for t in thumb.get("texts") or [] if str(t).strip()][:4],
                         "image_prompt": str(thumb.get("image_prompt") or "").strip()},
           "description": "\n\n".join(p for p in parts if p)}
    write_json_atomic(v.path(PUBLISH_FILE), out)
    log(f"Xong thẻ Đăng: {len(titles)} tiêu đề.")
    return out
