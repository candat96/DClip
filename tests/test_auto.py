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


# ---------- AI chọn chủ đề ----------

AI_TOPIC = {"topic": "Insurers are dropping homes in Utah", "why_now": "Utah regulator report, 2026-11-30.",
            "links": ["https://news.example/utah-insurance"], "notes": "Angle: renters vs owners."}


def test_pick_topic(cfg, channel):
    from dclip.outline import TOPIC_SCHEMA, pick_topic

    create_video(channel, "Rent renewal letters", [], "", today=TODAY)
    v = create_video(channel, "", [], "", today=TODAY, auto=True, hint="home insurance")
    seen = []

    def ask(prompt, **kw):
        seen.append((prompt, kw))
        return AI_TOPIC

    pick_topic(v, cfg, log=lambda m: None, ask=ask)
    prompt, kw = seen[0]
    assert kw["schema"] is TOPIC_SCHEMA and "WebSearch" in kw["tools"]
    assert "Rent renewal letters" in prompt and "home insurance" in prompt and "2026" in prompt
    again = load_video(channel, v.id)
    assert again.topic == AI_TOPIC["topic"] and again.links == AI_TOPIC["links"]
    assert "Utah regulator" in again.notes and "renters vs owners" in again.notes


def test_run_outline_picks_topic_when_auto(cfg, channel):
    from dclip.outline import OUTLINE_SCHEMA, TOPIC_SCHEMA, run_outline

    v = create_video(channel, "", [], "", today=TODAY, auto=True)
    asked = []

    def ask(prompt, *, schema=None, **kw):
        asked.append(schema)
        if schema is TOPIC_SCHEMA:
            return AI_TOPIC
        raise UserError("dừng thử")

    with pytest.raises(UserError):
        run_outline(v, cfg, log=lambda m: None, ask=ask)
    assert asked == [TOPIC_SCHEMA, OUTLINE_SCHEMA]
    assert load_video(channel, v.id).topic == AI_TOPIC["topic"]


def test_pick_topic_rejects_empty(cfg, channel):
    from dclip.outline import pick_topic

    v = create_video(channel, "", [], "", today=TODAY, auto=True)
    with pytest.raises(UserError, match="chủ đề"):
        pick_topic(v, cfg, log=lambda m: None, ask=lambda p, **k: {"topic": " ", "why_now": "", "links": [], "notes": ""})


# ---------- AI tự soát kịch bản ----------


@pytest.fixture
def board_video(channel):
    from dclip.clips import save_index
    from tests.test_edit import CLIPS, OUTLINE

    v = create_video(channel, "Topic", [], "", today=TODAY)
    save_index(v, CLIPS)
    write_json_atomic(v.path("outline.json"), OUTLINE)
    write_json_atomic(v.path("edit.json"), {"version": 1, "warnings": [], "segments": [
        {"id": "g01", "kind": "narration", "text": "Prices are going absolutely insane right now everywhere.", "visual": "kinetic"},
        {"id": "g02", "kind": "clip", "clip": "k01", "in": 0, "out": 5},
        {"id": "g03", "kind": "narration", "text": "Nobody prints that loss on the receipt.", "visual": "kinetic"}],
        "warnings": ["cảnh báo cũ"]})
    return v


def test_review_board_changes(cfg, board_video):
    from dclip.edit import REVIEW_SCHEMA, review_board

    seen = []

    def ask(prompt, *, schema=None, **kw):
        seen.append((prompt, schema))
        return {"changes": [{"id": "g01", "text": "Shelf prices rose again this year.", "reason": "Bớt giật gân."},
                            {"id": "g02", "text": "clips are not narration", "reason": "x"},
                            {"id": "g99", "text": "unknown", "reason": "x"}]}

    out = review_board(board_video, cfg, log=lambda m: None, ask=ask)
    assert seen[0][1] is REVIEW_SCHEMA and "absolutely insane" in seen[0][0]
    assert "cảnh báo cũ" in out["warnings"]
    texts = {s["id"]: s.get("text") for s in out["segments"]}
    assert texts["g01"] == "Shelf prices rose again this year." and texts["g03"].startswith("Nobody")
    assert out["review"] == [{"id": "g01", "reason": "Bớt giật gân.",
                              "before": "Prices are going absolutely insane right now everywhere."}]
    assert read_json(board_video.path("edit.json")) == out
    again = review_board(board_video, cfg, log=lambda m: None, ask=lambda p, **k: {"changes": []})
    assert again["review"] == out["review"]  # lần soát sau không sửa gì: giữ lý do của lần trước


def test_review_board_own_script_only_warns(cfg, board_video):
    from dclip import own
    from dclip.edit import review_board

    own.save_script(board_video, "Prices are going absolutely insane right now everywhere. Nobody prints that loss on the receipt.")
    ask = lambda p, **k: {"changes": [{"id": "g01", "text": "Calmer.", "reason": "Bớt giật gân."}]}
    out = review_board(board_video, cfg, log=lambda m: None, ask=ask)
    assert out["segments"][0]["text"].startswith("Prices are going")
    assert any("g01" in w and "Bớt giật gân" in w for w in out["warnings"])


def test_run_edit_reviews_when_auto(cfg, channel):
    from dclip.clips import save_index
    from dclip.edit import EDIT_SCHEMA, REVIEW_SCHEMA, run_edit
    from tests.test_edit import AI_EDIT, CLIPS, OUTLINE

    v = create_video(channel, "", [], "", today=TODAY, auto=True)
    save_index(v, CLIPS)
    write_json_atomic(v.path("outline.json"), OUTLINE)
    asked = []

    def ask(prompt, *, schema=None, **kw):
        asked.append(schema)
        return copy.deepcopy(AI_EDIT) if schema is EDIT_SCHEMA else {"changes": []}

    run_edit(v, cfg, log=lambda m: None, ask=ask)
    assert asked == [EDIT_SCHEMA, REVIEW_SCHEMA]
    assert read_state(v)["steps"]["edit"]["status"] == "xong"  # không dừng chờ duyệt


# ---------- thẻ Đăng ----------

AI_PUBLISH = {"titles": ["Homeowners Are FURIOUS Over One Letter", "The Letter Came", "Dropped. No Claim."],
              "thumbnail": {"texts": ["THE LETTER CAME!", "DROPPED!"], "image_prompt": "A man on a porch holding a letter."},
              "description": "One envelope changed everything for these homeowners."}


def test_publish(cfg, board_video):
    from dclip.publish import PUBLISH_SCHEMA, read_publish, run_publish

    edit = read_json(board_video.path("edit.json"))
    edit["segments"].append({"id": "g04", "kind": "narration", "text": "A number.", "visual": "article", "fact": "f1"})
    write_json_atomic(board_video.path("edit.json"), edit)
    seen = []

    def ask(prompt, *, schema=None, **kw):
        seen.append((prompt, schema))
        return AI_PUBLISH

    out = run_publish(board_video, cfg, log=lambda m: None, ask=ask)
    assert seen[0][1] is PUBLISH_SCHEMA and "Topic" in seen[0][0] and "Nobody prints" in seen[0][0]
    assert out["titles"] == AI_PUBLISH["titles"] and out["thumbnail"]["texts"][0] == "THE LETTER CAME!"
    d = out["description"]
    assert d.startswith("One envelope") and board_video.channel.disclaimer in d
    assert "Sources:" in d and "A — u" in d and "dropped claim" not in d and "B — u" not in d
    assert read_publish(board_video) == out


def test_publish_after_capcut_when_auto(cfg, channel):
    from dclip.jobs import Jobs
    from dclip.steps import continue_video

    v = create_video(channel, "", [], "", today=TODAY, auto=True)
    for s in ("outline", "clips", "edit", "voice", "capcut"):
        set_step(v, s, "xong")
    set_step(v, "capcut", "can-chay-lai")
    write_json_atomic(v.path("outline.json"), {"topic": "T", "angle": "", "thesis": [], "hook_slots": [], "chapters": []})
    write_json_atomic(v.path("edit.json"), {"version": 1, "warnings": [], "segments": []})
    calls = []
    import dclip.steps as steps

    def fake_capcut(v, cfg, *, log):
        set_step(v, "capcut", "xong")

    def fake_publish(v, cfg, *, log, ask=None):
        calls.append(v.id)

    steps.RUNNERS["capcut"], old = fake_capcut, steps.RUNNERS["capcut"]
    steps.PUBLISH, old_pub = fake_publish, steps.PUBLISH
    try:
        jobs = Jobs()
        job = continue_video(v, cfg, jobs=jobs)
        job.done.wait(10)
    finally:
        steps.RUNNERS["capcut"], steps.PUBLISH = old, old_pub
    assert calls == [v.id]


# ---------- chế độ giả ----------


def test_fake_answers_new_questions(tmp_path):
    from dclip.edit import REVIEW_SCHEMA
    from dclip.fake import fake_ask, fake_transcribe
    from dclip.outline import TOPIC_SCHEMA
    from dclip.publish import PUBLISH_SCHEMA
    from tests.conftest import _ff

    topic = fake_ask("Owner's direction (may be empty): renters\nToday is 2026-12-18.", schema=TOPIC_SCHEMA)
    assert "renters" in topic["topic"] and topic["why_now"]
    seg = '{"id": "g02", "kind": "narration", "text": "One. Two more words here."}'
    review = fake_ask(f"The cut list, one segment per line, in playback order:\n{seg}\n", schema=REVIEW_SCHEMA)
    assert review["changes"] == [{"id": "g02", "text": "One.", "reason": review["changes"][0]["reason"]}]
    pub = fake_ask('Write the YouTube package for the video "Big topic".', schema=PUBLISH_SCHEMA)
    assert len(pub["titles"]) >= 3 and "Big topic" in pub["titles"][0]
    (tmp_path / "voice").mkdir()
    write_json_atomic(tmp_path / "edit.json", {"segments": [{"id": "g02", "kind": "narration", "text": "Hello there friend."}]})
    _ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "1.5", "-c:a", "libmp3lame", str(tmp_path / "voice" / "g02.mp3"))
    words = fake_transcribe(tmp_path / "voice" / "g02.mp3", None)
    assert [w.w for w in words] == ["Hello", "there", "friend."]


def test_tts_keeps_uploaded_segment(cfg, tts_video, mp3_2s):
    from dclip.voice import save_upload

    client = FakeClient(mp3_2s)
    run_voice(tts_video, cfg, log=lambda m: None, client=client, transcribe=echo_transcribe)
    save_upload(tts_video, "g03", mp3_2s, ".wav")
    assert read_state(tts_video)["steps"]["voice"]["status"] == "can-chay-lai"
    client.calls.clear()
    index = run_voice(tts_video, cfg, log=lambda m: None, client=client, transcribe=echo_transcribe)
    assert client.calls == [] and index["items"]["g03"]["file"] == "voice/g03.wav"
    assert index["items"]["g03"]["duration"] > 0 and index["items"]["g03"]["words"]
    edit = read_json(tts_video.path("edit.json"))
    edit["segments"][2]["text"] = "Second line, changed."
    write_json_atomic(tts_video.path("edit.json"), edit)
    run_voice(tts_video, cfg, log=lambda m: None, client=client, transcribe=echo_transcribe)
    assert [c[0] for c in client.calls] == ["Second line, changed."]  # chữ đổi: file tải lên không còn đúng


def test_check_take_numbers_written_either_way():
    """Whisper chép số bằng con số ("2 ,000"), lời bình viết bằng chữ, hay ngược lại: không phải lỗi đọc."""
    def heard(s):
        return _words(s)

    text = "Two thousand miles away, the reason was wind and water."
    assert check_take(text, heard("2 ,000 miles away, the reason was wind and water."), 4.0) == ""
    text = "State Farm said it would not renew about 72,000 policies in California."
    assert check_take(text, heard("State Farm said it would not renew about seventy-two thousand policies in California."), 5.0) == ""
    text = "In 2018, the same number was 1.24%."
    assert check_take(text, heard("In 2018, the same number was 1.24%."), 3.0) == ""
    text = "One owner started calling agents the same afternoon."
    assert check_take(text, heard("1 owner started calling agents the same afternoon."), 3.0) == ""
    # chữ thật sự thiếu vẫn bị bắt
    assert "khớp" in check_take("The quotes that did come back were often far higher than the old bill.",
                                heard("The quotes came back."), 4.0)


def test_tts_rechecks_kept_segments_for_free(cfg, tts_video, mp3_2s):
    client = FakeClient(mp3_2s)
    run_voice(tts_video, cfg, log=lambda m: None, client=client, transcribe=echo_transcribe)
    index = read_json(tts_video.path("voice/index.json"))
    index["items"]["g02"]["check"] = "dấu lỗi cũ"
    write_json_atomic(tts_video.path("voice/index.json"), index)
    client.calls.clear()
    out = run_voice(tts_video, cfg, log=lambda m: None, client=client, transcribe=echo_transcribe)
    assert client.calls == [] and out["items"]["g02"]["check"] == ""


def test_publish_keeps_owner_title_first(cfg, board_video):
    from dclip.publish import run_publish
    from dclip.videos import save_video

    board_video.title = "My Own Title"
    save_video(board_video)
    out = run_publish(board_video, cfg, log=lambda m: None, ask=lambda p, **k: AI_PUBLISH)
    assert out["titles"][0] == "My Own Title" and out["titles"][1:] == AI_PUBLISH["titles"][:4]


def test_topic_prompt_follows_each_channels_own_niche(cfg):
    from dclip.outline import pick_topic

    seen = {}
    for name, niche in (("Kênh nhà", "home insurance"), ("Kênh thú cưng", "chó mèo và phí thú y")):
        ch = create_channel(cfg, name, niche=niche)
        v = create_video(ch, "", [], "", today=date(2026, 12, 22), auto=True)

        def ask(prompt, *, system="", _n=name, **kw):
            seen[_n] = (prompt, system)
            return AI_TOPIC
        pick_topic(v, cfg, log=lambda m: None, ask=ask)
    assert "home insurance" in seen["Kênh nhà"][1] and "thú y" not in seen["Kênh nhà"][1]
    assert "thú y" in seen["Kênh thú cưng"][1] and "home insurance" not in seen["Kênh thú cưng"][1]
    assert "households" not in seen["Kênh thú cưng"][0]  # hướng "toàn cảnh" là của riêng kênh tài chính


def test_check_take_forgives_words_the_transcriber_spells_its_own_way():
    def heard(text):
        return _words(text)

    assert check_take("A third woman built a thirty-dollar basket from her coworker's answers.",
                      heard("A third woman built a $30 basket from her co -worker's answers."), 4.0) == ""
    assert check_take("Another woman filmed a Fitbit, lotion and cocoa for her coworker.",
                      heard("Another woman filmed to fit it, lotion and cocoa for her co -worker."), 4.0) == ""
    assert check_take("In October 2026, the résumé company Zety surveyed 1,040 U.S. workers.",
                      heard("In October 2026, the resume company ZD surveyed 1 ,040 U .S. workers."), 5.0) == ""


def test_check_take_still_catches_a_dropped_or_changed_phrase():
    text = "Another woman filmed a Fitbit, lotion and cocoa for her coworker."
    assert "khớp" in check_take(text, _words("Another woman filmed a Fitbit for her coworker."), 3.5)
    assert "khớp" in check_take(text, _words("Another woman filmed a guitar, a hat and soup for her coworker."), 4.0)
