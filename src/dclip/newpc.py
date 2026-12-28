"""Chuẩn bị máy mới khi chạy từ bản tải trên GitHub (`python -m dclip setup`, do Cai-dat.cmd gọi).

Chép bộ skill vào chỗ Claude và Antigravity tìm, chọn thư mục dữ liệu, đặt sẵn một kênh trống.
Chạy lại bao nhiêu lần cũng được: kênh, dữ liệu và skill bạn tự sửa thì giữ nguyên.
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import secrets
import shutil
from datetime import datetime
from pathlib import Path

from dclip.config import Config, load_config, save_config
from dclip.store import read_json, write_json_atomic

SKILL_HOMES = {"claude": (".claude", "skills"), "antigravity": (".gemini", "config", "skills")}
RECORD = ".dclip-skill.json"  # dấu các bản skill app đã chép, để biết skill nào người dùng tự sửa
FIXED_DRIVE = 3  # GetDriveTypeW: ổ cứng gắn trong


def skill_hash(folder: Path) -> str:
    """Dấu nhận nội dung một skill; bỏ qua kiểu xuống dòng để bản Git tải về vẫn khớp."""
    h = hashlib.sha256()
    for f in sorted(p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        h.update(f.relative_to(folder).as_posix().encode() + b"\0" + f.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def install_skills(source: Path, home: Path) -> dict[str, list[str]]:
    """Chép skill máy chưa có và cập nhật skill cũ do app đặt. Skill người dùng tự sửa thì giữ nguyên.
    Trả về tên các skill vừa chép cho từng AI. `ban-cu.json` ghi dấu các bản từng phát hành trước khi app có sổ."""
    known = read_json(source / "ban-cu.json") or {}
    changed: dict[str, list[str]] = {}
    for ai, rest in SKILL_HOMES.items():
        target = home.joinpath(*rest)
        records = read_json(target / RECORD) or {}
        changed[ai] = []
        for note in sorted(source.glob("*/SKILL.md")):
            skill, there, new = note.parent, target / note.parent.name, skill_hash(note.parent)
            old = skill_hash(there) if there.exists() else None
            if old != new:
                if old and old not in {records.get(skill.name), *known.get(skill.name, [])}:
                    continue
                if old:
                    shutil.rmtree(there)
                shutil.copytree(skill, there, ignore=shutil.ignore_patterns("__pycache__"))
                changed[ai].append(skill.name)
            records[skill.name] = new
        if records:
            write_json_atomic(target / RECORD, records)
    return changed


def free_space() -> dict[str, int]:
    """Chỗ trống của các ổ cứng trong máy (bỏ USB, ổ mạng, ổ đĩa)."""
    out = {}
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        root = f"{letter}:/"
        if ctypes.windll.kernel32.GetDriveTypeW(f"{letter}:\\") == FIXED_DRIVE:
            try:
                out[root] = shutil.disk_usage(root).free
            except OSError:
                continue
    return out


def pick_data_dir(free: dict[str, int], home: Path) -> Path:
    """Ổ nhiều chỗ trống nhất; là ổ C thì để trong thư mục người dùng (gốc ổ C có máy không cho ghi)."""
    best = max(free, key=free.get, default="C:/")
    return home / "DClip-data" if best.upper().startswith("C:") else Path(best) / "DClip-data"


def seed_channel(cfg: Config, template: Path) -> bool:
    """Đặt sẵn một kênh trống nếu máy chưa có kênh nào."""
    channels = cfg.data_dir() / "kenh"
    if any(channels.glob("*/channel.json")) or not (template / "channel.json").is_file():
        return False
    folder = channels / "kenh-moi"
    (folder / "video").mkdir(parents=True, exist_ok=True)
    data = {**read_json(template / "channel.json"), "id": secrets.token_hex(4), "slug": folder.name,
            "created": datetime.now().isoformat(timespec="seconds")}
    shutil.copyfile(template / "style.md", folder / "style.md")
    write_json_atomic(folder / "channel.json", data)
    return True


def prepare(root: Path, *, home: Path | None = None, data: Path | None = None) -> list[str]:
    """Làm mọi việc chuẩn bị, trả về các dòng báo cho người dùng."""
    home = home or Path(os.environ.get("USERPROFILE") or Path.home())
    if not (root / "config.yaml").exists():
        save_config(load_config(root), {"data_dir": (data or pick_data_dir(free_space(), home)).as_posix()})
    cfg = load_config(root)
    seeded = seed_channel(cfg, root / "kenh-mau")
    added = install_skills(root / "skill", home)
    return [f"Thư mục dữ liệu: {cfg.data_dir()}",
            "Đã đặt sẵn kênh trống “Kênh mới”, đổi tên ở trang Kênh." if seeded else "Giữ nguyên các kênh đang có.",
            f"Skill: thêm hoặc cập nhật {len(added['claude'])} cho Claude, {len(added['antigravity'])} cho Antigravity "
            "(skill bạn tự sửa thì giữ)."]


def report(cfg: Config) -> list[str]:
    """Máy còn thiếu gì, cách cài từng thứ."""
    from dclip.machine import check

    missing = [r for r in check(cfg) if not r["ok"]]
    if not missing:
        return ["Máy đã đủ mọi thứ."]
    return ["Còn thiếu (xem lại ở Cài đặt → Kiểm tra máy):"] + [f"  - {r['name']}: {r['fix']}" for r in missing]
