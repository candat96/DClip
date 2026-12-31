"""Clip có nhạc: tách giữ giọng, không sạch thì tắt tiếng, luôn báo; không dùng mô hình thật và không mạng."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from dclip import checkup, media, music
from dclip.clips import read_index, save_index
from dclip.edit import _clips_text, read_edit, usable_clips
from dclip.errors import Stopped
from dclip.export import measure_loudness
from dclip.fetch import SOURCES
from dclip.store import read_json, write_json_atomic
from dclip.timeline import build_timeline
from dclip.voice import read_voice_index
from tests.test_checkup import board  # noqa: F401
from tests.test_voice import mp3_bytes  # noqa: F401

QUIET = {"windows": 100, "music": 0, "loud_music": 0, "speech": 90}
SONG = {"windows": 100, "music": 60, "loud_music": 60, "speech": 50}


def _entry(v, cid="k01"):
    return next(c for c in read_index(v)["clips"] if c["id"] == cid)


def _run(v, cfg, *, find=SONG, left=QUIET, ids=("k01",), logs=None):
    def remove(src, out, cfg, **kw):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(Path(src).read_bytes())
        return left

    if isinstance(find, Exception):
        def look(*a, **k):
            raise find
    else:
        def look(*a, **k):
            return find
    music.ensure(v, cfg, log=(logs if logs is not None else []).append, ids=set(ids), find=look, remove=remove)


def _shot(v):
    tl = build_timeline(read_edit(v), read_index(v), read_voice_index(v), folder=v.folder, channel=v.channel,
                        graphics_dir=v.folder / "graphics", outline=read_json(v.path("outline.json")))
    return next(c for c in tl.clips if c.id == "g02" and c.track == "hinh"), tl


def _tag(v, song="Goodies của Ciara"):
    write_json_atomic(v.path(SOURCES), {_entry(v)["file"]: {"music": song}})


def test_untagged_music_is_removed_and_the_video_uses_the_clean_sound(board, cfg):  # noqa: F811
    logs: list[str] = []
    before = (board.folder / _entry(board)["file"]).read_bytes()
    _run(board, cfg, logs=logs)
    shot, tl = _shot(board)
    assert _entry(board)["music"]["state"] == "tach" and shot.volume > 0
    assert tl.media["k01"].path == music.clean_file(board.folder, _entry(board))
    assert any("Đã tách nhạc" in m and "k01" in m for m in logs)
    assert (board.folder / _entry(board)["file"]).read_bytes() == before
    item = next(i for i in checkup.run_checkup(board, log=lambda m: None)["items"] if "Đã tách nhạc" in i["text"])
    assert item["seg"] == "g02" and item["tab"] == "clips"


@pytest.mark.parametrize("left, why", [({**QUIET, "loud_music": 11}, "vẫn còn"), ({**QUIET, "speech": 4}, "không còn tiếng người nói")])
def test_music_that_cannot_be_cleaned_mutes_the_clip_and_says_so(board, cfg, left, why):  # noqa: F811
    logs: list[str] = []
    _run(board, cfg, left=left, logs=logs)
    c = _entry(board)
    shot, tl = _shot(board)
    assert c["music"]["state"] == "tat" and why in c["music"]["why"] and shot.volume == 0
    assert not [x for x in tl.captions if shot.start <= x["start"] < shot.start + shot.duration]  # không hiện lời bài hát
    assert any("Đã tắt tiếng" in m and "k01" in m for m in logs)
    assert any("Đã tắt tiếng clip k01" in i["text"] for i in checkup.run_checkup(board, log=lambda m: None)["items"])
    text = _clips_text(board, {"k01": usable_clips(read_index(board))["k01"]})
    assert "NO SOUND" in text and "Transcript" not in text


def test_clip_without_music_is_left_alone_and_checked_once(board, cfg):  # noqa: F811
    _run(board, cfg, find={**QUIET, "music": music.MIN_WINDOWS - 1})
    assert _entry(board)["music"]["state"] == "khong" and not music.clean_file(board.folder, _entry(board)).exists()
    assert _shot(board)[1].media["k01"].path == board.folder / _entry(board)["file"]
    _run(board, cfg, find=AssertionError("không được nghe lại"))
    assert not _entry(board)["music"].get("retry")


def test_tagged_song_is_cleaned_even_when_the_machine_barely_hears_it(board, cfg):  # noqa: F811
    _tag(board)
    _run(board, cfg, find=QUIET)
    assert _entry(board)["music"] == {"state": "tach", "song": "Goodies của Ciara", "why": ""}


@pytest.mark.parametrize("tagged", [True, False])
def test_no_model_mutes_a_known_song_reports_and_retries(board, cfg, tagged):  # noqa: F811
    if tagged:
        _tag(board)
    logs: list[str] = []
    _run(board, cfg, find=music.Missing("Chưa tải được bộ tách nhạc."), logs=logs)
    assert (_shot(board)[0].volume == 0) is tagged
    assert any("Chưa tải được" in m and "thử lại" in m for m in logs)
    texts = " ".join(i["text"] for i in checkup.run_checkup(board, log=lambda m: None)["items"])
    assert ("Đã tắt tiếng" if tagged else "Chưa kiểm được nhạc") in texts
    _run(board, cfg)
    assert _entry(board)["music"]["state"] == "tach"


def test_missing_clean_file_never_falls_back_to_the_music(board, cfg):  # noqa: F811
    _run(board, cfg)
    music.clean_file(board.folder, _entry(board)).unlink()
    assert _shot(board)[0].volume == 0
    _run(board, cfg)  # lần ghép sau tự làm lại
    assert _shot(board)[0].volume > 0


def test_owner_choice_wins_and_loudness_follows_the_sound_used(board, cfg):  # noqa: F811
    _run(board, cfg)
    asked = []
    measure_loudness(board, log=lambda m: None, measure=lambda p: asked.append(Path(p)) or -20.0)
    assert music.clean_file(board.folder, _entry(board)) in asked
    for choice, muted, name in (("tat", True, None), ("goc", False, Path(_entry(board)["file"]).name), ("tach", False, music.CLEAN)):
        index = read_index(board)
        next(c for c in index["clips"] if c["id"] == "k01")["sound"] = choice
        save_index(board, index)
        shot, tl = _shot(board)
        assert (shot.volume == 0) is muted and (name is None or tl.media["k01"].path.name == name)


def test_edits_made_while_listening_are_kept(board, cfg):  # noqa: F811
    def find(*a, **k):
        index = read_index(board)
        next(c for c in index["clips"] if c["id"] == "k01")["handle"] = "@moi"
        save_index(board, index)
        return QUIET

    music.ensure(board, cfg, log=lambda m: None, ids={"k01"}, find=find)
    assert _entry(board)["handle"] == "@moi" and _entry(board)["music"]["state"] == "khong"


def test_stop_is_not_swallowed(board, cfg):  # noqa: F811
    def find(*a, **k):
        raise Stopped()

    with pytest.raises(Stopped):
        music.ensure(board, cfg, log=lambda m: None, ids={"k01"}, find=find)
    assert "music" not in _entry(board)


def test_models_are_downloaded_once_and_a_broken_file_is_refused(cfg, net, monkeypatch):
    url = "https://mo-hinh.test/a.onnx"
    monkeypatch.setattr(music, "MODELS", {"a.onnx": (url, hashlib.sha256(b"dung").hexdigest())})
    net.get(url).respond(content=b"hong")
    with pytest.raises(music.Missing):
        music.get_models(cfg, log=lambda m: None)
    assert not music.models_ready(cfg) and not list(music.models_dir(cfg).iterdir())
    route = net.get(url).respond(content=b"dung")
    n = route.call_count
    music.get_models(cfg, log=lambda m: None)
    music.get_models(cfg, log=lambda m: None)
    assert music.models_ready(cfg) and route.call_count == n + 1


def test_split_keeps_length_and_level_when_the_model_passes_everything():
    """Mô hình giả trả nguyên phổ: khâu cắt khúc và ghép lại không được lệch hay làm méo tiếng."""
    import numpy as np

    class Same:
        def get_inputs(self):
            return [type("I", (), {"shape": [1, 4, 2048, 256]})()]

        def run(self, _, feed):
            return [feed["input"]]

    t = np.arange(44100 * 13 + 123) / 44100
    x = np.stack([np.sin(2 * np.pi * 440 * t), 0.5 * np.sin(2 * np.pi * 900 * t)]).astype(np.float32) * 0.3
    y = music.split_voice(x, Same()) / music.GAIN
    assert y.shape == x.shape and float(np.abs(y - x)[:, 4000:-4000].max()) < 0.01


def test_remove_music_keeps_picture_and_length(cfg, sample_clips, tmp_path, monkeypatch):
    monkeypatch.setattr(music, "get_models", lambda cfg, **k: tmp_path)
    monkeypatch.setattr(music, "_session", lambda p: None)
    monkeypatch.setattr(music, "split_voice", lambda s, session, **k: s * 0)
    monkeypatch.setattr(music, "hear", lambda s, session: QUIET)
    out = tmp_path / "ra" / "sach.mp4"
    for key in ("doc", "xoay", "ngan"):
        assert music.remove_music(sample_clips[key], out, cfg, log=lambda m: None) == QUIET
        a, b = media.probe(sample_clips[key]), media.probe(out)
        assert (b.width, b.height, b.has_audio) == (a.width, a.height, True) and abs(a.duration - b.duration) < 0.15
        assert media.loudness(out) is None
