from __future__ import annotations

import pytest

from dclip.clips import read_index
from dclip.errors import UserError
from dclip.store import read_json
from dclip.timeline import build_timeline
from dclip.voice import read_voice_index
from tests.capcut_helpers import make_video
from tests.test_voice import mp3_bytes  # noqa: F401  (fixture)


@pytest.fixture
def mp3(tmp_path, mp3_bytes):  # noqa: F811
    p = tmp_path / "v.mp3"
    p.write_bytes(mp3_bytes)
    return p


def _build(v, outline=True):
    return build_timeline(read_json(v.path("edit.json")), read_index(v), read_voice_index(v), folder=v.folder,
                          channel=v.channel, graphics_dir=v.folder / "graphics",
                          outline=read_json(v.path("outline.json")))


def _on(tl, track):
    return sorted([c for c in tl.clips if c.track == track], key=lambda c: c.start)


def test_build_timeline_layout(cfg, sample_clips, mp3):
    v = make_video(cfg, sample_clips, mp3)
    tl = _build(v)
    assert (tl.width, tl.height, tl.fps) == (1920, 1080, 30)
    assert tl.tracks == ["chu", "the", "hinh", "giong"]
    hinh = _on(tl, "hinh")
    assert [round(c.start, 2) for c in hinh] == [0.0, 2.5, 4.5, 5.9, 7.3, 8.75, 11.0]
    chapter, clip, kin1, kin2, kinetic, article, broll = hinh  # chữ động: mỗi câu một ảnh, theo lúc giọng đọc tới
    assert chapter.duration == 2.5 and tl.media[chapter.media].kind == "image"
    assert clip.media == "k01" and clip.source_in == 0.5 and clip.duration == 2.0
    assert clip.background == {"kind": "blur", "amount": 0.75} and clip.volume == 1.0
    assert clip.name == "g02"
    assert round(kin1.duration, 2) == 1.4 and round(kinetic.start + kinetic.duration, 2) == 8.75
    assert all(tl.media[c.media].kind == "image" for c in (kin1, kin2, kinetic)) and len({kin1.media, kin2.media, kinetic.media}) == 3
    assert article.duration == 2.25
    assert broll.media == "k02" and broll.volume == 0.0 and broll.duration == 1.75
    assert broll.source_in == pytest.approx(0.25)  # lùi lại để đủ 1,75 giây trong clip 2 giây
    giong = _on(tl, "giong")
    assert [round(c.start, 2) for c in giong] == [4.5, 8.75, 11.0]
    assert all(tl.media[c.media].kind == "audio" for c in giong)
    chu = _on(tl, "chu")
    texts = [(round(c.start, 2), round(c.start + c.duration, 2), c.style["content"]) for c in chu]
    assert (2.5, 4.5, "@shopper1") in texts
    assert (2.5, 4.5, "Walmart · Texas") in texts
    assert not [t for t in texts if 4.5 <= t[0] < 8.75]  # chữ động đã vẽ vào ảnh, không còn lớp chữ CapCut
    caps = [(round(c["start"], 2), c["text"]) for c in tl.captions]
    assert (2.6, "hello there friend.") in caps  # 0,6 − 0,5 + 2,5; chữ sửa helo → hello
    assert any(t.startswith("The state") for _, t in caps)
    assert any(t.startswith("Over the") for _, t in caps)
    assert not any("Chores" in t for _, t in caps)  # chữ động thì không có phụ đề


def test_build_timeline_no_gaps(cfg, sample_clips, mp3):
    v = make_video(cfg, sample_clips, mp3)
    tl = _build(v)
    hinh = _on(tl, "hinh")
    for a, b in zip(hinh, hinh[1:]):
        assert a.start + a.duration == pytest.approx(b.start)
    assert hinh[-1].start + hinh[-1].duration == pytest.approx(2.5 + 2.0 + 4.25 + 2.25 + 1.75)


def test_build_timeline_missing_voice(cfg, sample_clips, mp3):
    v = make_video(cfg, sample_clips, mp3)
    index = read_voice_index(v)
    del index["items"]["g04"]
    with pytest.raises(UserError) as err:
        build_timeline(read_json(v.path("edit.json")), read_index(v), index, folder=v.folder, channel=v.channel,
                       graphics_dir=v.folder / "graphics", outline=read_json(v.path("outline.json")))
    assert "g04" in str(err.value) and "Giọng" in str(err.value)


def test_a_long_label_stays_inside_the_frame():
    from dclip.timeline import LABEL_STYLE, _left_text, measure_text
    text = "Florida Mall and Merritt Square Mall · November 2026"
    c = _left_text("n", 0.0, 2.0, text, LABEL_STYLE, left=0.77, top=0.05, name="g1")
    w, _ = measure_text({**LABEL_STYLE, "content": text})
    assert c.offset_x + 0.5 + w / 2 <= 0.99
    short = _left_text("n", 0.0, 2.0, "Ohio", LABEL_STYLE, left=0.35, top=0.05, name="g1")
    assert abs(short.offset_x + 0.5 - measure_text({**LABEL_STYLE, "content": "Ohio"})[0] / 2 - 0.35) < 1e-6
