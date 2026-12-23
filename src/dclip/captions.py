"""Cụm phụ đề từ mốc chữ Whisper: bỏ tiếng đệm, sửa chữ nghe nhầm, chia cụm ngắn."""

from __future__ import annotations

import re
from dataclasses import dataclass

from dclip.whisper import Word

FILLERS = {"um", "uh", "uhm", "umm", "erm", "er", "ah", "hmm", "mm", "mhm"}
MAX_WORDS = 7
MAX_SECONDS = 2.5
GAP = 0.6
SENTENCE_END = (".", "?", "!", '."', '?"', '!"', ".”", "?”", "!”")
SCRIPT_MATCH = 0.6  # giọng khớp kịch bản từ mức này thì chữ trên màn hình lấy theo kịch bản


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
        if c.text.rstrip().endswith(SENTENCE_END):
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
        tail = w.w.strip()[:1] in tuple(",.%-'’")  # đuôi của chữ trước ("$365" + ",000"): không sang cụm mới
        if cur and not tail and (len(cur) >= MAX_WORDS or w.e - cur[0].s > MAX_SECONDS or w.s - cur[-1].e > GAP):
            flush()
        cur.append(w)
        if w.w.endswith(SENTENCE_END):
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


def script_words(text: str, heard: list[Word]) -> list[Word]:
    """Chữ của kịch bản đặt vào mốc giờ máy nghe được: tên riêng, dấu ngoặc đúng như kịch bản ("Charron", không phải
    "Sharon"). Con số giữ kiểu chữ số máy chép ("750"). Giọng đọc khác hẳn kịch bản thì dùng nguyên chữ nghe được."""
    from difflib import SequenceMatcher

    from dclip.voice import _comparable

    want: list[str] = []
    for tok in text.split():
        if _bare(tok) or not want:
            want.append(tok)
        else:  # gạch ngang, dấu đứng riêng: dính vào chữ trước
            want[-1] += f" {tok}"
    if not want or not heard:
        return heard
    match = SequenceMatcher(None, [_bare(w) for w in want], [_bare(w.w) for w in heard], autojunk=False)
    if match.ratio() < SCRIPT_MATCH:
        return heard
    out: list[Word] = []
    for op, a0, a1, b0, b1 in match.get_opcodes():
        mine, theirs = want[a0:a1], heard[b0:b1]
        if op == "delete" or not mine:  # chữ kịch bản không nghe thấy: nằm sát chữ trước
            t = out[-1].e if out else heard[0].s
            out += [Word(w, t, t) for w in mine]
        elif op == "insert":
            continue
        elif len(mine) == len(theirs) and op == "equal":
            out += [Word(w, h.s, h.e) for w, h in zip(mine, theirs)]
        elif any(ch.isdigit() or ch == "%" for h in theirs for ch in h.w) and _comparable(" ".join(mine)) == _comparable(
                " ".join(h.w for h in theirs)):
            tail = re.search(r"[.,!?;:\"”’)]*$", mine[-1]).group()  # giữ dấu câu, dấu ngoặc của kịch bản
            last = theirs[-1]
            out += [*theirs[:-1], Word(re.sub(r"[.,!?;:]+$", "", last.w) + tail, last.s, last.e)]
        elif len(mine) == len(theirs):
            out += [Word(w, h.s, h.e) for w, h in zip(mine, theirs)]
        else:
            t0, t1 = theirs[0].s, theirs[-1].e
            step = (t1 - t0) / len(mine)
            out += [Word(w, round(t0 + i * step, 3), round(t0 + (i + 1) * step, 3)) for i, w in enumerate(mine)]
    return out
