"""Tìm và tải clip theo link bạn chọn.

DClip tìm trên TikTok thật (cửa sổ TikTok của DClip, xem browse.py), AI đọc chú thích các video tìm được và chỉ
chọn video đúng chủ đề, đúng ô; link được chọn kiểm lại bằng oEmbed của TikTok. Tải bằng yt-dlp vào thư mục tạm của video, đặt tên "@tên ô mã.mp4" rồi chuyển vào clips/, ghi
link gốc và @tên vào clips-nguon.json để Nhận clip điền sẵn.
"""

from __future__ import annotations

import json
import re
import math
import shutil
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from typing import Any, Callable

import httpx
from PIL import Image, ImageDraw

from dclip import media, prompts
from dclip.ai import AskFn, ask_step
from dclip.config import Config
from dclip.errors import UserError
from dclip.log import get_logger
from dclip.store import read_json, write_json_atomic
from dclip.videos import Video

logger = get_logger("fetch")

__all__ = ["Fetcher", "UserError", "download", "embed_url", "file_name", "find_tiktok", "handle_of", "kind_of",
           "peek"]

SOURCES = "clips-nguon.json"   # file clip → link gốc, @tên, ô (ở thư mục video)
SEARCHES = "tim-clip.json"     # kết quả tìm theo ô, để mở lại app vẫn còn
TEMP = "tai-tam"               # yt-dlp tải vào đây trước, xong mới chuyển vào clips/
PEEK = "xem-truoc"             # bản nhẹ để bấm ▶ xem trong app (TikTok chặn trình phát nhúng trên 127.0.0.1)
PEEK_DAYS = 3

_TIKTOK = re.compile(r"https?://(?:www\.|m\.)?tiktok\.com/@([\w.\-]+)/video/(\d+)")
_YOUTUBE = re.compile(r"https?://(?:(?:www\.|m\.)?youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/|embed/)|youtu\.be/)([\w-]{11})")
_HANDLE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.]{0,29}$")
# h264 + m4a để CapCut và ffmpeg đọc được; tối đa 1080p theo cạnh ngắn (clip dọc 1080×1920 vẫn lấy đủ).
FORMAT_SORT = ["res:1920", "vcodec:h264", "acodec:aac", "ext:mp4:m4a"]

PICK_SCHEMA = {
    "type": "object",
    "properties": {"picks": {"type": "array", "items": {
        "type": "object", "properties": {"n": {"type": "integer"}, "why": {"type": "string"},
                                         "fit": {"type": "string", "enum": ["dung", "gan"]}},
        "required": ["n", "why"]}}},
    "required": ["picks"],
}
MAX_CANDIDATES = 30  # video đưa AI chọn (gộp mọi từ khoá, chia đều) — ít video, ít token
MAX_QUERIES = 3      # số từ khoá tìm mỗi lần bấm
MAX_PICKS = 3        # ứng viên giữ lại cho một ô
ASK_PICKS = 6        # xin AI dư ra, để bù các video chỉ có nhạc bị loại
UNCLEAR = " Tiếng gốc nhưng chưa chắc có lời nói, bấm ▶ nghe thử."
NEAR = "Gần đúng ô, xem thử trước khi tải: "  # đúng chủ đề nhưng chú thích chưa chắc khớp ô


def kind_of(url: str) -> tuple[str, str]:
    """("tiktok"|"youtube", mã video) hoặc ("", "")."""
    url = (url or "").strip()
    if m := _TIKTOK.search(url):
        return "tiktok", m.group(2)
    if m := _YOUTUBE.search(url):
        return "youtube", m.group(1)
    return "", ""


def posted_at(vid: str) -> float | None:
    """Giờ đăng (giây) nằm trong 32 bit đầu của mã video TikTok; None nếu mã không phải của TikTok."""
    try:
        at = int(vid) >> 32
    except (TypeError, ValueError):
        return None
    return float(at) if 1_400_000_000 < at < time.time() + 86400 else None


def _day(vid: str) -> str:
    at = posted_at(vid)
    return time.strftime("%Y-%m-%d", time.localtime(at)) if at else ""


def _age(vid: str) -> str:
    at = posted_at(vid)
    return f" (posted {max(0, round((time.time() - at) / 86400))} days ago)" if at else ""


COVER = (200, 267)  # một ô ảnh bìa trong tấm ghép cho AI
COVER_COLS = 6


def cover_sheet(found: list[dict], out: Path, *, http: httpx.Client) -> bool:
    """Ghép ảnh bìa các video tìm được, đánh số như danh sách, để AI thấy cái nào là hoạt hình hay ảnh đồ hoạ.
    Trang TikTok chưa kịp hiện ảnh thì hỏi oEmbed. Không lấy được ảnh nào → False."""
    def load(c: dict) -> Image.Image | None:
        try:
            link = str(c.get("thumb") or "")
            if not link.startswith("https://"):
                r = http.get("https://www.tiktok.com/oembed", params={"url": c["url"]}, timeout=10)
                r.raise_for_status()
                link = str((r.json() or {}).get("thumbnail_url") or "")
            if not link.startswith("https://"):
                return None
            r = http.get(link, timeout=10)
            r.raise_for_status()
            im = Image.open(BytesIO(r.content)).convert("RGB")
            im.thumbnail(COVER)
            return im
        except Exception as exc:  # noqa: BLE001 - thiếu một ảnh bìa thì AI đọc chú thích như cũ
            logger.info("Không lấy được ảnh bìa %s: %s", c.get("url"), exc)
            return None

    with ThreadPoolExecutor(max_workers=6) as pool:
        covers = list(pool.map(load, found))
    if not any(covers):
        return False
    w, hgt, gap = *COVER, 6
    cols = min(COVER_COLS, len(covers))
    rows = math.ceil(len(covers) / cols)
    sheet = Image.new("RGB", (cols * (w + gap) + gap, rows * (hgt + gap) + gap), (13, 16, 21))
    draw, font = ImageDraw.Draw(sheet), media._font(28)
    for i, im in enumerate(covers):
        x, y = gap + (i % cols) * (w + gap), gap + (i // cols) * (hgt + gap)
        if im:
            sheet.paste(im, (x, y))
        box = draw.textbbox((x + 6, y + 4), str(i + 1), font=font)
        draw.rectangle((box[0] - 5, box[1] - 4, box[2] + 5, box[3] + 4), fill=(0, 0, 0))
        draw.text((x + 6, y + 4), str(i + 1), fill=(255, 220, 0), font=font)
    sheet.save(out, "JPEG", quality=80)
    return True


def embed_url(url: str) -> str:
    """Địa chỉ trình phát nhúng được trong app."""
    kind, vid = kind_of(url)
    if kind == "tiktok":
        return f"https://www.tiktok.com/embed/v2/{vid}"
    if kind == "youtube":
        return f"https://www.youtube-nocookie.com/embed/{vid}"
    return ""


def handle_of(info: dict, url: str) -> str:
    """@tên chính chủ từ link (TikTok) hoặc từ thông tin yt-dlp trả về; "" nếu không chắc."""
    for u in (info.get("webpage_url") or "", url or ""):
        if m := _TIKTOK.search(u):
            return "@" + m.group(1)
    uid = str(info.get("uploader_id") or "")
    if uid.startswith("@") and _HANDLE.match(uid[1:]):
        return uid
    if str(info.get("extractor_key") or "").lower().startswith("tiktok"):
        name = str(info.get("uploader") or "")
        if _HANDLE.match(name):
            return "@" + name
    return ""


def file_name(handle: str, slot: str, vid: str) -> str:
    """"@tên ô mã.mp4", bỏ ký tự Windows không cho phép."""
    raw = " ".join(x for x in (handle, slot, vid) if x)
    clean = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", raw)
    return (re.sub(r"\s+", " ", clean).strip(" .") or "clip") + ".mp4"


def _ydl_cls():
    import yt_dlp

    return yt_dlp.YoutubeDL


def _result(platform: str, url: str, vid: str, *, title: str = "", author: str = "", handle: str = "",
            duration: Any = None, thumb: str = "", why: str = "") -> dict:
    return {"platform": platform, "url": url, "id": vid, "title": title, "author": author, "handle": handle,
            "duration": duration, "thumb": thumb, "embed": embed_url(url), "why": why, "posted": _day(vid)}


Collect = Callable[[str], list[dict]]  # từ khoá → [{url, text, thumb}] lấy từ trang tìm TikTok thật
Hear = Callable[[str], dict]           # link → {song, speech}, xem `hear`


def find_tiktok(query: str | list[str], cfg: Config, *, describe: str = "", topic: str = "", log: Callable[[str], None],
                ask: AskFn | None = None, http: httpx.Client, collect: Collect,
                step: Callable[[str], None] | None = None, hear: Hear | None = None, days: int = 0) -> list[dict]:
    """Tìm trên TikTok thật (cửa sổ TikTok của DClip), rồi AI đọc chú thích và chỉ chọn video đúng chủ đề, đúng ô.
    `hear`: kiểm tiếng của video được chọn, bỏ video chỉ có bài hát mà không ai nói.
    `days`: chỉ lấy video đăng trong chừng này ngày; 0 là mọi lúc."""
    queries = []
    for q in [query] if isinstance(query, str) else query:
        q = " ".join(str(q).split())
        if q and q not in queries:
            queries.append(q)
    queries = queries[:MAX_QUERIES]
    say = step or (lambda m: None)
    share = -(-MAX_CANDIDATES // max(1, len(queries)))  # mỗi từ khoá góp tối đa chừng này video
    found, seen, stale = [], set(), 0
    oldest = time.time() - days * 86400 if days else 0
    for i, q in enumerate(queries, 1):  # mỗi từ khoá một lượt tìm trên TikTok, gộp lại, bỏ trùng
        say(f"Đang tìm “{q}” trên TikTok ({i}/{len(queries)})…")
        took = 0
        for c in collect(q) or []:
            kind, vid = kind_of(str(c.get("url") or ""))
            if kind == "tiktok" and vid not in seen and took < share:
                seen.add(vid)
                if (posted_at(vid) or 0) < oldest:
                    stale += 1
                    continue
                took += 1
                found.append({**c, "id": vid, "url": str(c["url"]).split("?")[0]})
    found = found[:MAX_CANDIDATES]
    if stale and not found:
        log(f"TikTok trả {stale} video nhưng không video nào đăng trong {days} ngày qua. Nới mục Video đăng trong, "
            "hoặc thử từ khoá có tháng, năm.")
        return []
    if not found:
        log("TikTok không hiện video nào sau 30 giây chờ. Xem cửa sổ TikTok của DClip: chưa đăng nhập, hiện ô xác minh, "
            "hay mạng chậm? Xử lý trong cửa sổ đó rồi bấm tìm lại, hoặc đổi từ khoá.")
        return []
    say(f"AI đang chọn {MAX_PICKS} video đúng ô trong {len(found)} video…")
    listing = "\n".join(f"{i}. {' '.join(str(c.get('text') or '').split())[:220]}{_age(c['id'])}" for i, c in enumerate(found, 1))
    system, task = prompts.load("pick-tiktok")
    with tempfile.TemporaryDirectory(prefix="dclip-bia-") as td:
        sheet = Path(td) / "covers.jpg"
        look = {"images": [("cover sheet of the results", sheet)]} if cover_sheet(found, sheet, http=http) else {}
        raw = ask_step(cfg, "outline", log=log, ask=ask, system=system, schema=PICK_SCHEMA, images_optional=True, **look,
                       prompt=prompts.fill(task, topic=topic or "-", describe=describe or "-",
                                           query=" · ".join(queries), videos=listing, count=ASK_PICKS))
    out, unclear, refused, songs, used = [], [], 0, 0, set()
    for p in raw.get("picks") or []:
        try:
            n = int(p.get("n"))
        except (TypeError, ValueError):
            continue
        if len(out) >= MAX_PICKS:
            break
        if not 1 <= n <= len(found) or n in used:
            continue
        if not used:
            say("Đang kiểm video AI chọn: còn xem được không, có lời nói không…")
        used.add(n)
        c = found[n - 1]
        try:
            r = http.get("https://www.tiktok.com/oembed", params={"url": c["url"]}, timeout=15)
            r.raise_for_status()
            data = r.json() or {}
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("TikTok không xác nhận %s: %s", c["url"], exc)
            refused += 1
            continue
        sound = _sound_note(c["url"], hear)
        if sound is None:
            songs += 1
            continue
        uid = str(data.get("author_unique_id") or "")
        caption = " ".join(str(c.get("text") or "").split())[:200]
        thumb = str(data.get("thumbnail_url") or c.get("thumb") or "")
        (unclear if sound == UNCLEAR else out).append(_result("TikTok", c["url"], c["id"], title=str(data.get("title") or caption),
                           author=str(data.get("author_name") or ""),
                           handle=f"@{uid}" if uid else handle_of({}, c["url"]),
                           thumb="" if thumb.startswith("data:") else thumb,  # ảnh giữ chỗ của TikTok, không phải ảnh thật
                           why=(NEAR if p.get("fit") == "gan" else "") + str(p.get("why") or "") + sound))
    out = (out + unclear)[:MAX_PICKS]  # video chắc có lời nói đứng trước
    if not out and songs:
        log(f"TikTok trả {len(found)} video, {songs} video AI chọn đều chỉ có nhạc, không có lời nói nên DClip bỏ. "
            "Thử từ khoá khác, kiểu câu người ta hay nói.")
    elif not out and not refused:
        log(f"TikTok trả {len(found)} video, AI thấy không video nào dùng được cho ô này.")
    else:
        near = sum(r["why"].startswith(NEAR) for r in out)
        log(f"TikTok trả {len(found)} video, AI chọn {len(out)} video"
            + (f", trong đó {near} video chỉ gần đúng ô" if near else " đúng ô")
            + (f" (bỏ {refused} video TikTok không cho xem)" if refused else "")
            + (f" (bỏ {songs} video chỉ có nhạc, không có lời nói)" if songs else "")
            + (f" (bỏ {stale} video đăng quá {days} ngày)" if stale else "") + ".")
    return out


def _sources(v: Video) -> dict:
    return read_json(v.folder / SOURCES) or {}


def source_for(v: Video, rel: str) -> dict:
    """Link gốc, @tên, ô của một file trong clips/ (nếu tải bằng DClip)."""
    return _sources(v).get(rel) or {}


_write_lock = threading.Lock()


class _Stopped(Exception):
    """Người dùng bấm Dừng tìm."""


_OWN_SOUND = re.compile(r"(?i)original|оригинал|nhạc nền -|^som |^son |^suono |orijinal|oryginaln|ต้นฉบับ|原[声聲]|オリジナル|오리지널|الأصلي")  # tiếng của chính người quay


def song_of(info: dict) -> str:
    """`Tên bài của Ca sĩ` khi clip gắn bài hát (YouTube dễ báo bản quyền); "" khi là tiếng gốc của người quay."""
    track = str(info.get("track") or "").strip()
    if not track or _OWN_SOUND.search(track):
        return ""
    artist = str(info.get("artist") or ", ".join(info.get("artists") or [])).strip()
    return f"{track} của {artist}" if artist else track


def hear(url: str, *, ydl_cls=None) -> dict:
    """Tiếng của một video TikTok, không tải video: `song` = bài hát gắn kèm, `speech` = TikTok có chép lời người nói."""
    opts = {"writesubtitles": True, "noplaylist": True, "quiet": True, "no_warnings": True, "socket_timeout": 15}
    with (ydl_cls or _ydl_cls())(opts) as y:
        info = y.extract_info(url, download=False) or {}
    return {"song": song_of(info), "speech": bool(info.get("subtitles"))}


def _sound_note(url: str, hear: Hear | None) -> str | None:
    """Câu thêm vào lý do chọn; None = chỉ có bài hát, không ai nói (không dùng được, YouTube còn báo bản quyền)."""
    if hear is None:
        return ""
    try:
        got = hear(url)
    except Exception as exc:  # noqa: BLE001 - không kiểm được thì giữ, khâu AI xem clip sẽ kiểm lại
        logger.info("Không kiểm được tiếng của %s: %s", url, exc)
        return ""
    if got["song"]:
        return f" ♪ Có nhạc nền “{got['song']}”, dễ bị báo bản quyền: DClip sẽ tự tách nhạc lúc Nhận clip." if got["speech"] else None
    return "" if got["speech"] else UNCLEAR


def _with_real_sound(url: str, video: Path, folder: Path, *, ydl_cls, log: Callable[[str], None]) -> Path:
    """File tiếng riêng của TikTok chỉ có bài hát gắn kèm, mất lời người nói: lấy tiếng từ bản gộp ghép vào hình."""
    folder.mkdir()
    opts = {"outtmpl": str(folder / "%(id)s.%(ext)s"), "format": "b[acodec!=none]", "format_sort": ["+res", "+tbr"],
            "noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True, "restrictfilenames": True}
    try:
        with (ydl_cls or _ydl_cls())(opts) as y:
            y.extract_info(url, download=True)
        sound = next(p for p in folder.iterdir() if p.suffix.lower() in media.VIDEO_EXTS)
        out = folder / "ghep.mp4"
        r = media.run_tool(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(sound), "-map", "0:v:0",
                            "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", str(out)])
        if r.returncode or not out.is_file():
            raise RuntimeError(r.stderr[:200])
        return out
    except Exception as exc:  # noqa: BLE001 - vẫn giữ clip đã tải, báo để chủ kênh nghe lại
        logger.info("Không lấy được tiếng thật của %s: %s", url, exc)
        log("⚠ Chưa lấy được tiếng thật của clip này, tiếng hiện có thể chỉ là bài nhạc gắn kèm. Bỏ clip rồi tải lại nếu cần lời nói.")
        return video


def download(url: str, v: Video, *, slot: str = "", ydl_cls=None, log: Callable[[str], None],
             progress: Callable[[float], None] | None = None) -> dict:
    """Tải một link vào clips/. Link đã tải rồi thì trả file cũ."""
    url = (url or "").strip()
    if not re.match(r"^https?://", url):
        raise UserError("Chỉ tải được link web (https://…). Dán link video TikTok/YouTube.")
    kind, vid = kind_of(url)
    with _write_lock:
        for rel, s in _sources(v).items():
            if (s.get("url") == url or (vid and s.get("id") == vid)) and (v.folder / rel).is_file():
                return {"file": rel, "handle": s.get("handle", ""), "title": s.get("title", ""), "already": True}
    tmp = v.folder / TEMP / uuid.uuid4().hex[:8]
    tmp.mkdir(parents=True, exist_ok=True)
    opts = {"outtmpl": str(tmp / "%(id)s.%(ext)s"), "format": "bv*+ba/b", "format_sort": FORMAT_SORT,
            "merge_output_format": "mp4", "noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True,
            "restrictfilenames": True}
    if progress:
        def hook(d: dict) -> None:
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if d.get("status") == "downloading" and total:
                progress(min(1.0, float(d.get("downloaded_bytes") or 0) / float(total)))
        opts["progress_hooks"] = [hook]
    try:
        log(f"Đang tải {url}…")
        with (ydl_cls or _ydl_cls())(opts) as y:
            info = y.extract_info(url, download=True) or {}
        files = sorted((p for p in tmp.iterdir() if p.suffix.lower() in media.VIDEO_EXTS),
                       key=lambda p: p.stat().st_size, reverse=True)
        if not files:
            raise UserError("Không tải được video từ link này (có thể video riêng tư, đã xoá hoặc bị chặn vùng).")
        if kind == "tiktok" and any(f.get("vcodec") == "none" for f in info.get("requested_formats") or []):
            files[0] = _with_real_sound(url, files[0], tmp / "tieng", ydl_cls=ydl_cls, log=log)
        handle = handle_of(info, url)
        vid = str(info.get("id") or vid)
        page = str(info.get("webpage_url") or url).split("?")[0] if kind == "tiktok" else str(info.get("webpage_url") or url)
        with _write_lock:
            target = v.clips_dir / file_name(handle, slot, vid)
            n = 1
            while target.exists():
                n += 1
                target = v.clips_dir / file_name(handle, slot, f"{vid} ({n})")
            shutil.move(str(files[0]), target)
            rel = f"clips/{target.name}"
            data = _sources(v)
            data[rel] = {"url": page, "id": vid, "handle": handle, "slot": slot, "title": str(info.get("title") or ""),
                         "music": song_of(info), "at": time.strftime("%Y-%m-%d %H:%M")}
            write_json_atomic(v.folder / SOURCES, data)
        log(f"Đã tải {target.name}.")
        return {"file": rel, "handle": handle, "title": str(info.get("title") or ""), "already": False}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def peek(url: str, v: Video, *, ydl_cls=None) -> Path:
    """Bản nhẹ h264 của một video TikTok để xem trong app; tải một lần, giữ vài ngày."""
    kind, vid = kind_of(url)
    if kind != "tiktok":
        raise UserError("Chỉ xem trước được link video TikTok (https://www.tiktok.com/@…/video/…).")
    folder = v.folder / PEEK
    out = folder / f"{vid}.mp4"
    if out.is_file():
        return out
    folder.mkdir(parents=True, exist_ok=True)
    old = time.time() - PEEK_DAYS * 86400
    for p in folder.glob("*"):
        if p.is_file() and p.stat().st_mtime < old:
            p.unlink(missing_ok=True)
    tmp = folder / f"dang-tai-{uuid.uuid4().hex[:6]}"
    tmp.mkdir()
    opts = {"outtmpl": str(tmp / "%(id)s.%(ext)s"), "format": "b/bv*+ba", "format_sort": ["vcodec:h264", "res:1024"],
            "merge_output_format": "mp4", "noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True}
    try:
        with (ydl_cls or _ydl_cls())(opts) as y:
            y.extract_info(url.split("?")[0], download=True)
        files = sorted((p for p in tmp.iterdir() if p.suffix.lower() in media.VIDEO_EXTS),
                       key=lambda p: p.stat().st_size, reverse=True)
        if not files:
            raise UserError("Không lấy được video này để xem (có thể đã xoá hoặc riêng tư).")
        shutil.move(str(files[0]), out)
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _error_text(exc: Exception) -> str:
    if isinstance(exc, UserError):
        return str(exc)
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).replace("ERROR: ", "").strip()
    return f"Không tải được: {text[:300]}" if text else "Không tải được video từ link này."


class Fetcher:
    """Hàng việc tìm/tải chạy nền, theo từng video. `inline=True` chạy ngay (dùng trong test)."""

    def __init__(self, *, inline: bool = False, workers: int = 3):
        self.inline = inline
        self.pool = None if inline else ThreadPoolExecutor(max_workers=workers, thread_name_prefix="tai-clip")
        # Tìm chạy lần lượt từng ô (một cửa sổ TikTok, đỡ dồn AI); không chặn hàng tải.
        self.search_pool = None if inline else ThreadPoolExecutor(max_workers=1, thread_name_prefix="tim-clip")
        self.lock = threading.Lock()
        self.items: dict[str, list[dict]] = {}
        self.searching: dict[str, dict] = {}
        self.stops: dict[tuple, threading.Event] = {}  # ô đang tìm/chờ → cờ dừng

    def busy(self) -> bool:
        """Còn clip đang tải hoặc ô đang tìm/chờ tìm (tắt DClip lúc này sẽ làm đứt việc đó)."""
        with self.lock:
            return any(i.get("status") == "dang-tai" for items in self.items.values() for i in items) or any(
                s.get("status") == "dang-tim" for s in self.searching.values())

    def _run(self, fn: Callable[[], None]) -> None:
        if self.pool is None:
            fn()
        else:
            self.pool.submit(fn)

    @staticmethod
    def _key(v: Video) -> str:
        return str(v.folder)

    def state(self, v: Video) -> dict:
        saved = read_json(v.folder / SEARCHES) or {}
        with self.lock:
            live = {k[1]: dict(s) for k, s in self.searching.items() if k[0] == self._key(v)}
            downloads = [dict(i) for i in self.items.get(self._key(v), [])]
        searches = {**saved, **live}
        return {"searches": searches, "downloads": downloads, "left": len(self._left(v, searches, downloads))}

    @staticmethod
    def _left(v: Video, searches: dict, downloads: list[dict]) -> list[tuple[str, str]]:
        """(ô, link) của các clip đã tìm thấy mà chưa tải; clip nằm ở nhiều ô chỉ lấy một lần, clip tải lỗi được tải lại."""
        have = {str(s.get("id") or "") for rel, s in _sources(v).items() if (v.folder / rel).is_file()}
        have |= {kind_of(d["url"])[1] for d in downloads if d["status"] == "dang-tai"}
        out = []
        for slot, s in searches.items():
            for r in s.get("results") or []:
                vid = kind_of(r.get("url") or "")[1]
                if vid and vid not in have:
                    have.add(vid)
                    out.append((slot, r["url"]))
        return out

    def download_all(self, v: Video, *, ydl_cls=None) -> int:
        """Đưa mọi clip đã tìm thấy mà chưa tải vào hàng tải, trả số clip."""
        now = self.state(v)
        todo = self._left(v, now["searches"], now["downloads"])
        for slot, url in todo:
            self.download(v, url, slot="" if slot == "tu-do" else slot, ydl_cls=ydl_cls)
        return len(todo)

    def download(self, v: Video, url: str, *, slot: str = "", ydl_cls=None,
                 on_change: Callable[[dict], None] | None = None) -> dict:
        """Thêm một link vào hàng tải. `on_change(item)` được gọi khi tiến độ nhích ≥5% và khi xong/lỗi."""
        item = {"id": uuid.uuid4().hex[:8], "url": url.strip(), "slot": slot, "status": "dang-tai", "file": "",
                "handle": "", "title": "", "error": "", "percent": 0}

        def tell() -> None:
            if on_change:
                try:
                    with self.lock:
                        snap = dict(item)
                    on_change(snap)
                except Exception as exc:  # noqa: BLE001 - người nghe lỗi không làm hỏng việc tải
                    logger.info("Báo tiến độ lỗi: %s", exc)

        def progress(frac: float) -> None:
            pct = int(frac * 100)
            with self.lock:
                if pct - item["percent"] < 5:
                    return
                item["percent"] = pct
            tell()
        with self.lock:
            self.items.setdefault(self._key(v), []).insert(0, item)

        def work() -> None:
            try:
                out = download(url, v, slot=slot, ydl_cls=ydl_cls, log=lambda m: logger.info(m), progress=progress)
                update = {"status": "xong", "file": out["file"], "handle": out["handle"], "title": out["title"],
                          "already": out["already"], "percent": 100}
            except Exception as exc:  # noqa: BLE001 - lỗi nào cũng báo lên giao diện
                logger.info("Tải %s lỗi: %s", url, exc)
                update = {"status": "loi", "error": _error_text(exc)}
            with self.lock:
                item.update(update)
            tell()

        self._run(work)
        with self.lock:
            return dict(item)

    def working_in(self, folder: Path) -> bool:
        """Đang tìm hoặc tải clip cho video nằm trong thư mục này (thư mục video hoặc thư mục kênh)."""
        def inside(key: str) -> bool:
            return Path(key).is_relative_to(folder)

        with self.lock:
            return (any(inside(k[0]) and s.get("status") == "dang-tim" for k, s in self.searching.items())
                    or any(inside(k) and any(i.get("status") == "dang-tai" for i in items) for k, items in self.items.items()))

    def stop(self, v: Video) -> int:
        """Dừng mọi ô đang tìm hoặc đang chờ của video; ô đang tìm dừng trước bước gọi AI. Trả số ô đã dừng."""
        n = 0
        with self.lock:
            for key in [k for k, s in self.searching.items() if k[0] == self._key(v) and s.get("status") == "dang-tim"]:
                if ev := self.stops.pop(key, None):
                    ev.set()
                self.searching.pop(key, None)
                n += 1
        return n

    def search(self, v: Video, *, cfg: Config, slot: str, query: str, collect: Collect, describe: str = "",
               more: list[str] | None = None, hear: Hear | None = None,
               ask: AskFn | None = None, http: httpx.Client | None = None) -> dict:
        key = (self._key(v), slot)
        entry = {"status": "dang-tim", "query": query, "platform": "tiktok", "results": [], "error": "",
                 "step": "Đang chờ tới lượt (DClip tìm lần lượt từng ô)…"}
        with self.lock:
            if self.searching.get(key, {}).get("status") == "dang-tim":
                return dict(self.searching[key])
            self.searching[key] = entry
            stop = self.stops[key] = threading.Event()

        notes: list[str] = []

        def step(text: str) -> None:  # bước đang làm, app hiện ở ô đang tìm; đã bấm dừng thì thôi (trước khi gọi AI)
            if stop.is_set():
                raise _Stopped
            with self.lock:
                entry["step"] = text

        def work() -> None:
            if stop.is_set():
                return
            try:
                own = http is None
                client = http or httpx.Client()
                try:
                    results = find_tiktok([query, *(more or [])], cfg, describe=describe, topic=v.topic, log=notes.append,
                                          ask=ask, http=client, collect=collect, step=step, hear=hear,
                                          days=v.clip_days)
                finally:
                    if own:
                        client.close()
                done = {**entry, "status": "xong", "step": "", "results": results, "note": " ".join(notes),
                        "at": time.strftime("%Y-%m-%d %H:%M")}
                with _write_lock:
                    saved = read_json(v.folder / SEARCHES) or {}
                    saved[slot] = done
                    write_json_atomic(v.folder / SEARCHES, saved)
            except _Stopped:
                logger.info("Đã dừng tìm ô %s.", slot)
                return
            except Exception as exc:  # noqa: BLE001
                logger.warning("Tìm %r lỗi: %s", query, exc)
                done = {**entry, "status": "loi", "error": _error_text(exc).replace("Không tải được", "Không tìm được")}
            with self.lock:
                if stop.is_set():
                    return
                self.stops.pop(key, None)
                if done["status"] == "xong":
                    self.searching.pop(key, None)
                else:
                    self.searching[key] = done

        if self.search_pool is None:
            work()
        else:
            self.search_pool.submit(work)
        with self.lock:
            return dict(self.searching.get(key) or (read_json(v.folder / SEARCHES) or {}).get(slot) or entry)
