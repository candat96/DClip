"""@tên chính chủ của clip: tự nhận từ tên file, ô nhập dễ thấy, hiện ở góc trên bên trái video."""

from __future__ import annotations

import shutil

import pytest

from dclip.clips import handle_from_filename, read_index, scan_clips
from dclip.channels import create_channel
from dclip.videos import create_video
from datetime import date


@pytest.mark.parametrize("name, handle", [
    ("@maria nha chay.mp4", "@maria"),
    ("nha chay @john.doe_12 (1).mp4", "@john.doe_12"),
    ("clip_@Ana-Lee.webm", "@Ana"),
    ("TikDown.com_TikTok_Media_002_951608707681e9bccaf8917367b0cbac.mp4", ""),
    ("email me@example.com.mp4", ""),
    ("@.mp4", ""),
])
def test_handle_from_filename(name, handle):
    assert handle_from_filename(name) == handle


def test_scan_takes_handle_from_file_name(cfg, sample_clips):
    ch = create_channel(cfg, "Kênh thử")
    v = create_video(ch, "Topic", [], "", today=date(2026, 12, 20))
    shutil.copy(sample_clips["doc"], v.clips_dir / "@maria nha chay.mp4")
    scan_clips(v, cfg, log=lambda _: None, transcribe=lambda p, c: [], sheet=lambda *a, **k: None)
    c = read_index(v)["clips"][0]
    assert (c["handle"], c["handle_from"]) == ("@maria", "ten-file")


def test_ai_does_not_override_file_name_handle():
    from dclip.clips import _merge

    c = {"id": "k01", "duration": 10.0, "handle": "@maria", "handle_from": "ten-file"}
    _merge(c, {"handle": "@someoneelse", "best_lines": []})
    assert c["handle"] == "@maria"


def test_portrait_clip_handle_sits_top_left_in_the_blur(cfg, sample_clips, tmp_path, mp3_bytes):
    from dclip.clips import read_index as ri
    from dclip.store import read_json
    from dclip.timeline import build_timeline
    from dclip.voice import read_voice_index
    from tests.capcut_helpers import make_video

    mp3 = tmp_path / "v.mp3"
    mp3.write_bytes(mp3_bytes)
    v = make_video(cfg, sample_clips, mp3)
    tl = build_timeline(read_json(v.path("edit.json")), ri(v), read_voice_index(v), folder=v.folder, channel=v.channel,
                        graphics_dir=v.folder / "graphics", outline=read_json(v.path("outline.json")))
    tag = next(c for c in tl.clips if c.track == "chu" and c.style.get("content") == "@shopper1")
    label = next(c for c in tl.clips if c.track == "chu" and c.style.get("content") == "Walmart · Texas")
    assert tag.offset_x + 0.5 < 0.3 and tag.offset_y + 0.5 < 0.2  # vùng mờ trái, phía trên
    assert tag.style["fontSize"] >= 0.04
    assert label.offset_x + 0.5 > 0.3  # nhãn vẫn ở mép trên clip


from tests.test_voice import mp3_bytes  # noqa: E402,F401  (fixture)
