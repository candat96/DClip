"""Bước Nhận clip: quét thư mục clips/, đọc thông số, chép lời, bảng khung hình; AI xem clip theo lô."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from dclip import media, sources, whisper
from dclip.config import Config
from dclip.errors import UserError
from dclip.store import read_json, sha1_file, write_json_atomic
from dclip.videos import Video

Log = Callable[[str], None]


def index_path(v: Video) -> Path:
    return v.clips_dir / "index.json"


def work_dir(v: Video, clip_id: str) -> Path:
    return v.clips_dir / ".work" / clip_id


def read_index(v: Video) -> dict:
    return read_json(index_path(v)) or {"clips": []}


def save_index(v: Video, index: dict) -> None:
    write_json_atomic(index_path(v), index)


def read_words(v: Video, clip_id: str) -> list[whisper.Word]:
    data = read_json(work_dir(v, clip_id) / "words.json") or {"words": []}
    return [whisper.Word.from_dict(w) for w in data.get("words", [])]


def _new_entry(cid: str, file: str, sha1: str) -> dict:
    return {"id": cid, "file": file, "sha1": sha1, "duration": 0.0, "width": 0, "height": 0, "has_audio": False,
            "status": "moi", "error": "", "handle": "", "source_url": "", "handle_from": "", "summary": "",
            "speaker": "", "place": "", "emotion": "", "best_lines": [], "privacy": [], "fits_topic": True,
            "slot_guess": "", "skip": False}


def _next_id(clips: list[dict]) -> str:
    nums = [int(c["id"][1:]) for c in clips if str(c.get("id", "")).startswith("k") and c["id"][1:].isdigit()]
    return f"k{(max(nums) if nums else 0) + 1:02d}"


def scan_clips(v: Video, cfg: Config, *, log: Log, probe=media.probe, transcribe=whisper.transcribe,
               sheet=media.contact_sheet, stop=None) -> dict:
    """Thêm clip mới vào clips/index.json rồi đọc thông số, chép lời, vẽ bảng khung hình cho clip chưa xong."""
    index = read_index(v)
    clips: list[dict] = index["clips"]
    known_files = {c["file"] for c in clips}
    known_sha = {c["sha1"]: c for c in clips}
    files = sorted(p for p in v.clips_dir.iterdir() if p.is_file() and p.suffix.lower() in media.VIDEO_EXTS)
    present = {f"clips/{p.name}" for p in files}
    gone = [c for c in clips if c["file"] not in present]
    for c in gone:
        log(f"Clip {c['id']} ({c['file']}) không còn trong thư mục, bỏ khỏi danh sách.")
        clips.remove(c)
    for p in files:
        rel = f"clips/{p.name}"
        if rel in known_files:
            continue
        digest = sha1_file(p)
        if digest in known_sha:
            log(f"Bỏ qua “{p.name}”: trùng nội dung với clip {known_sha[digest]['id']}.")
            continue
        entry = _new_entry(_next_id(clips), rel, digest)
        vid = sources.id_from_filename(p.name)
        if vid:
            entry["source_url"] = f"https://www.tiktok.com/@/video/{vid}"
        clips.append(entry)
        known_sha[digest] = entry
        log(f"Clip mới {entry['id']}: {p.name}")
    save_index(v, index)

    todo = [c for c in clips if c["status"] in ("moi", "loi")]
    for n, c in enumerate(todo, start=1):
        if stop is not None:
            stop.raise_if_set()
        path = v.folder / c["file"]
        log(f"[{n}/{len(todo)}] {c['id']}: đọc thông số, chép lời, lấy khung hình…")
        try:
            info = probe(path)
            c.update(duration=info.duration, width=info.width, height=info.height, has_audio=info.has_audio)
            words = transcribe(path, cfg) if info.has_audio else []
            wd = work_dir(v, c["id"])
            write_json_atomic(wd / "words.json", {"words": [w.to_dict() for w in words]})
            c["sheet_times"] = sheet(path, wd / "sheet.jpg", duration=info.duration)
            c["status"], c["error"] = "da-chep-loi", ""
            if info.duration < 2:
                log(f"{c['id']} chỉ dài {info.duration:.1f} giây.")
        except UserError as exc:
            c["status"], c["error"] = "loi", str(exc) if "Không đọc được" in str(exc) else f"Không đọc được clip: {exc}"
            log(f"{c['id']} lỗi: {c['error']}")
        except Exception as exc:  # một clip lạ không được làm hỏng cả lô
            c["status"], c["error"] = "loi", f"Không đọc được clip: {exc}"
            log(f"{c['id']} lỗi: {c['error']}")
        save_index(v, index)
    return index
