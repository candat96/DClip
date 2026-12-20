"""Task 16: thẻ bài báo động (vệt vàng tô dần, trượt lên), thẻ trích lời cạnh clip."""

from __future__ import annotations

import copy

import pytest
from PIL import Image

from dclip import graphics
from dclip.clips import read_index, save_index
from dclip.edit import validate
from dclip.store import read_json, write_json_atomic
from dclip.timeline import build_timeline
from dclip.voice import read_voice_index
from tests.capcut_helpers import EDIT, FACT, make_video
from tests.test_edit import OUTLINE, _clip
from tests.test_voice import mp3_bytes  # noqa: F401 (fixture)


@pytest.fixture
def video(cfg, sample_clips, tmp_path, mp3_bytes):  # noqa: F811
    mp3 = tmp_path / "v.mp3"
    mp3.write_bytes(mp3_bytes)
    return make_video(cfg, sample_clips, mp3)


def _build(v, edit):
    return build_timeline(edit, read_index(v), read_voice_index(v), folder=v.folder, channel=v.channel,
                          graphics_dir=v.folder / "graphics", outline=read_json(v.path("outline.json")))


def _yellow(img: Image.Image) -> int:
    px = img.convert("RGBA").resize((480, 270)).get_flattened_data()
    return sum(1 for r, g, b, a in px if a > 200 and r > 230 and 210 < g < 245 and b < 140)


def test_article_layers_progress(tmp_path):
    bg, cards = graphics.article_layers(FACT, accent="#F5C518", out_dir=tmp_path, steps=4)
    assert Image.open(bg).size == (1920, 1080) and Image.open(bg).mode == "RGB"
    assert len(cards) == 5
    imgs = [Image.open(p) for p in cards]
    assert all(i.size == (1920, 1080) and i.mode == "RGBA" for i in imgs)
    assert imgs[0].getpixel((5, 5))[3] == 0  # góc ngoài thẻ trong suốt
    counts = [_yellow(i) for i in imgs]
    assert counts[0] == 0 and counts == sorted(counts) and counts[-1] > counts[1] > 0
    again = graphics.article_layers(FACT, accent="#F5C518", out_dir=tmp_path, steps=4)
    assert again == (bg, cards)


def test_pull_quote_card(tmp_path):
    words = "I stop around 20 and make sure I can recharge".split()
    first = graphics.pull_quote_card(words, 1, "@meandmyev", accent="#F5C518", out_dir=tmp_path)
    full = graphics.pull_quote_card(words, len(words), "@meandmyev", accent="#F5C518", out_dir=tmp_path)
    assert first != full
    a, b = Image.open(first), Image.open(full)
    assert a.size == (1920, 1080) and a.mode == "RGBA"
    assert a.getpixel((1500, 540))[3] == 0  # nửa phải trống cho clip
    assert a.getpixel((480, 540))[3] == 255  # thẻ ở nửa trái
    dark = lambda img: sum(1 for p in img.convert("RGBA").get_flattened_data() if p[3] == 255 and max(p[:3]) < 60)  # noqa: E731
    assert dark(b) > dark(a)
    pink = lambda img: sum(1 for p in img.convert("RGBA").get_flattened_data() if p[3] == 255 and p[0] > 220 and p[1] < 190 and p[2] > 150)  # noqa: E731
    assert pink(a) > 500  # con số 20 được tô


def test_validate_pull_quote():
    clips = {"clips": [_clip("k01", 41.2), _clip("k02", 30.0, width=1280, height=720)]}
    edit = {"segments": [
        {"id": "g01", "kind": "clip", "clip": "k01", "in": 5, "out": 20,
         "pull_quote": {"text": "I stop around 20", "start": 3, "end": 9}},
        {"id": "g02", "kind": "clip", "clip": "k01", "in": 21, "out": 30, "pull_quote": {"text": "  ", "start": 22, "end": 25}},
        {"id": "g03", "kind": "clip", "clip": "k02", "in": 0, "out": 9, "pull_quote": {"text": "Wide", "start": 1, "end": 3}},
        {"id": "g04", "kind": "clip", "clip": "k01", "in": 31, "out": 40, "pull_quote": {"text": "Late", "start": 41, "end": 44}},
    ]}
    out, warnings = validate(edit, clips, OUTLINE)
    segs = {s["id"]: s for s in out["segments"]}
    assert segs["g01"]["pull_quote"] == {"text": "I stop around 20", "start": 5.0, "end": 9.0}
    for gid in ("g02", "g03", "g04"):
        assert "pull_quote" not in segs[gid]
    assert any("g03" in w for w in warnings) and any("g04" in w for w in warnings)


def test_build_timeline_article_layers(video):
    tl = _build(video, read_json(video.path("edit.json")))
    seg = next(c for c in tl.clips if c.track == "hinh" and c.name == "g04")
    layers = sorted((c for c in tl.clips if c.track == "the" and c.name == "g04"), key=lambda c: c.start)
    assert tl.tracks == ["chu", "the", "hinh", "giong"]
    assert len(layers) == 5
    assert layers[0].start == pytest.approx(seg.start)
    assert layers[1].start == pytest.approx(seg.start + 0.5)
    assert layers[-1].start == pytest.approx(seg.start + 0.7 * seg.duration)
    assert layers[-1].start + layers[-1].duration == pytest.approx(seg.start + seg.duration)
    for a, b in zip(layers, layers[1:]):
        assert a.start + a.duration == pytest.approx(b.start)
    first = layers[0]
    assert [k.value for k in first.keys["opacity"]] == [0.0, 1.0]
    assert [k.value for k in first.keys["offsetY"]] == [0.06, 0.0]
    assert first.keys["opacity"][1].at == pytest.approx(0.4 / first.duration)
    assert "opacity" not in layers[1].keys


def test_build_timeline_pull_quote(video):
    edit = copy.deepcopy(EDIT)
    edit["segments"][1]["pull_quote"] = {"text": "hello there friend.", "start": 0.6, "end": 1.8}
    tl = _build(video, edit)
    clip = next(c for c in tl.clips if c.track == "hinh" and c.name == "g02")
    assert clip.offset_x == pytest.approx(0.2)
    handle = next(c for c in tl.clips if c.id == "g02-ten")
    label = next(c for c in tl.clips if c.id == "g02-nhan")
    left_edge = 0.7 - (720 / 1280) * (1080 / 1920) / 2
    assert handle.offset_x + 0.5 < 0.3 and handle.offset_y + 0.5 < 0.2  # @tên ở vùng mờ trái, trên thẻ trích lời
    assert label.offset_x + 0.5 > left_edge  # nhãn nằm trên clip đã dời phải
    cards = sorted((c for c in tl.clips if c.track == "the" and c.name == "g02"), key=lambda c: c.start)
    assert len(cards) == 3
    assert [c.start for c in cards] == pytest.approx([0.6 - 0.5 + 2.5, 1.0 - 0.5 + 2.5, 1.4 - 0.5 + 2.5])
    assert cards[-1].start + cards[-1].duration == pytest.approx(clip.start + clip.duration)
    assert [k.value for k in cards[0].keys["opacity"]] == [0.0, 1.0]


def test_save_same_file_at_once(tmp_path, monkeypatch):
    """Bảng dựng xin xem trước nhiều đoạn giống nhau cùng lúc: hai lượt ghi cùng một ảnh không được làm hỏng nhau."""
    import os
    import threading
    from pathlib import Path

    from PIL import Image

    from dclip import graphics

    path = tmp_path / "a.png"
    real = os.replace
    gate = threading.Barrier(2)

    def slow_replace(src, dst):
        if str(dst) == str(path):
            gate.wait(timeout=5)
            if Path(dst).exists():
                raise PermissionError(32, "being used by another process")
        return real(src, dst)

    monkeypatch.setattr(graphics.os, "replace", slow_replace)
    errors = []

    def one():
        try:
            graphics._save(Image.new("RGB", (8, 8), "red"), path)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=one) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert path.is_file() and list(tmp_path.glob("*.tmp.png")) == []
