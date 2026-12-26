from __future__ import annotations

import shutil
from datetime import date

import pytest

from dclip.channels import create_channel
from dclip.clips import inspect_clips, read_index, run_clips, save_index, work_dir
from dclip.config import save_config
from dclip.errors import QuotaHit
from dclip.store import write_json_atomic
from dclip.videos import create_video, read_state
from dclip.whisper import Word


@pytest.fixture
def video(cfg):
    ch = create_channel(cfg, "Kênh thử")
    v = create_video(ch, "Topic", [], "", today=date(2026, 12, 18))
    write_json_atomic(v.path("outline.json"), {"topic": "Topic", "hook_slots": [{"id": "s1", "describe": "angry shopper"}],
                                               "chapters": [{"id": "c1", "title": "T", "slots": [{"id": "s2", "describe": "d"}], "facts": []}]})
    return v


def _ready_clips(v, n):
    """n clip đã chép lời (không cần file thật cho bước xem)."""
    index = {"clips": []}
    for i in range(1, n + 1):
        cid = f"k{i:02d}"
        wd = work_dir(v, cid)
        wd.mkdir(parents=True)
        (wd / "sheet.jpg").write_bytes(b"\xff\xd8fakejpg")
        write_json_atomic(wd / "words.json", {"words": [{"w": "price", "s": 1.0, "e": 1.4}, {"w": "wrong", "s": 1.5, "e": 1.9}]})
        index["clips"].append({"id": cid, "file": f"clips/{cid}.mp4", "sha1": f"h{i}", "duration": 30.0, "width": 720,
                               "height": 1280, "has_audio": True, "status": "da-chep-loi", "error": "", "handle": "",
                               "source_url": "", "handle_from": "", "summary": "", "speaker": "", "place": "",
                               "emotion": "", "best_lines": [], "privacy": [], "fits_topic": True, "slot_guess": "",
                               "skip": False})
    save_index(v, index)
    return index


def _answer(ids, **over):
    return {"clips": [{"id": i, "summary": f"sum {i}", "speaker": "woman", "place": "Texas", "emotion": "angry",
                       "best_lines": [{"start": 1.0, "end": 5.0, "text": "price wrong"}], "handle": f"@{i}user",
                       "privacy": [], "fits_topic": True, "slot_guess": "s2", **over} for i in ids]}


class Ask:
    def __init__(self, fn=None):
        self.calls = []
        self.fn = fn

    def __call__(self, prompt, **kw):
        self.calls.append((prompt, kw))
        if self.fn:
            return self.fn(prompt, kw)
        ids = [label.split()[0] for label, _ in kw["images"]]
        return _answer(ids)


def test_inspect_batches_by_config(cfg, video):
    _ready_clips(video, 5)
    ask = Ask()
    inspect_clips(video, cfg, log=lambda m: None, ask=ask)
    assert [len(kw["images"]) for _, kw in ask.calls] == [4, 1]
    assert ask.calls[0][1]["engine"] == "antigravity"
    assert "[1.0] price wrong" in ask.calls[0][0]
    assert "s2: d" in ask.calls[0][0]
    clips = read_index(video)["clips"]
    assert all(c["status"] == "da-xem" for c in clips)
    assert clips[0]["summary"] == "sum k01"
    assert clips[0]["handle"] == "@k01user" and clips[0]["handle_from"] == "ai"
    assert clips[0]["slot_guess"] == "s2"
    assert clips[0]["best_lines"] == [{"start": 1.0, "end": 5.0, "text": "price wrong"}]


def test_inspect_batch_size_from_config(cfg, video):
    cfg = save_config(cfg, {"ai": {"inspect_batch": 2}})
    _ready_clips(video, 5)
    ask = Ask()
    inspect_clips(video, cfg, log=lambda m: None, ask=ask)
    assert [len(kw["images"]) for _, kw in ask.calls] == [2, 2, 1]


def test_inspect_cache_by_sha1(cfg, video):
    _ready_clips(video, 2)
    inspect_clips(video, cfg, log=lambda m: None, ask=Ask())
    again = Ask()
    inspect_clips(video, cfg, log=lambda m: None, ask=again)
    assert again.calls == []


def test_inspect_keeps_manual_handle(cfg, video):
    index = _ready_clips(video, 1)
    index["clips"][0].update(handle="@thatguy", handle_from="tay")
    save_index(video, index)
    inspect_clips(video, cfg, log=lambda m: None, ask=Ask())
    c = read_index(video)["clips"][0]
    assert c["handle"] == "@thatguy" and c["handle_from"] == "tay"


def test_inspect_ignores_handle_without_at(cfg, video):
    _ready_clips(video, 1)
    inspect_clips(video, cfg, log=lambda m: None, ask=Ask(lambda p, kw: _answer(["k01"], handle="")))
    c = read_index(video)["clips"][0]
    assert c["handle"] == "" and c["handle_from"] == ""


def test_inspect_drops_unknown_ids_and_clamps_times(cfg, video):
    _ready_clips(video, 1)

    def fn(p, kw):
        out = _answer(["k01", "k99"])
        out["clips"][0]["best_lines"] = [{"start": 20.0, "end": 45.0, "text": "a"}, {"start": 9, "end": 3, "text": "b"}]
        return out

    inspect_clips(video, cfg, log=lambda m: None, ask=Ask(fn))
    clips = read_index(video)["clips"]
    assert [c["id"] for c in clips] == ["k01"]
    assert clips[0]["best_lines"] == [{"start": 20.0, "end": 30.0, "text": "a"}]


def test_inspect_clip_missing_from_answer_stays(cfg, video):
    _ready_clips(video, 2)
    inspect_clips(video, cfg, log=lambda m: None, ask=Ask(lambda p, kw: _answer(["k01"])))
    by = {c["id"]: c for c in read_index(video)["clips"]}
    assert by["k01"]["status"] == "da-xem"
    assert by["k02"]["status"] == "da-chep-loi"


def _fake_transcribe(path, cfg):
    return [Word("hi", 0.1, 0.3)]


def test_run_clips_no_files_waits(cfg, video):
    run_clips(video, cfg, log=lambda m: None, ask=Ask(), transcribe=_fake_transcribe)
    st = read_state(video)["steps"]["clips"]
    assert st["status"] == "cho-ban"
    assert "Tải clip" in st["why"]


def test_run_clips_done(cfg, video, sample_clips):
    shutil.copy(sample_clips["doc"], video.clips_dir / "doc.mp4")
    run_clips(video, cfg, log=lambda m: None, ask=Ask(), transcribe=_fake_transcribe)
    st = read_state(video)["steps"]["clips"]
    assert st["status"] == "cho-ban" and "chốt" in st["why"]  # chờ chủ kênh chốt clip
    assert read_index(video)["clips"][0]["status"] == "da-xem"


def test_inspect_quota_on_both_engines_sets_waiting(cfg, video, sample_clips):
    shutil.copy(sample_clips["doc"], video.clips_dir / "doc.mp4")

    def fn(p, kw):
        raise QuotaHit(f"{kw['engine']} usage limit")

    run_clips(video, cfg, log=lambda m: None, ask=Ask(fn), transcribe=_fake_transcribe)
    st = read_state(video)["steps"]["clips"]
    assert st["status"] == "cho-ban"
    assert "hết hạn mức" in st["why"]
    assert read_index(video)["clips"][0]["status"] == "da-chep-loi"


def test_clips_summary_names_off_topic():
    from dclip.clips import clips_summary

    clips = [{"id": "k01", "fits_topic": False}, {"id": "k02", "fits_topic": True}, {"id": "k03", "fits_topic": False},
             {"id": "k04"}]
    line = clips_summary(clips)
    assert line.startswith("Xong: 4 clip xem được, 2 clip hợp.") and "2 clip AI thấy không hợp" in line
    assert "k01 (lạc đề); k03 (lạc đề)" in line
    assert clips_summary([{"id": "k01", "fits_topic": True}]) == "Xong: 1 clip xem được, 1 clip hợp."


def test_inspect_keeps_vietnamese_verdict_for_owner(cfg, video):
    _ready_clips(video, 2)

    def fn(prompt, kw):
        assert "vi_summary" in prompt and "verdict" in prompt
        return {"clips": [
            {**_answer(["k01"])["clips"][0], "vi_summary": "Một phụ nữ ở Texas than giá sai.", "verdict": "dung",
             "vi_why": "Hợp ô s2: nói đúng chuyện giá."},
            {**_answer(["k02"])["clips"][0], "fits_topic": False, "slot_guess": "", "verdict": "rac"}]}
    inspect_clips(video, cfg, log=lambda m: None, ask=Ask(fn))
    a, b = read_index(video)["clips"]
    assert (a["verdict"], a["vi_summary"], a["vi_why"]) == ("dung", "Một phụ nữ ở Texas than giá sai.", "Hợp ô s2: nói đúng chuyện giá.")
    assert b["verdict"] == "bo"                       # lạc đề, câu trả lời lạ → không nên dùng


def test_review_again_makes_ai_watch_every_kept_clip(cfg, video):
    from dclip.clips import review_again
    _ready_clips(video, 3)
    inspect_clips(video, cfg, log=lambda m: None, ask=Ask())
    index = read_index(video)
    index["clips"][2]["skip"] = True
    save_index(video, index)
    assert review_again(video) == 2
    again = Ask()
    inspect_clips(video, cfg, log=lambda m: None, ask=again)
    assert sorted(label.split()[0] for _, kw in again.calls for label, _ in kw["images"]) == ["k01", "k02"]


def _with_song(v, words):
    """Một clip tải bằng DClip có gắn bài hát, kèm lời chép cho sẵn."""
    from dclip.fetch import SOURCES

    c = _ready_clips(v, 1)["clips"][0]
    write_json_atomic(v.folder / SOURCES, {c["file"]: {"music": "Gasolina của Daddy Yankee"}})
    write_json_atomic(work_dir(v, "k01") / "words.json", {"words": [w.to_dict() for w in words]})


@pytest.mark.parametrize("words", [[], [Word("Hey", 0.5, 0.8), Word("y'all", 0.8, 1.0)]])  # nhạc hay bị chép thành vài từ lẻ
def test_inspect_rejects_a_clip_with_a_song_and_no_words_even_if_ai_likes_it(cfg, video, words):
    _with_song(video, words)
    inspect_clips(video, cfg, log=lambda m: None, ask=Ask(lambda p, kw: _answer(["k01"], verdict="dung", vi_why="Hợp ô s2")))
    c = read_index(video)["clips"][0]
    assert c["verdict"] == "bo"
    assert "không có lời nói" in c["vi_why"] and "Gasolina của Daddy Yankee" in c["vi_why"]


def test_inspect_tells_ai_the_song_so_lyrics_are_not_taken_for_speech(cfg, video):
    _with_song(video, [Word(w, i, i + 0.5) for i, w in enumerate("a ella le gusta la gasolina dame más gasolina".split())])
    ask = Ask(lambda p, kw: _answer(["k01"], verdict="dung"))
    inspect_clips(video, cfg, log=lambda m: None, ask=ask)
    prompt = ask.calls[0][0]
    assert "attached song: Gasolina của Daddy Yankee" in prompt and "lyrics" in prompt
    assert read_index(video)["clips"][0]["verdict"] == "dung"  # có lời chép thì để AI phân biệt


def test_inspect_keeps_a_silent_clip_without_song_as_weak(cfg, video):
    _ready_clips(video, 1)
    write_json_atomic(work_dir(video, "k01") / "words.json", {"words": []})
    inspect_clips(video, cfg, log=lambda m: None, ask=Ask(lambda p, kw: _answer(["k01"], verdict="dung", vi_why="Hợp ô s2")))
    c = read_index(video)["clips"][0]
    assert c["verdict"] == "tam" and "không có lời nói" in c["vi_why"] and "Hợp ô s2" in c["vi_why"]
