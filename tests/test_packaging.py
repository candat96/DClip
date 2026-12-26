"""Bộ cài: công cụ kèm theo, thư mục dữ liệu trên máy khác, tự kiểm máy, không lọt khoá/dữ liệu riêng."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

from dclip import machine, tools
from dclip.config import load_config, save_config

ROOT = Path(__file__).resolve().parent.parent


def _build():
    spec = importlib.util.spec_from_file_location("build_setup", ROOT / "dong-goi" / "build_setup.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_bundled_ffmpeg_goes_first_and_ai_folders_last(tmp_path):
    (tmp_path / "tools" / "ffmpeg").mkdir(parents=True)
    local = tmp_path / "home" / ".local" / "bin"
    local.mkdir(parents=True)
    env = {"PATH": "C:\\cu", "USERPROFILE": str(tmp_path / "home"), "LOCALAPPDATA": str(tmp_path / "khong-co")}
    tools.use_bundled(env, folder=tmp_path / "tools")
    assert env["PATH"].split(os.pathsep) == [str(tmp_path / "tools" / "ffmpeg"), "C:\\cu", str(local)]
    tools.use_bundled(env, folder=tmp_path / "tools")  # gọi lại không thêm trùng
    assert env["PATH"].split(os.pathsep).count(str(tmp_path / "tools" / "ffmpeg")) == 1


def test_whisper_uses_the_bundled_model_folder(tmp_path):
    model = tmp_path / "whisper" / "small.en"
    model.mkdir(parents=True)
    assert tools.whisper_model("small.en", folder=tmp_path) == "small.en"  # chưa đủ file thì để tự tải
    (model / "model.bin").write_bytes(b"x")
    assert tools.whisper_model("small.en", folder=tmp_path) == str(model)
    assert tools.whisper_model("medium.en", folder=tmp_path) == "medium.en"


def test_data_dir_falls_back_to_home_when_the_default_drive_is_missing(tmp_path, monkeypatch):
    from dclip import config

    monkeypatch.setitem(config.DEFAULTS, "data_dir", "Q:/DClip-data")
    monkeypatch.setattr(config, "_drive_exists", lambda p: False)
    cfg = load_config(tmp_path)
    assert cfg.data_dir() == Path.home() / "DClip-data"
    cfg = save_config(cfg, {"data_dir": "Q:/chon-tay"})  # chủ kênh tự chọn thì giữ nguyên
    assert cfg.data_dir() == Path("Q:/chon-tay")


def _check(cfg, have=(), capcut=None):
    rows = machine.check(cfg, which=lambda n: n if n in have else None, capcut=lambda: capcut,
                         browser=lambda: Path("chrome.exe"), model_ready=lambda name: True)
    return {r["id"]: r for r in rows}


def test_machine_check_says_what_is_missing_and_how_to_fix(cfg):
    rows = _check(cfg, have=("ffmpeg", "ffprobe", "claude"))
    assert rows["ffmpeg"]["ok"] and rows["claude"]["ok"] and rows["browser"]["ok"] and rows["whisper"]["ok"]
    assert not rows["agy"]["ok"] and "Dùng Claude cho mọi việc" in rows["agy"]["fix"]
    assert "`irm https://claude.ai/install.ps1 | iex`" in _check(cfg)["claude"]["fix"]  # chép đúng nguyên lệnh
    assert not rows["capcut"]["ok"] and "mở" in rows["capcut"]["fix"]
    assert not rows["voice"]["ok"]


def test_machine_check_does_not_need_agy_when_no_step_uses_it(cfg):
    steps = {k: "claude" for k in cfg.raw["ai"]["engine_by_step"]}
    cfg = save_config(cfg, {"ai": {"engine_by_step": steps}})
    assert "agy" not in _check(cfg, have=("claude",))


def test_audit_refuses_keys_config_and_channel_data(tmp_path):
    build = _build()
    (tmp_path / "python").mkdir()
    (tmp_path / "python" / "a.py").write_text("x = 1", encoding="utf-8")
    build.audit(tmp_path)
    for bad in (".env", "config.yaml", "kenh/k/channel.json", "python/clip.mp4"):
        path = tmp_path / bad
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
        with pytest.raises(RuntimeError):
            build.audit(tmp_path)
        path.unlink()
        if bad.startswith("kenh"):
            path.parent.rmdir()
            path.parent.parent.rmdir()



def test_commands_print_vietnamese_on_a_cp1252_console(tmp_path, monkeypatch):
    import io
    import sys

    import uvicorn

    from dclip.__main__ import main

    save_config(load_config(tmp_path), {"data_dir": str(tmp_path / "du-lieu")})
    monkeypatch.setenv("PATH", os.environ["PATH"])
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="cp1252"))
    assert main(["serve", "--root", str(tmp_path), "--port", "8899"]) == 0


def test_channels_travel_beside_the_setup_without_trash_or_logs(tmp_path):
    ch = tmp_path / "data" / "kenh" / "kenh-a"
    for name in ("channel.json", "style.md", "video/v1/outline.json", "video/v1/log/a.log", ".da-xoa/cu/x.json"):
        (ch / name).parent.mkdir(parents=True, exist_ok=True)
        (ch / name).write_text("{}", encoding="utf-8")
    (tmp_path / "data" / "kenh" / "khong-phai-kenh").mkdir()
    out = tmp_path / "ra"
    (out / "kenh" / "kenh-cu").mkdir(parents=True)
    assert _build().pack_channels(tmp_path / "data", out) == ["kenh-a"]
    files = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    assert files == ["kenh/kenh-a/channel.json", "kenh/kenh-a/style.md", "kenh/kenh-a/video/v1/outline.json"]


def test_youtube_skills_travel_whole_without_caches(tmp_path):
    home = tmp_path / "skills"
    for name in ("yt-a/SKILL.md", "yt-a/scripts/a.py", "yt-a/__pycache__/a.pyc", "yt-hong/ghi-chu.md", "khac/SKILL.md"):
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text("x", encoding="utf-8")
    out = tmp_path / "ra"
    assert _build().pack_skills(home, out) == ["yt-a"]
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == ["yt-a/SKILL.md", "yt-a/scripts/a.py"]


def test_build_stops_when_there_are_no_skills(tmp_path):
    with pytest.raises(RuntimeError, match="skill"):
        _build().pack_skills(tmp_path / "khong-co", tmp_path / "ra")


def test_setup_puts_skills_where_claude_and_antigravity_look():
    text = (ROOT / "dong-goi" / "DClip.iss").read_text(encoding="utf-8-sig")
    lines = [row for row in text.splitlines() if row.startswith("Source:") and "\\skill\\*" in row]
    assert len(lines) == 2
    for folder, row in zip(("\\.claude\\skills", "\\.gemini\\config\\skills"), lines):
        assert folder in row and "onlyifdoesntexist" in row and "uninsneveruninstall" in row  # không đè skill máy đó đã có


def test_new_channel_takes_the_model_setup_but_no_videos_name_or_niche(cfg, tmp_path):
    from dclip.channels import create_channel, list_channels, save_channel

    model = create_channel(cfg, "Kênh Mẫu", niche="tiền bạc")
    model.voice["voice_id"], model.target_minutes = "giong-tre", [16, 20]
    save_channel(model)
    model.style_path.write_text("# Channel style book — Kênh Mẫu\n\nĐầu.\n\n## Niche\n\n- Chuyện tiền.\n\n## Format\n\n- Clip.\n",
                                encoding="utf-8")
    (model.folder / "video" / "v1").mkdir()
    (model.folder / "video" / "v1" / "outline.json").write_text("{}", encoding="utf-8")
    out = tmp_path / "ra"
    (out / "kenh" / "kenh-cu").mkdir(parents=True)
    _build().pack_new_channel(cfg, model.slug, out)
    there = save_config(load_config(tmp_path / "may-khac"), {"data_dir": str(out)})
    [new] = list_channels(there)
    assert (new.name, new.niche, new.target_minutes, new.voice["voice_id"]) == ("Kênh mới", "", [16, 20], "giong-tre")
    assert new.id != model.id and not list((new.folder / "video").iterdir())
    assert new.style() == "# Channel style book\n\nĐầu.\n\n## Format\n\n- Clip.\n"
