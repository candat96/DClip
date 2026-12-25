from __future__ import annotations

import copy
from datetime import date
from pathlib import Path

import pytest

from dclip.channels import create_channel, save_channel
from dclip.clips import save_index
from dclip.config import set_secret, load_config
from dclip.errors import UserError
from dclip.store import read_json, write_json_atomic
from dclip.videos import create_video, read_state
from dclip.voice import run_voice, save_upload
from dclip.voice.ai33 import Speech
from dclip.whisper import Word


@pytest.fixture(scope="session")
def mp3_bytes(tmp_path_factory) -> bytes:
    from tests.conftest import _ff

    out = tmp_path_factory.mktemp("mp3") / "im lặng.mp3"
    _ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "1", "-c:a", "libmp3lame", str(out))
    return out.read_bytes()


@pytest.fixture(autouse=True)
def _no_retakes(monkeypatch):
    """Lời chép giả ở đây không khớp lời bình; việc đọc lại khi lỗi có test riêng trong test_auto."""
    import dclip.voice

    monkeypatch.setattr(dclip.voice, "RETAKES", 0)


class FakeClient:
    def __init__(self, audio: bytes):
        self.audio = audio
        self.calls = []

    def synthesize(self, text, *, voice_id, speed=1.0, **kw):
        self.calls.append((text, voice_id, speed))
        return Speech(audio=self.audio, characters=len(text))


def fake_transcribe(path, cfg):
    return [Word("Chores", 0.05, 0.41), Word("cost", 0.5, 0.8)]


EDIT = {"version": 1, "warnings": [], "segments": [
    {"id": "g01", "kind": "chapter", "number": 1, "title": "One"},
    {"id": "g02", "kind": "narration", "text": "First line.", "visual": "kinetic"},
    {"id": "g03", "kind": "narration", "text": "Second line.", "visual": "kinetic"},
    {"id": "g04", "kind": "narration", "text": "Third line.", "visual": "kinetic"},
]}


@pytest.fixture
def video(cfg):
    ch = create_channel(cfg, "Kênh thử")
    ch.voice.update(provider="ai33", voice_id="minimax_abc", speed=1.1)
    save_channel(ch)
    v = create_video(ch, "Topic", [], "", today=date(2026, 12, 18))
    write_json_atomic(v.path("edit.json"), copy.deepcopy(EDIT))
    return v


def test_run_voice_one_file_per_narration(cfg, video, mp3_bytes):
    client = FakeClient(mp3_bytes)
    index = run_voice(video, cfg, log=lambda m: None, client=client, transcribe=fake_transcribe)
    assert [c[0] for c in client.calls] == ["First line.", "Second line.", "Third line."]
    assert all(c[1] == "minimax_abc" and c[2] == 1.1 for c in client.calls)
    assert set(index["items"]) == {"g02", "g03", "g04"}
    item = index["items"]["g02"]
    assert (video.folder / item["file"]).is_file()
    assert 0.9 <= item["duration"] <= 1.2
    assert item["words"][0] == {"w": "Chores", "s": 0.05, "e": 0.41}
    assert read_json(video.path("voice/index.json")) == index
    assert read_state(video)["steps"]["voice"]["status"] == "xong"


def test_run_voice_only_changed_segments(cfg, video, mp3_bytes):
    run_voice(video, cfg, log=lambda m: None, client=FakeClient(mp3_bytes), transcribe=fake_transcribe)
    edit = read_json(video.path("edit.json"))
    edit["segments"][2]["text"] = "Second line, sharper."
    write_json_atomic(video.path("edit.json"), edit)
    client = FakeClient(mp3_bytes)
    run_voice(video, cfg, log=lambda m: None, client=client, transcribe=fake_transcribe)
    assert [c[0] for c in client.calls] == ["Second line, sharper."]


def test_run_voice_reuses_by_text_after_reorder(cfg, video, mp3_bytes):
    run_voice(video, cfg, log=lambda m: None, client=FakeClient(mp3_bytes), transcribe=fake_transcribe)
    edit = read_json(video.path("edit.json"))
    edit["segments"][1]["id"], edit["segments"][3]["id"] = "g09", "g10"
    write_json_atomic(video.path("edit.json"), edit)
    client = FakeClient(mp3_bytes)
    index = run_voice(video, cfg, log=lambda m: None, client=client, transcribe=fake_transcribe)
    assert client.calls == []
    assert set(index["items"]) == {"g09", "g03", "g10"}


def test_run_voice_voice_changed_rereads_all(cfg, video, mp3_bytes):
    run_voice(video, cfg, log=lambda m: None, client=FakeClient(mp3_bytes), transcribe=fake_transcribe)
    video.channel.voice["voice_id"] = "minimax_other"
    save_channel(video.channel)
    client = FakeClient(mp3_bytes)
    run_voice(video, cfg, log=lambda m: None, client=client, transcribe=fake_transcribe)
    assert len(client.calls) == 3


def test_run_voice_upload_provider_waits(cfg, video, mp3_bytes):
    video.channel.voice["provider"] = "upload"
    save_channel(video.channel)
    run_voice(video, cfg, log=lambda m: None, transcribe=fake_transcribe)
    st = read_state(video)["steps"]["voice"]
    assert st["status"] == "cho-ban"
    assert "g02" in st["why"] and "g04" in st["why"]
    for sid in ("g02", "g03", "g04"):
        save_upload(video, sid, mp3_bytes, ".mp3")
    index = run_voice(video, cfg, log=lambda m: None, transcribe=fake_transcribe)
    assert read_state(video)["steps"]["voice"]["status"] == "xong"
    assert index["items"]["g03"]["duration"] > 0.5
    assert index["items"]["g03"]["words"]


def test_save_upload_rejects_unknown_type(video):
    with pytest.raises(UserError):
        save_upload(video, "g02", b"x", ".exe")
    with pytest.raises(UserError):
        save_upload(video, "g01", b"x", ".mp3")  # g01 là thẻ chương


def test_run_voice_missing_key_message(cfg, video):
    with pytest.raises(UserError) as err:
        run_voice(video, cfg, log=lambda m: None, transcribe=fake_transcribe)
    assert "trang Cài đặt" in str(err.value)
    st = read_state(video)["steps"]["voice"]
    assert st["status"] == "loi" and "trang Cài đặt" in st["error"]


def test_run_voice_missing_voice_id(cfg, video, mp3_bytes):
    video.channel.voice["voice_id"] = ""
    save_channel(video.channel)
    with pytest.raises(UserError) as err:
        run_voice(video, cfg, log=lambda m: None, client=FakeClient(mp3_bytes), transcribe=fake_transcribe)
    assert "trang Kênh" in str(err.value)


def test_removed_segments_files_cleaned(cfg, video, mp3_bytes):
    run_voice(video, cfg, log=lambda m: None, client=FakeClient(mp3_bytes), transcribe=fake_transcribe)
    old = video.folder / "voice" / "g04.mp3"
    assert old.is_file()
    edit = read_json(video.path("edit.json"))
    edit["segments"] = edit["segments"][:3]
    write_json_atomic(video.path("edit.json"), edit)
    index = run_voice(video, cfg, log=lambda m: None, client=FakeClient(mp3_bytes), transcribe=fake_transcribe)
    assert "g04" not in index["items"]
    assert not old.exists()
    assert list((video.channel.folder / ".da-xoa").rglob("*g04.mp3"))


class TaggedClient:
    """Mỗi câu một file khác nhau (mp3 + đuôi là chữ của câu) để biết file nào là giọng câu nào."""

    def __init__(self, audio: bytes):
        self.audio = audio
        self.calls = []

    def synthesize(self, text, *, voice_id, speed=1.0, **kw):
        self.calls.append(text)
        return Speech(audio=self.audio + text.encode(), characters=len(text))


def test_reuse_after_ids_shift_keeps_each_sentence_audio(cfg, video, mp3_bytes):
    run_voice(video, cfg, log=lambda m: None, client=TaggedClient(mp3_bytes), transcribe=fake_transcribe)
    edit = read_json(video.path("edit.json"))
    for seg, new in zip(edit["segments"][1:], ("g03", "g04", "g05")):  # dựng lại: mã dời lên 1
        seg["id"] = new
    write_json_atomic(video.path("edit.json"), edit)
    client = TaggedClient(mp3_bytes)
    index = run_voice(video, cfg, log=lambda m: None, client=client, transcribe=fake_transcribe)
    assert client.calls == []
    for sid, text in (("g03", "First line."), ("g04", "Second line."), ("g05", "Third line.")):
        assert (video.folder / index["items"][sid]["file"]).read_bytes().endswith(text.encode()), sid


def test_upload_mode_asks_again_when_text_changed(cfg, video, mp3_bytes):
    video.channel.voice["provider"] = "upload"
    save_channel(video.channel)
    for sid in ("g02", "g03", "g04"):
        save_upload(video, sid, mp3_bytes, ".mp3")
    run_voice(video, cfg, log=lambda m: None, transcribe=fake_transcribe)
    assert read_state(video)["steps"]["voice"]["status"] == "xong"
    edit = read_json(video.path("edit.json"))
    edit["segments"][2]["text"] = "Second line, rewritten."
    write_json_atomic(video.path("edit.json"), edit)
    run_voice(video, cfg, log=lambda m: None, transcribe=fake_transcribe)
    st = read_state(video)["steps"]["voice"]
    assert st["status"] == "cho-ban" and "g03" in st["why"] and "g02" not in st["why"]


def test_numbers_spoken_with_and_or_percent_match_digits():
    from dclip.voice import _comparable
    assert _comparable("some seven hundred and fifty roles") == _comparable("some 750 roles")
    assert _comparable("72.9 percent of workers, 57.3 percent.") == _comparable("72 .9 % of workers, 57 .3%.")
    assert _comparable("fifty and sixty") == ["50", "and", "60"]


def test_new_channel_voice_only_for_later_videos(cfg, video, mp3_bytes):
    from dclip.voice import keep_old_voice, voice_gaps, voice_of

    run_voice(video, cfg, log=lambda m: None, client=FakeClient(mp3_bytes), transcribe=fake_transcribe)
    before = video.path("voice/index.json").read_bytes()
    ch = video.channel
    fresh = create_video(ch, "Video sau", [], "", today=date(2026, 12, 25))
    old = dict(ch.voice)
    ch.voice = {**ch.voice, "voice_id": "edge_en-US-BrianNeural"}
    save_channel(ch)
    assert keep_old_voice(ch, old) == [video.id]
    assert video.path("voice/index.json").read_bytes() == before  # không làm bản nháp hay bản xem thử thành cũ
    assert voice_of(video)["voice_id"] == "minimax_abc" and voice_gaps(video) == []
    assert voice_of(fresh)["voice_id"] == "edge_en-US-BrianNeural"

    edit = read_json(video.path("edit.json"))
    edit["segments"][2]["text"] = "Second line, sharper."
    write_json_atomic(video.path("edit.json"), edit)
    client = FakeClient(mp3_bytes)
    run_voice(video, cfg, log=lambda m: None, client=client, transcribe=fake_transcribe)
    assert client.calls == [("Second line, sharper.", "minimax_abc", 1.1)]


def test_second_voice_change_keeps_first_voice(cfg, video, mp3_bytes):
    from dclip.voice import keep_old_voice, voice_of

    run_voice(video, cfg, log=lambda m: None, client=FakeClient(mp3_bytes), transcribe=fake_transcribe)
    ch = video.channel
    for vid in ("edge_b", "edge_c"):
        old = dict(ch.voice)
        ch.voice = {**ch.voice, "voice_id": vid}
        keep_old_voice(ch, old)
    assert voice_of(video)["voice_id"] == "minimax_abc"


def test_old_video_can_take_the_new_channel_voice(cfg, video, mp3_bytes):
    from dclip.voice import keep_old_voice, use_channel_voice, voice_gaps, voice_of

    run_voice(video, cfg, log=lambda m: None, client=FakeClient(mp3_bytes), transcribe=fake_transcribe)
    ch = video.channel
    old = dict(ch.voice)
    ch.voice = {**ch.voice, "voice_id": "edge_b"}
    keep_old_voice(ch, old)
    use_channel_voice(video)
    assert voice_of(video)["voice_id"] == "edge_b" and voice_gaps(video) == ["g02", "g03", "g04"]
    assert read_state(video)["steps"]["voice"]["status"] == "can-chay-lai"
