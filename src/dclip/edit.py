"""Bước Bảng dựng: AI viết danh sách đoạn (edit.json), app kiểm và sửa, tính thanh tổng, viết lại một đoạn."""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from dclip import looks, media, music, photos, prompts, props, sidenote, sources
from dclip.ai import AiError, AskFn, ask_step
from dclip.clips import read_index, read_words, transcript_text
from dclip.config import Config
from dclip.errors import UserError
from dclip.outline import all_facts
from dclip.store import read_json, write_json_atomic
from dclip.videos import Video, mark_later_stale, set_step, stops_after

Log = Callable[[str], None]
KINDS = ("clip", "narration", "chapter")
VISUALS = ("kinetic", "freeze", "article", "number", "quote", "broll")
BIG_MOST, NOTE_MOST = 20, 80  # ký tự trên thẻ một con số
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
        "props": {"type": "array", "items": {"type": "object", "properties": {
            "icon": {"type": "string"}, "photo": {"type": "string"}, "text": {"type": "string"},
            "note": {"type": "string"}, "said": {"type": "string"}, "at": {"type": "number"}},
            "required": ["icon", "photo", "text", "said", "at"]}},
        "summary": {"type": "array", "items": {"type": "object", "properties": {
            "text": {"type": "string"}, "at": {"type": "number"}}, "required": ["text", "at"]}},
        "label": {"type": "string"},
        "fixes": {"type": "array", "items": {"type": "object", "properties": {
            "from": {"type": "string"}, "to": {"type": "string"}}, "required": ["from", "to"]}},
        "text": {"type": "string"},
        "visual": {"type": "string", "enum": list(VISUALS)},
        "fact": {"type": "string"},
        "big": {"type": "string"},
        "note": {"type": "string"},
        "broll": {"type": "object", "properties": {"clip": {"type": "string"}, "in": {"type": "number"}},
                  "required": ["clip", "in"]},
        "freeze": {"type": "object", "properties": {"clip": {"type": "string"}, "at": {"type": "number"}},
                   "required": ["clip", "at"]},
        "lines": {"type": "object", "properties": {"from": {"type": "integer"}, "to": {"type": "integer"}},
                  "required": ["from", "to"]},
        "number": {"type": "integer"},
        "title": {"type": "string"},
    },
    "required": ["id", "kind"],
}
EDIT_SCHEMA = {"type": "object", "properties": {"segments": {"type": "array", "items": _SEGMENT}},
               "required": ["segments"]}
_BY_KIND = {  # loại đoạn: (mục bắt buộc, mục có thể bỏ)
    "clip": (("clip", "in", "out"), ("hook", "label", "captions", "pull_quote", "props", "summary")),
    "narration": (("text", "visual"), ("lines", "fact", "big", "note", "label", "freeze", "broll")),
    "chapter": (("number", "title"), ()),
}


def _local_segment(ok: dict[str, dict], outline: dict, *, own_script: bool = False) -> dict:
    """Khuôn một đoạn cho AI nội bộ: mỗi loại đoạn đủ mục của nó, mã clip và mã số liệu chỉ chọn trong danh sách."""
    clip_ids, fact_ids = list(ok), [f["id"] for f in all_facts(outline) if usable_fact(f)]
    props_ = dict(_SEGMENT["properties"])
    one = {"type": "string", "enum": clip_ids}
    props_["clip"] = one
    for name in ("broll", "freeze"):
        props_[name] = {**props_[name], "properties": {**props_[name]["properties"], "clip": one}}
    if fact_ids:
        props_["fact"] = {"type": "string", "enum": fact_ids}
    shapes = []
    for kind, (need, may) in _BY_KIND.items():
        if kind == "narration" and own_script:  # chữ lấy từ kịch bản của chủ kênh
            need, may = ("lines", "visual"), tuple(m for m in may if m != "lines")
        keys = [k for k in (*need, *may) if k != "fact" or fact_ids]
        shapes.append({"type": "object", "required": ["id", "kind", *need], "properties": {
            "id": props_["id"], "kind": {"type": "string", "enum": [kind]}, **{k: props_[k] for k in keys}}})
    return {"anyOf": shapes}


REWRITE_SCHEMA = {"type": "object", "properties": {"segment": _SEGMENT}, "required": ["segment"]}
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {"changes": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"}, "text": {"type": "string"}, "reason": {"type": "string"}},
        "required": ["id", "text", "reason"]}}},
    "required": ["changes"],
}
SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"}, "points": _SEGMENT["properties"]["summary"]},
        "required": ["id", "points"]}}},
    "required": ["items"],
}


def usable_fact(f: dict) -> bool:
    """Số liệu được dùng: chủ kênh bấm Giữ, hoặc chưa quyết mà đã kiểm khớp."""
    return f.get("keep") is True or (f.get("keep") is None and f.get("check") == "da-kiem")


def usable_clips(clips: dict) -> dict[str, dict]:
    return {c["id"]: c for c in clips.get("clips", []) if c.get("status") == "da-xem" and not c.get("skip")}


NO_CLIP_ON_BOARD = ("Bảng dựng không có clip nào dùng được (clip chưa được nhận, hoặc đã bị bỏ hết). "
                    "Sang thẻ Clip bấm ⤓ Nhận clip & AI xem, rồi để AI viết lại bảng dựng.")


def board_clip_count(v: Video) -> int:
    """Số đoạn clip trên bảng dựng mà clip còn dùng được."""
    from dclip.clips import read_index

    edit = read_json(v.path("edit.json")) or {}
    ok = usable_clips(read_index(v))
    return sum(1 for s in edit.get("segments") or [] if isinstance(s, dict) and s.get("kind") == "clip"
               and str(s.get("clip")) in ok)


def _num(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def validate(edit: dict, clips: dict, outline: dict, *, renumber: bool = False, script: list[str] | None = None,
             locked: bool = False, fill_gaps: bool = True) -> tuple[dict, list[str]]:
    """Sửa được thì sửa (kẹp giây, đổi kiểu hình), không được thì bỏ đoạn; trả bảng đã sửa + cảnh báo.

    `script`: các câu kịch bản của chủ kênh; đoạn lời bình gắn `lines` {from, to} (đánh số từ 1).
    `locked`: giọng là của chủ kênh, chữ lời bình luôn lấy từ kịch bản, đoạn không gắn câu nào bị bỏ.
    `fill_gaps`: bảng do AI vừa viết: chữ lấy từ kịch bản, câu bị sót được chèn thành đoạn chữ động.
    """
    ok_clips = usable_clips(clips)
    facts = {f["id"]: f for f in all_facts(outline or {})}
    warnings: list[str] = []
    out: list[dict] = []
    last_clip: tuple[str, float] | None = None  # (clip, giây ra) của đoạn clip gần nhất phía trước
    used: set[int] = set()  # câu kịch bản đã có đoạn lời bình
    for n, raw in enumerate(edit.get("segments") or [], start=1):
        seg = copy.deepcopy(raw) if isinstance(raw, dict) else {}
        # Bảng AI vừa viết sẽ đánh số lại: dùng mã tạm riêng cho từng đoạn để câu báo đổi theo số cuối cùng.
        sid = f"tam{n}" if renumber else str(seg.get("id") or "?")
        seg["id"] = sid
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
            side = sidenote.clean(seg.get("summary"), seg, c, sid, warnings)
            shown = props.clean(seg.pop("props", None), seg, c, sid, warnings)
            seg = {k: seg[k] for k in ("id", "kind", "clip", "in", "out", "hook", "captions", "label", "fixes", "pull_quote")
                   if k in seg}
            if shown:
                seg["props"] = shown
            if side:
                seg["summary"] = side
            last_clip = (c["id"], t_out)
        elif kind == "narration":
            text = str(seg.get("text") or "").strip()
            span = _script_span(seg.get("lines"), script, used) if script is not None else None
            if script is not None and span is None and isinstance(seg.get("lines"), dict):
                warnings.append(f"Bỏ đoạn {sid}: các câu kịch bản của đoạn này đã có ở đoạn khác.")
                continue
            if locked and span is None:
                warnings.append(f"Bỏ đoạn {sid}: giọng là của bạn nên không thêm được lời bình ngoài kịch bản.")
                continue
            if span is not None:
                used.update(range(span[0], span[1] + 1))
                if locked or fill_gaps or not text:
                    text = " ".join(script[span[0] - 1:span[1]])
            if not text:
                warnings.append(f"Bỏ đoạn {sid}: lời bình trống.")
                continue
            visual = seg.get("visual") if seg.get("visual") in VISUALS else "kinetic"
            fact = str(seg.get("fact") or "")
            big, small = (" ".join(str(seg.get(k) or "").split())[:most] for k, most in (("big", BIG_MOST), ("note", NOTE_MOST)))
            if visual == "number" and usable_fact(facts.get(fact) or {"keep": False}) and not _in_fact(big, facts[fact]):
                warnings.append(f"Đoạn {sid}: " + (f"số “{big}” không có trong số liệu {fact}" if big else "chưa ghi con số lớn")
                                + ", đổi sang thẻ bài báo.")
                visual = "article"
            if visual in ("article", "quote", "number"):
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
            if span is not None:
                new["lines"] = {"from": span[0], "to": span[1]}
            if fact:
                new["fact"] = fact
            if visual == "number":
                new.update(big=big, note=small)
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
    if renumber:
        _hook_first(out, warnings)
        _talk_limit(out, warnings)
    if script is not None:
        used = {i for s in out if s["kind"] == "narration" and s.get("lines")
                for i in range(s["lines"]["from"], s["lines"]["to"] + 1)}
        _script_gaps(out, script, used, warnings, fill=fill_gaps)
    before = [s["id"] for s in out]
    _fix_ids(out, renumber)
    if renumber:
        final = {a: s["id"] for a, s in zip(before, out) if a}
        warnings = [re.sub(r"\btam(\d+)\b", lambda m: final.get(m.group(0), f"thứ {m.group(1)} của AI"), w) for w in warnings]
    return {**{k: v for k, v in edit.items() if k not in ("segments", "warnings")}, "version": 1, "segments": out}, warnings


def _in_fact(big: str, fact: dict) -> bool:
    """Mọi con số trên thẻ số lớn đều có trong số liệu đã kiểm (câu tóm hoặc câu trích)."""
    want = props._digit_values(big)
    have = props._digit_values(f"{fact.get('claim', '')} {fact.get('quote', '')}")
    return bool(want) and all(any(abs(a - b) < 1e-6 for b in have) for a in want)


def _script_span(rng, script: list[str], used: set[int]) -> tuple[int, int] | None:
    """Khoảng câu {from, to} còn dùng được: kẹp trong kịch bản, bỏ phần đầu đã dùng, dừng ở câu đã dùng."""
    if not isinstance(rng, dict):
        return None
    a, b = max(1, int(_num(rng.get("from")))), min(len(script), int(_num(rng.get("to"))))
    while a <= b and a in used:
        a += 1
    if a > b:
        return None
    end = a
    while end + 1 <= b and end + 1 not in used:
        end += 1
    return a, end


def _script_gaps(out: list[dict], script: list[str], used: set[int], warnings: list[str], *, fill: bool) -> None:
    """Câu kịch bản chưa có trên bảng: báo, và (khi `fill`) chèn thành đoạn chữ động sau đoạn của câu liền trước."""
    missing = [i for i in range(1, len(script) + 1) if i not in used]
    runs: list[list[int]] = []
    for i in missing:
        if runs and runs[-1][-1] == i - 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    for run in runs:
        a, b = run[0], run[-1]
        name = f"L{a}" if a == b else f"L{a}–L{b}"
        if fill:  # bảng AI vừa dựng: câu không có là câu bỏ để lời bình sau mỗi clip không dài quá nửa phút
            warnings.append(f"Bỏ câu {name} của kịch bản: không đủ clip, mỗi quãng lời bình sau clip giữ khoảng "
                            f"{TALK_MAX:.0f} giây. Thêm clip rồi dựng lại để dùng nhiều câu hơn.")
        else:
            warnings.append(f"Câu {name} của kịch bản không còn trên bảng dựng.")


TEASER_SECONDS = 6.0
TALK_MAX = 30.0  # giây lời bình tối đa sau mỗi clip, rồi phải vào clip tiếp


def _talk_seconds(seg: dict) -> float:
    return len(str(seg.get("text") or "").split()) / WORDS_PER_SECOND + NARRATION_PAD


def _talk_limit(out: list[dict], warnings: list[str]) -> None:
    """Bảng AI vừa dựng: sau mỗi clip chỉ khoảng TALK_MAX giây lời bình rồi vào clip tiếp. Thẻ chương luôn giữ; câu
    đầu của quãng, câu mở mỗi chương và câu kết của video luôn giữ; các câu khác giữ theo thứ tự tới khi hết TALK_MAX, còn lại bỏ.
    Thiếu clip thì video ngắn lại chứ không nói dài."""
    if not any(s["kind"] == "clip" for s in out):
        return
    runs: list[tuple[str, list[dict]]] = []  # (clip ngay trước quãng, các đoạn trong quãng)
    for s in out:
        if s["kind"] == "clip":
            runs.append((s["clip"], []))
        elif runs:
            runs[-1][1].append(s)
    drop: set[int] = set()
    closing = next((id(s) if s["kind"] == "narration" else 0 for s in reversed(out) if s["kind"] != "chapter"), 0)
    for after, run in runs:
        must, opener = {id(s) for s in run if id(s) == closing}, True
        for s in run:
            if s["kind"] == "chapter":
                opener = True
            elif s["kind"] == "narration" and opener:
                must.add(id(s))
                opener = False
        spent = sum(_talk_seconds(s) for s in run if id(s) in must)
        cut = []
        for s in run:
            if s["kind"] != "narration" or id(s) in must:
                continue
            sec = _talk_seconds(s)
            if spent + sec > TALK_MAX:
                cut.append(s)
            else:
                spent += sec
        if cut:
            drop.update(id(s) for s in cut)
            secs = sum(_talk_seconds(s) for s in cut)
            warnings.append(f"Sau clip {after}: bỏ {len(cut)} đoạn lời bình (khoảng {secs:.0f} giây) để mỗi quãng "
                            f"lời bình chỉ khoảng {TALK_MAX:.0f} giây rồi vào clip tiếp.")
    out[:] = [s for s in out if id(s) not in drop]


def _hook_first(out: list[dict], warnings: list[str]) -> None:
    """Bảng AI vừa dựng phải vào clip ngay giây đầu: đưa clip `hook` lên đầu, không có thì mượn vài giây clip đầu tiên."""
    if not out or out[0]["kind"] == "clip":
        return
    clips = [s for s in out if s["kind"] == "clip"]
    if not clips:
        return
    hook = next((s for s in clips if s.get("hook")), None)
    if hook is not None:
        out.remove(hook)
        out.insert(0, hook)
        warnings.append(f"Đã đưa clip mở đầu {hook['clip']} lên đầu: video phải vào clip ngay.")
        return
    src = clips[0]
    teaser = {k: copy.deepcopy(v) for k, v in src.items() if k not in ("id", "pull_quote", "label", "props", "summary")}
    teaser.update({"id": "", "hook": True, "out": round(min(src["out"], src["in"] + TEASER_SECONDS), 2)})
    out.insert(0, teaser)
    warnings.append(f"Không có clip mở đầu: đã mở bằng {teaser['out'] - teaser['in']:.0f} giây đầu của clip "
                    f"{src['clip']}. Tìm clip mạnh hơn cho các ô mở đầu rồi dựng lại.")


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


def starts(edit: dict, voice_index: dict) -> dict[str, float]:
    """Giây bắt đầu của từng đoạn trong video, và "end" là độ dài video."""
    out, t = {}, 0.0
    for seg in edit.get("segments", []):
        out.setdefault(seg["id"], round(t, 3))
        t += segment_seconds(seg, voice_index)
    out["end"] = round(t, 3)
    return out


LEAST_CLIP = 1.5  # giây: cắt xong ngắn hơn mức này thì để nguyên


def trim_dead(v: Video, edit: dict, clips: dict) -> list[str]:
    """Cắt đầu và cuối các đoạn clip bị đen màn hình hoặc im hẳn (sửa ngay trong `edit`). Trả các câu báo."""
    by_id = {c["id"]: c for c in clips.get("clips", [])}
    segs = [s for s in edit.get("segments", []) if s["kind"] == "clip" and s["clip"] in by_id
            and (v.folder / by_id[s["clip"]]["file"]).is_file()]

    def look(s: dict) -> tuple[float, float]:
        path, muted = music.sound(v.folder, by_id[s["clip"]])
        if muted:  # cả đoạn đều im: không có đầu cuối nào để cắt
            return 0.0, 0.0
        try:
            return media.dead_ends(path, s["in"], s["out"])
        except UserError:
            return 0.0, 0.0

    with ThreadPoolExecutor(max_workers=3) as pool:
        found = list(pool.map(look, segs))
    notes = []
    for s, (head, tail) in zip(segs, found):
        a, b = s["in"] + head, s["out"] - tail
        if head + tail < 0.1 or b - a < LEAST_CLIP:
            continue
        old_out = s["out"]
        s["in"], s["out"] = round(a, 2), round(b, 2)
        pq = s.get("pull_quote")
        if pq:
            pq["start"], pq["end"] = max(pq["start"], s["in"]), min(pq["end"], s["out"])
            if pq["start"] >= pq["end"]:
                del s["pull_quote"]
        if s.get("props"):
            s["props"], _ = props.space_out(s["props"], s)
            if not s["props"]:
                del s["props"]
        if s.get("summary"):
            s["summary"] = sidenote.space_out(s["summary"], s)
        for f in edit["segments"]:
            fr = f.get("freeze") if f["kind"] == "narration" else None
            if fr and fr["clip"] == s["clip"] and s["out"] - 0.3 < fr["at"] <= old_out:
                fr["at"] = round(max(s["in"], s["out"] - 0.3), 2)
        c = by_id[s["clip"]]
        notes.append(f"Đoạn {s['id']} (clip {c['id']} {c.get('handle') or ''}".rstrip() + f"): đã tự cắt "
                     + " và ".join(x for x in (f"{head:.1f} giây đầu" if head else "", f"{tail:.1f} giây cuối" if tail else "") if x)
                     + " vì màn hình đen hoặc im hẳn.")
    return notes


def trim_board(v: Video) -> dict:
    """Nút ✂ Tự cắt chỗ đen, chỗ im: cắt rồi lưu; các bước sau cần chạy lại (giọng cũ vẫn dùng được)."""
    edit = read_edit(v)
    notes = trim_dead(v, edit, read_index(v))
    if notes:
        write_json_atomic(v.path("edit.json"), edit)
        mark_later_stale(v, "edit")
    return {"notes": notes}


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
        posted = sources.posted_on(c)
        if music.treatment(c) == "tat":
            blocks.append(f"### {c['id']} ({c['duration']:.1f} s, {c.get('handle') or 'no handle'}, NO SOUND)\n"
                          "The sound of this clip is switched off because it has copyrighted music. Use it only as a picture "
                          "under narration (broll or freeze), never as a clip segment, and never quote words from it.\n"
                          f"What happens: {c.get('summary', '')} Place: {c.get('place', '')}. Fits slot: {c.get('slot_guess') or '-'}.")
            continue
        blocks.append(f"### {c['id']} ({c['duration']:.1f} s, {c.get('handle') or 'no handle'}"
                      f"{posted.strftime(', posted %B %Y') if posted else ''}"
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


def _drop_samples(raw: dict, style: str) -> list[str]:
    """Bỏ câu AI chép nguyên từ câu mẫu (trong ngoặc kép) của sổ phong cách: đó là ví dụ, không phải chuyện có thật."""
    samples = [s for s in re.findall(r'"([^"\n]+)"', style) if len(s.split()) >= 6 and s.rstrip()[-1] in ".!?"]
    keep, cut = [], []
    for seg in raw.get("segments") or []:
        if isinstance(seg, dict) and seg.get("kind") == "narration":
            text = str(seg.get("text") or "")
            hit = [s for s in samples if s in text]
            for s in hit:
                text = " ".join(text.replace(s, " ").split())
            cut += hit
            if hit and not text:
                continue
            seg = {**seg, "text": text} if hit else seg
        keep.append(seg)
    if cut:
        raw["segments"] = keep
    return [f"Bỏ câu “{s}” vì AI chép từ câu mẫu trong sổ phong cách, không phải chuyện trong video." for s in dict.fromkeys(cut)]


def _fit_look(segments, look: str) -> None:
    """Bỏ thứ AI thêm mà kiểu dựng của video không dùng."""
    unused = ("props", "pull_quote") if looks.of(look) == looks.NOTES else ("summary",)
    for seg in segments or []:
        if isinstance(seg, dict):
            for key in unused:
                seg.pop(key, None)


NO_SUMMARY = "chưa có tóm tắt cạnh clip"


def _no_summary(v: Video, edit: dict, clips: dict) -> list[str]:
    if looks.of(v.look) != looks.NOTES:
        return []
    left = [s["id"] for s in sidenote.wanting(edit["segments"], usable_clips(clips))]
    return [f"Đoạn {', '.join(left)} {NO_SUMMARY}. Bấm 📝 AI viết tóm tắt, hoặc tự gõ ở từng đoạn."] if left else []


def write_summaries(v: Video, cfg: Config, *, log: Log, ask: AskFn | None = None) -> dict:
    """📝 AI viết tóm tắt cho các đoạn clip dọc chưa có (bảng dựng làm từ trước, hoặc vừa đổi sang kiểu Ghi chú bên).
    Lời bình, giọng và thứ tự đoạn giữ nguyên."""
    _outline, clips = _load_inputs(v)
    edit = read_edit(v)
    by_id = usable_clips(clips)
    todo = [s for s in edit["segments"] if s.get("kind") == "clip" and not s.get("summary") and s["out"] - s["in"] >= 2.0
            and (c := by_id.get(s["clip"])) and c["height"] > c["width"] and music.treatment(c) != "tat"]
    blocks = []
    for s in todo:
        words = [w for w in read_words(v, s["clip"]) if s["in"] - 0.05 <= w.s < s["out"]]
        if words:
            c = by_id[s["clip"]]
            blocks.append(f"### {s['id']} ({s['out'] - s['in']:.0f} s{', hook' if s.get('hook') else ''})\n"
                          f"What happens: {c.get('summary', '')}\n{transcript_text(words, limit=4000)}")
    if blocks:
        log(f"AI đang viết tóm tắt cho {len(blocks)} đoạn clip…")
        system, task = prompts.load("summary")
        raw = ask_step(cfg, "edit", log=log, ask=ask, prompt=prompts.fill(task, topic=v.topic, segments="\n\n".join(blocks)),
                       system=system, schema=SUMMARY_SCHEMA)
        got = {str(i.get("id")): i.get("points") for i in raw.get("items") or [] if isinstance(i, dict)}
        notes: list[str] = []
        for s in todo:
            points = sidenote.clean(got.get(s["id"]), s, by_id[s["clip"]], s["id"], notes)
            if points:
                s["summary"] = points
        notes += sidenote.settle(v, todo, strict=True)
    else:
        notes = []
    old = [w for w in edit.get("warnings") or [] if NO_SUMMARY not in w]
    edit["warnings"] = list(dict.fromkeys(old + notes + _no_summary(v, edit, clips)))
    write_json_atomic(v.path("edit.json"), edit)
    if blocks:
        mark_later_stale(v, "voice")  # giọng không đổi, chỉ CapCut cần xuất lại
    return edit


def run_edit(v: Video, cfg: Config, *, log: Log, ask: AskFn | None = None, stop=None, http=None) -> dict:
    set_step(v, "edit", "dang-chay")
    outline, clips = _load_inputs(v)
    ok = usable_clips(clips)
    if not ok:
        raise UserError("Chưa có clip nào dùng được. Làm bước Nhận clip trước.")
    material, warnings = _material_warnings(ok, v.channel.target_minutes)
    target = "–".join(str(x) for x in v.channel.target_minutes)
    script, locked = _own(v)
    values = dict(today=date.today().isoformat(), topic=v.topic, notes=v.notes.strip() or "(none)", angle=outline.get("angle", ""), target=target, material=f"{material:.1f}",
                  chapters=_chapters_text(outline), facts=_facts_text(outline), clips=_clips_text(v, ok), **looks.prompt_values(v.look))
    if script is not None:
        system, task = prompts.load("edit-own")
        prompt = prompts.fill(task, script="\n".join(f"L{i}: {line}" for i, line in enumerate(script, 1)), **values)
    else:
        system, task = prompts.load("edit")
        prompt = prompts.fill(task, thesis=" ".join(outline.get("thesis", [])), **values)
    log(f"AI đang viết bảng dựng từ {len(ok)} clip ({material:.1f} phút)…")
    raw = ask_step(cfg, "edit", log=log, ask=ask, prompt=prompt, system=prompts.fill(system, style=v.channel.ai_style()),
                   schema=EDIT_SCHEMA, local_schema={"type": "object", "required": ["segments"], "properties": {
                       "segments": {"type": "array", "items": _local_segment(ok, outline, own_script=script is not None)}}})
    if script is None:
        warnings += _drop_samples(raw, v.channel.ai_style())
    _fit_look(raw.get("segments"), v.look)
    edit, problems = validate(raw, clips, outline, renumber=True, script=script, locked=locked)
    if not any(s["kind"] == "clip" for s in edit["segments"]):
        raise AiError("AI viết bảng dựng mà không ghép clip nào, nên DClip không dùng bảng này. Bấm chạy lại bước Bảng dựng; "
                      "vẫn vậy thì chọn mô hình lớn hơn hoặc bộ máy AI khác ở trang Cài đặt.")
    log("Dò chỗ đen màn hình, chỗ im ở đầu và cuối từng clip…")
    edit["warnings"] = warnings + problems + trim_dead(v, edit, clips) + props.settle(v, edit["segments"], strict=True)
    edit["warnings"] += sidenote.settle(v, edit["segments"], strict=True) + _no_summary(v, edit, clips)
    if any(s.get("props") for s in edit["segments"]):
        log("Tìm ảnh thật cho hình minh hoạ…")
        edit["warnings"] += photos.fill(v, cfg, edit["segments"], http=http)
    write_json_atomic(v.path("edit.json"), edit)
    if v.auto:
        edit = review_board(v, cfg, log=log, ask=ask)
    s = stats(edit, clips, {}, outline)
    log(f"Bảng dựng: {s['segments']} đoạn, khoảng {s['total_s'] / 60:.1f} phút, clip {s['clip_share']:.0%}.")
    for w in edit["warnings"]:
        log(f"Cảnh báo: {w}")
    if stops_after(v, "edit"):
        set_step(v, "edit", "cho-ban", why="Duyệt bảng dựng rồi bấm Duyệt & chạy tiếp.")
    else:
        set_step(v, "edit", "xong")
    return edit


def read_edit(v: Video) -> dict:
    edit = read_json(v.path("edit.json"))
    if edit is None:
        raise UserError("Chưa có bảng dựng. Chạy bước Bảng dựng trước.")
    return edit


def _own(v: Video) -> tuple[list[str] | None, bool]:
    """Các câu kịch bản của chủ kênh (nếu có) và chữ lời bình có bị khoá không (giọng là của chủ kênh)."""
    from dclip import own

    text = own.read_script(v)
    return (own.script_lines(text) if text else None), bool(text) and own.has_own_voice(v)


def save_edit(v: Video, edit: dict) -> dict:
    """Lưu bảng dựng chủ kênh sửa tay: kiểm trước, bước sau đã xong thành cần chạy lại."""
    outline, clips = _load_inputs(v)
    script, locked = _own(v)
    fixed, warnings = validate(edit, clips, outline, script=script, locked=locked, fill_gaps=False)
    fixed["warnings"] = (warnings + props.settle(v, fixed["segments"], strict=False)
                         + sidenote.settle(v, fixed["segments"], strict=False) + _no_summary(v, fixed, clips))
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
    script, locked = _own(v)
    old = edit["segments"][idx]
    if locked and old.get("kind") == "narration":
        note = (note.strip() + " " if note.strip() else "") + (
            "The narration text is the owner's recorded voice: keep `text` exactly, change only the visual.")
    system, task = prompts.load("rewrite")
    compact = "\n".join(json.dumps(s, ensure_ascii=False) for s in edit["segments"])
    prompt = prompts.fill(task, topic=v.topic, facts=_facts_text(outline), clips=_clips_text(v, ok),
                          segments=compact, segment=json.dumps(edit["segments"][idx], ensure_ascii=False),
                          note=note.strip() or "(no note — just make it better)", **looks.prompt_values(v.look))
    log(f"AI viết lại đoạn {segment_id}…")
    raw = ask_step(cfg, "rewrite", log=log, ask=ask, prompt=prompt, system=prompts.fill(system, style=v.channel.ai_style()),
                   schema=REWRITE_SCHEMA, local_schema={"type": "object", "required": ["segment"],
                                                        "properties": {"segment": _local_segment(ok, outline)}})
    new = dict(raw.get("segment") or {})
    new["id"] = segment_id
    if script is not None and old.get("lines") and new.get("kind") == "narration":
        if locked:
            new["text"] = " ".join(script[old["lines"]["from"] - 1:old["lines"]["to"]])
    _fit_look([new], v.look)
    one, problems = validate({"segments": [new]}, clips, outline)
    if not one["segments"]:
        raise UserError("AI viết lại đoạn này không dùng được: " + "; ".join(problems))
    problems += props.settle(v, one["segments"], strict=True) + photos.fill(v, cfg, one["segments"])
    problems += sidenote.settle(v, one["segments"], strict=True)
    if script is not None and old.get("lines") and one["segments"][0].get("kind") == "narration":
        one["segments"][0]["lines"] = dict(old["lines"])
    edit["segments"][idx] = one["segments"][0]
    edit["warnings"] = [w for w in edit.get("warnings", []) if segment_id not in w] + problems
    write_json_atomic(v.path("edit.json"), edit)
    mark_later_stale(v, "edit")
    return edit


def review_board(v: Video, cfg: Config, *, log: Log, ask: AskFn | None = None) -> dict:
    """AI soát lời bình của bảng dựng theo sổ phong cách và sửa đoạn chưa ổn. Kịch bản của chủ kênh thì chỉ gợi ý."""
    outline, clips = _load_inputs(v)
    edit = read_edit(v)
    before = list(edit.get("warnings") or [])
    script, _locked = _own(v)
    ok = usable_clips(clips)
    system, task = prompts.load("review")
    compact = "\n".join(json.dumps(s, ensure_ascii=False) for s in edit["segments"])
    prompt = prompts.fill(task, topic=v.topic, angle=outline.get("angle", ""), facts=_facts_text(outline),
                          clips=_clips_text(v, ok), segments=compact)
    log("AI đang soát lại lời bình…")
    raw = ask_step(cfg, "review", log=log, ask=ask, prompt=prompt, system=prompts.fill(system, style=v.channel.ai_style()),
                   schema=REVIEW_SCHEMA)
    by_id = {s["id"]: s for s in edit["segments"] if s.get("kind") == "narration"}
    review, notes = [], []
    for ch in raw.get("changes") or []:
        seg = by_id.get(str(ch.get("id") or ""))
        text, reason = str(ch.get("text") or "").strip(), str(ch.get("reason") or "").strip()
        if seg is None or not text or text == seg.get("text"):
            continue
        if script is not None:
            notes.append(f"Gợi ý soát kịch bản, đoạn {seg['id']}: {reason}")
            continue
        review.append({"id": seg["id"], "reason": reason, "before": seg.get("text", "")})
        seg["text"] = text
        log(f"Soát: sửa đoạn {seg['id']}: {reason}")
    if review:
        edit, problems = validate(edit, clips, outline, script=script, locked=_locked, fill_gaps=False)
        notes += problems
    ids = {s.get("id") for s in edit["segments"]}
    earlier = [r for r in edit.get("review") or [] if r.get("id") in ids and r["id"] not in {x["id"] for x in review}]
    edit["review"] = earlier + review
    edit["warnings"] = list(dict.fromkeys(before + notes))
    write_json_atomic(v.path("edit.json"), edit)
    if not review and not notes:
        log("Soát: lời bình ổn, không sửa gì.")
    return edit
