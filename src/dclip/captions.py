"""Cụm phụ đề từ mốc chữ Whisper: bỏ tiếng đệm, sửa chữ nghe nhầm, chia cụm ngắn."""

from __future__ import annotations

import re
from dataclasses import dataclass

from dclip.whisper import Word

FILLERS = {"um", "uh", "uhm", "umm", "erm", "er", "ah", "hmm", "mm", "mhm"}
MAX_WORDS = 7
MAX_SECONDS = 2.5
GAP = 0.6


@dataclass
class Cue:
    start: float
    end: float
    text: str


def join_words(words: list[str]) -> str:
    """Ghép chữ Whisper thành câu: "non" + "-renewal" → "non-renewal", "don" + "'t" → "don't"."""
    out = ""
    for w in words:
        w = str(w).strip()
        if not w:
            continue
        glue = not out or out.endswith("-") or w.startswith(("-", "'", "’")) or w[0] in ",.!?;:%"
        out += w if glue else f" {w}"
    return out


def sentence_lines(cues: list[Cue]) -> list[tuple[float, str]]:
    """Gộp cụm phụ đề thành trọn câu cho thẻ chữ động: (giây bắt đầu, câu). Câu không ngắt giữa chừng."""
    out: list[tuple[float, str]] = []
    start, parts = 0.0, []
    for c in cues:
        if not parts:
            start = c.start
        parts.append(c.text)
        if c.text.rstrip().endswith((".", "?", "!", '."', '?"', '!"')):
            out.append((start, join_words(parts)))
            parts = []
    if parts:
        out.append((start, join_words(parts)))
    return out


def _bare(word: str) -> str:
    return re.sub(r"[^\w']", "", word.lower())


def _apply_fixes(text: str, fixes: list[dict]) -> str:
    for f in fixes or []:
        src, dst = str(f.get("from") or "").strip(), str(f.get("to") or "")
        if src:
            text = re.sub(rf"(?<!\w){re.escape(src)}(?!\w)", dst, text, flags=re.I)
    return text


def _group(words: list[Word], offset: float, limit: float | None) -> list[Cue]:
    cues: list[Cue] = []
    cur: list[Word] = []

    def flush() -> None:
        if cur:
            start = max(0.0, cur[0].s - offset)
            end = cur[-1].e - offset
            if limit is not None:
                end = min(end, limit)
            cues.append(Cue(round(start, 3), round(max(end, start + 0.1), 3), join_words([w.w for w in cur])))
            cur.clear()

    for w in words:
        if cur and (len(cur) >= MAX_WORDS or w.e - cur[0].s > MAX_SECONDS or w.s - cur[-1].e > GAP):
            flush()
        cur.append(w)
        if w.w.endswith((".", "?", "!")):
            flush()
    flush()
    return cues


def clip_cues(words: list[Word], t_in: float, t_out: float, fixes: list[dict]) -> list[Cue]:
    """Phụ đề của đoạn clip [t_in, t_out], giờ tính từ đầu đoạn."""
    inside = [w for w in words if w.s >= t_in - 0.05 and w.e <= t_out + 0.05 and _bare(w.w) not in FILLERS]
    cues = _group(inside, t_in, t_out - t_in)
    for c in cues:
        c.text = _apply_fixes(c.text, fixes)
    return [c for c in cues if c.text.strip()]


def text_cues(words: list[Word]) -> list[Cue]:
    """Phụ đề lời bình (mốc chữ của file giọng), giờ giữ nguyên."""
    return _group([w for w in words if _bare(w.w) not in FILLERS], 0.0, None)
