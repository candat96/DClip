from __future__ import annotations

import shutil
import threading
import time
from datetime import date

import pytest

from dclip.channels import create_channel, save_channel
from dclip.clips import scan_clips
from dclip.errors import UserError
from dclip.jobs import Jobs
from dclip.steps import approve, continue_video, run_step
from dclip.store import write_json_atomic
from dclip.videos import create_video, read_state, set_step
from dclip.whisper import Word

OUTLINE = {"angle": "a", "thesis": ["t"], "hook_slots": [], "chapters": [
    {"id": "c1", "title": "One", "point": "p", "slots": [], "facts": []}]}


@pytest.fixture
def video(cfg):
    ch = create_channel(cfg, "Kênh thử")
    return create_video(ch, "Topic", [], "", today=date(2026, 12, 18))


def _done(job):
    assert job.done.wait(20)
    return job


def test_run_step_error_marks_step_loi(cfg, video):
    def ask(prompt, **kw):
        raise UserError("AI lỗi rồi.")

    job = _done(run_step(video, cfg, "outline", jobs=Jobs(), fakes={"ask": ask}))
    assert job.status == "loi"
    st = read_state(video)["steps"]["outline"]
    assert st["status"] == "loi" and st["error"] == "AI lỗi rồi."


def test_run_step_unexpected_error_hides_detail(cfg, video):
    def ask(prompt, **kw):
        raise RuntimeError("chi tiết nội bộ")

    _done(run_step(video, cfg, "outline", jobs=Jobs(), fakes={"ask": ask}))
    st = read_state(video)["steps"]["outline"]
    assert st["status"] == "loi" and "Lỗi không mong đợi" in st["error"] and "nội bộ" not in st["error"]


def test_run_step_stop_marks_step_stopped(cfg, video, sample_clips):
    for name in ("doc", "ngan", "them", "xoay"):
        shutil.copy(sample_clips[name], video.clips_dir / sample_clips[name].name)
    started = threading.Event()

    def transcribe(path, cfg):
        started.set()
        time.sleep(0.3)
        return []

    jobs = Jobs()
    job = run_step(video, cfg, "clips", jobs=jobs, fakes={"transcribe": transcribe})
    started.wait(10)
    jobs.stop(f"{video.channel.id}/{video.id}")
    _done(job)
    assert job.status == "da-dung"
    assert read_state(video)["steps"]["clips"]["status"] == "da-dung"


def test_continue_video_stops_after_outline(cfg, video):
    video.channel.stop_after = ["outline", "edit"]
    save_channel(video.channel)
    job = _done(continue_video(video, cfg, jobs=Jobs(), fakes={"ask": lambda p, **k: OUTLINE}))
    assert job.status == "xong"
    st = read_state(video)["steps"]
    assert st["outline"]["status"] == "xong"
    assert st["clips"]["status"] == "cho-ban"
    assert "Tải clip vào thư mục clips" in st["clips"]["why"]


def test_continue_video_runs_on_when_not_stopping(cfg, video):
    video.channel.stop_after = []
    save_channel(video.channel)
    _done(continue_video(video, cfg, jobs=Jobs(), fakes={"ask": lambda p, **k: OUTLINE}))
    st = read_state(video)["steps"]
    assert st["outline"]["status"] == "xong"
    assert st["clips"]["status"] == "cho-ban"  # chưa có clip thì dừng ở đây


def test_continue_video_nothing_left(cfg, video):
    for s in ("outline", "clips", "edit", "voice", "capcut"):
        set_step(video, s, "xong")
    assert continue_video(video, cfg, jobs=Jobs()) is None


def test_approve_edit_then_continue_does_not_rerun_edit(cfg, video):
    _board(video, skip=False)
    for s in ("outline", "clips"):
        set_step(video, s, "xong")
    set_step(video, "edit", "cho-ban", why="Duyệt bảng dựng")
    approve(video, "edit")
    assert read_state(video)["steps"]["edit"]["status"] == "xong"


def test_whisper_lock_shared_across_channels(cfg, sample_clips):
    vids = []
    for name in ("Kênh A", "Kênh B"):
        ch = create_channel(cfg, name)
        v = create_video(ch, "T", [], "", today=date(2026, 12, 18))
        shutil.copy(sample_clips["doc"], v.clips_dir / "doc.mp4")
        vids.append(v)
    spans = []
    lock = threading.Lock()

    def transcribe(path, cfg):
        start = time.monotonic()
        time.sleep(0.25)
        with lock:
            spans.append((start, time.monotonic()))
        return [Word("hi", 0.1, 0.3)]

    threads = [threading.Thread(target=scan_clips, args=(v, cfg), kwargs={"log": lambda m: None, "transcribe": transcribe})
               for v in vids]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert len(spans) == 2
    (a0, a1), (b0, b1) = sorted(spans)
    assert b0 >= a1 - 1e-3


def test_continue_from_step_reruns_it_then_goes_on(cfg, video):
    calls = []

    def ask(prompt, **kw):
        from dclip import vi
        if kw.get("schema") is not vi.SCHEMA:  # chỉ đếm lượt lập dàn ý, không đếm lượt dịch tiếng Việt
            calls.append(1)
        return OUTLINE

    video.channel.stop_after = []
    save_channel(video.channel)
    _done(continue_video(video, cfg, jobs=Jobs(), fakes={"ask": ask}))
    assert len(calls) == 1
    _done(continue_video(video, cfg, jobs=Jobs(), fakes={"ask": ask}, start="outline"))
    assert len(calls) == 2  # bước đã xong vẫn chạy lại khi chọn "Chạy lại từ"
    assert read_state(video)["steps"]["clips"]["status"] == "cho-ban"


def test_continue_from_unknown_step(cfg, video):
    with pytest.raises(UserError):
        continue_video(video, cfg, jobs=Jobs(), start="render")


def test_continue_never_rewrites_board_waiting_for_approval(cfg, video):
    write_json_atomic(video.path("edit.json"), {"version": 1, "segments": [], "warnings": []})
    for s in ("outline", "clips"):
        set_step(video, s, "xong")
    set_step(video, "edit", "cho-ban", why="Duyệt bảng dựng rồi bấm Duyệt & chạy tiếp.")
    with pytest.raises(UserError) as err:
        continue_video(video, cfg, jobs=Jobs())
    assert "Duyệt & chạy tiếp" in str(err.value)
    assert read_state(video)["steps"]["edit"]["status"] == "cho-ban"


def _all_done(video):
    for s in ("outline", "clips", "edit", "voice", "capcut"):
        set_step(video, s, "xong")


def test_new_clip_files_send_continue_back_to_clip_intake(cfg, video):
    from dclip.steps import next_step

    _all_done(video)
    assert next_step(video) is None
    (video.clips_dir / "@maria s3 7301234567890123456.mp4").write_bytes(b"x")
    (video.clips_dir / "dang-tai.mp4.part").write_bytes(b"x")  # đang tải dở: chưa tính
    assert next_step(video) == "clips"
    steps = read_state(video)["steps"]
    assert steps["clips"]["status"] == "can-chay-lai"
    assert all(steps[s]["status"] == "can-chay-lai" for s in ("edit", "voice", "capcut"))
    assert steps["outline"]["status"] == "xong"


def _board(video, *, skip):
    write_json_atomic(video.clips_dir / "index.json", {"clips": [
        {"id": "k01", "file": "clips/a.mp4", "status": "da-xem", "skip": skip, "duration": 20.0}]})
    write_json_atomic(video.path("edit.json"), {"version": 1, "warnings": [], "segments": [
        {"id": "g01", "kind": "narration", "text": "Hi."}, {"id": "g02", "kind": "clip", "clip": "k01", "in": 0, "out": 5}]})


def test_approve_refused_when_the_board_has_no_usable_clip(cfg, video):
    _board(video, skip=True)
    set_step(video, "edit", "loi", error="Chưa có clip nào dùng được.")
    with pytest.raises(UserError, match="Nhận clip"):
        approve(video, "edit")
    assert read_state(video)["steps"]["edit"]["status"] == "loi"


def test_capcut_never_overwrites_the_draft_with_a_board_without_clips(cfg, video):
    from dclip.export import run_capcut

    _board(video, skip=True)
    with pytest.raises(UserError, match="không có clip"):
        run_capcut(video, cfg, log=lambda m: None, running=lambda: False)
    assert read_state(video)["steps"]["capcut"]["status"] == "loi"


def test_duplicate_file_is_not_waiting_after_intake(cfg, video):
    from dclip.clips import waiting_files

    write_json_atomic(video.clips_dir / "index.json", {"clips": [
        {"id": "k01", "file": "clips/a.mp4", "status": "da-xem", "sha1": "s"}], "duplicates": {"a (1).mp4": "k01"}})
    for name in ("a.mp4", "a (1).mp4"):
        (video.clips_dir / name).write_bytes(b"x")
    assert waiting_files(video) == []


def test_continue_never_loops_on_the_same_step(cfg, video, monkeypatch):
    from dclip import steps

    _all_done(video)
    monkeypatch.setattr("dclip.clips.waiting_files", lambda v: ["luon-moi.mp4"])  # file mới mãi không hết
    calls = []

    def fake_call(step, v, cfg_, job, fakes):
        calls.append(step)
        set_step(v, step, "xong")

    monkeypatch.setattr(steps, "_call", fake_call)
    video.channel.stop_after = []
    save_channel(video.channel)
    job = continue_video(video, cfg, jobs=Jobs())
    assert job.done.wait(10), "Chạy tiếp bị lặp vòng"
    assert calls.count("clips") == 1
