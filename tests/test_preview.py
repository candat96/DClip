"""🎬 Xem thử: MP4 720p ghép từ đúng dòng thời gian xuất CapCut."""

from __future__ import annotations

import json
import subprocess

import pytest
from PIL import Image

from dclip import preview
from dclip.clips import read_index
from dclip.store import read_json
from dclip.timeline import Clip, Media, Timeline, build_timeline
from dclip.voice import read_voice_index
from tests.capcut_helpers import make_video
from tests.test_voice import mp3_bytes  # noqa: F401  (fixture)


@pytest.fixture
def mp3(tmp_path, mp3_bytes):  # noqa: F811
    p = tmp_path / "v.mp3"
    p.write_bytes(mp3_bytes)
    return p


def _probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, encoding="utf-8").stdout
    return json.loads(out)


def _timeline(v):
    return build_timeline(read_json(v.path("edit.json")), read_index(v), read_voice_index(v), folder=v.folder,
                          channel=v.channel, graphics_dir=v.folder / "graphics",
                          outline=read_json(v.path("outline.json")))


def test_shots_cover_every_frame(tmp_path):
    img = tmp_path / "a.png"
    Image.new("RGB", (1920, 1080)).save(img)
    tl = Timeline(media={"a": Media("a", img, "image", 1920, 1080)}, clips=[
        Clip("x", "hinh", "media", 0.0, 1.01, media="a"),
        Clip("y", "hinh", "media", 1.5, 1.0, media="a"),  # khoảng trống 1,01 → 1,5 thành màn đen
        Clip("t", "the", "media", 1.6, 0.5, media="a"),
    ], captions=[{"start": 0.2, "end": 0.8, "text": "hello"}], caption_style={"fontSize": 0.05, "color": "#ffffff"})
    shots = preview.plan(tl, tmp_path / "chu")
    assert [(s.first, s.frames) for s in shots] == [(0, 30), (30, 15), (45, 30)]
    assert shots[1].clip is None  # màn đen
    assert [(round(a, 2), round(b, 2)) for a, b, _ in shots[0].overlays] == [(0.2, 0.8)]
    assert [(round(a, 2), round(b, 2)) for a, b, _ in shots[2].overlays] == [(0.1, 0.6)]


def test_caption_png_sits_low_and_centered(tmp_path):
    p = preview.text_png({"fontSize": 0.05, "color": "#ffffff", "background": "#000000a6", "align": "center",
                          "maxWidth": 0.8}, "Hello there friend.", 0.0, 0.38, tmp_path)
    img = Image.open(p)
    assert img.size == (preview.PW, preview.PH)
    box = img.getbbox()
    assert box[1] > preview.PH * 0.75 and abs((box[0] + box[2]) / 2 - preview.PW / 2) < 4


def test_render_matches_timeline_and_reuses_shots(cfg, sample_clips, mp3, tmp_path):
    v = make_video(cfg, sample_clips, mp3)
    tl = _timeline(v)
    end = max(c.start + c.duration for c in tl.clips)
    out = tmp_path / "xem thử.mp4"
    calls = []

    def run(args, **kw):
        calls.append(args)
        return preview.media.run_tool(args, **kw)

    preview.render(tl, out, work=tmp_path / "tam", log=lambda _: None, run=run)
    info = _probe(out)
    kinds = {s["codec_type"]: s for s in info["streams"]}
    assert kinds["video"]["width"] == 1280 and kinds["video"]["height"] == 720 and "audio" in kinds
    assert float(info["format"]["duration"]) == pytest.approx(end, abs=0.15)
    first = len(calls)
    calls.clear()
    preview.render(tl, out, work=tmp_path / "tam", log=lambda _: None, run=run)
    assert len(calls) < first and len(calls) <= 3  # cảnh đã ghép được dùng lại, chỉ nối và trộn tiếng


def test_run_preview_records_freshness(cfg, sample_clips, mp3):
    v = make_video(cfg, sample_clips, mp3)
    assert preview.read_preview(v)["ready"] is False
    preview.run_preview(v, cfg, log=lambda _: None)
    state = preview.read_preview(v)
    assert state["ready"] is True and state["stale"] is False and v.path(preview.FILE).is_file()
    edit = read_json(v.path("edit.json"))
    edit["segments"][2]["label"] = "TEXAS"
    v.path("edit.json").write_text(json.dumps(edit), encoding="utf-8")
    assert preview.read_preview(v)["stale"] is True


def test_web_preview_flow(cfg, sample_clips, mp3):
    import time

    from fastapi.testclient import TestClient

    from dclip.web import create_app

    v = make_video(cfg, sample_clips, mp3)
    base = f"/api/channels/{v.channel.id}/videos/{v.id}"
    with TestClient(create_app(cfg, fakes={}), base_url="http://127.0.0.1") as c:
        assert c.get(f"{base}/preview").json()["ready"] is False
        assert c.get(f"{base}/preview.mp4").status_code == 400
        job = c.post(f"{base}/preview").json()
        assert job["title"] == "Xem thử"
        for _ in range(600):
            data = c.get(base).json()
            if data["job"]["status"] not in ("cho", "chay"):
                break
            time.sleep(0.05)
        assert data["job"]["status"] == "xong", data["job"]
        state = c.get(f"{base}/preview").json()
        assert state["ready"] is True and state["stale"] is False
        r = c.get(f"{base}/preview.mp4", headers={"Range": "bytes=0-99"})
        assert r.status_code == 206 and r.headers["content-type"] == "video/mp4" and len(r.content) == 100
