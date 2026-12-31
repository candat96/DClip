"""Tóm tắt cạnh clip: 1–3 ý ngắn đứng bên cạnh clip dọc, mỗi ý hiện khi người trong clip nói tới.

Mỗi ý trong `summary` của đoạn clip: `text` (vài từ tiếng Anh, từ khoá đặt giữa hai dấu * được gạch chân), `at` (giây trong
clip). Bảng dựng chưa có `summary` mà có thẻ trích lời (`pull_quote`) thì câu trích đó hiện thay, có dấu ngoặc kép.
"""

from __future__ import annotations

from dclip.props import _digit_values, _num, number_time
from dclip.videos import Video
from dclip.whisper import Word

MOST = 3  # ý mỗi đoạn clip
TEXT_MOST = 90  # ký tự mỗi ý
GAP = 1.2  # giây tối thiểu giữa hai ý
FIRST_BY = 1.5  # ý đầu hiện chậm nhất ngần này giây sau khi vào clip, để khung chữ không trống
FIRST_NUMBER_BY = 3.0  # ý đầu có con số thì chờ lời nói tới, nhưng không quá ngần này
WORTH = 4.0  # clip dọc dài từ mức này nên có tóm tắt


def plain(text: str) -> str:
    """Chữ không còn dấu * đánh dấu từ khoá."""
    return str(text).replace("*", "")


def _tidy(text) -> str:
    out = " ".join(str(text or "").split())
    if len(plain(out)) > TEXT_MOST:
        out = plain(out)[:TEXT_MOST].rsplit(" ", 1)[0].rstrip(",;:")
    if out.count("*") % 2:
        out = plain(out)
    return out if plain(out).strip() else ""


def points(seg: dict) -> list[dict]:
    """Các ý của một đoạn clip; bảng dựng cũ chỉ có thẻ trích lời thì trích lời đó là một ý."""
    if seg.get("summary"):
        return seg["summary"]
    pq = seg.get("pull_quote")
    if isinstance(pq, dict) and str(pq.get("text") or "").strip():
        return [{"text": _tidy(pq["text"]), "at": _num(pq.get("start"), seg["in"]), "quote": True}]
    return []


def space_out(items: list[dict], seg: dict) -> list[dict]:
    """Xếp theo giờ, trong đoạn, cách nhau ít nhất GAP giây; ý đầu hiện sớm. Quá MOST ý thì bỏ bớt."""
    start, end = float(seg["in"]), float(seg["out"])
    kept: list[dict] = []
    for p in sorted(items, key=lambda x: x["at"]):
        at = max(start, p["at"])
        if not kept:
            at = min(at, start + (FIRST_NUMBER_BY if _digit_values(p["text"]) else FIRST_BY))
        if kept:
            at = max(at, kept[-1]["at"] + GAP)
        if len(kept) == MOST or (kept and at > end - GAP) or at >= end:
            break
        kept.append({**p, "at": round(at, 2)})
    return kept


def clean(raw, seg: dict, clip: dict, sid: str, warnings: list[str]) -> list[dict]:
    """Các ý dùng được của một đoạn clip; cái nào bỏ thì ghi vào `warnings`."""
    good = []
    for p in raw if isinstance(raw, list) else []:
        text = _tidy(p.get("text")) if isinstance(p, dict) else ""
        if text:
            good.append({"text": text, "at": round(_num(p.get("at"), seg["in"]), 2)})
    if not good:
        return []
    if clip["height"] <= clip["width"]:
        warnings.append(f"Đoạn {sid}: tóm tắt cạnh clip chỉ dùng cho clip dọc, đã bỏ.")
        return []
    kept = space_out(good, seg)
    if len(kept) < len(good):
        warnings.append(f"Đoạn {sid}: đã bỏ {len(good) - len(kept)} ý tóm tắt (nằm ngoài đoạn, hoặc quá {MOST} ý).")
    return kept


def settle(v: Video, segments: list[dict], *, strict: bool) -> list[str]:
    """Đối chiếu con số trong tóm tắt với lời nói thật của đoạn clip.

    `strict` (AI viết): con số không ai nói thì bỏ ý đó, có nói thì ý hiện đúng lúc nói.
    Không `strict` (chủ kênh sửa tay): giữ nguyên, chỉ báo.
    """
    from dclip.captions import _apply_fixes
    from dclip.clips import read_words

    notes: list[str] = []
    for seg in segments:
        if seg.get("kind") != "clip" or not seg.get("summary"):
            continue
        words = [w for w in read_words(v, seg["clip"]) if seg["in"] - 0.05 <= w.s < seg["out"]]
        fixed = _apply_fixes(words, seg.get("fixes") or [])
        kept = []
        for p in seg["summary"]:
            text = plain(p["text"])
            at = number_time(text, fixed, near=p["at"])
            if at is None:
                at = number_time(text, words, near=p["at"])
            if at is None:
                notes.append(f"Đoạn {seg['id']}: " + (f"bỏ ý tóm tắt “{text}” vì không ai nói con số đó trong đoạn clip này." if strict
                             else f"tóm tắt ghi “{text}” nhưng không nghe con số đó trong đoạn clip này. Nghe lại clip rồi sửa."))
                if strict:
                    continue
            kept.append({**p, "at": round(at, 2)} if strict and at is not None else p)
        kept = space_out(kept, seg) if strict else kept
        if kept:
            seg["summary"] = kept
        else:
            del seg["summary"]
    return notes


def wanting(segments: list[dict], by_id: dict[str, dict]) -> list[dict]:
    """Các đoạn clip dọc đủ dài mà chưa có tóm tắt."""
    return [s for s in segments if s.get("kind") == "clip" and not s.get("summary") and s["out"] - s["in"] >= WORTH
            and (c := by_id.get(s["clip"])) and c["height"] > c["width"]]
