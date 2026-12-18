"""Task 18: AI làm từ A–Z — giọng theo từng video, AI tự soát giọng và kịch bản, AI chọn chủ đề, thẻ Đăng."""

from __future__ import annotations

import copy
from datetime import date

import pytest

from dclip.channels import create_channel, save_channel
from dclip.errors import UserError, VoiceError
from dclip.store import read_json, write_json_atomic
from dclip.videos import create_video, load_video, read_state, set_step, stops_after
from dclip.voice import RETAKES, check_take, provider_for, redo_segment, run_voice
from dclip.whisper import Word
from tests.test_voice import EDIT, FakeClient

TODAY = date(2026, 12, 18)


def _words(text: str, start: float = 0.1, step: float = 0.35) -> list[dict]:
    return [{"w": w, "s": round(start + i * step, 2), "e": round(start + i * step + step - 0.05, 2)}
            for i, w in enumerate(text.split())]


@pytest.fixture
def channel(cfg):
    ch = create_channel(cfg, "Kênh A-Z")
    ch.voice.update(provider="ai33", voice_id="minimax_abc", speed=1.0)
    save_channel(ch)
    return ch


@pytest.fixture
def tts_video(channel):
    v = create_video(channel, "Topic", [], "", today=TODAY)
    write_json_atomic(v.path("edit.json"), copy.deepcopy(EDIT))
    return v


@pytest.fixture(scope="session")
def mp3_2s(tmp_path_factory) -> bytes:
    from tests.conftest import _ff

    out = tmp_path_factory.mktemp("mp3") / "hai-giay.mp3"
    _ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "1", "-c:a", "libmp3lame", str(out))
    return out.read_bytes()


def echo_transcribe(path, cfg):
    """Lời chép đúng chữ của đoạn (đọc từ edit.json bên cạnh)."""
    edit = read_json(path.parent.parent / "edit.json")
    seg = next(s for s in edit["segments"] if s["id"] == path.stem)
    return [Word(d["w"], d["s"], d["e"]) for d in _words(seg["text"])]


# ---------- video tự động, giọng theo từng video ----------


def test_auto_video_id_and_fields(channel):
    v = create_video(channel, "", [], "", today=TODAY, auto=True, voice_mode="segments", hint="insurance")
    assert v.id == "20261218-a-z" and v.topic == "" and v.auto and v.voice_mode == "segments"
    again = load_video(channel, v.id)
    assert (again.auto, again.voice_mode, again.hint) == (True, "segments", "insurance")
    with pytest.raises(UserError):
        create_video(channel, "", [], "", today=TODAY)
    with pytest.raises(UserError):
        create_video(channel, "x", [], "", today=TODAY, voice_mode="sai")


def test_auto_ignores_stop_after(channel):
    plain = create_video(channel, "Topic", [], "", today=TODAY)
    auto = create_video(channel, "", [], "", today=TODAY, auto=True)
    assert stops_after(plain, "edit") and not stops_after(auto, "edit")


def test_provider_for(channel, tmp_path):
    v = create_video(channel, "Topic", [], "", today=TODAY)
    assert provider_for(v) == "ai33"
    v.voice_mode = "segments"
    assert provider_for(v) == "upload"
    v.voice_mode = "tts"
    assert provider_for(v) == "ai33"
    channel.voice["provider"] = "upload"
    with pytest.raises(VoiceError, match="giọng AI"):
        provider_for(v)
    v.voice_mode = ""
    assert provider_for(v) == "upload"


# ---------- AI tự soát giọng ----------


def test_check_take():
    text = "The house did not change. The price did."
    assert check_take(text, _words("The house did not change. The price did."), 3.0) == ""
    assert "khớp" in check_take(text, _words("The house is fine."), 3.0)
    assert "chậm" in check_take(text, _words(text), 12.0)
    assert "nhanh" in check_take(text, _words(text, step=0.05), 0.6)
    gap = _words("The house did not change.") + _words("The price did.", start=4.0)
    assert "lặng" in check_take(text, gap, 5.5)
    assert "Không nghe" in check_take(text, [], 2.0)


def test_tts_retakes_bad_segment(cfg, tts_video, mp3_2s):
    tries = {"g03": 0}

    def transcribe(path, cfg):
        if path.stem == "g03":
            tries["g03"] += 1
            if tries["g03"] < 3:  # hai lần đầu đọc sai chữ
                return [Word(w, 0.1 + i * 0.3, 0.35 + i * 0.3) for i, w in enumerate("something else".split())]
        return echo_transcribe(path, cfg)

    client = FakeClient(mp3_2s)
    logs: list[str] = []
    index = run_voice(tts_video, cfg, log=logs.append, client=client, transcribe=transcribe)
    texts = [c[0] for c in client.calls]
    assert texts.count("Second line.") == 1 + RETAKES and texts.count("First line.") == 1
    assert index["items"]["g03"]["check"] == "" and index["items"]["g02"]["check"] == ""
    assert any("đọc lại" in m.lower() for m in logs)


def test_tts_gives_up_and_marks(cfg, tts_video, mp3_2s):
    def transcribe(path, cfg):
        if path.stem == "g04":
            return [Word("nope", 0.1, 0.4)]
        return echo_transcribe(path, cfg)

    client = FakeClient(mp3_2s)
    index = run_voice(tts_video, cfg, log=lambda m: None, client=client, transcribe=transcribe)
    assert [c[0] for c in client.calls].count("Third line.") == 1 + RETAKES
    assert "khớp" in index["items"]["g04"]["check"]
    assert read_state(tts_video)["steps"]["voice"]["status"] == "xong"


def test_redo_segment_text(cfg, tts_video, mp3_2s):
    client = FakeClient(mp3_2s)
    run_voice(tts_video, cfg, log=lambda m: None, client=client, transcribe=echo_transcribe)
    set_step(tts_video, "capcut", "xong")
    client.calls.clear()
    redo_segment(tts_video, cfg, "g02", client=client, transcribe=echo_transcribe)
    assert [c[0] for c in client.calls] == ["First line."]  # đọc lại, cùng chữ
    client.calls.clear()
    index = redo_segment(tts_video, cfg, "g02", text="A sharper first line.", client=client, transcribe=echo_transcribe)
    assert [c[0] for c in client.calls] == ["A sharper first line."]
    edit = read_json(tts_video.path("edit.json"))
    assert next(s for s in edit["segments"] if s["id"] == "g02")["text"] == "A sharper first line."
    assert index["items"]["g02"]["check"] == ""
    assert read_state(tts_video)["steps"]["capcut"]["status"] == "can-chay-lai"
    with pytest.raises(UserError):
        redo_segment(tts_video, cfg, "g01", client=client, transcribe=echo_transcribe)


def test_redo_segment_upload_mode_drops_file(cfg, tts_video, mp3_2s):
    from dclip.voice import save_upload

    tts_video.voice_mode = "segments"
    from dclip.videos import save_video

    save_video(tts_video)
    save_upload(tts_video, "g02", mp3_2s, ".mp3")
    with pytest.raises(UserError, match="Tải"):
        redo_segment(tts_video, cfg, "g02", client=FakeClient(mp3_2s), transcribe=echo_transcribe)
    index = redo_segment(tts_video, cfg, "g02", text="New words.", client=FakeClient(mp3_2s), transcribe=echo_transcribe)
    assert "g02" not in index["items"]


def test_segments_mode_voice_waits_for_uploads(cfg, channel, mp3_2s):
    v = create_video(channel, "Topic", [], "", today=TODAY, voice_mode="segments")
    write_json_atomic(v.path("edit.json"), copy.deepcopy(EDIT))
    client = FakeClient(mp3_2s)
    run_voice(v, cfg, log=lambda m: None, client=client, transcribe=echo_transcribe)
    assert client.calls == []
    st = read_state(v)["steps"]["voice"]
    assert st["status"] == "cho-ban" and "g02" in st["why"]
