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


def _card_timeline(tmp_path, n=2, seconds=3.0):
    img = tmp_path / "den.png"
    Image.new("RGB", (1920, 1080), (10, 10, 10)).save(img)
    clips = [Clip(f"x{i}", "hinh", "media", i * seconds, seconds, media="a") for i in range(n)]
    return Timeline(media={"a": Media("a", img, "image", 1920, 1080)}, clips=clips,
                    captions=[{"start": 2.0, "end": 2.9, "text": "LATE CAPTION"}],
                    caption_style={"fontSize": 0.08, "color": "#ffffff", "background": "#ffffffff"},
                    caption_offset_y=0.38)


def test_overlay_is_read_once_and_still_shows_late(tmp_path):
    tl = _card_timeline(tmp_path, n=1)
    shot = preview.plan(tl, tmp_path / "chu")[0]
    args = preview._shot_args(shot, tl, tmp_path / "o.mp4")
    png_at = args.index(str(shot.overlays[0][2]))
    assert args[png_at - 2:png_at] == [str(tmp_path / "den.png"), "-i"]  # ảnh đè: một khung, không lặp/không -t
    out = tmp_path / "xem.mp4"
    preview.render(tl, out, work=tmp_path / "tam", log=lambda _: None)
    for t, lit in ((1.0, False), (2.5, True)):
        frame = tmp_path / f"f{t}.png"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1", str(frame)])
        bottom = Image.open(frame).convert("L").crop((400, 560, 880, 700))
        assert (max(bottom.get_flattened_data()) > 200) is lit, t


def test_same_shot_is_made_once_and_sound_files_are_cleaned(tmp_path):
    tl = _card_timeline(tmp_path, n=2)
    tl.captions = []
    made = []

    def run(args, **kw):
        if "-frames:v" in args:
            made.append(args[-1])
        return preview.media.run_tool(args, **kw)

    work = tmp_path / "tam"
    preview.render(tl, tmp_path / "xem.mp4", work=work, log=lambda _: None, run=run)
    assert len(made) == 1
    assert not list(work.glob("*.wav")) and not list(work.glob("*.tam.mp4"))


def _tone(path, seconds=4.0):
    """Clip MP4 như tải từ TikTok (aac 44,1 kHz): cắt từ giữa clip thì mốc giờ tiếng không bắt đầu ở 0."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=44100:duration={seconds}",
                    "-f", "lavfi", "-i", f"color=s=64x64:d={seconds}", "-ac", "2", "-c:a", "aac", str(path)], check=True)
    return path


@pytest.mark.parametrize("chunk", [1, 2, 40])
def test_every_sound_plays_at_its_own_time(tmp_path, monkeypatch, chunk):
    """Nhiều file tiếng phải trộn theo nhóm; nhóm sau không được dồn lên đầu video."""
    import array
    import wave

    monkeypatch.setattr(preview, "AUDIO_CHUNK", chunk)
    tone = _tone(tmp_path / "t.mp4")
    starts = [0.0, 3.0, 6.0, 9.0]
    wav = preview._audio([(tone, src, 1.0, s, 1.0) for s, src in zip(starts, (0.5, 0.0, 0.7, 1.3))], 12.0, tmp_path, preview.media.run_tool)
    with wave.open(str(wav)) as w:
        rate, ch = w.getframerate(), w.getnchannels()
        data = array.array("h", w.readframes(w.getnframes()))
    assert len(data) / ch / rate == pytest.approx(12.0, abs=0.05)
    loud = [max(abs(x) for x in data[int((s + .3) * rate) * ch:int((s + .7) * rate) * ch]) > 500 for s in range(12)]
    assert [s for s in range(12) if loud[s]] == [0, 3, 6, 9]
