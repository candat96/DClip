"""📦 Gói báo lỗi: một file zip gồm nhật ký và trạng thái, để người không biết code gửi cho người hỗ trợ.

Không bao giờ có .env; mọi giá trị khoá lỡ nằm trong nhật ký đều bị che.
"""

from __future__ import annotations

import platform
import sys
import time
import zipfile
from pathlib import Path

from dclip import __version__, machine
from dclip.config import Config
from dclip.errors import scrub
from dclip.videos import STEP_NAMES, STEPS, Video, read_state

FOLDER = "bao-loi"
TAIL = 400_000  # số chữ cuối của mỗi nhật ký
RUN_LOGS = 10
VIDEO_FILES = ("video.json", "state.json", "outline.json", "edit.json", "soat.json", "capcut.json", "xem-thu.json",
               "clips/index.json", "voice/index.json")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")[-TAIL:]


def _summary(cfg: Config, v: Video | None) -> str:
    lines = [f"DClip {__version__}", f"Lúc: {time.strftime('%Y-%m-%d %H:%M:%S')}",
             f"Windows: {platform.platform()}", f"Python: {sys.version.split()[0]}", "", "Kiểm tra máy:"]
    lines += [f"- {r['name']}: {'có' if r['ok'] else 'THIẾU'} ({r['detail']})" for r in machine.check(cfg)]
    if v is not None:
        lines += ["", f"Video: {v.id}"]
        steps = read_state(v)["steps"]
        for s in STEPS:
            st = steps[s]
            lines.append(f"- {STEP_NAMES[s]}: {st['status']} {st.get('error') or st.get('why') or ''}".rstrip())
    return "\n".join(lines) + "\n"


def make_report(cfg: Config, v: Video | None = None) -> Path:
    """Tạo file zip trong thư mục dữ liệu. Trả đường dẫn."""
    folder = cfg.data_dir() / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"DClip-bao-loi-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    files: dict[str, Path] = {"app.log": cfg.data_dir() / "log" / "app.log"}
    if v is not None:
        files.update({f"video/{name.replace('/', '-')}": v.path(name) for name in VIDEO_FILES})
        logs = sorted((v.folder / "log").glob("*.log"), key=lambda p: p.stat().st_mtime)[-RUN_LOGS:]
        files.update({f"nhat-ky/{p.name}": p for p in logs})
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("thong-tin.txt", scrub(_summary(cfg, v), cfg))
        for name, path in files.items():
            if path.is_file():
                z.writestr(name, scrub(_text(path), cfg))
    return out
