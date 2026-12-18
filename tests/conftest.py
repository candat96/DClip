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
