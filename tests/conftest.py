"""Cấu hình chung cho test: không AI thật, không mạng thật, dữ liệu trong thư mục tạm."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import respx

_AI_EXES = ("claude.exe", "claude.cmd", "claude", "agy.exe", "agy.cmd", "agy")


def _safe_path(path: str) -> str:
    keep = []
    for part in path.split(os.pathsep):
        if not part:
            continue
        if any((Path(part) / exe).is_file() for exe in _AI_EXES):
            continue
        keep.append(part)
    return os.pathsep.join(keep)


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    """Giấu claude/agy khỏi PATH, đặt LOCALAPPDATA vào thư mục tạm."""
    monkeypatch.setenv("PATH", _safe_path(os.environ.get("PATH", "")))
    local = tmp_path / "_localappdata"
    local.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    for name in ("AI33_API_KEY", "MINIMAX_API_KEY", "NINEROUTER_API_KEY", "YOUTUBE_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def net():
    """Chặn mọi request httpx chưa khai báo. Test cần mạng giả thì dùng `net.get(url).respond(...)`."""
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as router:
        yield router


@pytest.fixture
def root(tmp_path) -> Path:
    """Thư mục gốc app (nơi có config.yaml, .env) trong thư mục tạm."""
    r = tmp_path / "app root"
    r.mkdir()
    return r


@pytest.fixture
def cfg(root, tmp_path):
    """Config có data_dir là thư mục tạm có dấu và khoảng trắng."""
    from dclip.config import load_config, save_config

    data = tmp_path / "Dữ liệu DClip"
    return save_config(load_config(root), {"data_dir": str(data)})


def _ff(*args: str) -> None:
    import subprocess

    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True, timeout=120,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


@pytest.fixture(scope="session")
def sample_clips(tmp_path_factory) -> dict[str, Path]:
    """Clip mẫu tạo bằng ffmpeg: dọc có tiếng, ngang không tiếng, xoay 90°, webm 1 giây, thêm một clip 2 giây."""
    d = tmp_path_factory.mktemp("mau") / "Clip của tôi"
    d.mkdir()
    out = {
        "doc": d / "doc.mp4",
        "ngang": d / "ngang khong tieng.mp4",
        "xoay": d / "xoay.mp4",
        "ngan": d / "ngan.webm",
        "them": d / "video của tôi (1).mp4",
    }
    av = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast"]
    _ff("-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=30:duration=3", "-f", "lavfi", "-i",
        "sine=frequency=440:duration=3", *av, "-c:a", "aac", "-shortest", str(out["doc"]))
    _ff("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=3", *av, str(out["ngang"]))
    land = d / "_land.mp4"
    _ff("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=2", "-f", "lavfi", "-i",
        "sine=frequency=300:duration=2", *av, "-c:a", "aac", "-shortest", str(land))
    _ff("-display_rotation:v:0", "90", "-i", str(land), "-c", "copy", str(out["xoay"]))
    land.unlink()
    _ff("-f", "lavfi", "-i", "testsrc2=size=480x640:rate=30:duration=1", "-f", "lavfi", "-i",
        "sine=frequency=500:duration=1", "-c:v", "libvpx-vp9", "-deadline", "realtime", "-c:a", "libopus",
        "-shortest", str(out["ngan"]))
    _ff("-f", "lavfi", "-i", "testsrc=size=720x1280:rate=30:duration=2", "-f", "lavfi", "-i",
        "sine=frequency=600:duration=2", *av, "-c:a", "aac", "-shortest", str(out["them"]))
    return out
