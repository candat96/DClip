from __future__ import annotations

import json

import pytest

from dclip.capcut.install import MARK, install
from dclip.capcut.writer import write_draft
from dclip.clips import read_index
from dclip.errors import CapCutOpen, UserError
from dclip.store import read_json
from dclip.timeline import build_timeline
from dclip.videos import read_state
from dclip.voice import read_voice_index
from dclip.export import run_capcut
from tests.capcut_helpers import fake_capcut, make_video
from tests.test_voice import mp3_bytes  # noqa: F401


@pytest.fixture
def mp3(tmp_path, mp3_bytes):  # noqa: F811
    p = tmp_path / "v.mp3"
    p.write_bytes(mp3_bytes)
    return p


@pytest.fixture
def video(cfg, sample_clips, mp3):
    return make_video(cfg, sample_clips, mp3)


def _timeline(v):
    return build_timeline(read_json(v.path("edit.json")), read_index(v), read_voice_index(v), folder=v.folder,
                          channel=v.channel, graphics_dir=v.folder / "graphics", outline=read_json(v.path("outline.json")))


def test_write_draft_files(video, tmp_path):
    home = fake_capcut(tmp_path / "cc")
    folder = tmp_path / "Bản nháp có dấu" / "x"
    notes = write_draft(_timeline(video), folder, name="Thử", draft_root=home.draft_root)
    assert isinstance(notes, list)
    main = (folder / "draft_content.json").read_bytes()
    inner = list((folder / "Timelines").glob("*/draft_content.json"))
    assert len(inner) == 1 and inner[0].read_bytes() == main
    meta = json.loads((folder / "draft_meta_info.json").read_text(encoding="utf-8"))
    assert meta["draft_name"] == "Thử"
    content = json.loads(main)
    videos = {m["id"]: m for m in content["materials"]["videos"]}
    assert all("\\" not in m["path"] for m in videos.values())
    video_tracks = [t for t in content["tracks"] if t["type"] == "video"]
    clip_seg = next(s for s in video_tracks[0]["segments"] if videos[s["material_id"]]["path"].endswith("doc.mp4"))
    assert clip_seg["source_timerange"]["start"] == 500_000
    assert clip_seg["target_timerange"] == {"start": 2_500_000, "duration": 2_000_000}
    canvases = {c["id"]: c for c in content["materials"]["canvases"]}
    blur = [canvases[r] for r in clip_seg["extra_material_refs"] if r in canvases]
    assert blur and blur[0]["type"] == "canvas_blur"
    assert any(t["type"] == "audio" for t in content["tracks"])
    assert content["duration"] == 12_750_000


def test_install_new_and_reexport(video, tmp_path):
    home = fake_capcut(tmp_path / "cc")
    trash = tmp_path / "thung rac"
    built = tmp_path / "tam" / "a"
    write_draft(_timeline(video), built, name="T", draft_root=home.draft_root)
    target = install(built, home, channel_id="c1", slug="vid", title="Tiêu đề", trash=trash)
    assert (target / MARK).is_file() and target.name == "vid-dclip"
    data = json.loads(home.meta.read_text(encoding="utf-8"))
    assert data["all_draft_store"][0]["draft_name"] == "Tiêu đề"
    assert any(e["draft_id"] == "U0" for e in data["all_draft_store"])
    assert home.meta.with_name("root_meta_info.json.dclip-bak").is_file()
    built2 = tmp_path / "tam" / "b"
    write_draft(_timeline(video), built2, name="T", draft_root=home.draft_root)
    again = install(built2, home, channel_id="c1", slug="vid", title="Tiêu đề 2", trash=trash)
    assert again == target
    data = json.loads(home.meta.read_text(encoding="utf-8"))
    assert [e["draft_name"] for e in data["all_draft_store"]].count("Tiêu đề 2") == 1
    assert "Tiêu đề" not in [e["draft_name"] for e in data["all_draft_store"]]
    assert len(list(trash.iterdir())) == 1
    assert (home.draft_root / "Dự án của tôi 0").is_dir()


def test_install_never_touches_user_draft_same_name(video, tmp_path):
    home = fake_capcut(tmp_path / "cc")
    mine = home.draft_root / "vid-dclip"
    mine.mkdir()
    (mine / "draft_content.json").write_text("{}", encoding="utf-8")
    built = tmp_path / "tam" / "a"
    write_draft(_timeline(video), built, name="T", draft_root=home.draft_root)
    target = install(built, home, channel_id="c1", slug="vid", title="T", trash=tmp_path / "r")
    assert target.name == "vid-dclip-2"
    assert (mine / "draft_content.json").read_text(encoding="utf-8") == "{}"


def test_run_capcut_refuses_when_running(cfg, video, tmp_path):
    home = fake_capcut(tmp_path / "cc")
    before = sorted(p.name for p in home.draft_root.iterdir())
    with pytest.raises(CapCutOpen) as err:
        run_capcut(video, cfg, log=lambda m: None, home=home, running=lambda: True)
    assert "Đóng CapCut" in str(err.value)
    assert sorted(p.name for p in home.draft_root.iterdir()) == before
    assert read_state(video)["steps"]["capcut"]["status"] == "cho-ban"


def test_run_capcut_no_capcut(cfg, video):
    with pytest.raises(UserError) as err:
        run_capcut(video, cfg, log=lambda m: None, home=None, running=lambda: False)
    assert "Cài CapCut PC rồi mở nó một lần" in str(err.value)
    assert read_state(video)["steps"]["capcut"]["status"] == "loi"


def test_run_capcut_writes_capcut_json(cfg, video, tmp_path):
    home = fake_capcut(tmp_path / "cc")
    out = run_capcut(video, cfg, log=lambda m: None, home=home, running=lambda: False)
    saved = read_json(video.path("capcut.json"))
    assert saved == out
    assert saved["draft"].endswith("-dclip") and saved["fingerprint"] and isinstance(saved["notes"], list)
    assert read_state(video)["steps"]["capcut"]["status"] == "xong"
    assert not (video.folder / "capcut-tam").exists() or not any((video.folder / "capcut-tam").iterdir())
