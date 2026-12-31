"""Task 15: phụ đề theo clip, dừng hình, cân âm lượng, chuyển cảnh, zoom chậm."""

from __future__ import annotations

import copy

import pytest
from PIL import Image, ImageStat

from dclip import media
from dclip.clips import inspect_clips, read_index, save_index
from dclip.edit import validate
from dclip.export import run_capcut
from dclip.store import read_json, write_json_atomic
from dclip.timeline import build_timeline, gain
from dclip.voice import read_voice_index
from tests.capcut_helpers import EDIT, fake_capcut, make_video
from tests.test_clips_inspect import Ask, _answer, _ready_clips
from tests.test_clips_inspect import video as inspect_video  # noqa: F401 (fixture)
from tests.test_edit import CLIPS, OUTLINE, _clip
from tests.test_voice import mp3_bytes  # noqa: F401 (fixture)


@pytest.fixture
def mp3(tmp_path, mp3_bytes):  # noqa: F811
    p = tmp_path / "v.mp3"
    p.write_bytes(mp3_bytes)
    return p


@pytest.fixture
def video(cfg, sample_clips, mp3):
    return make_video(cfg, sample_clips, mp3)


def _build(v, edit=None):
    return build_timeline(edit or read_json(v.path("edit.json")), read_index(v), read_voice_index(v), folder=v.folder,
                          channel=v.channel, graphics_dir=v.folder / "graphics", outline=read_json(v.path("outline.json")))


def _hinh(tl):
    return sorted([c for c in tl.clips if c.track == "hinh"], key=lambda c: c.start)


# ---------- 1. phụ đề: không chồng lên chữ in sẵn ----------


def test_inspect_has_captions(cfg, inspect_video):  # noqa: F811
    _ready_clips(inspect_video, 2)

    def answer(prompt, kw):
        out = _answer(["k01", "k02"])
        out["clips"][0]["has_captions"] = True
        return out

    inspect_clips(inspect_video, cfg, log=lambda m: None, ask=Ask(answer))
    clips = {c["id"]: c for c in read_index(inspect_video)["clips"]}
    assert clips["k01"]["has_captions"] is True
    assert clips["k02"]["has_captions"] is False


def test_validate_captions_default():
    clips = {"clips": [_clip("k01", has_captions=True), _clip("k02")]}
    edit = {"segments": [{"id": "g01", "kind": "clip", "clip": "k01", "in": 0, "out": 5},
                         {"id": "g02", "kind": "clip", "clip": "k02", "in": 0, "out": 5},
                         {"id": "g03", "kind": "clip", "clip": "k01", "in": 6, "out": 9, "captions": True}]}
    out, _ = validate(edit, clips, OUTLINE)
    assert [s["captions"] for s in out["segments"]] == [False, True, True]


def test_build_timeline_skips_captions_for_burned_in(video):
    index = read_index(video)
    index["clips"][0]["has_captions"] = True
    save_index(video, index)
    edit = copy.deepcopy(EDIT)
    edit["segments"][1].pop("captions", None)
    tl = _build(video, edit)
    assert not any(c["text"].startswith("hello") for c in tl.captions)
    edit["segments"][1]["captions"] = True
    tl = _build(video, edit)
    assert any(c["text"].startswith("hello") for c in tl.captions)


# ---------- 2. lời bình dừng hình ----------


def test_validate_freeze_defaults_to_previous_clip():
    edit = {"segments": [
        {"id": "g01", "kind": "narration", "text": "Too early.", "visual": "freeze"},
        {"id": "g02", "kind": "clip", "clip": "k01", "in": 2, "out": 8},
        {"id": "g03", "kind": "narration", "text": "Over the frozen frame.", "visual": "freeze"},
        {"id": "g04", "kind": "narration", "text": "Bad clip given.", "visual": "freeze", "freeze": {"clip": "k03", "at": 1}},
        {"id": "g05", "kind": "narration", "text": "Own pick.", "visual": "freeze", "freeze": {"clip": "k02", "at": 99}},
    ]}
    out, warnings = validate(edit, CLIPS, OUTLINE)
    segs = {s["id"]: s for s in out["segments"]}
    assert segs["g01"]["visual"] == "kinetic" and "freeze" not in segs["g01"]
    assert segs["g03"]["freeze"] == {"clip": "k01", "at": 7.9}
    assert segs["g04"]["freeze"] == {"clip": "k01", "at": 7.9}
    assert segs["g05"]["freeze"] == {"clip": "k02", "at": 29.9}
    assert any("g01" in w for w in warnings)


def test_build_timeline_freeze(video):
    edit = copy.deepcopy(EDIT)
    edit["segments"][2] = {"id": "g03", "kind": "narration", "text": "Chores cost time.", "visual": "freeze",
                           "freeze": {"clip": "k01", "at": 2.4}}
    tl = _build(video, edit)
    seg = next(c for c in _hinh(tl) if c.name == "g03")
    m = tl.media[seg.media]
    assert m.kind == "image" and m.path.is_file() and (m.width, m.height) == (720, 1280)
    assert seg.background == {"kind": "blur", "amount": 0.75}
    assert [k.value for k in seg.keys["scale"]] == [1.0, 1.05]
    assert any(c["text"].startswith("Chores") for c in tl.captions)
    assert not [c for c in tl.clips if c.track == "chu" and c.name == "g03"]


def test_freeze_style_follows_channel(video):
    edit = copy.deepcopy(EDIT)
    edit["segments"][2] = {"id": "g03", "kind": "narration", "text": "Chores.", "visual": "freeze",
                           "freeze": {"clip": "k01", "at": 2.4}}
    dim = _build(video, edit)
    video.channel.brand["freeze"] = "mono"
    mono = _build(video, edit)
    pick = lambda tl: tl.media[next(c for c in _hinh(tl) if c.name == "g03").media].path  # noqa: E731
    assert pick(dim) != pick(mono)
    r, g, b = Image.open(pick(mono)).convert("RGB").split()
    assert ImageStat.Stat(r).mean == pytest.approx(ImageStat.Stat(b).mean, abs=1.5)


# ---------- 3. âm lượng ----------


def test_gain():
    assert gain(-16.0) == pytest.approx(1.0)
    assert gain(-26.0) == pytest.approx(10 ** 0.5, rel=1e-3)
    assert gain(-10.0) == pytest.approx(10 ** (-6 / 20), rel=1e-3)
    assert gain(-36.0) == pytest.approx(10.0)  # clip quay nhỏ tiếng vẫn nghe bằng giọng dẫn
    assert gain(-70.0) == 10.0 and gain(5.0) == 0.25  # CapCut cho tăng tối đa 20 dB
    assert gain(None) == 1.0


def test_build_timeline_gain(video):
    index = read_index(video)
    index["clips"][0]["lufs"] = -26.0
    save_index(video, index)
    voice = read_voice_index(video)
    voice["items"]["g04"]["lufs"] = -10.0
    write_json_atomic(video.folder / "voice" / "index.json", voice)
    tl = _build(video)
    clip = next(c for c in _hinh(tl) if c.name == "g02")
    assert clip.volume == pytest.approx(10 ** 0.5, rel=1e-3)
    voices = {c.name: c for c in tl.clips if c.track == "giong"}
    assert voices["g04"].volume == pytest.approx(10 ** (-6 / 20), rel=1e-3)
    assert voices["g03"].volume == 1.0
    assert next(c for c in _hinh(tl) if c.name == "g05").volume == 0.0  # b-roll vẫn tắt tiếng


def test_loudness_and_freeze_frame(sample_clips, tmp_path):
    lufs = media.loudness(sample_clips["doc"])
    assert lufs is not None and -60 < lufs < 0
    assert media.loudness(sample_clips["ngang"]) is None
    dim = media.freeze_frame(sample_clips["doc"], 0.5, tmp_path / "a.png", style="dim")
    mono = media.freeze_frame(sample_clips["doc"], 0.5, tmp_path / "b.png", style="mono")
    raw = media.freeze_frame(sample_clips["doc"], 0.5, tmp_path / "c.png", style="none")
    assert Image.open(dim).size == (720, 1280)
    mean = lambda p: ImageStat.Stat(Image.open(p).convert("L")).mean[0]  # noqa: E731
    assert mean(dim) < mean(raw) * 0.7
    assert mean(mono) < mean(raw)


def test_run_capcut_measures_missing_loudness(cfg, video, tmp_path):
    seen = []

    def measure(path):
        seen.append(path.name)
        return -20.0

    index = read_index(video)
    index["clips"][1]["lufs"] = -18.0
    save_index(video, index)
    run_capcut(video, cfg, log=lambda m: None, home=fake_capcut(tmp_path / "cc"), running=lambda: False, measure=measure)
    clips = {c["id"]: c for c in read_index(video)["clips"]}
    assert clips["k01"]["lufs"] == -20.0 and clips["k02"]["lufs"] == -18.0
    assert all(item["lufs"] == -20.0 for item in read_voice_index(video)["items"].values())
    assert "doc.mp4" in seen and "video của tôi (1).mp4" not in seen
    seen.clear()
    run_capcut(video, cfg, log=lambda m: None, home=fake_capcut(tmp_path / "cc2"), running=lambda: False, measure=measure)
    assert seen == []


# ---------- 4–5. chuyển cảnh, zoom chậm ----------


def test_build_timeline_dissolve_rules(video):
    edit = copy.deepcopy(EDIT)
    edit["segments"].insert(2, {"id": "g02b", "kind": "clip", "clip": "k02", "in": 0.0, "out": 1.5})
    tl = _build(video, edit)
    by = {c.name: c for c in _hinh(tl)}
    dissolve = {"id": "concat.dissolve", "duration": 0.4}
    assert by["g01"].transition_in is None  # đoạn đầu
    assert by["g02"].transition_in == dissolve  # thẻ chương → clip
    assert by["g02b"].transition_in is None  # clip → clip: cắt thẳng
    assert by["g03"].transition_in == dissolve  # clip → chữ động
    assert by["g04"].transition_in == dissolve
    assert by["g05"].transition_in == dissolve  # thẻ → b-roll


def test_build_timeline_slow_zoom(video):
    tl = _build(video)
    by = {c.name: c for c in _hinh(tl)}
    for name in ("g02", "g05"):
        assert [k.value for k in by[name].keys["scale"]] == [1.0, 1.05]
    assert "scale" not in by["g01"].keys
