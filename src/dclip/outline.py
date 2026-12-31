"""Bước Dàn ý: AI nghiên cứu chủ đề, trả chương + chỗ cần clip + số liệu; app kiểm số liệu."""

from __future__ import annotations

from collections.abc import Callable

import httpx

from dclip import prompts
from dclip.ai import AiError, AskFn, ask_step
from dclip.config import Config
from dclip.errors import UserError
from dclip.factcheck import UA, check_fact
from dclip.store import write_json_atomic
from dclip.videos import Video, list_videos, save_video, set_step

_SLOT = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "describe": {"type": "string"},
        "want_seconds": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
        "queries": {"type": "array", "items": {"type": "string"}, "minItems": 1},
        "stance": {"type": "string", "enum": ["complain", "defend", "neutral"]},
    },
    "required": ["id", "describe", "want_seconds", "queries", "stance"],
}
_FACT = {
    "type": "object",
    "properties": {k: {"type": "string"} for k in ("id", "claim", "source_name", "url", "date", "quote")},
    "required": ["id", "claim", "source_name", "url", "date", "quote"],
}
OUTLINE_SCHEMA = {
    "type": "object",
    "properties": {
        "topic": {"type": "string"},
        "angle": {"type": "string"},
        "thesis": {"type": "array", "items": {"type": "string"}},
        "hook_slots": {"type": "array", "items": _SLOT},
        "chapters": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "point": {"type": "string"},
                    "slots": {"type": "array", "items": _SLOT},
                    "facts": {"type": "array", "items": _FACT},
                },
                "required": ["id", "title", "point", "slots", "facts"],
            },
        },
    },
    "required": ["angle", "thesis", "hook_slots", "chapters"],
}


def normalize(outline: dict, topic: str) -> dict:
    """Đánh lại id liên tục (s1…, c1…, f1…), thêm `check`/`keep` cho số liệu."""
    out = {"topic": topic, "angle": str(outline.get("angle", "")),
           "thesis": [str(x) for x in outline.get("thesis") or []], "hook_slots": [], "chapters": []}
    n_slot = 0

    def slot(s: dict) -> dict:
        nonlocal n_slot
        n_slot += 1
        want = list(s.get("want_seconds") or [15, 45])[:2] or [15, 45]
        return {"id": f"s{n_slot}", "describe": str(s.get("describe", "")), "want_seconds": want,
                "queries": [str(q) for q in s.get("queries") or [] if str(q).strip()],
                "stance": s.get("stance") if s.get("stance") in ("complain", "defend", "neutral") else "neutral"}

    out["hook_slots"] = [slot(s) for s in outline.get("hook_slots") or []]
    n_fact = 0
    for i, ch in enumerate(outline.get("chapters") or [], start=1):
        facts = []
        for f in ch.get("facts") or []:
            n_fact += 1
            facts.append({"id": f"f{n_fact}", **{k: str(f.get(k, "")) for k in
                          ("claim", "source_name", "url", "date", "quote")}, "check": "chua-kiem", "keep": None})
        out["chapters"].append({"id": f"c{i}", "title": str(ch.get("title", "")), "point": str(ch.get("point", "")),
                                "slots": [slot(s) for s in ch.get("slots") or []], "facts": facts})
    return out


def all_facts(outline: dict) -> list[dict]:
    return [f for ch in outline.get("chapters", []) for f in ch.get("facts", [])]


def all_slots(outline: dict) -> list[dict]:
    return list(outline.get("hook_slots", [])) + [s for ch in outline.get("chapters", []) for s in ch.get("slots", [])]


TOPIC_SCHEMA = {
    "type": "object",
    "properties": {"topic": {"type": "string"}, "why_now": {"type": "string"},
                   "links": {"type": "array", "items": {"type": "string"}}, "notes": {"type": "string"}},
    "required": ["topic", "why_now", "links", "notes"],
}


def _own_url(url: str, read: list[str]) -> str:
    from dclip import research

    return research.own_url(url, read[-1]) if read else url


def _pages(links: list[str], topic: str, log: Callable[[str], None], small: Callable[[str, dict], dict],
           read: list[str]) -> str:
    """Báo DClip mở giúp cho AI không tự vào web; từ khoá do chính AI đó chọn. `read` giữ lại để soát link AI chép."""
    from dclip import research

    try:
        raw = small("A US video topic: " + topic + "\n\nGive 4 different English news search queries for it, 2 or 3 plain "
                    "words each, the way a newspaper headline would name the subject.",
                    {"type": "object", "properties": {"queries": {"type": "array", "items": {"type": "string"}}},
                     "required": ["queries"]})
        words = [str(q).strip() for q in raw.get("queries") or [] if str(q).strip()][:4]
    except AiError:
        words = []
    with httpx.Client(headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}) as http:
        read.append(research.gather(links, words or research.queries(topic), http=http, log=log))
    return read[-1]


def pick_topic(v: Video, cfg: Config, *, log: Callable[[str], None], ask: AskFn | None = None) -> Video:
    """AI chọn chủ đề cho video tự động (tìm tin mới, tránh trùng video cũ của kênh) rồi ghi vào video.json."""
    from datetime import date

    done = [o.topic for o in list_videos(v.channel) if o.id != v.id and o.topic.strip()]
    system, task = prompts.load("topic")
    prompt = prompts.fill(task, channel=v.channel.name, today=date.today().isoformat(), hint=v.hint or "(none)",
                          done="\n".join(f"- {t}" for t in done) or "(none yet)")
    log("AI đang tìm tin mới để chọn chủ đề…")
    read: list[str] = []
    raw = ask_step(cfg, "topic", log=log, ask=ask, prompt=prompt,
                   material=lambda small: _pages([], v.hint or v.channel.niche or v.channel.name, log, small, read),
                   system=prompts.fill(system, style=v.channel.ai_style()), schema=TOPIC_SCHEMA,
                   tools=("WebSearch", "WebFetch"))
    topic = str(raw.get("topic") or "").strip()
    if not topic:
        raise UserError("AI không chọn được chủ đề. Bấm Chủ đề khác để thử lại, hoặc gõ chủ đề ở Sửa chủ đề.")
    v.topic = topic
    v.links = [_own_url(str(u).strip(), read) for u in raw.get("links") or [] if str(u).strip().startswith("http")][:5]
    v.notes = "\n".join(x for x in (str(raw.get("why_now") or "").strip(), str(raw.get("notes") or "").strip()) if x)
    save_video(v)
    log(f"Chủ đề: {topic}")
    if raw.get("why_now"):
        log(f"Vì sao lúc này: {raw['why_now']}")
    return v


OWN_SCRIPT_NOTE = (
    "\nThe owner's own script is below. It is the narration, word for word. Do not write a new story: take the angle, "
    "thesis, chapters and clip slots from it (chapters follow the script's order), and facts only for numbers or "
    "claims the script states — find the page that supports each.\n\n<script>\n{script}\n</script>\n")


def run_outline(v: Video, cfg: Config, *, log: Callable[[str], None], ask: AskFn | None = None,
                http: httpx.Client | None = None, transcribe=None, watch=None) -> dict:
    from dclip import own, rival, whisper

    set_step(v, "outline", "dang-chay")
    try:
        if v.rival and not v.topic.strip():
            rival.study(v, cfg, log=log, ask=ask, watch=watch)
        elif v.auto and not v.topic.strip():
            pick_topic(v, cfg, log=log, ask=ask)
        own.ensure_script(v, cfg, transcribe or whisper.transcribe, log=log)
    except UserError as exc:
        set_step(v, "outline", "loi", error=str(exc))
        raise
    try:  # AI đọc và soát kịch bản của chủ kênh; soát hỏng thì dùng nguyên kịch bản
        from dclip import script_review

        script_review.review(v, cfg, log=log, ask=ask)
    except Exception as exc:  # noqa: BLE001
        log(f"AI chưa soát được kịch bản ({exc}). Dùng nguyên kịch bản của bạn.")
    script = own.read_script(v)
    system, task = prompts.load("outline")
    links = "\n".join(f"- {u}" for u in v.links) or "(none)"
    prompt = prompts.fill(task, topic=v.topic, notes=v.notes or "(none)", links=links,
                          script=OWN_SCRIPT_NOTE.format(script=script) if script else rival.outline_note(v))
    log("AI đang nghiên cứu chủ đề và lập dàn ý (có thể mất vài phút)…")
    read: list[str] = []
    raw = ask_step(cfg, "outline", log=log, ask=ask, prompt=prompt,
                   material=lambda small: _pages(v.links, v.topic, log, small, read),
                   system=prompts.fill(system, style=v.channel.ai_style()), schema=OUTLINE_SCHEMA,
                   tools=("WebSearch", "WebFetch"))
    outline = normalize(raw, v.topic)
    facts = all_facts(outline)
    for f in facts:
        f["url"] = _own_url(f["url"], read)
    log(f"Dàn ý có {len(outline['chapters'])} chương, {len(all_slots(outline))} chỗ cần clip, {len(facts)} số liệu.")
    own = http is None
    http = http or httpx.Client(headers={"User-Agent": UA})
    pages: dict[str, str | None] = {}
    try:
        for f in facts:
            f["check"] = check_fact(f, http=http, pages=pages)
            log(f"Số liệu {f['id']} ({f['source_name']}): {f['check']}")
    finally:
        if own:
            http.close()
    write_json_atomic(v.path("outline.json"), outline)
    set_step(v, "outline", "xong")
    try:  # bản tiếng Việt cho chủ kênh; dịch hỏng không làm hỏng dàn ý
        from dclip import vi

        vi.translate(v, cfg, log=log, ask=ask)
    except Exception as exc:  # noqa: BLE001
        log(f"Chưa dịch được sang tiếng Việt ({exc}). Bấm Dịch sang tiếng Việt ở đầu trang video.")
    return outline
