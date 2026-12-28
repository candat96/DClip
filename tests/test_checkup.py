"""App tự bắt lỗi thay cho người không biết code: chờ khi giọng bận, cắt đuôi clip đen, soát video, gói báo lỗi."""

from __future__ import annotations

import re
import subprocess
import zipfile
from datetime import date
from pathlib import Path

import pytest

from dclip import ai, checkup, media, sources
from dclip.ai import AiError, AiUnavailable, ask_json, ask_step
from dclip.clips import read_index, save_index
from dclip.config import save_config
from dclip.edit import _clips_text, read_edit, run_edit, starts, trim_dead, usable_clips
from dclip.errors import Stopped, VoiceError
from dclip.guide import next_action
from dclip.publish import read_publish, run_publish
from dclip.store import read_json, write_json_atomic
from dclip.videos import set_step
from dclip.voice import read_voice_index, run_voice
from tests.capcut_helpers import make_video
from tests.conftest import _ff
from tests.test_auto import channel, mp3_2s, tts_video  # noqa: F401
from tests.test_voice import FakeClient, mp3_bytes  # noqa: F401

OLD_LINK = "https://www.tiktok.com/@a/video/7450247626601090350"  # đăng 2024-12-19/20


@pytest.fixture
def board(cfg, sample_clips, mp3_bytes, tmp_path):  # noqa: F811
    p = tmp_path / "v.mp3"
    p.write_bytes(mp3_bytes)
    return make_video(cfg, sample_clips, p)


@pytest.fixture(scope="session")
def dead_tail(tmp_path_factory):
    """Clip 6 giây: 3 giây có hình có tiếng, 3 giây cuối đen và im."""
    out = tmp_path_factory.mktemp("duoi-den") / "duoi.mp4"
    _ff("-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30:duration=3", "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
        "-f", "lavfi", "-i", "color=black:s=360x640:r=30:d=3", "-f", "lavfi", "-t", "3", "-i", "anullsrc=r=44100:cl=mono",
        "-filter_complex", "[0:v][1:a][2:v][3:a]concat=n=2:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out))
    return out


# ---------- AI ----------


def test_ai_not_logged_in_is_explained_in_vietnamese():
    def run(args, **kw):
        return subprocess.CompletedProcess(args, 1, "", "Not logged in · Please run /login")

    with pytest.raises(AiUnavailable) as e:
        ask_json("p", system="s", schema={}, engine="claude", run=run)
    assert "đăng nhập" in str(e.value) and "PowerShell" in str(e.value) and "/login" not in str(e.value)


def test_ai_no_network_is_explained_in_vietnamese():
    def run(args, **kw):
        return subprocess.CompletedProcess(args, 1, "", "API Error: Unable to connect (ECONNREFUSED)")

    with pytest.raises(AiError, match="mạng"):
        ask_json("p", system="s", schema={}, engine="claude", run=run)


def test_ai_odd_answer_is_retried_once(cfg):
    calls, logs = [], []

    def fake(prompt, *, engine, **kw):
        calls.append(engine)
        if len(calls) == 1:
            raise AiError("không trả lời theo khuôn")
        return {"ok": 1}

    assert ask_step(cfg, "edit", log=logs.append, ask=fake, prompt="p", system="s", schema={}) == {"ok": 1}
    assert calls == ["claude", "claude"] and any("thử lại" in x for x in logs)


def test_ai_missing_on_this_machine_uses_the_other_one(cfg, monkeypatch):
    calls = []

    def fake(prompt, *, engine, **kw):
        calls.append(engine)
        if engine == "antigravity":
            raise AiUnavailable("chưa cài agy")
        return {"ok": 1}

    monkeypatch.setattr(ai, "_installed", lambda engine: True)
    assert ask_step(cfg, "inspect", log=lambda m: None, ask=fake, prompt="p", system="s", schema={}) == {"ok": 1}
    assert calls == ["antigravity", "claude"]
    monkeypatch.setattr(ai, "_installed", lambda engine: False)
    with pytest.raises(AiUnavailable, match="chưa cài agy"):
        ask_step(cfg, "inspect", log=lambda m: None, ask=fake, prompt="p", system="s", schema={})


# ---------- giọng bận ----------


class BusyClient(FakeClient):
    def __init__(self, audio, fails):
        super().__init__(audio)
        self.fails = fails

    def synthesize(self, text, **kw):
        if self.fails:
            self.fails -= 1
            err = VoiceError("ai33.pro gọi quá nhanh.")
            err.kind, err.code = "busy", 429
            raise err
        return super().synthesize(text, **kw)


def test_voice_waits_when_the_service_is_busy(cfg, tts_video, mp3_2s, monkeypatch):  # noqa: F811
    import dclip.voice as voice

    waits, logs = [], []
    monkeypatch.setattr(voice, "_pause", lambda s, stop: waits.append(s))
    run_voice(tts_video, cfg, log=logs.append, client=BusyClient(mp3_2s, 2), transcribe=lambda p, c: [])
    assert waits == list(voice.BUSY_WAITS[:2])
    assert any("tự thử lại" in x for x in logs)


def test_voice_gives_up_after_all_waits(cfg, tts_video, mp3_2s, monkeypatch):  # noqa: F811
    import dclip.voice as voice

    monkeypatch.setattr(voice, "_pause", lambda s, stop: None)
    with pytest.raises(VoiceError, match="quá nhanh"):
        run_voice(tts_video, cfg, log=lambda m: None, client=BusyClient(mp3_2s, 99), transcribe=lambda p, c: [])


def test_pause_can_be_stopped():
    from dclip.jobs import StopFlag
    from dclip.voice import _pause

    stop = StopFlag()
    stop.set()
    with pytest.raises(Stopped):
        _pause(60, stop)


# ---------- ngày đăng clip ----------


def test_posted_date_comes_from_the_tiktok_id():
    assert sources.posted_on({"source_url": OLD_LINK}).isoformat()[:7] == "2024-12"
    assert sources.posted_on({"file": "clips/@a s1 7527784421588602143.mp4"}).isoformat()[:7] == "2025-07"
    assert sources.posted_on({"file": "clips/12345.mp4"}) is None
    assert sources.posted_on({}) is None


def test_ai_sees_when_a_clip_was_posted(board):
    index = read_index(board)
    index["clips"][0]["source_url"] = OLD_LINK
    save_index(board, index)
    assert "posted December 2024" in _clips_text(board, usable_clips(index))


# ---------- đuôi clip đen, im ----------


def test_dead_ends_finds_black_silent_tail(dead_tail, sample_clips):
    head, tail = media.dead_ends(dead_tail, 0.0, 6.0)
    assert head == 0 and 2.5 <= tail <= 3.2
    assert media.dead_ends(sample_clips["doc"], 0.0, 3.0) == (0.0, 0.0)
    assert media.dead_ends(sample_clips["ngang"], 0.0, 3.0) == (0.0, 0.0)  # clip không tiếng: không phải lỗi


def _with_dead_tail(v, dead_tail):
    import shutil

    shutil.copy(dead_tail, v.clips_dir / "doc.mp4")
    index = read_index(v)
    index["clips"][0].update(duration=6.0, width=360, height=640)
    save_index(v, index)
    edit = read_edit(v)
    edit["segments"][1].update({"in": 0.0, "out": 6.0})
    edit["segments"].insert(2, {"id": "g99", "kind": "narration", "text": "Over the end.", "visual": "freeze",
                                "freeze": {"clip": "k01", "at": 5.9}})
    write_json_atomic(v.path("edit.json"), edit)
    return edit


def test_trim_dead_cuts_the_tail_and_moves_the_freeze(board, dead_tail):
    edit = _with_dead_tail(board, dead_tail)
    notes = trim_dead(board, edit, read_index(board))
    clip, freeze = edit["segments"][1], edit["segments"][2]
    assert 2.8 <= clip["out"] <= 3.4 and freeze["freeze"]["at"] < clip["out"]
    assert len(notes) == 1 and "g02" in notes[0]
    assert trim_dead(board, edit, read_index(board)) == []


def test_run_edit_trims_by_itself(cfg, board, dead_tail):
    _with_dead_tail(board, dead_tail)
    out = run_edit(board, cfg, log=lambda m: None, ask=lambda *a, **k: {"segments": [
        {"id": "g01", "kind": "clip", "clip": "k01", "in": 0, "out": 6, "hook": True}]})
    assert out["segments"][0]["out"] < 3.5


# ---------- thẻ Đăng ----------

PUB = {"titles": ["Are Tips Over?", "x" * 120], "titles_vi": ["Hết thời tiền tip?", "dài"],
       "thumbnail": {"texts": ["TIPS?"], "image_prompt": "p"}, "description": "One <b> envelope.",
       "description_vi": "Một phong thư.", "tags": ["tipping", "Tipping", "restaurant prices"]}


def test_publish_has_chapters_tags_credits_and_vietnamese(cfg, board):
    edit = read_edit(board)
    chapter = edit["segments"].pop(0)
    clip = {**edit["segments"][0], "in": 0.0, "out": 3.0}
    edit["segments"] = [clip] * 4 + [chapter] + [clip] * 4 + [{**chapter, "title": "Two"}] + [clip] * 4 + [
        {**chapter, "title": "Too short"}, clip]
    write_json_atomic(board.path("edit.json"), edit)
    out = run_publish(board, cfg, log=lambda m: None, ask=lambda *a, **k: PUB)
    assert out["titles"] == ["Are Tips Over?"] and out["titles_vi"] == ["Hết thời tiền tip?"]
    assert out["tags"] == ["tipping", "restaurant prices"] and out["description_vi"] == "Một phong thư."
    d = out["description"]
    assert "0:00 Intro\n0:12 When the plug says no\n0:26 Two" in d and "Too short" not in d
    assert "shopper1" in d and "@shopper1" not in d and "<" not in d and "#Tipping" in d
    assert len(d) <= 5000 and read_publish(board) == out


def test_publish_chapters_follow_the_board(cfg, board):
    run_publish(board, cfg, log=lambda m: None, ask=lambda *a, **k: PUB)
    assert "0:00" not in read_publish(board)["description"]  # quá ít chương: YouTube không nhận
    write_json_atomic(board.path("publish.json"), {"titles": ["A"], "thumbnail": {}, "description": "cũ"})
    assert read_publish(board)["description"] == "cũ"  # file bản cũ vẫn đọc được


# ---------- soát video ----------


def test_starts_match_the_timeline(board):
    from dclip.timeline import build_timeline
    from dclip.voice import read_voice_index

    tl = build_timeline(read_edit(board), read_index(board), read_voice_index(board), folder=board.folder,
                        channel=board.channel, graphics_dir=board.folder / "graphics",
                        outline=read_json(board.path("outline.json")))
    at = starts(read_edit(board), read_voice_index(board))
    first = {c.id: c.start for c in tl.clips if c.track == "hinh"}
    assert at["g01"] == 0 and at["g02"] == pytest.approx(first["g02"], abs=0.02)
    assert at["end"] == pytest.approx(max(c.start + c.duration for c in tl.clips), abs=0.05)


def _items(v, **kw):
    return checkup.run_checkup(v, log=lambda m: None, **kw)["items"]


def test_checkup_lists_what_the_owner_must_do(board):
    index = read_index(board)
    index["clips"][0].update(privacy=["name_badge"], source_url=OLD_LINK)
    save_index(board, index)
    voice = read_json(board.folder / "voice" / "index.json")
    voice["items"]["g03"]["check"] = "Có đoạn im lặng 2.0 giây."
    write_json_atomic(board.folder / "voice" / "index.json", voice)
    items = _items(board, today=date(2026, 12, 24))
    text = "\n".join(f"{i['level']} {i['text']} {i['fix']}" for i in items)
    assert "bảng tên" in text and "@shopper1" in text and "0:02" in text
    assert "im lặng 2.0 giây" in text and "12/2024" in text
    assert "k02" in text and "@tên" in text  # clip nền chưa có @tên
    assert [i["level"] for i in items] == sorted((i["level"] for i in items), key=checkup.LEVELS.index)


def test_checkup_asks_to_cover_a_third_party_name_on_screen(board):
    """Khung bình luận nêu tên thật của người khác: thành một việc che, có mốc thời gian."""
    index = read_index(board)
    index["clips"][0].update(privacy=["person_name"])
    save_index(board, index)
    at = starts(read_edit(board), read_voice_index(board))
    todo = [i for i in _items(board) if i["level"] == "capcut"]
    assert len(todo) == 1 and todo[0]["seg"] == "g02" and todo[0]["at"] == pytest.approx(at["g02"], abs=0.01)
    assert "Che tên người trên hình trong clip k01" in todo[0]["text"]
    assert f"{checkup.clock(at['g02'])} đến " in todo[0]["text"]


def test_checkup_warns_about_songs_where_the_clip_sound_is_heard(board):
    """Video đã đăng bị YouTube chặn vì nhạc nền của clip: phải báo trước, đúng chỗ nghe thấy tiếng clip."""
    from dclip.edit import starts
    from dclip.fetch import SOURCES
    from dclip.voice import read_voice_index

    assert not any("bản quyền" in i["text"] for i in _items(board))
    file = next(c for c in read_index(board)["clips"] if c["id"] == "k01")["file"]
    write_json_atomic(board.path(SOURCES), {file: {"music": "Goodies (Instrumental) của Ciara"}})
    song = [i for i in _items(board) if "bản quyền" in i["text"]]
    assert len(song) == 1 and song[0]["level"] == "capcut" and song[0]["seg"] == "g02"
    at = starts(read_edit(board), read_voice_index(board))["g02"]
    assert "Goodies (Instrumental) của Ciara" in song[0]["text"] and checkup.clock(at) in song[0]["text"]
    assert "Isolate voice" in song[0]["fix"]


def test_every_privacy_kind_the_ai_may_return_has_the_same_label_everywhere():
    """Loại AI được phép trả (inspect.md) phải có nhãn tiếng Việt ở cả phần soát video lẫn thẻ Clip."""
    src = Path(checkup.__file__).parent
    asked = next(x for x in (src / "prompts" / "inspect.md").read_text(encoding="utf-8").splitlines() if x.startswith("- `privacy`"))
    kinds = set(re.findall(r"`([a-z_]+)`", asked)) - {"privacy", "handle"}
    line = re.search(r"const PRIVACY = \{(.*?)\};", (src / "web/static/pages/clips.js").read_text(encoding="utf-8"), re.S)
    assert "person_name" in kinds and kinds == set(checkup.PRIVACY)
    assert dict(re.findall(r'(\w+): "([^"]+)"', line[1])) == checkup.PRIVACY


def test_checkup_accepts_an_old_clip_with_its_year_on_screen(board):
    index = read_index(board)
    index["clips"][0]["source_url"] = OLD_LINK
    save_index(board, index)
    edit = read_edit(board)
    edit["segments"][1]["label"] = "Walmart · December 2024"
    write_json_atomic(board.path("edit.json"), edit)
    assert not any("2024" in i["text"] for i in _items(board, today=date(2026, 12, 24)))


def test_checkup_finds_black_and_silence_in_the_finished_video(cfg, board, dead_tail):
    from dclip import preview

    _with_dead_tail(board, dead_tail)
    voice = read_json(board.folder / "voice" / "index.json")
    voice["items"]["g99"] = dict(voice["items"]["g05"])
    write_json_atomic(board.folder / "voice" / "index.json", voice)
    preview.run_preview(board, cfg, log=lambda m: None)
    got = preview.read_preview(board)["checkup"]
    black = [i for i in got["items"] if "đen" in i["text"]]
    assert black and black[0]["seg"] == "g02" and black[0]["do"] == "trim" and black[0]["level"] == "loi"
    assert got["bad"] >= 1


def test_black_in_the_middle_of_a_clip_does_not_offer_the_trim_button(board, monkeypatch):
    """Chủ clip cố ý tắt màn hình giữa chừng: nút ✂ chỉ cắt đầu và cuối nên không được khuyên bấm."""
    from dclip import media
    from dclip.edit import read_edit, starts
    from dclip.voice import read_voice_index

    a = starts(read_edit(board), read_voice_index(board))["g02"]
    monkeypatch.setattr(media, "silent_spans", lambda *_: [])
    monkeypatch.setattr(media, "black_spans", lambda *_: [(a + 0.6, a + 1.0)])
    items = checkup.run_checkup(board, log=lambda m: None, movie=board.path("xem-thu.mp4"))["items"]
    black = next(i for i in items if "đen" in i["text"])
    assert black["seg"] == "g02" and black["level"] == "xem" and black["do"] == ""
    assert "✂" not in black["fix"] and "CapCut" in black["fix"]


def test_guide_points_to_problems_found(video_done):
    a = next_action(video_done)
    assert a["primary"]["do"] == "tab:preview" and "1 chỗ" in a["title"]


@pytest.fixture
def video_done(board):
    from dclip import preview

    for s in ("outline", "clips", "edit", "voice", "capcut"):
        set_step(board, s, "xong")
    board.path(preview.FILE).write_bytes(b"x")
    print_ = preview._fingerprint(board)
    write_json_atomic(board.path(preview.META), {"made_at": "t", "fingerprint": print_, "seconds": 1})
    write_json_atomic(board.path(checkup.FILE), {"made_at": "t", "items": [
        {"level": "loi", "text": "Màn hình đen", "fix": "", "seg": "g02", "at": 1.0, "do": "trim", "tab": "edit"}]})
    return board


# ---------- gói báo lỗi ----------


def test_report_has_logs_but_never_keys(root, board):
    from dclip.config import load_config
    from dclip.report import make_report

    (root / ".env").write_text("AI33_API_KEY=khoa-thu-nghiem-123\n", encoding="utf-8")
    cfg = load_config(root)
    log = cfg.data_dir() / "log"
    log.mkdir(parents=True, exist_ok=True)
    (log / "app.log").write_text("dòng nhật ký khoa-thu-nghiem-123\n", encoding="utf-8")
    set_step(board, "voice", "loi", error="Lỗi giọng")
    path = make_report(cfg, board)
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        body = "\n".join(z.read(n).decode("utf-8") for n in names)
    assert "khoa-thu-nghiem-123" not in body and "dòng nhật ký" in body and "Lỗi giọng" in body
    assert not any(".env" in n for n in names) and "thong-tin.txt" in names


def test_web_report_trim_and_unexpected_error(cfg, board, monkeypatch):
    from fastapi.testclient import TestClient

    import dclip.web as web

    opened = []
    monkeypatch.setattr(web, "open_path", opened.append)
    base = f"/api/channels/{board.channel.id}/videos/{board.id}"
    with TestClient(web.create_app(cfg), base_url="http://127.0.0.1", raise_server_exceptions=False) as client:
        out = client.post("/api/report", json={"cid": board.channel.id, "vid": board.id}).json()
        assert out["file"].endswith(".zip") and opened
        assert client.post("/api/report", json={}).status_code == 200
        assert client.post(f"{base}/edit/trim").json()["notes"] == []
        monkeypatch.setattr(web, "read_voice_index", lambda v: 1 / 0)
        r = client.get(f"{base}/voice")
    assert r.status_code == 500 and "Gói báo lỗi" in r.json()["error"]


def test_error_card_offers_the_report(board):
    set_step(board, "outline", "loi", error="Hỏng")
    assert any(b["do"] == "report" for b in next_action(board)["secondary"])


def test_fallback_can_be_off(cfg, monkeypatch):
    cfg = save_config(cfg, {"ai": {"fallback_on_quota": False}})
    monkeypatch.setattr(ai, "_installed", lambda engine: True)

    def fake(prompt, **kw):
        raise AiUnavailable("chưa cài")

    with pytest.raises(AiUnavailable):
        ask_step(cfg, "edit", log=lambda m: None, ask=fake, prompt="p", system="s", schema={})


def test_checkup_does_not_cry_wolf(board):
    """Nghỉ hơi 1,6 giây chỉ là nên xem lại; clip đăng đầu tháng 1 mà ghi năm trước (đêm giao thừa) là đúng."""
    index = read_index(board)
    index["clips"][0]["source_url"] = "https://www.tiktok.com/@a/video/7459547306501672234"  # 14/01/2025
    save_index(board, index)
    edit = read_edit(board)
    edit["segments"][1]["label"] = "Ski town · New Year's Eve 2024"
    write_json_atomic(board.path("edit.json"), edit)
    voice = read_json(board.folder / "voice" / "index.json")
    voice["items"]["g03"]["check"] = "Có đoạn im lặng 1.6 giây."
    voice["items"]["g04"]["check"] = "Giọng đọc thiếu hay sai chữ: chỉ khớp 40% lời bình."
    write_json_atomic(board.folder / "voice" / "index.json", voice)
    items = _items(board, today=date(2026, 12, 24))
    assert not any("k01" in i["text"] and "năm" in i["text"] for i in items)
    assert {i["seg"]: i["level"] for i in items if "Giọng" in i["text"]} == {"g03": "xem", "g04": "loi"}


def _opening(board, middle: list[dict]) -> list[dict]:
    """Bảng dựng: một clip mở đầu, các đoạn `middle`, rồi clip đầu tiên phát đủ. Trả về các mục soát về mở đầu."""
    edit = read_edit(board)
    clip = next(s for s in edit["segments"] if s["kind"] == "clip")
    hook = {**clip, "id": "h1", "hook": True, "out": clip["in"] + 1}
    write_json_atomic(board.path("edit.json"), {**edit, "segments": [hook, *middle, {**clip, "id": "c1", "hook": False}]})
    items = checkup.run_checkup(board, log=lambda m: None)["items"]
    return [i for i in items if i["text"].startswith("Mở đầu chậm")]


def _say(sid: str, words: int) -> dict:
    return {"id": sid, "kind": "narration", "visual": "kinetic", "text": " ".join(["word"] * words)}


def test_checkup_flags_a_long_talk_before_the_first_full_clip(board):
    slow = _opening(board, [_say("n1", 28), {"id": "k1", "kind": "chapter", "number": 1, "title": "One"}, _say("n2", 28)])
    assert len(slow) == 1
    assert slow[0]["level"] == "loi" and slow[0]["seg"] == "n1" and slow[0]["tab"] == "edit" and slow[0]["at"] == 1.0
    assert "0:01" in slow[0]["text"]


def test_checkup_accepts_one_short_line_before_the_first_full_clip(board):
    assert _opening(board, [_say("n1", 14)]) == []
