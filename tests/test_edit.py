from __future__ import annotations

import copy
from datetime import date

import pytest

from dclip.channels import create_channel, save_channel
from dclip.clips import save_index, work_dir
from dclip.edit import rewrite_segment, run_edit, save_edit, stats, validate
from dclip.store import read_json, write_json_atomic
from dclip.videos import create_video, read_state, set_step


def _clip(cid, duration=41.2, **over):
    return {"id": cid, "file": f"clips/{cid}.mp4", "sha1": cid, "duration": duration, "width": 720, "height": 1280,
            "has_audio": True, "status": "da-xem", "error": "", "handle": "@" + cid, "source_url": "",
            "handle_from": "ai", "summary": "s", "speaker": "", "place": "", "emotion": "", "best_lines": [],
            "privacy": [], "fits_topic": True, "slot_guess": "", "skip": False, **over}


CLIPS = {"clips": [_clip("k01"), _clip("k02", 30.0), _clip("k03", 20.0, skip=True)]}
OUTLINE = {"topic": "T", "angle": "a", "thesis": ["t"], "hook_slots": [], "chapters": [
    {"id": "c1", "title": "One", "point": "p", "slots": [], "facts": [
        {"id": "f1", "claim": "kept claim", "source_name": "A", "url": "u", "date": "", "quote": "q1", "check": "da-kiem", "keep": None},
        {"id": "f2", "claim": "dropped claim", "source_name": "B", "url": "u", "date": "", "quote": "q2", "check": "da-kiem", "keep": False},
        {"id": "f3", "claim": "unmatched claim", "source_name": "C", "url": "u", "date": "", "quote": "q3", "check": "chua-khop", "keep": None},
        {"id": "f4", "claim": "owner kept", "source_name": "D", "url": "u", "date": "", "quote": "q4", "check": "khong-mo-duoc", "keep": True}]}]}


def test_validate_clamps_and_drops():
    edit = {"segments": [
        {"id": "a", "kind": "clip", "clip": "k01", "in": 10, "out": 50},
        {"id": "b", "kind": "clip", "clip": "k01", "in": 12, "out": 12},
        {"id": "c", "kind": "clip", "clip": "k99", "in": 0, "out": 5},
        {"id": "d", "kind": "narration", "text": "A line.", "visual": "article", "fact": "f2"},
        {"id": "e", "kind": "narration", "text": "Quote line.", "visual": "quote"},
        {"id": "f", "kind": "narration", "text": "Ok.", "visual": "article", "fact": "f1"},
        {"id": "g", "kind": "narration", "text": "", "visual": "kinetic"},
        {"id": "h", "kind": "chapter", "number": 1, "title": "One"},
        {"id": "i", "kind": "narration", "text": "Over b-roll.", "visual": "broll", "broll": {"clip": "k99", "in": 0}},
        {"id": "j", "kind": "weird"},
    ]}
    out, warnings = validate(edit, CLIPS, OUTLINE)
    segs = out["segments"]
    assert [s["id"] for s in segs] == ["a", "d", "e", "f", "h", "i"]
    assert segs[0]["out"] == 41.2
    assert segs[1]["visual"] == "kinetic" and "fact" not in segs[1]
    assert segs[2]["visual"] == "kinetic"
    assert segs[3]["visual"] == "article" and segs[3]["fact"] == "f1"
    assert segs[5]["visual"] == "kinetic" and "broll" not in segs[5]
    assert len(warnings) >= 7
    assert all(isinstance(w, str) and w for w in warnings)


def test_validate_renumber():
    edit = {"segments": [{"id": "x", "kind": "chapter", "number": 1, "title": "A"},
                         {"id": "x", "kind": "narration", "text": "Hi.", "visual": "kinetic"}]}
    out, _ = validate(edit, CLIPS, OUTLINE, renumber=True)
    assert [s["id"] for s in out["segments"]] == ["g01", "g02"]


def test_validate_keeps_ids_and_fills_missing():
    edit = {"segments": [{"id": "g05", "kind": "chapter", "number": 1, "title": "A"},
                         {"kind": "narration", "text": "Hi.", "visual": "kinetic"},
                         {"id": "g05", "kind": "narration", "text": "Dup.", "visual": "kinetic"}]}
    out, _ = validate(edit, CLIPS, OUTLINE)
    ids = [s["id"] for s in out["segments"]]
    assert ids[0] == "g05" and len(set(ids)) == 3


def test_validate_skipped_clip_dropped():
    out, warnings = validate({"segments": [{"id": "a", "kind": "clip", "clip": "k03", "in": 0, "out": 5}]}, CLIPS, OUTLINE)
    assert out["segments"] == []
    assert warnings


def test_stats_ratio():
    edit = {"segments": [
        {"id": "a", "kind": "clip", "clip": "k01", "in": 0, "out": 30},
        {"id": "b", "kind": "clip", "clip": "k02", "in": 0, "out": 20},
        {"id": "c", "kind": "clip", "clip": "k01", "in": 30, "out": 40},
        {"id": "d", "kind": "clip", "clip": "k01", "in": 40, "out": 41.2, "hook": True},
        {"id": "n", "kind": "narration", "text": " ".join(["word"] * 78), "visual": "article", "fact": "f3"},
    ]}
    edit["segments"].pop(3)
    clips = copy.deepcopy(CLIPS)
    clips["clips"][1]["handle"] = ""
    s = stats(edit, clips, {"items": {}}, OUTLINE)
    assert s["clip_s"] == 60.0  # 30 + 20 + 10
    edit["segments"][0]["out"] = 40.0
    s = stats(edit, clips, {"items": {}}, OUTLINE)
    assert s["clip_s"] == 70.0
    assert abs(s["narration_s"] - 30.0) < 1e-6
    assert abs(s["clip_share"] - 0.70) < 1e-6
    assert s["total_s"] == 100.0
    assert s["missing_handles"] == 1
    assert s["unchecked_facts"] == 1


def test_stats_uses_voice_duration():
    edit = {"segments": [{"id": "n", "kind": "narration", "text": "a b c", "visual": "kinetic"},
                         {"id": "h", "kind": "chapter", "number": 1, "title": "x"}]}
    s = stats(edit, CLIPS, {"items": {"n": {"duration": 4.0}}}, OUTLINE)
    assert s["narration_s"] == 4.25
    assert s["total_s"] == 6.75


@pytest.fixture
def video(cfg):
    ch = create_channel(cfg, "Kênh thử")
    v = create_video(ch, "Topic", [], "", today=date(2026, 12, 18))
    write_json_atomic(v.path("outline.json"), OUTLINE)
    save_index(v, copy.deepcopy(CLIPS))
    for c in CLIPS["clips"]:
        write_json_atomic(work_dir(v, c["id"]) / "words.json", {"words": [{"w": "price", "s": 3.0, "e": 3.4}]})
    return v


AI_EDIT = {"segments": [
    {"id": "g01", "kind": "clip", "clip": "k01", "in": 3, "out": 9, "hook": True},
    {"id": "g02", "kind": "clip", "clip": "k02", "in": 1, "out": 6, "hook": True},
    {"id": "g03", "kind": "chapter", "number": 1, "title": "One"},
    {"id": "g04", "kind": "narration", "text": "A shopper in Ohio saw it too.", "visual": "kinetic", "label": "OHIO"},
    {"id": "g05", "kind": "narration", "text": "The state found errors.", "visual": "article", "fact": "f1"},
    {"id": "g06", "kind": "clip", "clip": "k77", "in": 0, "out": 4},
]}


class Ask:
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def __call__(self, prompt, **kw):
        self.calls.append((prompt, kw))
        return copy.deepcopy(self.answer)


def test_run_edit_writes_valid_file(cfg, video):
    ask = Ask(AI_EDIT)
    out = run_edit(video, cfg, log=lambda m: None, ask=ask)
    saved = read_json(video.path("edit.json"))
    assert saved == out
    assert len(saved["segments"]) == 5
    assert [s["id"] for s in saved["segments"]] == ["g01", "g02", "g03", "g04", "g05"]
    assert any("k77" in w for w in saved["warnings"])
    st = read_state(video)["steps"]["edit"]
    assert st["status"] == "cho-ban" and "Duyệt" in st["why"]
    assert ask.calls[0][1]["engine"] == "claude"


def test_run_edit_xong_when_not_stopping(cfg, video):
    video.channel.stop_after = ["outline"]
    save_channel(video.channel)
    run_edit(video, cfg, log=lambda m: None, ask=Ask(AI_EDIT))
    assert read_state(video)["steps"]["edit"]["status"] == "xong"


def test_run_edit_only_kept_or_checked_facts_sent(cfg, video):
    ask = Ask(AI_EDIT)
    run_edit(video, cfg, log=lambda m: None, ask=ask)
    prompt = ask.calls[0][0]
    assert "kept claim" in prompt and "owner kept" in prompt
    assert "dropped claim" not in prompt and "unmatched claim" not in prompt
    assert "[3.0] price" in prompt
    assert "k03" not in prompt  # clip bị bỏ


def test_run_edit_short_material_warns(cfg, video):
    out = run_edit(video, cfg, log=lambda m: None, ask=Ask(AI_EDIT))
    assert any("thiếu khoảng" in w and "phút clip" in w for w in out["warnings"])


def test_rewrite_segment_replaces_one(cfg, video):
    run_edit(video, cfg, log=lambda m: None, ask=Ask(AI_EDIT))
    before = read_json(video.path("edit.json"))
    ask = Ask({"segment": {"id": "zzz", "kind": "narration", "text": "Sharper line.", "visual": "kinetic"}})
    out = rewrite_segment(video, cfg, "g04", "make it sharper", log=lambda m: None, ask=ask)
    assert "make it sharper" in ask.calls[0][0]
    assert ask.calls[0][1]["engine"] == "claude"
    segs = {s["id"]: s for s in out["segments"]}
    assert segs["g04"]["text"] == "Sharper line."
    for s in before["segments"]:
        if s["id"] != "g04":
            assert segs[s["id"]] == s


def test_save_edit_marks_later_steps_stale(cfg, video):
    run_edit(video, cfg, log=lambda m: None, ask=Ask(AI_EDIT))
    set_step(video, "edit", "xong")
    set_step(video, "voice", "xong")
    edit = read_json(video.path("edit.json"))
    edit["segments"][0]["out"] = 99
    out = save_edit(video, edit)
    assert out["segments"][0]["out"] == 41.2
    assert out["warnings"]
    state = read_state(video)["steps"]
    assert state["voice"]["status"] == "can-chay-lai"
    assert state["edit"]["status"] == "xong"


def test_run_edit_sends_owner_notes_and_strongest_first(cfg, video):
    """Ghi chú của chủ kênh tới được người viết kịch bản, và clip mạnh được lên trước."""
    video.notes = "Open with the woman from Ohio."
    ask = Ask(AI_EDIT)
    run_edit(video, cfg, log=lambda m: None, ask=ask)
    prompt = ask.calls[0][0]
    assert "Open with the woman from Ohio." in prompt
    assert "strongest clips first" in prompt.lower()


def test_run_edit_without_notes_says_none(cfg, video):
    video.notes = ""
    ask = Ask(AI_EDIT)
    run_edit(video, cfg, log=lambda m: None, ask=ask)
    prompt = ask.calls[0][0]
    assert "Owner's notes (follow them): (none)" in prompt


def test_run_edit_refuses_a_board_without_any_clip(cfg, video):
    """Mô hình nhỏ quên ghi mã clip: bảng toàn chữ thì phải báo lỗi, không được ghi là xong."""
    from dclip.ai import AiError

    def ask(prompt, *, schema, **kw):
        return {"segments": [{"id": "g01", "kind": "clip"}, {"id": "g02", "kind": "narration", "text": "A.", "visual": "kinetic"}]}

    with pytest.raises(AiError, match="không ghép clip nào"):
        run_edit(video, cfg, log=lambda m: None, ask=ask)
    assert not video.path("edit.json").exists()


def test_local_ai_gets_a_board_shape_that_forces_real_clip_ids(cfg, video, monkeypatch):
    from dclip import ai, edit, fake

    seen = {}
    monkeypatch.setattr(ai, "ready", lambda c, e: e == "local")

    def ask(prompt, *, schema, engine, **kw):
        seen[engine] = schema
        return fake.fake_ask(prompt, schema=edit.EDIT_SCHEMA)

    run_edit(video, cfg, log=lambda m: None, ask=ask)
    shapes = {s["properties"]["kind"]["enum"][0]: s for s in seen["local"]["properties"]["segments"]["items"]["anyOf"]}
    clip = shapes["clip"]
    assert clip["properties"]["clip"]["enum"] == ["k01", "k02"] and {"clip", "in", "out"} <= set(clip["required"])
    assert {"text", "visual"} <= set(shapes["narration"]["required"]) and "text" not in clip["properties"]
    assert shapes["narration"]["properties"]["fact"]["enum"] == ["f1", "f4"]
    rewrite_segment(video, cfg, "g01", "", log=lambda m: None, ask=lambda p, *, schema, engine, **kw: (
        seen.update(rewrite=schema), fake.fake_ask(p, schema=edit.REWRITE_SCHEMA))[1])
    assert seen["rewrite"]["properties"]["segment"]["anyOf"][0]["properties"]["clip"]["enum"] == ["k01", "k02"]
    monkeypatch.setattr(ai, "ready", lambda c, e: e == "claude")
    run_edit(video, cfg, log=lambda m: None, ask=ask)
    assert seen["claude"] is edit.EDIT_SCHEMA


def test_run_edit_drops_sentences_copied_from_the_style_book_examples(cfg, video):
    """Câu mẫu trong sổ phong cách là ví dụ, không phải chuyện có thật: AI chép nguyên thì phải bỏ."""
    sample = "A nurse in Phoenix opened her lease renewal at the kitchen table."
    assert sample in video.channel.ai_style()

    def ask(prompt, *, schema, **kw):
        return {"segments": [
            {"id": "a", "kind": "clip", "clip": "k01", "in": 0, "out": 20, "hook": True},
            {"id": "b", "kind": "narration", "text": sample, "visual": "kinetic"},
            {"id": "c", "kind": "narration", "text": f"The bill went up. {sample}", "visual": "kinetic"},
            {"id": "d", "kind": "clip", "clip": "k02", "in": 0, "out": 20}]}

    out = run_edit(video, cfg, log=lambda m: None, ask=ask)
    assert [s["text"] for s in out["segments"] if s["kind"] == "narration"] == ["The bill went up."]
    assert any("câu mẫu" in w for w in out["warnings"])
