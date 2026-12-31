"""Video của một kênh: thư mục, video.json, state.json (trạng thái từng bước)."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from dclip import looks
from dclip.channels import Channel
from dclip.errors import UserError
from dclip.log import get_logger
from dclip.store import read_json, slugify, write_json_atomic

log = get_logger("videos")

STEPS = ("outline", "clips", "edit", "voice", "capcut")
STATUSES = ("chua-chay", "dang-chay", "xong", "loi", "cho-ban", "can-chay-lai", "da-dung")
STEP_NAMES = {"outline": "Dàn ý", "clips": "Nhận clip", "edit": "Bảng dựng", "voice": "Giọng", "capcut": "CapCut"}

VOICE_MODES = ("", "tts", "segments")  # "": theo kênh; tts: giọng AI; segments: chủ kênh tải từng đoạn
CLIP_DAYS = (0, 7, 30, 90)  # AI tìm TikTok chỉ lấy video đăng trong chừng này ngày; 0: mọi lúc
_STATE_LOCK = threading.Lock()


@dataclass
class Video:
    id: str
    channel: Channel
    folder: Path
    topic: str
    links: list[str] = field(default_factory=list)
    notes: str = ""
    created: str = ""
    auto: bool = False  # AI làm từ A–Z: tự chọn chủ đề, không dừng chờ duyệt
    voice_mode: str = ""
    hint: str = ""  # hướng chủ đề chủ kênh gợi ý cho AI (video tự động)
    title: str = ""  # tiêu đề YouTube chủ kênh đã có (giữ làm tiêu đề số 1 ở thẻ Đăng)
    rival: str = ""  # link video YouTube của kênh khác làm mẫu: AI phân tích rồi chọn chủ đề tương tự
    same: bool = False  # làm đúng chủ đề và mạch kể của video mẫu, AI không đổi sang chủ đề khác
    posted: str = ""  # lúc chủ kênh đánh dấu đã đăng lên YouTube; rỗng là chưa đăng
    clip_days: int = 0  # AI tìm TikTok chỉ lấy video đăng trong chừng này ngày; 0 là mọi lúc
    look: str = ""  # kiểu dựng (looks.py); rỗng: video cũ, kiểu Ảnh nổi

    @property
    def clips_dir(self) -> Path:
        return self.folder / "clips"

    def path(self, name: str) -> Path:
        return self.folder / name

    def to_json(self) -> dict:
        return {"id": self.id, "channel": self.channel.id, "topic": self.topic, "links": self.links,
                "notes": self.notes, "created": self.created, "auto": self.auto, "voice_mode": self.voice_mode,
                "hint": self.hint, "title": self.title, "rival": self.rival, "posted": self.posted,
                "clip_days": self.clip_days, "look": self.look, "same": self.same}


def _videos_dir(ch: Channel) -> Path:
    return ch.folder / "video"


def _empty_state() -> dict:
    return {"steps": {s: {"status": "chua-chay", "at": "", "error": "", "why": ""} for s in STEPS}}


def youtube_link(text: str) -> tuple[str, str]:
    """(link video YouTube chuẩn, phần chữ còn lại); không có link thì ("", chữ ban đầu)."""
    from dclip.fetch import kind_of

    for word in (text or "").split():
        kind, vid = kind_of(word if "://" in word else f"https://{word}")
        if kind == "youtube":
            return f"https://www.youtube.com/watch?v={vid}", " ".join(w for w in text.split() if w != word)
    return "", (text or "").strip()


def create_video(ch: Channel, topic: str, links: list[str], notes: str, *, today: date, auto: bool = False,
                 voice_mode: str = "", hint: str = "", title: str = "", rival: str = "", look: str = "",
                 same: bool = False) -> Video:
    if look:
        looks.check(look)
    if rival.strip():
        rival, _ = youtube_link(rival)
        if not rival:
            raise UserError("Dán link một video YouTube, dạng https://www.youtube.com/watch?v=…")
    elif youtube_link(topic)[0]:  # dán nhầm link vào ô chủ đề hay ô gợi ý thì vẫn hiểu
        rival, rest = youtube_link(topic)
        topic, hint = "", hint or rest
    elif youtube_link(hint)[0]:
        rival, hint = youtube_link(hint)
    title = (title or "").strip()
    topic = (topic or "").strip() or title
    if not topic and not auto and not rival:
        raise UserError("Nhập chủ đề video.")
    if voice_mode not in VOICE_MODES:
        raise UserError("Cách đọc giọng không hợp lệ.")
    root = _videos_dir(ch)
    base = f"{today:%Y%m%d}-{slugify(topic, 40) if topic else 'theo-link' if rival else 'a-z'}"
    vid, n = base, 1
    while (root / vid).exists():
        n += 1
        vid = f"{base}-{n}"
    folder = root / vid
    (folder / "clips").mkdir(parents=True)
    v = Video(id=vid, channel=ch, folder=folder, topic=topic,
              links=[s.strip() for s in links if s and s.strip()], notes=notes or "",
              created=datetime.now().isoformat(timespec="seconds"), auto=bool(auto), voice_mode=voice_mode,
              hint=(hint or "").strip(), title=title, rival=rival, look=look, same=bool(same and rival))
    write_json_atomic(folder / "video.json", v.to_json())
    write_json_atomic(folder / "state.json", _empty_state())
    return v


def _load(ch: Channel, folder: Path) -> Video:
    data = read_json(folder / "video.json")
    return Video(id=folder.name, channel=ch, folder=folder, topic=data.get("topic", ""),
                 links=list(data.get("links") or []), notes=data.get("notes", ""), created=data.get("created", ""),
                 auto=bool(data.get("auto", False)), voice_mode=str(data.get("voice_mode") or ""),
                 hint=str(data.get("hint") or ""), title=str(data.get("title") or ""),
                 rival=str(data.get("rival") or ""), posted=str(data.get("posted") or ""),
                 clip_days=int(data.get("clip_days") or 0), look=str(data.get("look") or ""),
                 same=bool(data.get("same", False)))


def list_videos(ch: Channel) -> list[Video]:
    root = _videos_dir(ch)
    out: list[Video] = []
    if not root.is_dir():
        return out
    for folder in root.iterdir():
        if (folder / "video.json").is_file():
            try:
                out.append(_load(ch, folder))
            except (ValueError, TypeError, AttributeError) as exc:
                log.warning("Bỏ qua video hỏng %s: %s", folder, exc)
    return sorted(out, key=lambda v: (v.id[:8], v.created), reverse=True)


def load_video(ch: Channel, video_id: str) -> Video:
    folder = _videos_dir(ch) / video_id
    if "/" in video_id or "\\" in video_id or ".." in video_id or not (folder / "video.json").is_file():
        raise UserError("Không tìm thấy video này trong kênh.")
    return _load(ch, folder)


def stops_after(v: Video, step: str) -> bool:
    """Dừng chờ chủ kênh sau bước này? Video AI làm từ A–Z thì không dừng."""
    return step in v.channel.stop_after and not v.auto


def save_video(v: Video) -> None:
    write_json_atomic(v.folder / "video.json", v.to_json())


def read_state(v: Video) -> dict:
    state = read_json(v.folder / "state.json") or _empty_state()
    for s in STEPS:
        state.setdefault("steps", {}).setdefault(s, {"status": "chua-chay", "at": "", "error": "", "why": ""})
    return state


def set_step(v: Video, step: str, status: str, *, error: str = "", why: str = "") -> dict:
    """Đặt trạng thái một bước. Bắt đầu chạy lại bước i → mọi bước sau đang `xong` thành `can-chay-lai`."""
    if step not in STEPS:
        raise UserError(f"Không có bước '{step}'.")
    if status not in STATUSES:
        raise UserError(f"Trạng thái '{status}' không hợp lệ.")
    with _STATE_LOCK:
        state = read_state(v)
        state["steps"][step] = {"status": status, "at": datetime.now().isoformat(timespec="seconds"),
                                "error": error, "why": why}
        if status == "dang-chay":
            for later in STEPS[STEPS.index(step) + 1:]:
                if state["steps"][later]["status"] == "xong":
                    state["steps"][later]["status"] = "can-chay-lai"
        write_json_atomic(v.folder / "state.json", state)
        return state


def mark_later_stale(v: Video, step: str) -> dict:
    """Dữ liệu của `step` vừa đổi tay → mọi bước sau đang `xong` thành `can-chay-lai`."""
    if step not in STEPS:
        raise UserError(f"Không có bước '{step}'.")
    with _STATE_LOCK:
        state = read_state(v)
        for later in STEPS[STEPS.index(step) + 1:]:
            if state["steps"][later]["status"] == "xong":
                state["steps"][later]["status"] = "can-chay-lai"
        write_json_atomic(v.folder / "state.json", state)
        return state
