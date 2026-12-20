"""Bản tiếng Việt của chủ đề và dàn ý, cho chủ kênh không đọc tiếng Anh (tieng-viet.json)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable

from dclip import prompts
from dclip.ai import AskFn, ask_step
from dclip.config import Config
from dclip.store import read_json, write_json_atomic
from dclip.videos import Video

FILE = "tieng-viet.json"

SCHEMA = {
    "type": "object",
    "properties": {
        "topic": {"type": "string"}, "why": {"type": "string"}, "angle": {"type": "string"},
        "thesis": {"type": "array", "items": {"type": "string"}},
        "chapters": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}, "title": {"type": "string"}},
                                                "required": ["id", "title"]}},
        "slots": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}, "describe": {"type": "string"}},
                                             "required": ["id", "describe"]}},
    },
    "required": ["topic", "why", "angle", "thesis", "chapters", "slots"],
}


def source(v: Video) -> dict:
    """Phần tiếng Anh cần dịch: chủ đề, lý do chọn, hướng kể, luận điểm, tên chương, mô tả ô clip."""
    outline = read_json(v.path("outline.json")) or {}
    slots = list(outline.get("hook_slots", [])) + [s for ch in outline.get("chapters", []) for s in ch.get("slots", [])]
    return {
        "topic": v.topic,
        "why": (v.notes or "").strip().split("\n")[0],
        "angle": str(outline.get("angle") or ""),
        "thesis": [str(t) for t in outline.get("thesis") or []],
        "chapters": [{"id": c.get("id", ""), "title": c.get("title", "")} for c in outline.get("chapters", [])],
        "slots": [{"id": s.get("id", ""), "describe": s.get("describe", "")} for s in slots],
    }


def _key(src: dict) -> str:
    return hashlib.sha1(json.dumps(src, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def read(v: Video) -> dict | None:
    """Bản dịch đã lưu; `stale` = tiếng Anh đã đổi sau lần dịch (nên dịch lại)."""
    data = read_json(v.path(FILE))
    if not data:
        return None
    return {**data, "stale": data.get("key") != _key(source(v))}


def translate(v: Video, cfg: Config, *, log: Callable[[str], None], ask: AskFn | None = None) -> dict:
    src = source(v)
    system, task = prompts.load("translate-vi")
    log("AI đang dịch chủ đề và dàn ý sang tiếng Việt…")
    raw = ask_step(cfg, "translate", log=log, ask=ask, system=system, schema=SCHEMA,
                   prompt=prompts.fill(task, source=json.dumps(src, ensure_ascii=False, indent=1)))
    out = {
        "key": _key(src),
        "topic": str(raw.get("topic") or ""),
        "why": str(raw.get("why") or ""),
        "angle": str(raw.get("angle") or ""),
        "thesis": [str(t) for t in raw.get("thesis") or []],
        "chapters": {str(c.get("id")): str(c.get("title") or "") for c in raw.get("chapters") or [] if c.get("id")},
        "slots": {str(s.get("id")): str(s.get("describe") or "") for s in raw.get("slots") or [] if s.get("id")},
    }
    write_json_atomic(v.path(FILE), out)
    if out["topic"]:
        log(f"Chủ đề (tiếng Việt): {out['topic']}")
    return out
