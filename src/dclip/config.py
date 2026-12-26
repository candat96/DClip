"""Cấu hình app: config.yaml (mặc định nằm trong code) và .env (khoá dịch vụ)."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from dclip.errors import MissingKey, UserError
from dclip.store import write_text_atomic

ENGINES = ("claude", "antigravity", "local")

DEFAULTS: dict[str, Any] = {
    "data_dir": "E:/DClip-data",
    "port": 8790,
    "ai": {
        "engine_by_step": {"outline": "claude", "inspect": "antigravity", "edit": "claude", "rewrite": "claude",
                           "topic": "claude", "review": "claude", "publish": "claude"},
        "model_by_engine": {"claude": "", "antigravity": "", "local": ""},
        "local": {"url": "http://127.0.0.1:11434", "model": "", "vision_model": ""},
        "fallback_on_quota": True,
        "timeout_seconds": 900,
        "inspect_batch": 4,
    },
    "whisper": {"model": "small.en", "device": "auto"},
    "capcut": {"draft_root": ""},
    "tiktok": {"browser": "edge",  # nút Mở TikTok. edge, chrome: trình duyệt hằng ngày; dclip: cửa sổ riêng có nút ⤓
               "search": "edge"},  # AI tìm: cửa sổ riêng của DClip chạy bằng Edge hay Chrome
}

KEY_HELP = {
    "AI33_API_KEY": "Chưa có khoá ai33. Lấy khoá ở https://ai33.pro (mục API Key) rồi dán vào trang Cài đặt.",
    "MINIMAX_API_KEY": "Chưa có khoá MiniMax. Lấy khoá ở https://platform.minimax.io (API Keys) rồi dán vào trang Cài đặt.",
    "MINIMAX_GROUP_ID": "Chưa có Group ID của MiniMax. Xem ở https://platform.minimax.io (Account) rồi dán vào trang Cài đặt.",
    "LOCAL_AI_KEY": "Chưa có khoá AI nội bộ. Máy chủ AI của bạn có đòi khoá thì dán vào trang Cài đặt.",
    "NINEROUTER_API_KEY": "Chưa có khoá 9Router. Lấy khoá trên trang 9Router rồi dán vào trang Cài đặt.",
    "PIXABAY_API_KEY": "Chưa có khoá Pixabay (ảnh minh hoạ miễn phí). Đăng nhập rồi chép khoá ở https://pixabay.com/api/docs, dán vào trang Cài đặt.",
    "YOUTUBE_API_KEY": "Chưa có khoá YouTube Data API. Tạo ở https://console.cloud.google.com (APIs & Services → Credentials) rồi dán vào trang Cài đặt.",
}
KNOWN_KEYS = tuple(KEY_HELP)
_NAME = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")


def deep_merge(base: dict, over: dict) -> dict:
    """Gộp sâu `over` vào bản sao của `base`."""
    out = copy.deepcopy(base)
    for key, value in (over or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _read_yaml(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise UserError(f"File {path.name} viết sai cú pháp: {exc}. Sửa lại hoặc xoá file để dùng mặc định.") from exc
    if not isinstance(data, dict):
        raise UserError(f"File {path.name} phải là bảng khoá: giá trị. Xoá file để dùng mặc định.")
    return data


def read_env(path: Path) -> dict[str, str]:
    """Đọc .env dạng TÊN=giá trị, bỏ dòng trống và dòng #."""
    out: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[name.strip()] = value
    return out


@dataclass
class Config:
    root: Path
    raw: dict
    env: dict[str, str] = field(default_factory=dict, repr=False)

    def __repr__(self) -> str:
        return f"Config(root={self.root!r})"

    def data_dir(self) -> Path:
        return Path(self.raw["data_dir"])

    def secret(self, name: str) -> str:
        value = self.env.get(name, "").strip()
        if not value:
            raise MissingKey(KEY_HELP.get(name, f"Chưa có khoá {name}. Dán khoá vào trang Cài đặt."))
        return value

    def has_secret(self, name: str) -> bool:
        return bool(self.env.get(name, "").strip())

    def engine_for(self, step: str) -> str:
        steps = self.raw["ai"]["engine_by_step"]
        engine = steps.get(step) or steps.get("outline", "claude")
        return engine if engine in ENGINES else "claude"

    def local_ai(self) -> dict:
        """Địa chỉ, mô hình và khoá (nếu có) của AI nội bộ."""
        local = self.raw["ai"].get("local") or {}
        return {**{k: str(local.get(k) or "").strip() for k in ("url", "model", "vision_model")},
                "key": self.env.get("LOCAL_AI_KEY", "").strip()}

    def model_for(self, engine: str) -> str:
        return self.raw["ai"].get("model_by_engine", {}).get(engine, "") or ""


def _drive_exists(path: Path) -> bool:
    return not path.anchor or Path(path.anchor).exists()


def load_config(root: Path) -> Config:
    root = Path(root)
    local = _read_yaml(root / "config.yaml")
    raw = deep_merge(DEFAULTS, local)
    if not local.get("data_dir") and not _drive_exists(Path(raw["data_dir"])):
        raw["data_dir"] = (Path.home() / "DClip-data").as_posix()  # máy khác không có ổ E
    return Config(root=root, raw=raw, env=read_env(root / ".env"))


def save_config(cfg: Config, patch: dict) -> Config:
    """Gộp sâu `patch` vào config.yaml (chỉ phần chủ kênh đã đổi) rồi đọc lại."""
    path = cfg.root / "config.yaml"
    local = deep_merge(_read_yaml(path), patch)
    write_text_atomic(path, yaml.safe_dump(local, allow_unicode=True, sort_keys=False))
    return load_config(cfg.root)


def set_secret(root: Path, name: str, value: str) -> None:
    """Đặt một khoá trong .env, giữ nguyên các dòng khác. Không in giá trị ra đâu cả."""
    if not _NAME.match(name or ""):
        raise UserError("Tên khoá chỉ gồm chữ in hoa, số và dấu gạch dưới.")
    value = (value or "").strip()
    if "\n" in value or "\r" in value:
        raise UserError("Khoá không được có xuống dòng. Dán lại đúng một dòng.")
    path = Path(root) / ".env"
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        lines = []
    out, done = [], False
    for line in lines:
        if line.split("=", 1)[0].strip() == name and "=" in line and not line.lstrip().startswith("#"):
            if not done:
                out.append(f"{name}={value}")
                done = True
            continue
        out.append(line)
    if not done:
        out.append(f"{name}={value}")
    write_text_atomic(path, "\n".join(out) + "\n")
