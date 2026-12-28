"""Bước Giọng: mỗi đoạn lời bình một file giọng (ai33 / MiniMax / chủ kênh tự tải lên), kèm mốc từng chữ.

Đọc lại chỉ khi chữ, giọng hay tốc độ đổi; đoạn đổi chỗ (đổi id) mà chữ giữ nguyên thì dùng lại file cũ.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from dclip import whisper
from dclip.config import Config
from dclip.errors import UserError, VoiceError, scrub
from dclip.store import read_json, set_aside, sha1_text, write_bytes_atomic, write_json_atomic
from dclip.videos import Video, list_videos, mark_later_stale, read_state, set_step

Log = Callable[[str], None]
PROVIDERS = ("ai33", "minimax", "upload")
UPLOAD_TYPES = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BUSY_WAITS = (60, 120, 240)  # dịch vụ giọng báo bận hay rớt mạng: chờ chừng này giây rồi tự thử lại
RETAKES = 2  # giọng AI đọc lỗi: đọc lại tối đa chừng này lần (mỗi lần tính tiền)
MIN_MATCH = 0.85  # tỉ lệ chữ của lời bình nghe thấy trong lời chép
ALIKE = 0.6  # cụm chữ chép khác đi nhưng giống từ mức này trở lên thì tính một phần
SLOW, FAST = 0.75, 0.2  # giây mỗi chữ: chậm hơn hay nhanh hơn mức này là bất thường
LONG_SILENCE = 1.5  # giây im lặng giữa đoạn


def _kept_file(v: Video) -> Path:
    return v.folder / "voice" / "giong.json"


def voice_of(v: Video) -> dict:
    """Giọng của video: video đã đọc bằng giọng cũ của kênh thì giữ giọng đó, còn lại theo kênh."""
    return read_json(_kept_file(v)) or v.channel.voice


def keep_old_voice(ch, old: dict) -> list[str]:
    """Kênh vừa đổi giọng: ghi giọng `old` vào các video đã đọc giọng AI, để giọng mới chỉ dùng cho video sau.
    Trả mã các video giữ giọng cũ."""
    if old.get("provider") not in ("ai33", "minimax"):
        return []
    kept = []
    for v in list_videos(ch):
        items = read_voice_index(v)["items"].values()
        if _kept_file(v).is_file() or not any(len(str(it.get("hash") or "")) == 40 for it in items):
            continue
        write_json_atomic(_kept_file(v), {k: old.get(k) for k in ("provider", "voice_id", "speed")})
        kept.append(v.id)
    return kept


def use_channel_voice(v: Video) -> None:
    """Chủ kênh muốn video cũ đọc lại bằng giọng hiện tại của kênh."""
    if not _kept_file(v).is_file():
        return
    _kept_file(v).unlink()
    if read_state(v)["steps"]["voice"]["status"] == "xong":
        set_step(v, "voice", "can-chay-lai", why="Bạn đổi video này sang giọng mới của kênh.")
    mark_later_stale(v, "voice")


def provider_for(v: Video) -> str:
    """Cách có giọng của video: own (file cả bài), upload (tải từng đoạn), ai33 / minimax (giọng AI)."""
    from dclip import own

    if own.has_own_voice(v):
        return "own"
    channel = str(voice_of(v).get("provider") or "ai33")
    if v.voice_mode == "segments":
        return "upload"
    if v.voice_mode == "tts" and channel == "upload":
        raise VoiceError("Video này đọc bằng giọng AI nhưng kênh chưa chọn giọng AI. "
                         "Chọn ai33 hoặc MiniMax và mã giọng ở trang Kênh.")
    return channel


_SMALL = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                       "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2)}
_SCALE = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9}


def _comparable(text: str) -> list[str]:
    """Chữ để so lời bình với lời chép: số viết bằng chữ hay bằng con số ("Two thousand", "2,000", "2 ,000") đều
    thành "2000"."""
    import re

    from dclip.own import _norm

    text = re.sub(r"(\d)\s*,\s*(?=\d{3}(?!\d))", r"\1", text.lower())
    text = re.sub(r"(\d)\s+(?=\.\d)", r"\1", text).replace("%", " percent ")  # Whisper tách "72 .9 %"
    text = re.sub(r"\$\s*([\d.,]*\d)", r"\1 dollars", text)
    out: list[str] = []
    total = cur = 0
    in_number = False

    def flush() -> None:
        nonlocal total, cur, in_number
        if in_number:
            out.append(str(total + cur))
        total = cur = 0
        in_number = False

    raws = text.replace("-", " ").split()
    for i, raw in enumerate(raws):
        w = _norm(raw)
        if w == "and" and in_number and _norm(raws[i - 1]) in _SCALE and i + 1 < len(raws) and (
                _norm(raws[i + 1]) in _SMALL or _norm(raws[i + 1]) in _TENS):
            continue  # "seven hundred and fifty" = 750
        if w in _SMALL or w in _TENS:
            cur += _SMALL.get(w, 0) + _TENS.get(w, 0)
            in_number = True
        elif w in _SCALE and in_number:
            if w == "hundred":
                cur *= 100
            else:
                total += cur * _SCALE[w]
                cur = 0
        else:
            flush()
            if w:
                out.append(w)
            continue
        if raw[-1:] in ".,!?;:":  # dấu câu sau chữ số: hết con số
            flush()
    flush()
    return out


def check_take(text: str, words: list[dict], duration: float) -> str:
    """Soát một đoạn giọng theo lời chép. Trả vấn đề (tiếng Việt), hoặc "" khi ổn."""
    from difflib import SequenceMatcher

    want = _comparable(text)
    if not want:
        return ""
    if not words:
        return "Không nghe thấy chữ nào trong file giọng."
    heard = _comparable(" ".join(str(w.get("w", "")) for w in words))
    same = 0.0
    for op, a, b, c, d in SequenceMatcher(None, want, heard, autojunk=False).get_opcodes():
        if op == "equal":
            same += b - a
        elif op == "replace":  # máy chép viết khác ("co worker", "to fit it") mà chữ cái gần giống: không phải đọc sai
            alike = SequenceMatcher(None, "".join(want[a:b]), "".join(heard[c:d]), autojunk=False).ratio()
            same += (b - a) * alike if alike >= ALIKE else 0
    if same / len(want) < MIN_MATCH:
        return f"Giọng đọc thiếu hay sai chữ: chỉ khớp {same / len(want):.0%} lời bình."
    per = duration / len(want)
    if per > SLOW:
        return f"Đọc quá chậm ({per:.2f} giây mỗi chữ)."
    if per < FAST:
        return f"Đọc quá nhanh ({per:.2f} giây mỗi chữ)."
    times = [(float(w.get("s", 0)), float(w.get("e", 0))) for w in words]
    gaps = [times[0][0]] + [b[0] - a[1] for a, b in zip(times, times[1:])] + [duration - times[-1][1]]
    if max(gaps) > LONG_SILENCE:
        return f"Có đoạn im lặng {max(gaps):.1f} giây."
    return ""


def audio_duration(path: Path) -> float:
    """Thời lượng (giây) của một file âm thanh, đọc bằng ffprobe."""
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                           capture_output=True, encoding="utf-8", errors="replace", timeout=60,
                           creationflags=_NO_WINDOW)
        return round(float(json.loads(p.stdout)["format"]["duration"]), 3)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
        raise VoiceError(f"Không đọc được thời lượng của {Path(path).name}. File giọng hỏng?") from e


def voice_dir(v: Video) -> Path:
    return v.folder / "voice"


def read_voice_index(v: Video) -> dict:
    return read_json(voice_dir(v) / "index.json") or {"items": {}}


def _narrations(v: Video) -> list[dict]:
    edit = read_json(v.path("edit.json"))
    if edit is None:
        raise UserError("Chưa có bảng dựng. Chạy bước Bảng dựng trước.")
    return [s for s in edit.get("segments", []) if s.get("kind") == "narration"]


def voice_gaps(v: Video, *, strict: bool = False) -> list[str]:
    """Mã các đoạn lời bình chưa có file giọng, hoặc file giọng đọc chữ cũ.
    `strict`: đoạn không chắc là đọc đúng lời hiện tại (giọng cả bài, giọng chủ kênh tự thu) cũng tính là thiếu."""
    items = read_voice_index(v)["items"]
    voice = voice_of(v)
    speed = float(voice.get("speed") or 1.0)
    out = []
    for s in _narrations(v):
        item = items.get(s["id"])
        ok = item is not None and (v.folder / item["file"]).is_file()
        h = str((item or {}).get("hash") or "")
        if ok and (h.startswith("upload|") or len(h) == 40):  # hash của giọng cả bài có cách tính riêng: chỉ xét file
            tts = {sha1_text(f"{p}|{str(voice.get('voice_id') or '').strip()}|{speed:g}|{s['text']}") for p in ("ai33", "minimax")}
            ok = h == _upload_hash(s["text"]) or h in tts
            if not ok and not strict and provider_for(v) == "own":
                ok = True
        elif strict:
            ok = False
        if not ok:
            out.append(s["id"])
    return out


def make_client(cfg: Config, provider: str):
    if provider == "ai33":
        from dclip.voice.ai33 import Ai33Client

        return Ai33Client(cfg.secret("AI33_API_KEY"))
    if provider == "minimax":
        from dclip.voice.minimax import MiniMaxClient

        return MiniMaxClient(cfg.secret("MINIMAX_API_KEY"))
    raise VoiceError(f"Không có nhà cung cấp giọng “{provider}”. Chọn ở trang Kênh.")


def _speak(client, text: str, voice_id: str, speed: float, out: Path) -> None:
    from dclip.voice.split import PART_LIMIT, split_text

    parts = split_text(text, PART_LIMIT) or [text]
    if len(parts) == 1:
        out.write_bytes(client.synthesize(parts[0], voice_id=voice_id, speed=speed).audio)
        return
    tmp = out.parent / f".{out.stem}-parts"
    tmp.mkdir(exist_ok=True)
    names = []
    for i, chunk in enumerate(parts, start=1):
        (tmp / f"{i:02d}.mp3").write_bytes(client.synthesize(chunk, voice_id=voice_id, speed=speed).audio)
        names.append(f"{i:02d}.mp3")
    (tmp / "list.txt").write_text("".join(f"file '{n}'\n" for n in names), encoding="utf-8")
    p = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy",
                        str(out)], cwd=str(tmp), capture_output=True, encoding="utf-8", errors="replace", timeout=300,
                       creationflags=_NO_WINDOW)
    shutil.rmtree(tmp, ignore_errors=True)
    if p.returncode != 0:
        raise VoiceError(f"Không nối được các phần giọng: {(p.stderr or '').strip()[-300:]}")


def _finish(v: Video, cfg: Config, item: dict, transcribe, text: str = "") -> None:
    path = v.folder / item["file"]
    item["duration"] = audio_duration(path)
    with whisper.WHISPER_LOCK:
        item["words"] = [w.to_dict() for w in transcribe(path, cfg)]
    item["check"] = check_take(text, item["words"], item["duration"]) if text else ""


def _tts_take(v: Video, cfg: Config, s: dict, h: str, client, voice_id: str, speed: float, transcribe,
              log: Log) -> dict:
    """Đọc một đoạn bằng giọng AI, soát, đọc lại khi lỗi (tối đa RETAKES lần). Trả mục của index."""
    out = voice_dir(v) / f"{s['id']}.mp3"
    item = {"hash": h, "file": f"voice/{out.name}"}
    for attempt in range(RETAKES + 1):
        _speak(client, s["text"], voice_id, speed, out)
        _finish(v, cfg, item, transcribe, s["text"])
        if not item["check"]:
            break
        if attempt < RETAKES:
            log(f"Đoạn {s['id']}: {item['check']} Đọc lại lần {attempt + 1}…")
        else:
            log(f"Đoạn {s['id']}: {item['check']} Đã đọc lại {RETAKES} lần vẫn chưa ổn, bạn nghe thử ở thẻ Giọng.")
    return item


def _pause(seconds: float, stop) -> None:
    """Chờ, nhưng dừng ngay khi chủ kênh bấm Tạm dừng."""
    end = time.monotonic() + seconds
    while True:
        if stop is not None:
            stop.raise_if_set()
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(1.0, left))


def _patient(read: Callable[[], dict], *, log: Log, stop) -> dict:
    """Đọc một đoạn; dịch vụ báo gọi quá nhanh, quá tải hay rớt mạng thì chờ rồi tự thử lại, không bắt chủ kênh bấm."""
    for wait in BUSY_WAITS:
        try:
            return read()
        except VoiceError as exc:
            kind = getattr(exc, "kind", "")
            if not (kind == "network" or kind == "busy" and getattr(exc, "code", None) is not None):
                raise
            log(f"{str(exc).split('. ')[0].rstrip('.')}. DClip chờ {wait // 60} phút rồi tự thử lại, bạn không cần bấm gì.")
            _pause(wait, stop)
    return read()


def _drop_removed(v: Video, items: dict, wanted: set[str]) -> None:
    """Đoạn đã bị xoá khỏi bảng dựng: cất file giọng vào thùng rác của kênh, bỏ khỏi index."""
    keep_files = {it["file"] for k, it in items.items() if k in wanted}
    for sid in [k for k in items if k not in wanted]:
        path = v.folder / items[sid]["file"]
        if path.exists() and items[sid]["file"] not in keep_files:
            set_aside(path, v.channel.trash / v.id / "voice")
        del items[sid]


def run_voice(v: Video, cfg: Config, *, log: Log, client=None, transcribe=None, stop=None) -> dict:
    set_step(v, "voice", "dang-chay")
    try:
        return _run(v, cfg, log=log, client=client, transcribe=transcribe or whisper.transcribe, stop=stop)
    except UserError as exc:
        msg = scrub(str(exc), cfg)
        set_step(v, "voice", "loi", error=msg)
        raise type(exc)(msg) from None


def _run(v: Video, cfg: Config, *, log: Log, client, transcribe, stop) -> dict:
    narr = _narrations(v)
    folder = voice_dir(v)
    folder.mkdir(exist_ok=True)
    index = read_voice_index(v)
    items: dict = index["items"]
    voice = voice_of(v)
    provider = provider_for(v)
    voice_id = str(voice.get("voice_id") or "").strip()
    speed = float(voice.get("speed") or 1.0)
    wanted = {s["id"] for s in narr}

    from dclip import own

    if provider == "own":  # giọng của chủ kênh: cắt từ file cả bài theo câu kịch bản
        _drop_removed(v, items, wanted)
        done = own.cut_segments(v, cfg, narr, items, transcribe=transcribe, log=log, stop=stop)
        write_json_atomic(folder / "index.json", index)
        log(f"Giọng xong: {len(narr)} đoạn cắt từ giọng của bạn, cắt mới {done}.")
        set_step(v, "voice", "xong")
        return index

    if provider == "upload":
        _drop_removed(v, items, wanted)
        tts_voice = (str(voice.get("provider") or ""), str(voice.get("voice_id") or "").strip(),
                     float(voice.get("speed") or 1.0))

        def fits(s: dict) -> bool:  # file giọng có và đúng chữ hiện tại của đoạn (tải lên, hoặc giọng AI cùng chữ)
            item = items.get(s["id"])
            if not item or not (v.folder / item["file"]).is_file():
                return False
            ok = {_upload_hash(s["text"]), sha1_text("{}|{}|{:g}|{}".format(*tts_voice, s["text"]))}
            return item.get("hash") in ok or not item.get("hash")

        missing = [s["id"] for s in narr if not fits(s)]
        for s in narr:
            item = items.get(s["id"])
            if item and s["id"] not in missing and not item.get("words") and not item.get("duration"):
                _finish(v, cfg, item, transcribe, s["text"])
        write_json_atomic(folder / "index.json", index)
        if missing:
            set_step(v, "voice", "cho-ban", why="Tải file giọng lên cho các đoạn: " + ", ".join(missing))
        else:
            set_step(v, "voice", "xong")
        return index

    if not voice_id:
        raise VoiceError("Chưa chọn giọng. Điền mã giọng ở trang Kênh.")
    by_hash = {it.get("hash"): dict(it) for it in items.values() if (v.folder / it["file"]).is_file()}
    todo = []
    blobs: dict[str, bytes] = {}
    copies: list[tuple[str, str]] = []
    for s in narr:
        h = sha1_text(f"{provider}|{voice_id}|{speed:g}|{s['text']}")
        item = items.get(s["id"])
        if item and item.get("hash") in (h, _upload_hash(s["text"])) and (v.folder / item["file"]).is_file():
            if not item.get("duration"):
                _finish(v, cfg, item, transcribe, s["text"])
            else:  # soát lại bằng lời chép đã có: không tốn lần đọc nào
                item["check"] = check_take(s["text"], item.get("words") or [], float(item["duration"]))
            continue
        src = by_hash.get(h)
        if src is not None:
            dst = f"voice/{s['id']}{Path(src['file']).suffix}"
            if src["file"] != dst:  # đọc file nguồn ngay, ghi sau: mã đoạn dời thì file nguồn có thể bị ghi đè
                blobs.setdefault(src["file"], (v.folder / src["file"]).read_bytes())
                copies.append((src["file"], dst))
            items[s["id"]] = {**src, "file": dst}
            continue
        todo.append((s, h))
    for name, dst in copies:
        write_bytes_atomic(v.folder / dst, blobs[name])
    _drop_removed(v, items, wanted)
    write_json_atomic(folder / "index.json", index)
    if todo:
        own = client is None
        client = client or make_client(cfg, provider)
        try:
            for n, (s, h) in enumerate(todo, start=1):
                if stop is not None:
                    stop.raise_if_set()
                log(f"[{n}/{len(todo)}] Đọc giọng đoạn {s['id']}…")
                items[s["id"]] = _patient(lambda s=s, h=h: _tts_take(v, cfg, s, h, client, voice_id, speed, transcribe, log),
                                          log=log, stop=stop)
                write_json_atomic(folder / "index.json", index)
        finally:
            if own and hasattr(client, "close"):
                client.close()
    log(f"Giọng xong: {len(narr)} đoạn, đọc mới {len(todo)}.")
    set_step(v, "voice", "xong")
    return index


def save_upload(v: Video, segment_id: str, data: bytes, suffix: str) -> dict:
    """Chủ kênh tải file giọng cho một đoạn lời bình."""
    suffix = (suffix or "").lower()
    if suffix not in UPLOAD_TYPES:
        raise UserError(f"File giọng phải là một trong: {', '.join(UPLOAD_TYPES)}.")
    seg = next((s for s in _narrations(v) if s["id"] == segment_id), None)
    if seg is None:
        raise UserError(f"Đoạn {segment_id} không phải đoạn lời bình.")
    folder = voice_dir(v)
    folder.mkdir(exist_ok=True)
    for old in folder.glob(f"{segment_id}.*"):
        old.unlink()
    (folder / f"{segment_id}{suffix}").write_bytes(data)
    index = read_voice_index(v)
    index["items"][segment_id] = {"hash": _upload_hash(seg["text"]), "file": f"voice/{segment_id}{suffix}"}
    write_json_atomic(folder / "index.json", index)
    mark_later_stale(v, "edit")  # bước Giọng chạy lại để đo file mới; CapCut làm lại
    return index


def _upload_hash(text: str) -> str:
    """File chủ kênh tải lên cho một đoạn: còn dùng khi chữ của đoạn chưa đổi, kể cả ở chế độ giọng AI."""
    return "upload|" + sha1_text(text)


def redo_segment(v: Video, cfg: Config, segment_id: str, *, text: str | None = None, client=None,
                 transcribe=None, log: Log = lambda m: None) -> dict:
    """Đọc lại một đoạn lời bình (giọng AI), sau khi đổi chữ nếu có `text`. Giọng tải từng đoạn: đổi chữ thì bỏ
    file cũ để chủ kênh tải lại."""
    from dclip.edit import read_edit

    provider = provider_for(v)
    if provider == "own":
        raise UserError("Giọng là file cả bài của bạn: sửa kịch bản rồi thu lại, không đọc lại từng đoạn được.")
    edit = read_edit(v)
    seg = next((s for s in edit["segments"] if s["id"] == segment_id and s.get("kind") == "narration"), None)
    if seg is None:
        raise UserError(f"Đoạn {segment_id} không phải đoạn lời bình.")
    index = read_voice_index(v)
    items = index["items"]
    if text is not None and text.strip() and text.strip() != seg["text"]:
        seg["text"] = text.strip()
        write_json_atomic(v.path("edit.json"), edit)
        if provider == "upload":
            old = items.pop(segment_id, None)
            if old and (v.folder / old["file"]).is_file():
                set_aside(v.folder / old["file"], v.channel.trash / v.id / "voice")
            write_json_atomic(voice_dir(v) / "index.json", index)
            mark_later_stale(v, "edit")
            return index
    elif provider == "upload":
        raise UserError("Đoạn này dùng giọng bạn tải lên: bấm Tải file lên để thay file khác.")
    voice = voice_of(v)
    voice_id = str(voice.get("voice_id") or "").strip()
    if not voice_id:
        raise VoiceError("Chưa chọn giọng. Điền mã giọng ở trang Kênh.")
    speed = float(voice.get("speed") or 1.0)
    voice_dir(v).mkdir(exist_ok=True)
    own_client = client is None
    client = client or make_client(cfg, provider)
    try:
        h = sha1_text(f"{provider}|{voice_id}|{speed:g}|{seg['text']}")
        items[segment_id] = _tts_take(v, cfg, seg, h, client, voice_id, speed, transcribe or whisper.transcribe, log)
    finally:
        if own_client and hasattr(client, "close"):
            client.close()
    write_json_atomic(voice_dir(v) / "index.json", index)
    mark_later_stale(v, "voice")
    return index
