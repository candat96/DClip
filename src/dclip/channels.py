"""Kênh: thông tin kênh (channel.json) và sổ phong cách (style.md)."""

from __future__ import annotations

import copy
import secrets
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from dclip.config import Config
from dclip.errors import UserError
from dclip.log import get_logger
from dclip.store import read_json, slugify, write_json_atomic

log = get_logger("channels")

DEFAULT_STYLE = Path(__file__).parent / "defaults" / "style.md"
DEFAULT_RIVALS = ["@usanewofone", "@PublicSignal2212", "UCIAOTahWMr-E_m866PSbubA", "@RepossessedAmerica"]
DEFAULT_DISCLAIMER = (
    "This video is for news commentary, educational and informational purposes only. "
    "It is based on publicly available reports and public posts. "
    "It is not financial or legal advice."
)
DEFAULT_VOICE = {"provider": "ai33", "voice_id": "edge_en-US-AndrewNeural", "speed": 1.15}
DEFAULT_BRAND = {"accent": "#F5C518", "font": "Segoe UI", "freeze": "dim"}  # freeze: dim (tối đi) | mono (đen trắng)


@dataclass
class Channel:
    id: str
    name: str
    slug: str
    folder: Path
    voice: dict = field(default_factory=lambda: copy.deepcopy(DEFAULT_VOICE))
    brand: dict = field(default_factory=lambda: copy.deepcopy(DEFAULT_BRAND))
    rivals: list[str] = field(default_factory=lambda: list(DEFAULT_RIVALS))
    target_minutes: list[int] = field(default_factory=lambda: [16, 20])
    disclaimer: str = DEFAULT_DISCLAIMER
    stop_after: list[str] = field(default_factory=lambda: ["outline", "edit"])
    niche: str = ""  # kênh làm về chủ đề gì (chủ kênh viết tiếng Việt hay tiếng Anh đều được)
    created: str = ""

    @property
    def style_path(self) -> Path:
        return self.folder / "style.md"

    @property
    def trash(self) -> Path:
        return self.folder / ".da-xoa"

    def style(self) -> str:
        try:
            return self.style_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return DEFAULT_STYLE.read_text(encoding="utf-8")

    def ai_style(self) -> str:
        """Sổ phong cách AI đọc: chủ đề riêng của kênh (nếu có) đứng đầu, rồi tới style.md."""
        if not self.niche:
            return self.style()
        return ("# This channel's niche\n\nWritten by the owner, maybe in Vietnamese; it wins over anything below. "
                "Every topic, clip and line stays inside it. Your output language does not change.\n\n"
                f"{self.niche}\n\n" + self.style())

    def to_json(self) -> dict:
        data = asdict(self)
        data.pop("folder")
        return data


def _channels_dir(cfg: Config) -> Path:
    return cfg.data_dir() / "kenh"


def _from_json(data: dict, folder: Path) -> Channel:
    base = Channel(id=str(data["id"]), name=str(data["name"]), slug=folder.name, folder=folder)
    for key in ("voice", "brand"):
        merged = getattr(base, key)
        merged.update(data.get(key) or {})
    for key in ("rivals", "target_minutes", "disclaimer", "stop_after", "niche", "created"):
        if key in data:
            setattr(base, key, data[key])
    return base


def list_channels(cfg: Config) -> list[Channel]:
    root = _channels_dir(cfg)
    out: list[Channel] = []
    if not root.is_dir():
        return out
    for folder in sorted(root.iterdir()):
        path = folder / "channel.json"
        if not path.is_file():
            continue
        try:
            out.append(_from_json(read_json(path), folder))
        except (ValueError, KeyError, TypeError) as exc:
            log.warning("Bỏ qua kênh hỏng %s: %s", folder, exc)
    return sorted(out, key=lambda c: c.name.lower())


def create_channel(cfg: Config, name: str, *, niche: str = "") -> Channel:
    name = (name or "").strip()
    if not name:
        raise UserError("Nhập tên kênh.")
    root = _channels_dir(cfg)
    base = slugify(name)
    slug, n = base, 1
    while (root / slug).exists():
        n += 1
        slug = f"{base}-{n}"
    folder = root / slug
    folder.mkdir(parents=True)
    ch = Channel(id=secrets.token_hex(4), name=name, slug=slug, folder=folder, niche=(niche or "").strip(),
                 created=datetime.now().isoformat(timespec="seconds"))
    shutil.copyfile(DEFAULT_STYLE, ch.style_path)
    (folder / "video").mkdir()
    save_channel(ch)
    return ch


def load_channel(cfg: Config, channel_id: str) -> Channel:
    for ch in list_channels(cfg):
        if ch.id == channel_id:
            return ch
    raise UserError("Không tìm thấy kênh này. Có thể thư mục kênh đã bị xoá hay đổi chỗ.")


def save_channel(ch: Channel) -> None:
    write_json_atomic(ch.folder / "channel.json", ch.to_json())
