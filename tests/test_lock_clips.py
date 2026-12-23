"""Chốt clip: AI xem xong thì báo clip không hợp và dừng; chủ kênh chốt rồi mới viết lời, đọc giọng."""

from __future__ import annotations

from datetime import date

import pytest

from dclip import steps
from dclip.channels import create_channel, save_channel
from dclip.clips import lock_info, read_index, run_clips, save_index
from dclip.errors import UserError
from dclip.guide import next_action
from dclip.jobs import Jobs
from dclip.videos import create_video, read_state, set_step


def _clip(kid, verdict, **kw):
    return {"id": kid, "file": f"clips/{kid}.mp4", "status": "da-xem", "skip": False, "duration": 60.0,
            "handle": f"@{kid}", "verdict": verdict, "fits_topic": verdict != "bo", "vi_why": f"lý do {kid}",
            "vi_summary": "", "slot_guess": "", **kw}


@pytest.fixture(params=[False, True], ids=["thường", "A-Z"])
def video(cfg, request):
    ch = create_channel(cfg, "Kênh thử")
    ch.stop_after = []
    save_channel(ch)
    v = create_video(ch, "Chủ đề", [], "", today=date(2026, 12, 23), auto=request.param)
    for kid in ("k01", "k02", "k03"):
        (v.clips_dir / f"{kid}.mp4").write_bytes(b"x")
    save_index(v, {"clips": [_clip("k01", "dung"), _clip("k02", "tam"), _clip("k03", "bo")]})
    set_step(v, "outline", "xong")
    return v


@pytest.fixture
def edited(monkeypatch):
    """Bước dựng bảng giả: ghi lại các clip được đưa vào."""
    seen = []

    def run_edit(v, cfg, *, log):
        seen.append([c["id"] for c in read_index(v)["clips"] if not c["skip"]])
        set_step(v, "edit", "cho-ban")
    monkeypatch.setitem(steps.RUNNERS, "edit", run_edit)
    monkeypatch.setattr("dclip.clips.scan_clips", lambda v, cfg, **k: read_index(v))
    return seen


def _continue(video, cfg):
    job = steps.continue_video(video, cfg, jobs=Jobs())
    assert job.done.wait(20)


def test_seeing_clips_stops_for_the_owner_before_any_writing(cfg, video, edited):
    logs = []
    run_clips(video, cfg, log=logs.append)
    st = read_state(video)["steps"]["clips"]
    assert st["status"] == "cho-ban" and "chốt" in st["why"].lower()
    assert any("k03" in m and "lý do k03" in m for m in logs)
    assert lock_info(video) == {"ready": True, "bad": ["k03"]}
    with pytest.raises(UserError, match="[Cc]hốt"):
        steps.continue_video(video, cfg, jobs=Jobs())
    assert edited == []


def test_locking_drops_chosen_clips_then_writes(cfg, video, edited):
    run_clips(video, cfg, log=lambda m: None)
    steps.approve(video, "clips", drop=["k02", "k03"])
    _continue(video, cfg)
    assert edited == [["k01"]]


def test_locking_without_a_choice_follows_the_ai(cfg, video, edited):
    run_clips(video, cfg, log=lambda m: None)
    steps.approve(video, "clips")
    assert [c["skip"] for c in read_index(video)["clips"]] == [False, False, True]


def test_owner_can_keep_a_clip_the_ai_dislikes(cfg, video, edited):
    run_clips(video, cfg, log=lambda m: None)
    steps.approve(video, "clips", drop=[])
    _continue(video, cfg)
    assert edited == [["k01", "k02", "k03"]]


def test_cannot_lock_with_no_clip_left_or_with_new_files(cfg, video, edited):
    run_clips(video, cfg, log=lambda m: None)
    with pytest.raises(UserError, match="ít nhất một clip"):
        steps.approve(video, "clips", drop=["k01", "k02", "k03"])
    assert not any(c["skip"] for c in read_index(video)["clips"])
    (video.clips_dir / "moi.mp4").write_bytes(b"y")
    assert lock_info(video)["ready"] is False
    with pytest.raises(UserError, match="chưa nhận"):
        steps.approve(video, "clips")


def test_guide_names_the_clips_to_reconsider(cfg, video, edited):
    run_clips(video, cfg, log=lambda m: None)
    a = next_action(video)
    assert "chốt" in a["title"].lower() and "@k03" in a["detail"] and "lý do k03" in a["detail"]
    assert a["primary"]["do"] == "tab:clips" and [b["do"] for b in a["secondary"]] == ["lock"]


def test_guide_locks_in_one_click_when_every_clip_fits(cfg, video, edited):
    save_index(video, {"clips": [_clip(k, "dung") for k in ("k01", "k02", "k03")]})
    run_clips(video, cfg, log=lambda m: None)
    assert next_action(video)["primary"]["do"] == "lock"
