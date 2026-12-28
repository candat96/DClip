from __future__ import annotations

from datetime import date

import pytest

from dclip.channels import create_channel
from dclip.guide import next_action
from dclip.store import write_json_atomic
from dclip.videos import create_video, set_step


@pytest.fixture
def video(cfg):
    ch = create_channel(cfg, "Kênh thử")
    return create_video(ch, "Chủ đề", [], "", today=date(2026, 12, 21))


def _done(v, *steps):
    for s in steps:
        set_step(v, s, "xong")


def test_new_video_starts_with_the_outline(video):
    a = next_action(video)
    assert a["step"] == "outline" and a["primary"]["do"] == "continue" and "dàn ý" in a["primary"]["label"].lower()


def test_running_job_says_wait_and_offers_stop(video):
    set_step(video, "outline", "dang-chay")
    a = next_action(video, running=True)
    assert a["tone"] == "busy" and a["primary"]["do"] == "stop" and "Dàn ý" in a["title"]


def test_no_clips_yet_sends_owner_to_the_clip_tab(video):
    _done(video, "outline")
    set_step(video, "clips", "cho-ban", why="Tải clip")
    a = next_action(video)
    assert a["tone"] == "wait" and a["primary"]["do"] == "tab:clips"


def test_downloaded_clips_offer_intake_with_the_count(video):
    _done(video, "outline")
    set_step(video, "clips", "cho-ban", why="Tải clip")
    for n in range(3):
        (video.clips_dir / f"c{n}.mp4").write_bytes(b"x")
    a = next_action(video)
    assert a["primary"]["do"] == "continue" and "3 clip" in a["primary"]["label"]


def test_board_waiting_for_approval(video):
    _done(video, "outline", "clips")
    write_json_atomic(video.path("edit.json"), {"segments": []})
    set_step(video, "edit", "cho-ban", why="Duyệt")
    a = next_action(video)
    assert a["tone"] == "wait" and a["primary"]["do"] == "approve" and a["step"] == "edit"
    assert any(s["do"] == "tab:edit" for s in a["secondary"])


def test_error_offers_retry_and_shows_the_error(video):
    set_step(video, "outline", "loi", error="AI hết hạn mức.")
    a = next_action(video)
    assert a["tone"] == "error" and "AI hết hạn mức." in a["detail"] and a["primary"]["do"] == "continue"


def test_capcut_open_asks_to_close_it(video):
    _done(video, "outline", "clips", "edit", "voice")
    set_step(video, "capcut", "cho-ban", why="CapCut đang mở")
    a = next_action(video)
    assert "Đóng CapCut" in a["title"] and a["primary"]["do"] == "continue"


def test_all_done_points_to_capcut_preview_and_publish(video):
    from dclip import preview

    _done(video, "outline", "clips", "edit", "voice", "capcut")
    video.path(preview.FILE).write_bytes(b"x")
    write_json_atomic(video.path(preview.META), {"made_at": "t", "fingerprint": preview._fingerprint(video)})
    a = next_action(video)
    assert a["tone"] == "done" and a["primary"]["do"] == "open-capcut"
    assert {s["do"] for s in a["secondary"]} >= {"tab:preview", "tab:publish"}


def test_every_action_has_plain_vietnamese_title_and_detail(video):
    for status in ("chua-chay", "can-chay-lai", "da-dung", "loi", "cho-ban"):
        set_step(video, "outline", status)
        a = next_action(video)
        assert a["title"] and a["detail"] and a["primary"]["label"]


def test_done_but_preview_old_offers_a_new_preview(video):
    from dclip import preview

    _done(video, "outline", "clips", "edit", "voice", "capcut")
    write_json_atomic(video.path("edit.json"), {"segments": []})
    video.path(preview.FILE).write_bytes(b"x")
    write_json_atomic(video.path(preview.META), {"made_at": "2026-12-20T09:57:07", "fingerprint": "cu", "seconds": 1})
    a = next_action(video)
    assert a["tone"] == "done" and a["primary"]["do"] == "preview" and "cũ" in a["detail"]
    assert any(s["do"] == "open-capcut" for s in a["secondary"])


def test_posted_video_has_nothing_left_to_do(video):
    _done(video, "outline", "clips", "edit", "capcut")
    set_step(video, "voice", "can-chay-lai")
    video.posted = "2026-12-28T11:00:00"
    a = next_action(video)
    assert a["tone"] == "done" and "đã đăng" in a["title"].lower() and a["primary"]["do"] == "tab:publish"


def test_remaking_a_draft_warns_that_edits_in_capcut_are_lost(video):
    _done(video, "outline", "clips", "edit", "voice")
    set_step(video, "capcut", "can-chay-lai")
    write_json_atomic(video.path("capcut.json"), {"draft": "C:/x/ten-dclip-2"})
    assert "chỉnh lại" in next_action(video)["detail"]


def test_done_names_the_real_draft(video):
    from dclip import preview

    _done(video, "outline", "clips", "edit", "voice", "capcut")
    write_json_atomic(video.path("capcut.json"), {"draft": "C:/x/ten-dclip-2"})
    video.path(preview.FILE).write_bytes(b"x")
    write_json_atomic(video.path(preview.META), {"made_at": "t", "fingerprint": preview._fingerprint(video)})
    assert "“ten-dclip-2”" in next_action(video)["detail"]
