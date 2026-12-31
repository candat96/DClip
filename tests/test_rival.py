"""Tạo chủ đề từ link YouTube của kênh khác: đọc video mẫu, AI phân tích, rồi lập dàn ý riêng."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from dclip import rival
from dclip.channels import create_channel
from dclip.errors import UserError
from dclip.outline import run_outline
from dclip.videos import create_video, load_video, read_state

URL = "https://www.youtube.com/watch?v=_5hvecSWUWQ"
INFO = {"id": "_5hvecSWUWQ", "title": "FLIGHTS CANCELLED!", "channel": "Brandon Explains", "view_count": 64340,
        "upload_date": "20261225", "duration": 1481, "description": "Christmas travel chaos.",
        "automatic_captions": {"vi": [{"ext": "json3", "url": "https://yt.example/vi"}],
                               "en-orig": [{"ext": "vtt", "url": "https://yt.example/vtt"},
                                           {"ext": "json3", "url": "https://yt.example/en"}]}}
JSON3 = {"events": [{"segs": [{"utf8": "We slept"}, {"utf8": " on the floor"}]}, {"aAppend": 1}, {"segs": [{"utf8": "\n"}]},
                    {"segs": [{"utf8": "for two nights"}]}]}
ANSWER = {"topic": "Stranded flyers show what airlines owe after a holiday cancellation", "why_now": "DOT, 2026-12-20.",
          "links": ["https://dot.example/rules", "rác"], "notes": "Question first.",
          "vi": {"title": "Huỷ chuyến!", "about": "Khách kẹt ở sân bay.", "why_hot": "Đúng dịp lễ.",
                 "flow": ["Mở bằng cảnh ngủ sàn", "Quyền của khách"], "strong": ["Người thật"], "weak": ["Trộn clip cũ"],
                 "ours": "Hỏi hãng bay phải trả gì."}}


class Ydl:
    info: dict = INFO
    error: Exception | None = None

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=True):
        assert download is False
        if Ydl.error:
            raise Ydl.error
        return dict(Ydl.info)


@pytest.fixture(autouse=True)
def _reset():
    Ydl.info, Ydl.error = INFO, None


@pytest.fixture
def channel(cfg):
    return create_channel(cfg, "Kênh thử")


def _http(status=200, seen=None):
    def reply(req):
        if seen is not None:
            seen.append(str(req.url))
        return httpx.Response(status, json=JSON3)
    return httpx.Client(transport=httpx.MockTransport(reply))


def _watch(url):
    return rival.watch(url, ydl_cls=Ydl, http=_http(), pause=0)


# ---------- đọc video mẫu ----------


def test_watch_reads_numbers_and_original_captions():
    seen: list = []
    got = rival.watch(URL + "&t=30s", ydl_cls=Ydl, http=_http(seen=seen), pause=0)
    assert seen == ["https://yt.example/en"]  # phụ đề gốc, không phải bản dịch máy
    assert got["transcript"] == "We slept on the floor for two nights"
    assert (got["url"], got["title"], got["channel"], got["views"], got["date"], got["minutes"]) == (
        URL, "FLIGHTS CANCELLED!", "Brandon Explains", 64340, "2026-12-25", 25)


def test_watch_without_captions_still_works():
    seen: list = []
    got = rival.watch(URL, ydl_cls=Ydl, http=_http(status=429, seen=seen), pause=0)
    assert got["transcript"] == "" and got["description"] == "Christmas travel chaos." and len(seen) > 1  # có thử lại
    Ydl.info = {**INFO, "automatic_captions": {}}
    assert rival.watch(URL, ydl_cls=Ydl, http=_http(), pause=0)["transcript"] == ""


def test_long_transcript_keeps_start_and_end(monkeypatch):
    monkeypatch.setattr(rival, "MOST", 20)
    cut = rival.shorten("a" * 50 + "z" * 50)
    assert cut.startswith("aaaa") and cut.endswith("zzzz") and len(cut) < 40


def test_unreadable_video_says_so_in_vietnamese():
    Ydl.error = RuntimeError("Private video. Sign in")
    with pytest.raises(UserError, match="riêng tư"):
        rival.watch(URL, ydl_cls=Ydl, http=_http(), pause=0)


# ---------- tạo video từ link ----------


def test_create_from_link(channel):
    v = create_video(channel, "", [], "", today=date(2026, 12, 26), rival="https://youtu.be/_5hvecSWUWQ?si=x")
    assert v.rival == URL and v.topic == "" and not v.auto
    assert load_video(channel, v.id).rival == URL
    with pytest.raises(UserError, match="YouTube"):
        create_video(channel, "", [], "", today=date(2026, 12, 26), rival="https://example.com/a")


def test_link_pasted_as_topic_or_hint_counts_too(channel):
    v = create_video(channel, URL, [], "", today=date(2026, 12, 26))
    assert (v.rival, v.topic) == (URL, "")
    a = create_video(channel, "", [], "", today=date(2026, 12, 26), auto=True, hint=f"{URL} nói về hoàn tiền")
    assert (a.rival, a.hint, a.auto) == (URL, "nói về hoàn tiền", True)


# ---------- phân tích rồi lập dàn ý ----------


def test_outline_studies_the_video_first(cfg, channel):
    from dclip.fake import _outline, _vi
    from dclip.outline import OUTLINE_SCHEMA
    from dclip.vi import SCHEMA as VI

    create_video(channel, "Old topic about tips", [], "", today=date(2026, 12, 1))
    v = create_video(channel, "", [], "", today=date(2026, 12, 26), rival=URL, hint="nói về hoàn tiền")
    prompts = []

    def ask(prompt, *, schema=None, **kw):
        prompts.append(prompt)
        if schema is rival.SCHEMA:
            assert "WebSearch" in kw["tools"]
            return ANSWER
        return _outline(prompt) if schema is OUTLINE_SCHEMA else _vi(prompt)

    logs = []
    run_outline(v, cfg, log=logs.append, ask=ask, http=_http(status=404), watch=_watch)
    first = prompts[0]
    assert "We slept on the floor" in first and "Old topic about tips" in first and "nói về hoàn tiền" in first
    saved = load_video(channel, v.id)
    assert saved.topic == ANSWER["topic"] and saved.links == ["https://dot.example/rules"]
    assert "Question first." in saved.notes and "do not copy" in saved.notes.lower()
    assert URL not in saved.links  # video đối thủ không phải nguồn tin
    assert ANSWER["topic"] in prompts[1] and read_state(v)["steps"]["outline"]["status"] == "xong"
    seen = rival.read(v)
    assert seen["vi"]["ours"] == "Hỏi hãng bay phải trả gì." and seen["views"] == 64340 and "transcript" not in seen

    prompts.clear()
    run_outline(saved, cfg, log=logs.append, ask=ask, http=_http(status=404), watch=_watch)
    assert "We slept" not in prompts[0]  # đã có chủ đề thì không phân tích lại


def test_study_keeps_what_the_owner_already_gave(cfg, channel):
    v = create_video(channel, URL, ["https://mine.example/a"], "Nhấn mạnh tiền khách sạn", today=date(2026, 12, 26))
    prompts = []

    def ask(prompt, **kw):
        prompts.append(prompt)
        return ANSWER

    rival.study(v, cfg, log=lambda m: None, ask=ask, watch=_watch)
    assert "Nhấn mạnh tiền khách sạn" in prompts[0]
    assert v.links == ["https://mine.example/a", "https://dot.example/rules"]
    assert v.notes.startswith("DOT, 2026-12-20.") and "Nhấn mạnh tiền khách sạn" in v.notes


def test_own_title_is_not_mistaken_for_a_link(channel):
    v = create_video(channel, "My title", [], "", today=date(2026, 12, 26), title="My title")
    assert v.rival == "" and v.topic == "My title"


def test_failed_study_marks_the_step(cfg, channel):
    v = create_video(channel, "", [], "", today=date(2026, 12, 26), rival=URL)

    def broken(url):
        raise UserError("Video này riêng tư.")

    with pytest.raises(UserError):
        run_outline(v, cfg, log=lambda m: None, ask=lambda *a, **k: ANSWER, watch=broken)
    step = read_state(v)["steps"]["outline"]
    assert step["status"] == "loi" and "riêng tư" in step["error"]


# ---------- làm đúng chủ đề ----------


def test_same_subject_keeps_topic_and_story_order(cfg, channel):
    from dclip.fake import _outline, _vi
    from dclip.outline import OUTLINE_SCHEMA

    create_video(channel, "NeeDoh toys sold out", [], "", today=date(2026, 12, 1))
    v = create_video(channel, "", [], "", today=date(2026, 12, 26), rival=URL, same=True)
    assert load_video(channel, v.id).same
    prompts = []

    def ask(prompt, *, schema=None, **kw):
        prompts.append(prompt)
        return ANSWER if schema is rival.SCHEMA else _outline(prompt) if schema is OUTLINE_SCHEMA else _vi(prompt)

    run_outline(v, cfg, log=lambda m: None, ask=ask, http=_http(status=404), watch=_watch)
    study, plan = prompts[0], prompts[1]
    assert "same story order" in study and "clearly different question" not in study and "its own order" not in study
    assert "{{" not in study and channel.name in study
    assert "<model_video>" in plan and "We slept on the floor" in plan and "SAME subject" in plan


def test_free_topic_still_works_and_forgets_the_model_script(cfg, channel):
    v = create_video(channel, "", [], "", today=date(2026, 12, 26), rival=URL, same=True)
    rival.study(v, cfg, log=lambda m: None, ask=lambda *a, **k: ANSWER, watch=_watch)
    assert "slept" in rival.outline_note(v)
    v.same = False
    prompts = []
    rival.study(v, cfg, log=lambda m: None, ask=lambda p, **k: prompts.append(p) or ANSWER, watch=_watch)
    assert "clearly different question" in prompts[0] and rival.outline_note(v) == "" and not v.path(rival.SCRIPT).exists()


def test_same_needs_a_model_video(channel):
    assert create_video(channel, "Topic", [], "", today=date(2026, 12, 26), same=True).same is False


# ---------- web ----------


def test_web_from_link(cfg):
    from fastapi.testclient import TestClient

    from dclip.fake import fakes
    from dclip.web import create_app
    from tests.test_web import _wait_idle

    with TestClient(create_app(cfg, fakes=fakes(cfg)), base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        base = f"/api/channels/{ch['id']}/videos"
        assert "YouTube" in c.post(f"{base}/from-link", json={"url": "abc"}).json()["error"]
        out = c.post(f"{base}/from-link", json={"url": URL, "hint": ""}).json()
        one = f"{base}/{out['video']['id']}"
        data = _wait_idle(c, one)
        assert data["video"]["topic"] and data["state"]["steps"]["outline"]["status"] == "xong"
        assert data["rival"]["vi"]["about"] and data["rival"]["title"]
        assert c.post(f"{one}/new-topic", json={"hint": "góc khác", "same": True}).status_code == 200
        again = _wait_idle(c, one)
        assert again["video"]["same"] is True
        assert again["video"]["hint"] == "góc khác" and again["video"]["rival"] == URL and again["video"]["topic"]


@pytest.mark.parametrize("text", ["youtube.com/watch?v=_5hvecSWUWQ", "www.youtube.com/live/_5hvecSWUWQ?si=a",
                                  "https://m.youtube.com/watch?app=desktop&v=_5hvecSWUWQ", "https://youtu.be/_5hvecSWUWQ"])
def test_every_way_people_paste_a_link(text):
    from dclip.videos import youtube_link

    assert youtube_link(text) == (URL, "")
