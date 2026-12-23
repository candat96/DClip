"""Kịch bản và giọng của chủ kênh: lưu, nối, chép lời, khớp với kịch bản, cắt theo từng đoạn lời bình.

Kịch bản là bản đúng. Lời chép chỉ dùng để lấy mốc thời gian cho từng câu và để biết giọng có khớp kịch bản không.
"""

from __future__ import annotations

import re
import shutil
from collections.abc import Callable
from difflib import SequenceMatcher
from pathlib import Path

from dclip.config import Config
from dclip.errors import UserError, VoiceError
from dclip.media import run_tool
from dclip.store import read_json, sha1_file, sha1_text, write_json_atomic, write_text_atomic
from dclip.videos import Video
from dclip.voice import UPLOAD_TYPES, audio_duration
from dclip.whisper import Word

SCRIPT_FILE = "script.txt"
OWN_DIR = "voice/goc"
JOINED = "ca-bai.mp3"
MIN_MATCH = 0.5  # dưới mức này coi như giọng không phải của kịch bản
LEAD_IN = 0.08  # cắt giọng lùi trước chữ đầu
TAIL = 0.15  # và để thêm sau chữ cuối
Transcribe = Callable[[Path, Config], list[Word]]
_SENTENCE_END = re.compile(r"(?<=[.!?…])[\"”’)\]]*\s+")
_TOKEN = re.compile(r"[^0-9a-z]+")
# Không phải lời đọc: khối [ON SCREEN: …] đứng riêng (có thể nhiều dòng), tiêu đề #, dòng kẻ, trích dẫn >,
# dòng "**Title:** …", dòng có link nguồn. Ngoặc vuông nằm giữa câu là lời thật nên giữ.
_NOT_SPOKEN = re.compile(r"^[ \t]*(?:\[[^\[\]]*\]|#{1,6}[ \t][^\n]*|([-*_])\1{2,}|>[^\n]*"
                         r"|(?:[-*][ \t]+)?\*\*[^*\n]+:\*\*[^\n]*|[^\n]*https?://[^\n]*)[ \t]*$", re.M)


# ---------- kịch bản ----------


def read_script(v: Video) -> str | None:
    path = v.path(SCRIPT_FILE)
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8").strip()
    return text or None


def save_script(v: Video, text: str) -> None:
    text = str(text or "").strip()
    path = v.path(SCRIPT_FILE)
    if not text:
        path.unlink(missing_ok=True)
        return
    write_text_atomic(path, text + "\n")


def spoken(text: str) -> str:
    """Chỉ phần để đọc thành tiếng: bỏ chỉ dẫn hình, tiêu đề, nguồn và dấu ** của kịch bản."""
    return _NOT_SPOKEN.sub("", str(text or "")).replace("**", "")


def script_lines(text: str) -> list[str]:
    """Lời đọc của kịch bản thành từng câu (theo dòng rồi theo dấu chấm câu), giữ nguyên chữ."""
    out: list[str] = []
    for row in spoken(text).splitlines():
        for part in _SENTENCE_END.split(row.strip()):
            if part.strip():
                out.append(part.strip())
    return out


# ---------- giọng ----------


def _own_dir(v: Video) -> Path:
    return v.folder / OWN_DIR


def _natural(name: str) -> list:
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", name)]


def voice_parts(v: Video) -> list[Path]:
    d = _own_dir(v)
    if not d.is_dir():
        return []
    return sorted((p for p in d.iterdir() if p.suffix.lower() in UPLOAD_TYPES and p.stem.isdigit()), key=lambda p: p.name)


def has_own_voice(v: Video) -> bool:
    return bool(voice_parts(v))


def save_voice_parts(v: Video, parts: list[tuple[str, bytes]]) -> list[Path]:
    """Lưu giọng của chủ kênh (một file cả bài hoặc nhiều phần, xếp theo tên), thay bộ cũ."""
    if not parts:
        raise UserError("Chọn ít nhất một file giọng.")
    for name, _ in parts:
        if Path(name).suffix.lower() not in UPLOAD_TYPES:
            raise UserError(f"File giọng “{Path(name).name}” phải là một trong: {', '.join(UPLOAD_TYPES)}.")
    d = _own_dir(v)
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    out = []
    for n, (name, data) in enumerate(sorted(parts, key=lambda p: _natural(Path(p[0]).name)), start=1):
        path = d / f"{n:02d}{Path(name).suffix.lower()}"
        path.write_bytes(data)
        out.append(path)
    return out


def parts_hash(v: Video) -> str:
    return sha1_text("|".join(sha1_file(p) for p in voice_parts(v)))


def joined_voice(v: Video) -> Path:
    """Các phần giọng nối thành một file mp3 (làm lại khi các phần đổi)."""
    parts = voice_parts(v)
    if not parts:
        raise UserError("Video này chưa có file giọng của bạn.")
    out = _own_dir(v) / JOINED
    meta = _own_dir(v) / "ca-bai.json"
    h = parts_hash(v)
    if out.is_file() and (read_json(meta) or {}).get("hash") == h:
        return out
    args = ["ffmpeg", "-y", "-v", "error"]
    for p in parts:
        args += ["-i", str(p)]
    inputs = "".join(f"[{i}:a]" for i in range(len(parts)))
    args += ["-filter_complex", f"{inputs}concat=n={len(parts)}:v=0:a=1[a]", "-map", "[a]", "-ar", "44100",
             "-c:a", "libmp3lame", "-q:a", "2", str(out)]
    p = run_tool(args, timeout=900)
    if p.returncode != 0 or not out.is_file():
        raise VoiceError(f"Không nối được các file giọng: {(p.stderr or '').strip()[-300:]}")
    write_json_atomic(meta, {"hash": h})
    return out


def voice_words(v: Video, cfg: Config, transcribe: Transcribe) -> list[Word]:
    """Lời chép (có mốc từng chữ) của cả bài giọng; chỉ chép lại khi file giọng đổi."""
    joined = joined_voice(v)
    cache = _own_dir(v) / "words.json"
    h = parts_hash(v)
    data = read_json(cache) or {}
    if data.get("hash") == h:
        return [Word.from_dict(w) for w in data.get("words", [])]
    words = list(transcribe(joined, cfg))
    write_json_atomic(cache, {"hash": h, "words": [w.to_dict() for w in words]})
    return words


def ensure_script(v: Video, cfg: Config, transcribe: Transcribe, *, log: Callable[[str], None]) -> None:
    """Có giọng của bạn mà chưa có kịch bản: lấy lời chép làm kịch bản."""
    if read_script(v) is not None or not has_own_voice(v):
        return
    log("Chép lời giọng của bạn để làm kịch bản…")
    words = voice_words(v, cfg, transcribe)
    text = " ".join(w.w.strip() for w in words if w.w.strip())
    if not text:
        raise UserError("Không chép được lời nào từ file giọng. Kiểm tra file giọng, hoặc dán kịch bản.")
    save_script(v, text)


# ---------- khớp kịch bản với lời chép ----------


def _norm(token: str) -> str:
    return _TOKEN.sub("", token.lower())


def align(lines: list[str], words: list[Word]) -> tuple[list[tuple[float, float]], float]:
    """Mốc (đầu, cuối) của từng câu kịch bản theo lời chép, và tỉ lệ chữ kịch bản tìm thấy trong lời chép."""
    toks: list[tuple[int, str]] = [(i, t) for i, line in enumerate(lines) for t in map(_norm, line.split()) if t]
    if not toks:
        return [(0.0, 0.0) for _ in lines], 0.0
    spoken = [_norm(w.w) for w in words]
    hit: dict[int, int] = {}
    for block in SequenceMatcher(None, [t for _, t in toks], spoken, autojunk=False).get_matching_blocks():
        for k in range(block.size):
            hit[block.a + k] = block.b + k
    matched = len(hit) / len(toks)
    times: list[tuple[float, float]] = [(0.0, 0.0)] * len(toks)
    known = sorted(hit)
    for a, b in hit.items():
        times[a] = (words[b].s, words[b].e)
    first = words[0].s if words else 0.0
    last = words[-1].e if words else 0.0
    for a in range(len(toks)):  # chữ không nghe thấy: chia đều giữa hai chữ nghe thấy hai bên
        if a in hit:
            continue
        before = max((k for k in known if k < a), default=None)
        after = min((k for k in known if k > a), default=None)
        t0 = times[before][1] if before is not None else first
        t1 = times[after][0] if after is not None else last
        lo = before if before is not None else -1
        hi = after if after is not None else len(toks)
        frac = (a - lo) / (hi - lo)
        t = t0 + (t1 - t0) * frac
        times[a] = (t, t)
    spans: list[tuple[float, float]] = []
    for i in range(len(lines)):
        mine = [times[k] for k, (li, _) in enumerate(toks) if li == i]
        spans.append((mine[0][0], mine[-1][1]) if mine else (spans[-1][1] if spans else first,) * 2)
    for i in range(len(spans) - 1):  # câu sau không bắt đầu trước khi câu trước hết
        if spans[i][1] > spans[i + 1][0]:
            spans[i] = (spans[i][0], max(spans[i][0], spans[i + 1][0]))
    return spans, matched


# ---------- cắt giọng theo đoạn lời bình ----------


def cut_segments(v: Video, cfg: Config, narr: list[dict], items: dict, *, transcribe: Transcribe,
                 log: Callable[[str], None], stop=None) -> int:
    """Mỗi đoạn lời bình (có `lines`) một file giọng cắt từ giọng của bạn. Trả số đoạn cắt mới."""
    script = read_script(v)
    if script is None:
        raise UserError("Có giọng của bạn nhưng chưa có kịch bản. Chạy lại từ bước Dàn ý.")
    lines = script_lines(script)
    words = voice_words(v, cfg, transcribe)
    spans, matched = align(lines, words)
    if matched < MIN_MATCH:
        raise VoiceError(f"Giọng không khớp kịch bản: chỉ {matched:.0%} chữ của kịch bản nghe thấy trong file giọng. "
                         "Kiểm tra file giọng có đúng của kịch bản này không.")
    log(f"Giọng của bạn khớp {matched:.0%} chữ kịch bản.")
    joined = joined_voice(v)
    total = audio_duration(joined)
    h = parts_hash(v)
    done = 0
    for s in narr:
        rng = s.get("lines") or {}
        a, b = int(rng.get("from") or 0), int(rng.get("to") or 0)
        if not (1 <= a <= b <= len(lines)):
            raise UserError(f"Đoạn {s['id']} không gắn với câu nào của kịch bản. Chạy lại bước Bảng dựng.")
        key = f"goc|{h}|{a}|{b}"
        item = items.get(s["id"])
        if item and item.get("hash") == key and (v.folder / item["file"]).is_file():
            continue
        if stop is not None:
            stop.raise_if_set()
        start = max(0.0, spans[a - 1][0] - LEAD_IN)
        end = spans[b - 1][1] + TAIL
        if b < len(lines):
            end = min(end, max(spans[b][0], spans[b - 1][1]))
        end = min(max(end, start + 0.2), total)
        out = v.folder / "voice" / f"{s['id']}.mp3"
        p = run_tool(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(joined),
                      "-c:a", "libmp3lame", "-q:a", "2", str(out)], timeout=300)
        if p.returncode != 0 or not out.is_file():
            raise VoiceError(f"Không cắt được giọng cho đoạn {s['id']}: {(p.stderr or '').strip()[-200:]}")
        mine = [Word(w.w, round(max(0.0, w.s - start), 3), round(max(0.0, w.e - start), 3))
                for w in words if w.s >= start - 0.01 and w.e <= end + 0.01]
        items[s["id"]] = {"hash": key, "file": f"voice/{out.name}", "duration": audio_duration(out),
                          "words": [w.to_dict() for w in mine]}
        done += 1
    return done
