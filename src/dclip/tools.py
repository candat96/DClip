"""Công cụ bộ cài mang theo (thư mục `tools` cạnh thư mục Python của bản cài): ffmpeg và mô hình chép lời.

Bản chạy từ mã nguồn không có thư mục này: dùng ffmpeg trên PATH và mô hình trong bộ đệm của máy như cũ.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def tools_dir() -> Path:
    return Path(sys.prefix).resolve().parent / "tools"


def use_bundled(environ=None, *, folder: Path | None = None) -> None:
    """Đưa ffmpeg kèm theo lên đầu PATH; thêm vào cuối PATH chỗ `claude` và `agy` hay được cài
    (trình cài của chúng không phải lúc nào cũng thêm vào PATH của Windows)."""
    environ = os.environ if environ is None else environ
    folder = tools_dir() if folder is None else folder
    parts = [p for p in environ.get("PATH", "").split(os.pathsep) if p]
    ffmpeg = str(folder / "ffmpeg")
    if Path(ffmpeg).is_dir():
        parts = [ffmpeg] + [p for p in parts if p != ffmpeg]
    for base, rest in (("USERPROFILE", (".local", "bin")), ("LOCALAPPDATA", ("agy", "bin"))):
        if environ.get(base):
            extra = Path(environ[base]).joinpath(*rest)
            if extra.is_dir() and str(extra) not in parts:
                parts.append(str(extra))
    environ["PATH"] = os.pathsep.join(parts)


def whisper_model(name: str, *, folder: Path | None = None) -> str:
    """Đường dẫn mô hình chép lời kèm theo; không có thì trả lại tên để faster-whisper tự tìm hoặc tải."""
    path = (tools_dir() if folder is None else folder) / "whisper" / name
    return str(path) if (path / "model.bin").is_file() else name
