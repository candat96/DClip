"""Task 17: kịch bản dán sẵn, giọng có sẵn."""

from __future__ import annotations

from datetime import date

import pytest

from dclip import own
from dclip.channels import create_channel
from dclip.clips import save_index
from dclip.edit import validate
from dclip.errors import UserError
from dclip.store import read_json, write_json_atomic
from dclip.videos import create_video
from dclip.whisper import Word
from tests.conftest import _ff
from tests.test_edit import CLIPS, OUTLINE

SCRIPT = """Prices are rising fast. Shoppers noticed first!

The state checked 200 stores. One in four had wrong tags.
Nobody paid it back."""


@pytest.fixture
def video(cfg):
    ch = create_channel(cfg, "Kênh thử")
    return create_video(ch, "Topic", [], "", today=date(2026, 12, 18))


def _words(text: str, start: float = 0.5, step: float = 0.4) -> list[Word]:
    out, t = [], start
    for w in text.split():
        out.append(Word(w, round(t, 3), round(t + step - 0.05, 3)))
        t += step
    return out


def _tone(path, seconds):
    _ff("-f", "lavfi", "-i", f"sine=frequency=300:duration={seconds}", "-c:a", "libmp3lame", str(path))
    return path.read_bytes()


# ---------- kịch bản ----------


def test_script_lines():
    assert own.script_lines(SCRIPT) == ["Prices are rising fast.", "Shoppers noticed first!", "The state checked 200 stores.",
                                        "One in four had wrong tags.", "Nobody paid it back."]
    assert own.script_lines("  \n\n ") == []
    assert own.script_lines("No end mark here") == ["No end mark here"]


def test_save_and_read_script(video):
    assert own.read_script(video) is None
    own.save_script(video, "  Hello there.  ")
    assert own.read_script(video) == "Hello there."
    own.save_script(video, "")
    assert own.read_script(video) is None


# ---------- giọng ----------


def test_save_voice_parts_order(video, tmp_path):
    a, b = _tone(tmp_path / "a.mp3", 1), _tone(tmp_path / "b.mp3", 2)
    own.save_voice_parts(video, [("phan 10.mp3", b), ("phan 2.mp3", a)])
    files = own.voice_parts(video)
    assert [p.name for p in files] == ["01.mp3", "02.mp3"]
    assert files[0].read_bytes() == a  # "phan 2" trước "phan 10"
    assert own.has_own_voice(video)
    joined = own.joined_voice(video)
    from dclip.voice import audio_duration
    assert audio_duration(joined) == pytest.approx(3.0, abs=0.15)
    own.save_voice_parts(video, [("x.mp3", a)])
    assert [p.name for p in own.voice_parts(video)] == ["01.mp3"]
    with pytest.raises(UserError):
        own.save_voice_parts(video, [("x.txt", b"no")])


def test_voice_words_cached(video, tmp_path, cfg):
    own.save_voice_parts(video, [("a.mp3", _tone(tmp_path / "a.mp3", 1))])
    calls = []

    def transcribe(path, cfg):
        calls.append(path.name)
        return _words("hello there")

    assert [w.w for w in own.voice_words(video, cfg, transcribe)] == ["hello", "there"]
    assert [w.w for w in own.voice_words(video, cfg, transcribe)] == ["hello", "there"]
    assert calls == ["ca-bai.mp3"]


def test_ensure_script_from_voice(video, tmp_path, cfg):
    own.save_voice_parts(video, [("a.mp3", _tone(tmp_path / "a.mp3", 1))])
    own.ensure_script(video, cfg, lambda p, c: _words("so I went in. the price was wrong."), log=lambda m: None)
    assert own.read_script(video) == "so I went in. the price was wrong."
    own.save_script(video, "Mine stays.")
    own.ensure_script(video, cfg, lambda p, c: _words("other"), log=lambda m: None)
    assert own.read_script(video) == "Mine stays."


# ---------- khớp ----------


def test_align_spans():
    lines = own.script_lines(SCRIPT)
    spoken = _words("prices are rising fast shoppers noticed first the state checked two hundred stores "
                    "one in four had wrong tags nobody paid it back")
    spans, matched = own.align(lines, spoken)
    assert matched > 0.85
    assert spans[0] == (pytest.approx(0.5), pytest.approx(0.5 + 3 * 0.4 + 0.35))
    assert spans[2][0] == pytest.approx(0.5 + 7 * 0.4)  # "The" của câu 3
    assert all(a < b for a, b in spans)
    assert all(spans[i][1] <= spans[i + 1][0] for i in range(len(spans) - 1))


def test_align_mismatch_low_score():
    spans, matched = own.align(own.script_lines(SCRIPT), _words("totally different words about cats and dogs"))
    assert matched < 0.5


# ---------- bảng dựng theo kịch bản ----------


def _own_edit():
    return {"segments": [
        {"id": "a", "kind": "narration", "visual": "kinetic", "lines": {"from": 1, "to": 2}, "text": "ignored"},
        {"id": "b", "kind": "clip", "clip": "k01", "in": 0, "out": 5},
        {"id": "c", "kind": "narration", "visual": "kinetic", "lines": {"from": 2, "to": 3}},
        {"id": "d", "kind": "narration", "visual": "kinetic", "lines": {"from": 5, "to": 5}},
    ]}


def test_edit_own_fills_text_and_gaps():
    lines = own.script_lines(SCRIPT)
    out, warnings = validate(_own_edit(), CLIPS, OUTLINE, script=lines)
    narr = [s for s in out["segments"] if s["kind"] == "narration"]
    assert [(s["lines"]["from"], s["lines"]["to"]) for s in narr] == [(1, 2), (3, 3), (5, 5)]
    assert narr[0]["text"] == "Prices are rising fast. Shoppers noticed first!"
    assert narr[1]["text"] == "The state checked 200 stores."
    kinds = [s["kind"] for s in out["segments"]]
    assert kinds == ["narration", "clip", "narration", "narration"]  # câu AI bỏ không bị chèn lại nữa
    assert any("Bỏ câu L4" in w for w in warnings)


def test_edit_own_voice_locks_text():
    lines = own.script_lines(SCRIPT)
    edit = {"segments": [
        {"id": "g01", "kind": "narration", "visual": "kinetic", "lines": {"from": 1, "to": 5}, "text": "I rewrote this"},
        {"id": "g02", "kind": "narration", "visual": "kinetic", "text": "A brand new line."},
    ]}
    out, warnings = validate(edit, CLIPS, OUTLINE, script=lines, locked=True)
    assert len(out["segments"]) == 1
    assert out["segments"][0]["text"].startswith("Prices are rising fast.")
    assert any("g02" in w for w in warnings)
    free, _ = validate(edit, CLIPS, OUTLINE, script=lines, locked=False, fill_gaps=False)
    assert free["segments"][0]["text"] == "I rewrote this" and len(free["segments"]) == 2


# ---------- nối vào các bước ----------


def test_outline_prompt_has_script(cfg, video):
    from dclip.outline import run_outline

    own.save_script(video, SCRIPT)
    seen = []

    def ask(prompt, **kw):
        seen.append(prompt)
        raise UserError("dừng thử")

    with pytest.raises(UserError):
        run_outline(video, cfg, log=lambda m: None, ask=ask)
    assert len(seen) == 2  # lần 1: AI soát kịch bản (hỏng thì bỏ qua), lần 2: dàn ý
    assert "The state checked 200 stores." in seen[-1] and "owner's own script" in seen[-1]


def test_outline_makes_script_from_own_voice(cfg, video, tmp_path):
    from dclip.outline import run_outline

    own.save_voice_parts(video, [("a.mp3", _tone(tmp_path / "a.mp3", 1))])
    seen = []

    def ask(prompt, **kw):
        seen.append(prompt)
        raise UserError("dừng thử")

    with pytest.raises(UserError):
        run_outline(video, cfg, log=lambda m: None, ask=ask, transcribe=lambda p, c: _words("my own words here."))
    assert own.read_script(video) == "my own words here."
    assert "my own words here." in seen[0]


@pytest.fixture
def edit_video(cfg):

    ch = create_channel(cfg, "Kênh dựng")
    v = create_video(ch, "Topic", [], "", today=date(2026, 12, 18))
    save_index(v, CLIPS)
    write_json_atomic(v.path("outline.json"), OUTLINE)
    return v


def test_run_edit_uses_script_lines(cfg, edit_video):
    from dclip.edit import run_edit

    own.save_script(edit_video, SCRIPT)
    seen = []

    def ask(prompt, **kw):
        seen.append(prompt)
        return {"segments": [{"id": "x", "kind": "clip", "clip": "k01", "in": 0, "out": 5},
                             {"id": "y", "kind": "narration", "visual": "kinetic", "text": "AI words", "lines": {"from": 1, "to": 5}}]}

    out = run_edit(edit_video, cfg, log=lambda m: None, ask=ask)
    assert "L3: The state checked 200 stores." in seen[0]
    narr = out["segments"][1]
    assert narr["text"].startswith("Prices are rising fast.") and narr["text"].endswith("Nobody paid it back.")


def test_save_edit_locks_text_with_own_voice(cfg, edit_video, tmp_path):
    from dclip.edit import save_edit

    own.save_script(edit_video, SCRIPT)
    edit = {"segments": [{"id": "g01", "kind": "narration", "visual": "kinetic", "text": "changed", "lines": {"from": 1, "to": 5}}]}
    assert save_edit(edit_video, edit)["segments"][0]["text"] == "changed"  # giọng đọc máy: sửa được
    own.save_voice_parts(edit_video, [("a.mp3", _tone(tmp_path / "a.mp3", 1))])
    assert save_edit(edit_video, edit)["segments"][0]["text"].startswith("Prices")


@pytest.fixture
def voiced(cfg, tmp_path):
    ch = create_channel(cfg, "Kênh giọng")  # chưa có mã giọng: giọng của bạn thì không cần
    v = create_video(ch, "Topic", [], "", today=date(2026, 12, 18))
    own.save_script(v, SCRIPT)
    own.save_voice_parts(v, [("b.mp3", _tone(tmp_path / "b.mp3", 4)), ("a.mp3", _tone(tmp_path / "a.mp3", 4))])
    write_json_atomic(v.path("edit.json"), {"version": 1, "warnings": [], "segments": [
        {"id": "g01", "kind": "narration", "visual": "kinetic", "text": "x", "lines": {"from": 1, "to": 2}},
        {"id": "g02", "kind": "narration", "visual": "kinetic", "text": "x", "lines": {"from": 3, "to": 5}}]})
    return v


SPOKEN = ("prices are rising fast shoppers noticed first the state checked two hundred stores "
          "one in four had wrong tags nobody paid it back")


def test_voice_cuts_own_voice(cfg, voiced):
    from dclip.videos import read_state
    from dclip.voice import run_voice

    calls = []

    def transcribe(path, cfg):
        calls.append(path.name)
        return _words(SPOKEN, start=0.3, step=0.3)

    index = run_voice(voiced, cfg, log=lambda m: None, transcribe=transcribe)
    assert read_state(voiced)["steps"]["voice"]["status"] == "xong"
    g1, g2 = index["items"]["g01"], index["items"]["g02"]
    assert (voiced.folder / g1["file"]).is_file() and (voiced.folder / g2["file"]).is_file()
    assert g1["duration"] == pytest.approx(0.3 + 7 * 0.3 - 0.3 + LEAD, abs=0.12)
    assert g1["words"][0]["w"] == "prices" and g1["words"][0]["s"] == pytest.approx(0.08, abs=0.01)
    assert g2["words"][0]["w"] == "the" and [w["w"] for w in g2["words"]][-1] == "back"
    run_voice(voiced, cfg, log=lambda m: None, transcribe=transcribe)
    assert calls == ["ca-bai.mp3"]  # chép lời một lần, cắt một lần


LEAD = 0.08


def test_voice_own_mismatch_error(cfg, voiced):
    from dclip.errors import VoiceError
    from dclip.videos import read_state
    from dclip.voice import run_voice

    with pytest.raises(VoiceError, match="không khớp kịch bản"):
        run_voice(voiced, cfg, log=lambda m: None, transcribe=lambda p, c: _words("cats and dogs only"))
    assert read_state(voiced)["steps"]["voice"]["status"] == "loi"


def test_rewrite_keeps_script_lines_and_locked_text(cfg, edit_video, tmp_path):
    from dclip.edit import rewrite_segment

    own.save_script(edit_video, SCRIPT)
    own.save_voice_parts(edit_video, [("a.mp3", _tone(tmp_path / "a.mp3", 1))])
    write_json_atomic(edit_video.path("edit.json"), {"version": 1, "warnings": [], "segments": [
        {"id": "g01", "kind": "narration", "visual": "kinetic", "text": "Prices are rising fast.", "lines": {"from": 1, "to": 1}}]})
    seen = []

    def ask(prompt, **kw):
        seen.append(prompt)
        return {"segment": {"kind": "narration", "visual": "kinetic", "text": "AI rewrote it", "label": "PRICES"}}

    out = rewrite_segment(edit_video, cfg, "g01", "", log=lambda m: None, ask=ask)
    seg = out["segments"][0]
    assert seg["text"] == "Prices are rising fast." and seg["lines"] == {"from": 1, "to": 1} and seg["label"] == "PRICES"
    assert "keep `text` exactly" in seen[0]


def test_own_voice_without_script_does_not_lock(cfg, edit_video, tmp_path):
    from dclip.edit import save_edit

    own.save_voice_parts(edit_video, [("a.mp3", _tone(tmp_path / "a.mp3", 1))])
    edit = {"segments": [{"id": "g01", "kind": "narration", "visual": "kinetic", "text": "Kept line."}]}
    assert [s["text"] for s in save_edit(edit_video, edit)["segments"]] == ["Kept line."]


def test_fake_edit_uses_script_lines():
    from dclip.edit import EDIT_SCHEMA
    from dclip.fake import fake_ask

    prompt = "The owner's script, one sentence per line, numbered:\nL1: A.\nL2: B.\nL3: C.\nL4: D.\nL5: E.\n\n### k01 (8.0 s"
    segs = fake_ask(prompt, schema=EDIT_SCHEMA)["segments"]
    narr = [s for s in segs if s["kind"] == "narration"]
    assert all("text" not in s for s in narr)
    covered = [i for s in narr for i in range(s["lines"]["from"], s["lines"]["to"] + 1)]
    assert covered == [1, 2, 3, 4, 5]


def test_fake_transcribe_reads_script_for_own_voice(video, tmp_path):
    from dclip.fake import fake_transcribe

    own.save_script(video, "Hello there. General words here.")
    own.save_voice_parts(video, [("a.mp3", _tone(tmp_path / "a.mp3", 3))])
    words = fake_transcribe(own.joined_voice(video), None)
    assert [w.w for w in words] == ["Hello", "there.", "General", "words", "here."]
    assert words[-1].e <= 3.0


STAGED = """# Script: Video 01

**Title:** Too Old To Hire?
**Voice:** calm narrator

---

## 1. HOOK (0:00-0:12)

[ON SCREEN: Black screen. A counter ticks
from 1 to 750.]

750 applications in 2 years.
He said "[the company] never called."

> If you use B, change line 1.
- CNBC, Jul 15 2025: https://www.cnbc.com/x.html
It is **still** impossible.
"""


def test_stage_directions_headings_and_sources_are_never_spoken():
    assert own.script_lines(STAGED) == ["750 applications in 2 years.", 'He said "[the company] never called."',
                                        "It is still impossible."]
