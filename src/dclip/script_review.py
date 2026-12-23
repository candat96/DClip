"""AI đọc kịch bản chủ kênh dán vào, sửa chỗ cần sửa và giải thích bằng tiếng Việt (kich-ban-soat.json).

Bản gốc cất ở script-goc.txt; chủ kênh bấm "Dùng lại bản gốc" để trả lại. Đã có file giọng của chủ kênh
thì không sửa chữ nào (giọng đã đọc theo kịch bản đó).
"""

from __future__ import annotations

from collections.abc import Callable

from dclip import own, prompts
from dclip.ai import AskFn, ask_step
from dclip.config import Config
from dclip.store import read_json, sha1_text, write_json_atomic, write_text_atomic
from dclip.videos import Video

FILE = "kich-ban-soat.json"
ORIGINAL = "script-goc.txt"
MIN_KEEP = 0.8  # AI trả kịch bản ngắn hơn 80% số chữ của phần lời đọc thì coi như cắt bậy, giữ nguyên

SCHEMA = {
    "type": "object",
    "properties": {
        "script": {"type": "string"},
        "changes": {"type": "array", "items": {"type": "object", "properties": {
            "before": {"type": "string"}, "after": {"type": "string"}, "why_vi": {"type": "string"}},
            "required": ["before", "after", "why_vi"]}},
        "summary_vi": {"type": "string"},
        "title_vi": {"type": "string"},
        "notes_vi": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["script", "changes", "summary_vi", "title_vi", "notes_vi"],
}


def _key(text: str | None) -> str:
    return sha1_text((text or "").strip())[:16]


def _words(text: str) -> int:
    return len(text.split())


def read(v: Video) -> dict | None:
    """Kết quả soát đã lưu; `edited_after` = kịch bản đã đổi sau lần soát (chủ kênh sửa tay hoặc dùng lại bản gốc)."""
    data = read_json(v.path(FILE))
    if not data:
        return None
    return {**data, "edited_after": data.get("key") != _key(own.read_script(v)),
            "has_original": v.path(ORIGINAL).is_file()}


def review(v: Video, cfg: Config, *, log: Callable[[str], None], ask: AskFn | None = None) -> dict | None:
    script = own.read_script(v)
    if not script:
        return None
    if own.has_own_voice(v):
        log("Kịch bản đã có file giọng của bạn: giữ nguyên từng chữ, AI không sửa.")
        return None
    old = read_json(v.path(FILE)) or {}
    if old.get("key") == _key(script) or old.get("source_key") == _key(script):
        return old  # đã soát đúng kịch bản này rồi
    system, task = prompts.load("script-review")
    log("AI đang đọc và soát kịch bản của bạn…")
    raw = ask_step(cfg, "outline", log=log, ask=ask, system=system, schema=SCHEMA,
                   prompt=prompts.fill(task, title=v.title or v.topic or "(none)", script=script))
    fixed = str(raw.get("script") or "").strip()
    notes = [str(n).strip() for n in raw.get("notes_vi") or [] if str(n).strip()]
    changes = [{"before": str(c.get("before") or ""), "after": str(c.get("after") or ""),
                "why_vi": str(c.get("why_vi") or "")} for c in raw.get("changes") or []]
    if _words(fixed) < MIN_KEEP * _words(own.spoken(script)):  # bỏ chỉ dẫn hình, tiêu đề không phải cắt bậy
        notes.append("AI trả về kịch bản ngắn hơn nhiều so với bản của bạn nên DClip giữ nguyên bản của bạn.")
        fixed, changes = script, []
    if fixed != script:
        write_text_atomic(v.path(ORIGINAL), script + "\n")
        own.save_script(v, fixed)
    out = {"key": _key(fixed), "source_key": _key(script), "changes": changes if fixed != script else [],
           "summary_vi": str(raw.get("summary_vi") or ""), "title_vi": str(raw.get("title_vi") or ""),
           "notes_vi": notes}
    write_json_atomic(v.path(FILE), out)
    log(f"AI soát xong kịch bản: sửa {len(out['changes'])} chỗ." if out["changes"]
        else "AI soát xong kịch bản: giữ nguyên, không cần sửa.")
    return out


def restore(v: Video) -> None:
    """Trả lại kịch bản gốc của chủ kênh."""
    path = v.path(ORIGINAL)
    if path.is_file():
        own.save_script(v, path.read_text(encoding="utf-8"))
