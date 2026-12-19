from __future__ import annotations

import shutil
from datetime import date

import pytest

from dclip.channels import create_channel
from dclip.clips import scan_clips
from dclip.store import read_json
from dclip.videos import create_video
from dclip.whisper import Word


@pytest.fixture
def video(cfg):
    ch = create_channel(cfg, "Kênh thử")
    return create_video(ch, "Topic", [], "", today=date(2026, 12, 18))


class FakeTranscribe:
    def __init__(self):
        self.calls = []

    def __call__(self, path, cfg):
        self.calls.append(path.name)
        return [Word("hello", 0.1, 0.5), Word("there", 0.6, 0.9)]


def _put(video, sample_clips, *names):
    for n in names:
        shutil.copy(sample_clips[n], video.clips_dir / sample_clips[n].name)


def test_scan_clips_assigns_ids_and_skips_duplicates(cfg, video, sample_clips):
    _put(video, sample_clips, "doc", "ngang", "xoay", "ngan")
    shutil.copy(sample_clips["doc"], video.clips_dir / "zz ban sao.mp4")
    fake = FakeTranscribe()
    logs: list[str] = []
    index = scan_clips(video, cfg, log=logs.append, transcribe=fake)
    clips = index["clips"]
    assert [c["id"] for c in clips] == ["k01", "k02", "k03", "k04"]
    assert any("trùng" in line for line in logs)
    assert sorted(fake.calls) == sorted(["doc.mp4", "xoay.mp4", "ngan.webm"])
    by_file = {c["file"]: c for c in clips}
    quiet = by_file["clips/ngang khong tieng.mp4"]
    assert quiet["has_audio"] is False and quiet["status"] == "da-chep-loi"
    assert read_json(video.clips_dir / ".work" / quiet["id"] / "words.json") == {"words": []}
    loud = by_file["clips/doc.mp4"]
    assert loud["status"] == "da-chep-loi"
    assert read_json(video.clips_dir / ".work" / loud["id"] / "words.json")["words"][0] == {"w": "hello", "s": 0.1, "e": 0.5}
    assert (video.clips_dir / ".work" / loud["id"] / "sheet.jpg").is_file()
    assert by_file["clips/xoay.mp4"]["width"] == 720
    assert read_json(video.clips_dir / "index.json") == index


def test_scan_clips_one_bad_file_does_not_break_batch(cfg, video, sample_clips):
    _put(video, sample_clips, "doc")
    (video.clips_dir / "hỏng.mp4").write_bytes(b"junk" * 500)
    index = scan_clips(video, cfg, log=lambda m: None, transcribe=FakeTranscribe())
    by_file = {c["file"]: c for c in index["clips"]}
    assert by_file["clips/hỏng.mp4"]["status"] == "loi"
    assert "Không đọc được" in by_file["clips/hỏng.mp4"]["error"]
    assert by_file["clips/doc.mp4"]["status"] == "da-chep-loi"


def test_scan_clips_keeps_ids_on_rescan(cfg, video, sample_clips):
    _put(video, sample_clips, "doc", "ngang", "xoay", "ngan")
    fake = FakeTranscribe()
    first = {c["file"]: c["id"] for c in scan_clips(video, cfg, log=lambda m: None, transcribe=fake)["clips"]}
    _put(video, sample_clips, "them")
    fake.calls.clear()
    second = scan_clips(video, cfg, log=lambda m: None, transcribe=fake)["clips"]
    again = {c["file"]: c["id"] for c in second}
    for f, cid in first.items():
        assert again[f] == cid
    assert again["clips/video của tôi (1).mp4"] == "k05"
    assert fake.calls == ["video của tôi (1).mp4"]


def test_scan_clips_suggests_source_from_filename(cfg, video, sample_clips):
    shutil.copy(sample_clips["doc"], video.clips_dir / "snaptik_7312345678901234567.mp4")
    clip = scan_clips(video, cfg, log=lambda m: None, transcribe=FakeTranscribe())["clips"][0]
    assert clip["source_url"] == "https://www.tiktok.com/@/video/7312345678901234567"
    assert clip["handle_from"] == ""
    assert clip["handle"] == ""
