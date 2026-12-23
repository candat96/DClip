"""AI xem lại đúng một clip, chỉ xem clip chưa xem, và nhận ra clip bị thay bằng file khác cùng tên."""

from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from dclip.clips import lock_clips, lock_info, read_index, review_again, run_clips, unseen_count, waiting_files
from dclip.guide import next_action
from dclip.jobs import Jobs
from dclip.videos import read_state
from dclip.web import create_app
from tests.test_clips_inspect import Ask, _fake_transcribe, video  # noqa: F401


def _watched(ask):
    return sorted(label.split()[0] for _, kw in ask.calls for label, _ in kw["images"])


@pytest.fixture
def seen(cfg, video, sample_clips):  # noqa: F811
    for name in ("doc", "ngan"):
        shutil.copy(sample_clips[name], video.clips_dir / f"{name}.mp4")
    run_clips(video, cfg, log=lambda m: None, ask=Ask(), transcribe=_fake_transcribe)
    return video


def _run(v, cfg, **kw):
    ask = Ask()
    run_clips(v, cfg, log=lambda m: None, ask=ask, transcribe=_fake_transcribe, **kw)
    return ask


def test_only_the_chosen_clip_is_watched_again(cfg, seen, sample_clips):
    shutil.copy(sample_clips["them"], seen.clips_dir / "them.mp4")  # clip mới, chưa bấm nhận
    assert review_again(seen, ["k02"]) == 1
    assert _watched(_run(seen, cfg, only=["k02"])) == ["k02"]
    assert waiting_files(seen) == ["them.mp4"] and lock_info(seen)["ready"] is False


def test_receiving_watches_only_what_ai_has_not_seen(cfg, seen, sample_clips):
    shutil.copy(sample_clips["them"], seen.clips_dir / "them.mp4")
    assert unseen_count(seen) == 1
    assert _watched(_run(seen, cfg)) == ["k03"]
    assert unseen_count(seen) == 0


def test_a_clip_swapped_under_the_same_name_is_watched_again(cfg, seen, sample_clips):
    lock_clips(seen, drop=["k01"])
    shutil.copy(sample_clips["xoay"], seen.clips_dir / "doc.mp4")
    assert waiting_files(seen) == ["doc.mp4"] and unseen_count(seen) == 1
    assert "1" in next_action(seen)["title"] or "1" in next_action(seen)["primary"]["label"]
    old = read_index(seen)["clips"][0]
    assert _watched(_run(seen, cfg)) == ["k01"]
    new = read_index(seen)["clips"][0]
    assert new["id"] == "k01" and new["sha1"] != old["sha1"] and new["skip"] is False
    assert waiting_files(seen) == [] and read_state(seen)["steps"]["clips"]["status"] == "cho-ban"


def test_swap_is_noticed_for_clips_saved_by_an_older_version(cfg, seen, sample_clips):
    from dclip.clips import save_index
    index = read_index(seen)
    for c in index["clips"]:
        c.pop("size", None)
    save_index(seen, index)
    assert waiting_files(seen) == []
    shutil.copy(sample_clips["xoay"], seen.clips_dir / "doc.mp4")
    assert _watched(_run(seen, cfg)) == ["k01"]


@pytest.fixture
def web(cfg, seen):
    ask = Ask()
    app = create_app(cfg, fakes={"inline_fetch": True, "ask": ask, "transcribe": _fake_transcribe})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        yield c, f"/api/channels/{seen.channel.id}/videos/{seen.id}", ask, app


def test_route_reviews_one_clip(web, seen):
    c, base, ask, _ = web
    r = c.post(f"{base}/clips/review", json={"ids": ["k02"]})
    assert r.status_code == 200 and r.json()["count"] == 1
    for _ in range(200):
        if c.get(base).json()["job"]["status"] not in ("cho", "chay"):
            break
        __import__("time").sleep(0.05)
    assert _watched(ask) == ["k02"]
    assert c.post(f"{base}/clips/review", json={"ids": ["k99"]}).status_code == 400
    assert c.get(f"{base}/clips").json()["unseen"] == 0


def test_review_refused_while_the_video_is_busy(web, seen, monkeypatch):
    c, base, _, _ = web

    class Busy:
        status = "chay"
    monkeypatch.setattr(Jobs, "get", lambda self, key: Busy())
    r = c.post(f"{base}/clips/review", json={"ids": ["k01"]})
    assert r.status_code == 400 and "đang chạy" in r.json()["error"]
    assert read_index(seen)["clips"][0]["status"] == "da-xem"  # không bị đánh dấu chưa xem rồi bỏ đó
