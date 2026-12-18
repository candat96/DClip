from __future__ import annotations

from datetime import date

import pytest

from dclip.channels import create_channel
from dclip.errors import UserError
from dclip.videos import STEPS, create_video, list_videos, load_video, read_state, set_step


@pytest.fixture
def ch(cfg):
    return create_channel(cfg, "Kênh thử")


def test_create_video_folder_and_files(ch):
    v = create_video(ch, "Walmart digital price tags", ["https://a.example"], "ghi chú", today=date(2026, 12, 18))
    assert v.id == "20261218-walmart-digital-price-tags"
    assert (v.folder / "video.json").is_file()
    assert (v.folder / "clips").is_dir()
    state = read_state(v)
    assert list(state["steps"]) == list(STEPS)
    assert all(s["status"] == "chua-chay" for s in state["steps"].values())
    again = load_video(ch, v.id)
    assert again.topic == "Walmart digital price tags"
    assert again.links == ["https://a.example"]


def test_create_video_same_topic_same_day_gets_suffix(ch):
    a = create_video(ch, "Same topic", [], "", today=date(2026, 12, 18))
    b = create_video(ch, "Same topic", [], "", today=date(2026, 12, 18))
    assert b.id == a.id + "-2"


def test_set_step_rerun_marks_later_steps(ch):
    v = create_video(ch, "Topic", [], "", today=date(2026, 12, 18))
    for step in ("outline", "clips", "edit"):
        set_step(v, step, "xong")
    state = set_step(v, "clips", "dang-chay")
    assert state["steps"]["outline"]["status"] == "xong"
    assert state["steps"]["clips"]["status"] == "dang-chay"
    assert state["steps"]["edit"]["status"] == "can-chay-lai"
    assert state["steps"]["voice"]["status"] == "chua-chay"


def test_set_step_keeps_error_and_why(ch):
    v = create_video(ch, "Topic", [], "", today=date(2026, 12, 18))
    state = set_step(v, "clips", "cho-ban", why="Thả clip vào rồi bấm Nhận clip")
    assert state["steps"]["clips"]["why"] == "Thả clip vào rồi bấm Nhận clip"
    assert read_state(v)["steps"]["clips"]["status"] == "cho-ban"


def test_set_step_unknown_step_raises(ch):
    v = create_video(ch, "Topic", [], "", today=date(2026, 12, 18))
    with pytest.raises(UserError):
        set_step(v, "render", "xong")
    with pytest.raises(UserError):
        set_step(v, "clips", "lam-xong")


def test_list_videos_newest_first(ch):
    create_video(ch, "Old", [], "", today=date(2026, 12, 1))
    create_video(ch, "New", [], "", today=date(2026, 12, 18))
    assert [v.topic for v in list_videos(ch)] == ["New", "Old"]


def test_create_video_needs_topic(ch):
    with pytest.raises(UserError):
        create_video(ch, "  ", [], "", today=date(2026, 12, 18))
