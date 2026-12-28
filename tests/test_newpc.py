"""Cài từ bản tải trên GitHub: chép skill, chọn thư mục dữ liệu, đặt sẵn một kênh, chạy lại không hỏng gì."""

from __future__ import annotations

import json
from pathlib import Path

from dclip import newpc
from dclip.channels import create_channel, list_channels
from dclip.config import load_config, save_config

ROOT = Path(__file__).resolve().parent.parent


def _skill(folder: Path, name: str, text: str = "x") -> None:
    (folder / name).mkdir(parents=True)
    (folder / name / "SKILL.md").write_text(text, encoding="utf-8")


def test_skills_go_to_claude_and_antigravity_without_replacing_what_is_there(tmp_path):
    home, source = tmp_path / "home", tmp_path / "skill"
    _skill(source, "yt-a", "moi")
    _skill(source, "yt-b", "moi")
    _skill(home / ".claude" / "skills", "yt-a", "cua toi")
    assert newpc.install_skills(source, home) == {"claude": ["yt-b"], "antigravity": ["yt-a", "yt-b"]}
    assert (home / ".claude" / "skills" / "yt-a" / "SKILL.md").read_text(encoding="utf-8") == "cua toi"
    assert (home / ".gemini" / "config" / "skills" / "yt-b" / "SKILL.md").is_file()


def test_a_skill_the_app_installed_is_updated_but_one_the_owner_edited_is_kept(tmp_path):
    home, source = tmp_path / "home", tmp_path / "skill"
    _skill(source, "yt-a", "ban 1")
    _skill(source, "yt-b", "ban 1")
    newpc.install_skills(source, home)
    mine = home / ".claude" / "skills"
    (mine / "yt-b" / "SKILL.md").write_text("toi sua", encoding="utf-8")
    for name in ("yt-a", "yt-b"):
        (source / name / "SKILL.md").write_text("ban 2", encoding="utf-8")
    assert newpc.install_skills(source, home) == {"claude": ["yt-a"], "antigravity": ["yt-a", "yt-b"]}
    assert (mine / "yt-a" / "SKILL.md").read_text(encoding="utf-8") == "ban 2"
    assert (mine / "yt-b" / "SKILL.md").read_text(encoding="utf-8") == "toi sua"
    assert newpc.install_skills(source, home) == {"claude": [], "antigravity": []}


def test_a_skill_from_before_the_app_kept_records_is_updated_when_it_is_a_known_old_version(tmp_path):
    home, source = tmp_path / "home", tmp_path / "skill"
    _skill(home / ".claude" / "skills", "yt-a")
    (home / ".claude" / "skills" / "yt-a" / "SKILL.md").write_bytes(b"ban cu\r\n")
    _skill(tmp_path / "cu", "yt-a")
    (tmp_path / "cu" / "yt-a" / "SKILL.md").write_bytes(b"ban cu\n")
    _skill(source, "yt-a", "ban moi")
    (source / "ban-cu.json").write_text(json.dumps({"yt-a": [newpc.skill_hash(tmp_path / "cu" / "yt-a")]}), encoding="utf-8")
    assert newpc.install_skills(source, home)["claude"] == ["yt-a"]
    assert (home / ".claude" / "skills" / "yt-a" / "SKILL.md").read_text(encoding="utf-8") == "ban moi"


def test_data_goes_to_the_roomiest_drive_but_never_to_the_root_of_c(tmp_path):
    assert newpc.pick_data_dir({"C:/": 50, "D:/": 200}, tmp_path) == Path("D:/DClip-data")
    assert newpc.pick_data_dir({"C:/": 300, "D:/": 200}, tmp_path) == tmp_path / "DClip-data"
    assert newpc.pick_data_dir({}, tmp_path) == tmp_path / "DClip-data"


def _repo(folder: Path) -> Path:
    _skill(folder / "skill", "yt-a")
    (folder / "kenh-mau").mkdir()
    (folder / "kenh-mau" / "channel.json").write_text(json.dumps({"id": "mau", "name": "Kênh mới"}), encoding="utf-8")
    (folder / "kenh-mau" / "style.md").write_text("# Mẫu", encoding="utf-8")
    return folder


def test_first_run_makes_one_channel_and_a_second_run_changes_nothing(tmp_path):
    root, home, data = _repo(tmp_path / "app"), tmp_path / "home", tmp_path / "du-lieu"
    newpc.prepare(root, home=home, data=data)
    [ch] = list_channels(load_config(root))
    assert load_config(root).data_dir() == data
    assert ch.name == "Kênh mới" and ch.style() == "# Mẫu" and ch.id != "mau" and (ch.folder / "video").is_dir()
    before = (root / "config.yaml").read_text(encoding="utf-8")
    newpc.prepare(root, home=home, data=tmp_path / "cho-khac")
    assert [c.id for c in list_channels(load_config(root))] == [ch.id]
    assert (root / "config.yaml").read_text(encoding="utf-8") == before


def test_channels_already_on_the_machine_are_left_alone(tmp_path):
    root, data = _repo(tmp_path / "app"), tmp_path / "du-lieu"
    create_channel(save_config(load_config(root), {"data_dir": data.as_posix()}), "Của tôi")
    newpc.prepare(root, home=tmp_path / "home", data=tmp_path / "cho-khac")
    assert [c.name for c in list_channels(load_config(root))] == ["Của tôi"]


def test_the_repo_carries_the_skills_and_an_empty_channel():
    skills = {p.parent.name for p in (ROOT / "skill").glob("*/SKILL.md")}
    assert {"yt-script", "yt-edit", "yt-package", "yt-seo", "yt-viral", "yt-docu", "yt-survival"} <= skills
    channel = json.loads((ROOT / "kenh-mau" / "channel.json").read_text(encoding="utf-8"))
    assert channel["niche"] == "" and channel["voice"]["voice_id"]
    assert (ROOT / "kenh-mau" / "style.md").is_file()


def test_the_setup_script_is_readable_by_windows_powershell():
    raw = (ROOT / "dong-goi" / "cai-may-moi.ps1").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # PowerShell 5.1 đọc tiếng Việt sai nếu thiếu BOM
    assert b"cai-may-moi.ps1" in (ROOT / "Cai-dat.cmd").read_bytes()
