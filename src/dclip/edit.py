"""Bước Bảng dựng: AI viết danh sách đoạn (edit.json), app kiểm và sửa, tính thanh tổng, viết lại một đoạn."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable

from dclip import prompts
from dclip.ai import AskFn, ask_step
from dclip.clips import read_index, read_words, transcript_text
from dclip.config import Config
from dclip.errors import UserError
from dclip.outline import all_facts
from dclip.store import read_json, write_json_atomic
from dclip.videos import Video, mark_later_stale, set_step

Log = Callable[[str], None]
KINDS = ("clip", "narration", "chapter")
VISUALS = ("kinetic", "freeze", "article", "quote", "broll")
FREEZE_BEFORE_END = 0.1  # dừng hình lấy khung trước giây ra một chút cho chắc có hình
WORDS_PER_SECOND = 2.6
NARRATION_PAD = 0.25
CHAPTER_SECONDS = 2.5
CLIP_SHARE = 0.70

_SEGMENT = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "kind": {"type": "string", "enum": list(KINDS)},
        "clip": {"type": "string"},
        "in": {"type": "number"},
        "out": {"type": "number"},
        "hook": {"type": "boolean"},
        "captions": {"type": "boolean"},
        "pull_quote": {"type": "object", "properties": {
            "text": {"type": "string"}, "start": {"type": "number"}, "end": {"type": "number"}},
            "required": ["text", "start", "end"]},
        "label": {"type": "string"},
        "fixes": {"type": "array", "items": {"type": "object", "properties": {
            "from": {"type": "string"}, "to": {"type": "string"}}, "required": ["from", "to"]}},
        "text": {"type": "string"},
        "visual": {"type": "string", "enum": list(VISUALS)},
        "fact": {"type": "string"},
        "broll": {"type": "object", "properties": {"clip": {"type": "string"}, "in": {"type": "number"}},
                  "required": ["clip", "in"]},
        "freeze": {"type": "object", "properties": {"clip": {"type": "string"}, "at": {"type": "number"}},
                   "required": ["clip", "at"]},
        "number": {"type": "integer"},
        "title": {"type": "string"},
    },
    "required": ["id", "kind"],
}
EDIT_SCHEMA = {"type": "object", "properties": {"segments": {"type": "array", "items": _SEGMENT}},
               "required": ["segments"]}
REWRITE_SCHEMA = {"type": "object", "properties": {"segment": _SEGMENT}, "required": ["segment"]}


def usable_fact(f: dict) -> bool:
    """Số liệu được dùng: chủ kênh bấm Giữ, hoặc chưa quyết mà đã kiểm khớp."""
    return f.get("keep") is True or (f.get("keep") is None and f.get("check") == "da-kiem")


def usable_clips(clips: dict) -> dict[str, dict]:
    return {c["id"]: c for c in clips.get("clips", []) if c.get("status") == "da-xem" and not c.get("skip")}


def _num(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def validate(edit: dict, clips: dict, outline: dict, *, renumber: bool = False) -> tuple[dict, list[str]]:
    """Sửa được thì sửa (kẹp giây, đổi kiểu hình), không được thì bỏ đoạn; trả bảng đã sửa + cảnh báo."""
    ok_clips = usable_clips(clips)
    facts = {f["id"]: f for f in all_facts(outline or {})}
    warnings: list[str] = []
    out: list[dict] = []
    last_clip: tuple[str, float] | None = None  # (clip, giây ra) của đoạn clip gần nhất phía trước
    for raw in edit.get("segments") or []:
        seg = copy.deepcopy(raw) if isinstance(raw, dict) else {}
        sid = str(seg.get("id") or "?")
        kind = seg.get("kind")
        if kind not in KINDS:
            warnings.append(f"Bỏ đoạn {sid}: loại “{kind}” không có.")
            continue
        if kind == "clip":
            c = ok_clips.get(str(seg.get("clip")))
            if c is None:
                warnings.append(f"Bỏ đoạn {sid}: clip {seg.get('clip')} không có hoặc đã bị bỏ.")
                continue
            t_in, t_out = max(0.0, _num(seg.get("in"))), _num(seg.get("out"))
            if t_out > c["duration"]:
                warnings.append(f"Đoạn {sid}: giây ra {t_out:.1f} vượt độ dài clip {c['id']}, kẹp về {c['duration']:.1f}.")
                t_out = float(c["duration"])
            if t_in >= t_out:
                warnings.append(f"Bỏ đoạn {sid}: giây vào không nhỏ hơn giây ra.")
                continue
            captions = seg.get("captions")
            seg.update({"in": round(t_in, 2), "out": round(t_out, 2), "hook": bool(seg.get("hook")),
                        "captions": bool(captions) if isinstance(captions, bool) else not c.get("has_captions"),
                        "fixes": [f for f in seg.get("fixes") or [] if isinstance(f, dict) and f.get("from")]})
            pq = seg.get("pull_quote") if isinstance(seg.get("pull_quote"), dict) else None
            seg.pop("pull_quote", None)
            if pq and str(pq.get("text") or "").strip():
                p_in, p_out = max(t_in, _num(pq.get("start"))), min(t_out, _num(pq.get("end")))
                if c["height"] <= c["width"]:
                    warnings.append(f"Đoạn {sid}: thẻ trích lời chỉ dùng cho clip dọc, đã bỏ.")
                elif p_in >= p_out:
                    warnings.append(f"Đoạn {sid}: câu trích nằm ngoài đoạn clip, đã bỏ.")
                else:
                    seg["pull_quote"] = {"text": str(pq["text"]).strip(), "start": round(p_in, 2), "end": round(p_out, 2)}
            seg = {k: seg[k] for k in ("id", "kind", "clip", "in", "out", "hook", "captions", "label", "fixes", "pull_quote")
                   if k in seg}
            last_clip = (c["id"], t_out)
        elif kind == "narration":
            text = str(seg.get("text") or "").strip()
            if not text:
                warnings.append(f"Bỏ đoạn {sid}: lời bình trống.")
                continue
            visual = seg.get("visual") if seg.get("visual") in VISUALS else "kinetic"
            fact = str(seg.get("fact") or "")
            if visual in ("article", "quote"):
                f = facts.get(fact)
                if f is None or not usable_fact(f):
                    why = "chưa chọn số liệu" if not fact else f"số liệu {fact} chưa kiểm hoặc đã bị bỏ"
                    warnings.append(f"Đoạn {sid}: {why}, đổi sang chữ động.")
                    visual, fact = "kinetic", ""
            elif fact and (fact not in facts or not usable_fact(facts[fact])):
                fact = ""
            broll = seg.get("broll")
            if visual == "broll":
                bc = ok_clips.get(str((broll or {}).get("clip")))
                if bc is None:
                    warnings.append(f"Đoạn {sid}: clip nền không có, đổi sang chữ động.")
                    visual, broll = "kinetic", None
                else:
                    broll = {"clip": bc["id"], "in": round(min(max(0.0, _num(broll.get("in"))), bc["duration"]), 2)}
            freeze = None
            if visual == "freeze":
                want = seg.get("freeze") if isinstance(seg.get("freeze"), dict) else {}
                fc = ok_clips.get(str(want.get("clip")))
                if fc is not None:
                    at = min(_num(want.get("at")), float(fc["duration"]) - FREEZE_BEFORE_END)
                    freeze = {"clip": fc["id"], "at": round(max(0.0, at), 2)}
                elif last_clip is not None:
                    freeze = {"clip": last_clip[0], "at": round(max(0.0, last_clip[1] - FREEZE_BEFORE_END), 2)}
                else:
                    warnings.append(f"Đoạn {sid}: chưa có clip nào phía trước để dừng hình, đổi sang chữ động.")
                    visual = "kinetic"
            new = {"id": sid, "kind": "narration", "text": text, "visual": visual}
            if fact:
                new["fact"] = fact
            if seg.get("label"):
                new["label"] = str(seg["label"])
            if visual == "broll":
                new["broll"] = broll
            if visual == "freeze":
                new["freeze"] = freeze
            seg = new
        else:
            seg = {"id": sid, "kind": "chapter", "number": int(_num(seg.get("number"), 0)) or 1,
                   "title": str(seg.get("title") or "").strip() or "Untitled"}
        out.append(seg)
    _fix_ids(out, renumber)
    return {**{k: v for k, v in edit.items() if k not in ("segments", "warnings")}, "version": 1, "segments": out}, warnings


def _fix_ids(segments: list[dict], renumber: bool) -> None:
    if renumber:
        for i, s in enumerate(segments, start=1):
            s["id"] = f"g{i:02d}"
        return
    seen: set[str] = set()
    nums = [int(s["id"][1:]) for s in segments if str(s.get("id", "")).startswith("g") and s["id"][1:].isdigit()]
    nxt = max(nums, default=0) + 1
    for s in segments:
        if s.get("id") in (None, "", "?") or s["id"] in seen:
            s["id"] = f"g{nxt:02d}"
            nxt += 1
        seen.add(s["id"])


def segment_seconds(seg: dict, voice_index: dict) -> float:
    if seg["kind"] == "clip":
        return seg["out"] - seg["in"]
    if seg["kind"] == "chapter":
        return CHAPTER_SECONDS
    item = (voice_index or {}).get("items", {}).get(seg["id"])
    if item and item.get("duration"):
        return float(item["duration"]) + NARRATION_PAD
    return len(seg.get("text", "").split()) / WORDS_PER_SECOND


def stats(edit: dict, clips: dict, voice_index: dict, outline: dict | None = None) -> dict:
    by_clip = {c["id"]: c for c in clips.get("clips", [])}
    facts = {f["id"]: f for f in all_facts(outline or {})}
    clip_s = narration_s = chapter_s = 0.0
    used: set[str] = set()
    unchecked: set[str] = set()
    for seg in edit.get("segments", []):
        sec = segment_seconds(seg, voice_index)
        if seg["kind"] == "clip":
            clip_s += sec
            used.add(seg["clip"])
        elif seg["kind"] == "narration":
            narration_s += sec
            f = facts.get(seg.get("fact", ""))
            if f and f.get("check") != "da-kiem":
                unchecked.add(f["id"])
            if seg.get("visual") == "broll":
                used.add(seg["broll"]["clip"])
        else:
            chapter_s += sec
    total = clip_s + narration_s + chapter_s
    return {"total_s": round(total, 2), "clip_s": round(clip_s, 2), "narration_s": round(narration_s, 2),
            "chapter_s": round(chapter_s, 2), "clip_share": round(clip_s / total, 4) if total else 0.0,
            "missing_handles": sum(1 for cid in used if not (by_clip.get(cid) or {}).get("handle")),
            "unchecked_facts": len(unchecked), "segments": len(edit.get("segments", []))}


# ---------------- AI ----------------


def _facts_text(outline: dict) -> str:
    lines = [f"- {f['id']}: {f['claim']} — {f['source_name']} ({f.get('date') or 'no date'}): \"{f['quote']}\""
             for f in all_facts(outline) if usable_fact(f)]
    return "\n".join(lines) or "(none — do not use any numbers)"


def _clips_text(v: Video, ok: dict[str, dict]) -> str:
    blocks = []
    for c in ok.values():
        best = "; ".join(f"[{b['start']:.1f}-{b['end']:.1f}] {b['text']}" for b in c.get("best_lines", []))
        blocks.append(f"### {c['id']} ({c['duration']:.1f} s, {c.get('handle') or 'no handle'}"
                      f"{', off topic' if not c.get('fits_topic', True) else ''}"
                      f"{', burned-in captions' if c.get('has_captions') else ''})\n"
                      f"What happens: {c.get('summary', '')} Speaker: {c.get('speaker', '')}. Place: {c.get('place', '')}."
                      f" Fits slot: {c.get('slot_guess') or '-'}.\nBest lines: {best or '-'}\n"
                      f"Transcript:\n{transcript_text(read_words(v, c['id']), limit=4000)}")
    return "\n\n".join(blocks)


def _chapters_text(outline: dict) -> str:
    return "\n".join(f"- {c['id']} {c['title']}: {c.get('point', '')} (slots: "
                     + ", ".join(f"{s['id']} {s.get('stance', '')}: {s.get('describe', '')}" for s in c.get("slots", []))
                     + ")" for c in outline.get("chapters", [])) or "(none)"


def _material_warnings(ok: dict[str, dict], target: list[int]) -> tuple[float, list[str]]:
    material = sum(c["duration"] for c in ok.values()) / 60
    need = (target[0] if target else 18) * CLIP_SHARE
    if material < need:
        return material, [f"Clip dùng được mới có {material:.1f} phút, thiếu khoảng {need - material:.0f} phút clip "
                          f"cho video {target[0]} phút. Tìm thêm clip rồi chạy lại Bảng dựng, hoặc để video ngắn hơn."]
    return material, []


def _load_inputs(v: Video) -> tuple[dict, dict]:
    outline = read_json(v.path("outline.json"))
    if outline is None:
        raise UserError("Chưa có dàn ý. Chạy bước Dàn ý trước.")
    return outline, read_index(v)


def run_edit(v: Video, cfg: Config, *, log: Log, ask: AskFn | None = None, stop=None) -> dict:
    set_step(v, "edit", "dang-chay")
    outline, clips = _load_inputs(v)
    ok = usable_clips(clips)
    if not ok:
        raise UserError("Chưa có clip nào dùng được. Làm bước Nhận clip trước.")
    material, warnings = _material_warnings(ok, v.channel.target_minutes)
    system, task = prompts.load("edit")
    target = "–".join(str(x) for x in v.channel.target_minutes)
    prompt = prompts.fill(task, topic=v.topic, angle=outline.get("angle", ""), thesis=" ".join(outline.get("thesis", [])),
                          target=target, material=f"{material:.1f}", chapters=_chapters_text(outline),
                          facts=_facts_text(outline), clips=_clips_text(v, ok))
    log(f"AI đang viết bảng dựng từ {len(ok)} clip ({material:.1f} phút)…")
    raw = ask_step(cfg, "edit", log=log, ask=ask, prompt=prompt, system=prompts.fill(system, style=v.channel.style()),
                   schema=EDIT_SCHEMA)
    edit, problems = validate(raw, clips, outline, renumber=True)
    edit["warnings"] = warnings + problems
    write_json_atomic(v.path("edit.json"), edit)
    s = stats(edit, clips, {}, outline)
    log(f"Bảng dựng: {s['segments']} đoạn, khoảng {s['total_s'] / 60:.1f} phút, clip {s['clip_share']:.0%}.")
    for w in edit["warnings"]:
        log(f"Cảnh báo: {w}")
    if "edit" in v.channel.stop_after:
        set_step(v, "edit", "cho-ban", why="Duyệt bảng dựng rồi bấm Duyệt & chạy tiếp.")
    else:
        set_step(v, "edit", "xong")
    return edit


def read_edit(v: Video) -> dict:
    edit = read_json(v.path("edit.json"))
    if edit is None:
        raise UserError("Chưa có bảng dựng. Chạy bước Bảng dựng trước.")
    return edit


def save_edit(v: Video, edit: dict) -> dict:
    """Lưu bảng dựng chủ kênh sửa tay: kiểm trước, bước sau đã xong thành cần chạy lại."""
    outline, clips = _load_inputs(v)
    fixed, warnings = validate(edit, clips, outline)
    fixed["warnings"] = warnings
    write_json_atomic(v.path("edit.json"), fixed)
    mark_later_stale(v, "edit")
    return fixed


def rewrite_segment(v: Video, cfg: Config, segment_id: str, note: str, *, log: Log, ask: AskFn | None = None) -> dict:
    outline, clips = _load_inputs(v)
    edit = read_edit(v)
    idx = next((i for i, s in enumerate(edit["segments"]) if s["id"] == segment_id), None)
    if idx is None:
        raise UserError(f"Không có đoạn {segment_id} trong bảng dựng.")
    ok = usable_clips(clips)
    system, task = prompts.load("rewrite")
    compact = "\n".join(json.dumps(s, ensure_ascii=False) for s in edit["segments"])
    prompt = prompts.fill(task, topic=v.topic, facts=_facts_text(outline), clips=_clips_text(v, ok),
                          segments=compact, segment=json.dumps(edit["segments"][idx], ensure_ascii=False),
                          note=note.strip() or "(no note — just make it better)")
    log(f"AI viết lại đoạn {segment_id}…")
    raw = ask_step(cfg, "rewrite", log=log, ask=ask, prompt=prompt, system=prompts.fill(system, style=v.channel.style()),
                   schema=REWRITE_SCHEMA)
    new = dict(raw.get("segment") or {})
    new["id"] = segment_id
    one, problems = validate({"segments": [new]}, clips, outline)
    if not one["segments"]:
        raise UserError("AI viết lại đoạn này không dùng được: " + "; ".join(problems))
    edit["segments"][idx] = one["segments"][0]
    edit["warnings"] = [w for w in edit.get("warnings", []) if segment_id not in w] + problems
    write_json_atomic(v.path("edit.json"), edit)
    mark_later_stale(v, "edit")
    return edit
