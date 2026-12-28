"""Thẻ Đăng: AI viết tiêu đề, chữ thumbnail, mô tả, thẻ YouTube (kèm bản tiếng Việt để chủ kênh hiểu).

App tự ghép vào mô tả: mốc chương, nguồn của số liệu đã dùng, tên người quay clip, câu miễn trừ, hashtag.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from dclip import prompts
from dclip.ai import AskFn, ask_step
from dclip.config import Config
from dclip.errors import UserError
from dclip.outline import all_facts
from dclip.store import read_json, sha1_text, write_json_atomic
from dclip.videos import Video

PUBLISH_FILE = "publish.json"
PUBLISH_SCHEMA = {
    "type": "object",
    "properties": {
        "titles": {"type": "array", "items": {"type": "string"}},
        "titles_vi": {"type": "array", "items": {"type": "string"}},
        "thumbnail": {"type": "object", "properties": {"texts": {"type": "array", "items": {"type": "string"}},
                                                       "image_prompt": {"type": "string"}},
                      "required": ["texts", "image_prompt"]},
        "description": {"type": "string"},
        "description_vi": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["titles", "thumbnail", "description"],
}
TITLE_MAX, DESCRIPTION_MAX, TAGS_MAX = 100, 5000, 480  # giới hạn của YouTube (thẻ: 500, chừa dấu phẩy)
CHAPTER_LEAST = 10.0  # giây: YouTube bỏ hết mốc chương nếu có chương ngắn hơn


def _script_mark(v: Video) -> str:
    segs = (read_json(v.path("edit.json")) or {}).get("segments", [])
    return sha1_text("\n".join(str(s.get("text") or s.get("title") or "") for s in segs))


def publish_state(v: Video) -> dict:
    """`ready`: đã viết; `stale`: lời bình đã đổi sau khi viết nên nên viết lại."""
    data = read_json(v.path(PUBLISH_FILE))
    return {"ready": bool(data), "stale": bool(data and data.get("script") and data["script"] != _script_mark(v))}


def keep_publish(v: Video) -> dict:
    """Chủ kênh xem lại thấy tiêu đề, mô tả vẫn đúng với lời bình mới: thôi nhắc viết lại, không tốn AI."""
    data = read_json(v.path(PUBLISH_FILE))
    if not data:
        raise UserError("Chưa có tiêu đề, mô tả nào để giữ. Bấm AI viết trước.")
    write_json_atomic(v.path(PUBLISH_FILE), {**data, "script": _script_mark(v)})
    return publish_state(v)


def read_publish(v: Video) -> dict | None:
    """Thẻ Đăng; mô tả ghép lại mỗi lần đọc để mốc chương luôn theo bảng dựng và giọng hiện tại."""
    data = read_json(v.path(PUBLISH_FILE))
    if data and "body" in data:
        data["description"] = _description(v, data)
    return data


def chapters(v: Video) -> list[tuple[float, str]]:
    """Mốc chương YouTube: từ 0:00, ít nhất 3 chương, mỗi chương ít nhất 10 giây. Không đủ thì trả rỗng."""
    from dclip.edit import starts
    from dclip.voice import read_voice_index

    edit = read_json(v.path("edit.json")) or {}
    segs, voice = edit.get("segments", []), read_voice_index(v)
    if any(s["kind"] == "narration" and not (voice["items"].get(s["id"]) or {}).get("duration") for s in segs):
        return []  # chưa có giọng thì chưa biết mốc
    out, t = [(0.0, "Intro")], 0.0
    for s in segs:
        if s["kind"] == "chapter":
            if t == 0:
                out = [(0.0, s["title"])]
            elif t - out[-1][0] >= CHAPTER_LEAST:
                out.append((t, s["title"]))
        t += starts({"segments": [s]}, voice)["end"]
    while out and t - out[-1][0] < CHAPTER_LEAST:
        out.pop()
    return out if len(out) >= 3 else []


def _creators(v: Video) -> list[str]:
    """Tên người quay các clip có trong video. Không ghi dấu @: trên YouTube, @tên sẽ trỏ sang kênh YouTube khác."""
    from dclip.checkup import _clip_of
    from dclip.clips import read_index

    used = [_clip_of(s) for s in (read_json(v.path("edit.json")) or {}).get("segments", [])]
    names = {c["id"]: str(c.get("handle") or "").lstrip("@") for c in read_index(v)["clips"]}
    return list(dict.fromkeys(names[c] for c in used if names.get(c)))


def _description(v: Video, data: dict) -> str:
    edit = read_json(v.path("edit.json")) or {}
    marks = [f"{int(t) // 60}:{int(t) % 60:02d} {name}" for t, name in chapters(v)]
    sources, people = _sources(v, edit), _creators(v)
    hashtags = " ".join("#" + "".join(w[:1].upper() + w[1:] for w in re.findall(r"\w+", t)) for t in data.get("tags", [])[:3])
    parts = {"body": data["body"], "marks": "Chapters:\n" + "\n".join(marks) if marks else "",
             "sources": "Sources:\n" + "\n".join(f"- {s}" for s in sources) if sources else "",
             "people": "Clip creators (TikTok): " + ", ".join(people) if people else "",
             "note": v.channel.disclaimer.strip(), "hashtags": hashtags}
    for drop in (None, "people", "sources"):  # quá dài thì bỏ dần phần ít cần nhất
        if drop:
            parts[drop] = ""
        text = "\n\n".join(p for p in parts.values() if p).replace("<", "").replace(">", "")
        if len(text) <= DESCRIPTION_MAX:
            break
    return text[:DESCRIPTION_MAX]


def _tags(raw) -> list[str]:
    out: list[str] = []
    for t in raw or []:
        t = " ".join(re.sub(r"[<>,#\"]", " ", str(t)).split())
        if t and t.lower() not in [x.lower() for x in out] and len(", ".join([*out, t])) <= TAGS_MAX:
            out.append(t)
    return out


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
    meaning = list(raw.get("titles_vi") or [])
    pairs = [(str(t).strip(), str(meaning[i]).strip() if i < len(meaning) else "")
             for i, t in enumerate(raw.get("titles") or []) if str(t).strip() and len(str(t).strip()) <= TITLE_MAX]
    if v.title.strip():  # tiêu đề chủ kênh tự đặt luôn đứng đầu
        mine = v.title.strip()
        vi = next((m for t, m in pairs if t.lower() == mine.lower()), "")
        pairs = [(mine, vi)] + [p for p in pairs if p[0].lower() != mine.lower()]
    pairs = pairs[:5]
    titles = [t for t, _ in pairs]
    thumb = raw.get("thumbnail") or {}
    out = {"titles": titles, "titles_vi": [m for _, m in pairs], "tags": _tags(raw.get("tags")),
           "thumbnail": {"texts": [t.strip() for t in thumb.get("texts") or [] if str(t).strip()][:4],
                         "image_prompt": str(thumb.get("image_prompt") or "").strip()},
           "body": str(raw.get("description") or "").strip(), "description_vi": str(raw.get("description_vi") or "").strip()}
    out["script"] = _script_mark(v)
    out["description"] = _description(v, out)
    write_json_atomic(v.path(PUBLISH_FILE), out)
    log(f"Xong thẻ Đăng: {len(titles)} tiêu đề.")
    return out
