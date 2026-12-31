"""Bước Nhận clip: quét thư mục clips/, đọc thông số, chép lời, bảng khung hình; AI xem clip theo lô."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from dclip import fetch, media, music, prompts, sources, whisper
from dclip.ai import AskFn, ask_step
from dclip.config import Config
from dclip.errors import QuotaHit, UserError
from dclip.store import read_json, sha1_file, write_json_atomic
from dclip.videos import Video, mark_later_stale, read_state, set_step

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


_FILE_HANDLE = re.compile(r"(?<![A-Za-z0-9.])@([A-Za-z0-9_][A-Za-z0-9_.]{0,29})")


def handle_from_filename(name: str) -> str:
    """@tên chính chủ chủ kênh ghi trong tên file khi tải về, ví dụ "@maria nha chay.mp4" → "@maria"."""
    m = _FILE_HANDLE.search(Path(name).stem)
    return "@" + m.group(1).rstrip(".") if m else ""


def _new_entry(cid: str, file: str, sha1: str) -> dict:
    return {"id": cid, "file": file, "sha1": sha1, "duration": 0.0, "width": 0, "height": 0, "has_audio": False,
            "status": "moi", "error": "", "handle": "", "source_url": "", "handle_from": "", "summary": "",
            "speaker": "", "place": "", "emotion": "", "best_lines": [], "privacy": [], "fits_topic": True,
            "slot_guess": "", "skip": False, "has_captions": False}


def _next_id(clips: list[dict]) -> str:
    nums = [int(c["id"][1:]) for c in clips if str(c.get("id", "")).startswith("k") and c["id"][1:].isdigit()]
    return f"k{(max(nums) if nums else 0) + 1:02d}"


def waiting_files(v: Video) -> list[str]:
    """File video trong thư mục clip mà chưa có trong danh sách clip (vừa tải về, chưa Nhận clip)."""
    if not v.clips_dir.is_dir():
        return []
    index = read_index(v)
    known = {c["file"]: c for c in index["clips"]}

    def fresh(p: Path) -> bool:
        c = known.get(f"clips/{p.name}")
        return c is None or bool(c.get("size")) and c["size"] != p.stat().st_size  # cùng tên nhưng đã thay file khác

    duplicates = index.get("duplicates") or {}  # file trùng nội dung clip đã có: đã xét, cố ý bỏ qua
    return sorted(p.name for p in v.clips_dir.iterdir()
                  if p.is_file() and p.suffix.lower() in media.VIDEO_EXTS and fresh(p)
                  and p.name not in duplicates)


def unseen_count(v: Video) -> int:
    """Số clip AI chưa xem: file mới (hoặc vừa thay) và clip còn dở, không tính clip đã Bỏ."""
    new = set(waiting_files(v))
    left = [c for c in read_index(v)["clips"]
            if c["status"] in ("moi", "da-chep-loi") and not c.get("skip") and Path(c["file"]).name not in new]
    return len(new) + len(left)


def is_bad(clip: dict) -> bool:
    """AI khuyên không ghép clip này (lạc đề hoặc không nên dùng)."""
    return clip.get("verdict") == "bo" or clip.get("fits_topic") is False


def lock_info(v: Video) -> dict:
    """Bước chốt clip: `ready` = AI đã xem hết clip và đang chờ chủ kênh chốt; `bad` = các clip AI khuyên bỏ."""
    clips = [c for c in read_index(v)["clips"] if not c.get("skip")]
    seen = [c for c in clips if c["status"] == "da-xem"]
    unseen = any(c["status"] not in ("da-xem", "loi") for c in clips)
    ready = bool(seen) and not unseen and not waiting_files(v) and read_state(v)["steps"]["clips"]["status"] == "cho-ban"
    return {"ready": ready, "bad": [c["id"] for c in seen if is_bad(c)]}


def lock_clips(v: Video, drop: list[str] | None = None) -> None:
    """Chủ kênh chốt bộ clip: bỏ các clip trong `drop` (None = theo gợi ý của AI), phần còn lại mới đem viết lời."""
    new = waiting_files(v)
    if new:
        raise UserError(f"Có {len(new)} clip mới chưa nhận. Bấm Nhận clip & AI xem rồi hẵng chốt.")
    info = lock_info(v)
    if not info["ready"]:
        raise UserError("Chưa chốt được: AI chưa xem hết clip. Bấm Nhận clip & AI xem.")
    out = set(info["bad"] if drop is None else drop)
    index = read_index(v)
    if not any(c["status"] == "da-xem" and not c.get("skip") and c["id"] not in out for c in index["clips"]):
        raise UserError("Phải giữ ít nhất một clip. Bỏ hết thì không có gì để dựng: tải thêm clip hợp hơn.")
    for c in index["clips"]:
        c["skip"] = bool(c.get("skip")) or c["id"] in out
    save_index(v, index)
    mark_later_stale(v, "clips")
    set_step(v, "clips", "xong")


def _entry_for(v: Video, cid: str, p: Path, digest: str) -> dict:
    """Mục mới trong danh sách clip, điền sẵn @tên và link gốc nếu biết từ tên file hay lượt tải."""
    rel = f"clips/{p.name}"
    entry = _new_entry(cid, rel, digest)
    named = handle_from_filename(rel)
    if named:
        entry["handle"], entry["handle_from"] = named, "ten-file"
    got = fetch.source_for(v, rel)  # tải bằng DClip: có sẵn link gốc và @tên
    if got.get("url"):
        entry["source_url"] = got["url"]
    if got.get("handle"):
        entry["handle"], entry["handle_from"] = got["handle"], "link"
    vid = sources.id_from_filename(p.name)
    if vid and not entry["source_url"]:
        entry["source_url"] = f"https://www.tiktok.com/@/video/{vid}"
    entry["size"] = p.stat().st_size
    return entry


def scan_clips(v: Video, cfg: Config, *, log: Log, probe=media.probe, transcribe=whisper.transcribe,
               sheet=media.contact_sheet, stop=None, only: list[str] | None = None) -> dict:
    """Thêm clip mới vào clips/index.json rồi đọc thông số, chép lời, vẽ bảng khung hình cho clip chưa xong."""
    index = read_index(v)
    clips: list[dict] = index["clips"]
    known_files = {c["file"]: c for c in clips}
    known_sha = {c["sha1"]: c for c in clips}
    files = sorted(p for p in v.clips_dir.iterdir() if p.is_file() and p.suffix.lower() in media.VIDEO_EXTS)
    present = {f"clips/{p.name}" for p in files}
    gone = [c for c in clips if c["file"] not in present]
    for c in gone:
        log(f"Clip {c['id']} ({c['file']}) không còn trong thư mục, bỏ khỏi danh sách.")
        clips.remove(c)
    names = {p.name for p in files}
    duplicates = {n: k for n, k in (index.get("duplicates") or {}).items() if n in names}
    index["duplicates"] = duplicates
    for p in files:
        rel = f"clips/{p.name}"
        old = known_files.get(rel)
        if only is not None and (old is None or old["id"] not in only):
            continue
        if old is not None:
            size = p.stat().st_size
            if old.get("size") == size:
                continue
            digest = sha1_file(p)
            if digest == old["sha1"]:
                old["size"] = size
                continue
            fresh = _entry_for(v, old["id"], p, digest)
            clips[clips.index(old)] = fresh
            known_sha[digest] = fresh
            log(f"Clip {old['id']}: “{p.name}” đã thay bằng file khác, xem lại từ đầu.")
            continue
        digest = sha1_file(p)
        if digest in known_sha:
            if p.name not in duplicates:
                log(f"Bỏ qua “{p.name}”: trùng nội dung với clip {known_sha[digest]['id']}.")
            duplicates[p.name] = known_sha[digest]["id"]
            continue
        entry = _entry_for(v, _next_id(clips), p, digest)
        clips.append(entry)
        known_sha[digest] = entry
        log(f"Clip mới {entry['id']}: {p.name}")
    save_index(v, index)

    todo = [c for c in clips if c["status"] in ("moi", "loi") and (only is None or c["id"] in only)]
    for n, c in enumerate(todo, start=1):
        if stop is not None:
            stop.raise_if_set()
        path = v.folder / c["file"]
        log(f"[{n}/{len(todo)}] {c['id']}: đọc thông số, chép lời, lấy khung hình…")
        try:
            info = probe(path)
            c.update(duration=info.duration, width=info.width, height=info.height, has_audio=info.has_audio)
            with whisper.WHISPER_LOCK:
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


# ---------------- AI xem clip ----------------

TRANSCRIPT_CHARS = 2500
INSPECT_SCHEMA = {
    "type": "object",
    "properties": {
        "clips": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "summary": {"type": "string"},
                    "speaker": {"type": "string"},
                    "place": {"type": "string"},
                    "emotion": {"type": "string"},
                    "best_lines": {"type": "array", "items": {
                        "type": "object",
                        "properties": {"start": {"type": "number"}, "end": {"type": "number"}, "text": {"type": "string"}},
                        "required": ["start", "end", "text"]}},
                    "handle": {"type": "string"},
                    "privacy": {"type": "array", "items": {"type": "string"}},
                    "fits_topic": {"type": "boolean"},
                    "slot_guess": {"type": "string"},
                    "has_captions": {"type": "boolean"},
                    "vi_summary": {"type": "string"},
                    "verdict": {"type": "string", "enum": ["dung", "tam", "bo"]},
                    "vi_why": {"type": "string"},
                },
                "required": ["id", "summary", "best_lines", "handle", "fits_topic", "slot_guess"],
            },
        }
    },
    "required": ["clips"],
}


def transcript_text(words: list[whisper.Word], limit: int = TRANSCRIPT_CHARS) -> str:
    """Lời chép chia dòng theo câu/khoảng nghỉ, mỗi dòng mở đầu bằng [giây]."""
    lines: list[str] = []
    cur: list[str] = []
    start = 0.0
    last_end = 0.0
    for w in words:
        if cur and (w.s - last_end > 0.8 or len(cur) >= 14):
            lines.append(f"[{start:.1f}] {' '.join(cur)}")
            cur = []
        if not cur:
            start = w.s
        cur.append(w.w)
        last_end = w.e
        if w.w.endswith((".", "?", "!")):
            lines.append(f"[{start:.1f}] {' '.join(cur)}")
            cur = []
    if cur:
        lines.append(f"[{start:.1f}] {' '.join(cur)}")
    text = "\n".join(lines) or "(no speech)"
    return text if len(text) <= limit else text[:limit] + " …"


def _slots_text(v: Video) -> str:
    outline = read_json(v.path("outline.json")) or {}
    slots = list(outline.get("hook_slots", [])) + [s for c in outline.get("chapters", []) for s in c.get("slots", [])]
    return "\n".join(f"- {s['id']}: {s.get('describe', '')}" for s in slots) or "(no outline)"


VERDICTS = ("dung", "tam", "bo")


def review_again(v: Video, ids: list[str] | None = None) -> int:
    """Cho AI xem lại các clip trong `ids` (None = mọi clip chưa bị Bỏ). Trả số clip sẽ xem lại."""
    index = read_index(v)
    n = 0
    for c in index["clips"]:
        if c["id"] not in ids if ids is not None else c.get("skip"):
            continue
        if c["status"] == "da-xem":
            c["status"] = "da-chep-loi"
        elif ids is None:
            continue
        n += 1
    save_index(v, index)
    return n


def _merge(c: dict, ans: dict) -> None:
    for key in ("summary", "speaker", "place", "emotion", "slot_guess"):
        c[key] = str(ans.get(key) or "")
    c["fits_topic"] = bool(ans.get("fits_topic", True))
    c["has_captions"] = bool(ans.get("has_captions", False))
    c["privacy"] = [str(x) for x in ans.get("privacy") or []]
    # Nhận xét tiếng Việt cho chủ kênh: dùng được / tạm / không nên dùng.
    c["vi_summary"] = str(ans.get("vi_summary") or "")
    c["vi_why"] = str(ans.get("vi_why") or "")
    verdict = str(ans.get("verdict") or "")
    if verdict not in VERDICTS:
        verdict = "dung" if c["fits_topic"] else "bo"
    c["verdict"] = "bo" if not c["fits_topic"] else verdict
    lines = []
    for b in ans.get("best_lines") or []:
        try:
            s, e = max(0.0, float(b["start"])), min(float(c["duration"]), float(b["end"]))
        except (KeyError, TypeError, ValueError):
            continue
        if e > s:
            lines.append({"start": round(s, 2), "end": round(e, 2), "text": str(b.get("text", ""))})
    c["best_lines"] = lines
    handle = str(ans.get("handle") or "").strip()
    if handle.startswith("@") and len(handle) > 1 and c.get("handle_from") not in ("tay", "link", "ten-file"):
        c["handle"], c["handle_from"] = handle, "ai"
    c["status"] = "da-xem"


MIN_WORDS = 8  # clip gắn bài hát mà chép được ít hơn chừng này từ: máy chép nhầm tiếng nhạc, không phải người nói


def _check_speech(v: Video, c: dict) -> None:
    """Clip không ai nói thì không dựng được: có bài hát gắn kèm → không nên dùng, còn lại → tạm."""
    song = fetch.source_for(v, c["file"]).get("music")
    if len(read_words(v, c["id"])) >= (MIN_WORDS if song else 1):
        m = c.get("music") or {}
        if music.treatment(c) == "tat" and not m.get("retry"):  # lời chép được là lời bài hát, hoặc nhạc lấn hết tiếng nói
            c["verdict"] = "tam" if c["verdict"] == "dung" else c["verdict"]
            c["vi_why"] = f"Clip đã tắt tiếng vì có nhạc{music.song_text(c)}, chỉ dùng làm hình minh hoạ. {c['vi_why']}".strip()
        return
    if song:
        c["verdict"] = "bo"
        c["vi_why"] = f"Clip không có lời nói, chỉ có bài “{song}”: không kể được chuyện và dễ bị báo bản quyền."
    else:
        c["verdict"] = "tam" if c["verdict"] == "dung" else c["verdict"]
        c["vi_why"] = f"Clip không có lời nói, chỉ dùng làm hình minh hoạ. {c['vi_why']}".strip()


def inspect_clips(v: Video, cfg: Config, *, log: Log, ask: AskFn | None = None, stop=None,
                  only: list[str] | None = None) -> dict:
    """AI xem các clip đã chép lời mà chưa xem, theo lô `ai.inspect_batch`."""
    index = read_index(v)
    todo = [c for c in index["clips"] if c["status"] == "da-chep-loi" and (only is None or c["id"] in only)]
    if not todo:
        return index
    size = max(1, int(cfg.raw["ai"].get("inspect_batch") or 4))
    system, task = prompts.load("inspect")
    system = prompts.fill(system, style=v.channel.ai_style())
    slots = _slots_text(v)
    batches = [todo[i:i + size] for i in range(0, len(todo), size)]
    for n, batch in enumerate(batches, start=1):
        if stop is not None:
            stop.raise_if_set()
        log(f"AI xem clip, lô {n}/{len(batches)}: {', '.join(c['id'] for c in batch)}")
        blocks, images = [], []
        for c in batch:
            song = fetch.source_for(v, c["file"]).get("music")
            blocks.append(f"### {c['id']} ({c['duration']:.1f} s{', attached song: ' + song if song else ''})\n{transcript_text(read_words(v, c['id']))}")
            images.append((f"{c['id']} contact sheet", work_dir(v, c["id"]) / "sheet.jpg"))
        prompt = prompts.fill(task, topic=v.topic, slots=slots, count=len(batch), clips="\n\n".join(blocks))
        answer = ask_step(cfg, "inspect", log=log, ask=ask, prompt=prompt, system=system, schema=INSPECT_SCHEMA,
                          images=images)
        by_id = {c["id"]: c for c in batch}
        for item in answer.get("clips") or []:
            c = by_id.get(str(item.get("id", "")))
            if c is not None:
                _merge(c, item)
                _check_speech(v, c)
        missing = [c["id"] for c in batch if c["status"] != "da-xem"]
        if missing:
            log(f"AI chưa trả lời về {', '.join(missing)}; bấm Nhận clip lần nữa để xem lại.")
        save_index(v, index)
    return index


def run_clips(v: Video, cfg: Config, *, log: Log, ask: AskFn | None = None, transcribe=None, probe=None,
              http=None, stop=None, only: list[str] | None = None, hush=music.ensure) -> dict:
    """Bước Nhận clip: quét + chép lời + khung hình, lấy @tên từ link, rồi AI xem và dừng cho chủ kênh chốt.
    `only`: chỉ xem lại các clip này. `hush`: tách nhạc hoặc tắt tiếng clip có nhạc, trước khi AI xem."""
    locked = (read_state(v)["steps"]["clips"]["status"] == "xong" and not waiting_files(v)
              and all(c["status"] == "da-xem" or c.get("skip") for c in read_index(v)["clips"]))
    set_step(v, "clips", "dang-chay")
    if not any(p.suffix.lower() in media.VIDEO_EXTS for p in v.clips_dir.iterdir() if p.is_file()):
        set_step(v, "clips", "cho-ban", why=("Tải clip vào thư mục clips (từ khoá tìm clip ở thẻ Dàn ý) rồi bấm ▶ Chạy tiếp: "
                                             "AI xem clip, dựng, soát, đọc giọng và xuất CapCut một mạch."
                                             if v.auto else "Tải clip vào thư mục clips rồi bấm Nhận clip."))
        return read_index(v)
    index = scan_clips(v, cfg, log=log, probe=probe or media.probe, transcribe=transcribe or whisper.transcribe,
                       stop=stop, only=only)
    hush(v, cfg, log=log, ids=set(only) if only is not None else None, stop=stop)
    index = read_index(v)
    _fill_handles(v, index, log=log, http=http)
    try:
        index = inspect_clips(v, cfg, log=log, ask=ask, stop=stop, only=only)
    except QuotaHit as exc:
        log(str(exc))
        set_step(v, "clips", "cho-ban", why="AI hết hạn mức cả hai bộ máy. Đợi hạn mức hồi rồi bấm Nhận clip lại.")
        return read_index(v)
    usable = [c for c in index["clips"] if c["status"] == "da-xem" and not c.get("skip")]
    if not usable:
        set_step(v, "clips", "loi", error="Chưa có clip nào dùng được. Xem lỗi từng clip trong bảng clip.")
    else:
        log(clips_summary(usable))
        if locked:  # đã chốt trước đó và không có clip nào mới
            set_step(v, "clips", "xong")
        else:
            set_step(v, "clips", "cho-ban", why="Xem nhận xét của AI rồi chốt clip. Chốt xong AI mới viết lời và đọc giọng.")
    return index


def clips_summary(usable: list[dict]) -> str:
    """Nhật ký sau khi AI xem clip: bao nhiêu clip hợp, clip nào AI khuyên không ghép và vì sao."""
    bad = [c for c in usable if is_bad(c)]
    line = f"Xong: {len(usable)} clip xem được, {len(usable) - len(bad)} clip hợp."
    if bad:
        line += f" {len(bad)} clip AI thấy không hợp, bạn cân nhắc không ghép: " + "; ".join(
            f"{c['id']} {c.get('handle') or ''}".strip() + f" ({c.get('vi_why') or 'lạc đề'})" for c in bad) + "."
    return line


def _fill_handles(v: Video, index: dict, *, log: Log, http=None) -> None:
    """Clip có link gốc mà chưa có @tên → hỏi oEmbed."""
    todo = [c for c in index["clips"] if c.get("source_url") and not c.get("handle")]
    if not todo:
        return
    import httpx

    own = http is None
    http = http or httpx.Client()
    try:
        for c in todo:
            handle, how = sources.handle_from_url(c["source_url"], http=http)
            if handle:
                c["handle"], c["handle_from"] = handle, how
                log(f"{c['id']}: lấy được {handle} từ link gốc.")
    finally:
        if own:
            http.close()
    save_index(v, index)
