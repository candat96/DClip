"""Tìm clip (YouTube qua yt-dlp, TikTok do AI tìm rồi kiểm oEmbed) và tải về đúng thư mục clip."""

from __future__ import annotations

import shutil
import threading
import time
from datetime import date
from pathlib import Path

import httpx
import pytest
import respx

from dclip import fetch
from dclip.channels import create_channel
from dclip.clips import read_index, scan_clips
from dclip.videos import create_video


class FakeYDL:
    """Đứng thay yt_dlp.YoutubeDL: trả `info` cho sẵn, tải = chép file mẫu vào outtmpl."""

    info: dict = {}
    source: Path | None = None
    calls: list = []

    def __init__(self, opts: dict):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=True):
        FakeYDL.calls.append((url, download, self.opts))
        info = dict(FakeYDL.info)
        if download and FakeYDL.source:
            for hook in self.opts.get("progress_hooks", []):
                hook({"status": "downloading", "downloaded_bytes": 30, "total_bytes": 100})
                hook({"status": "downloading", "downloaded_bytes": 31, "total_bytes": 100})
                hook({"status": "downloading", "downloaded_bytes": 80, "total_bytes_estimate": 100})
                hook({"status": "finished"})
            out = Path(self.opts["outtmpl"].replace("%(id)s", info["id"]).replace("%(ext)s", "mp4"))
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(FakeYDL.source, out)
        return info


@pytest.fixture
def ydl():
    FakeYDL.info, FakeYDL.source, FakeYDL.calls = {}, None, []
    return FakeYDL


@pytest.fixture
def video(cfg):
    ch = create_channel(cfg, "Kênh thử")
    return create_video(ch, "Topic", [], "", today=date(2026, 12, 20))


@pytest.mark.parametrize("url, kind, vid", [
    ("https://www.tiktok.com/@maria.k/video/7412345678901234567?lang=en", "tiktok", "7412345678901234567"),
    ("https://youtube.com/shorts/abcdefghijk", "youtube", "abcdefghijk"),
    ("https://www.youtube.com/watch?v=q6B2ngysQTU&t=3", "youtube", "q6B2ngysQTU"),
    ("https://youtu.be/q6B2ngysQTU", "youtube", "q6B2ngysQTU"),
    ("https://example.com/x.mp4", "", ""),
])
def test_kind_and_id(url, kind, vid):
    assert fetch.kind_of(url) == (kind, vid)


def test_embed_urls():
    assert fetch.embed_url("https://www.tiktok.com/@a/video/123456789") == "https://www.tiktok.com/embed/v2/123456789"
    assert fetch.embed_url("https://youtu.be/q6B2ngysQTU") == "https://www.youtube-nocookie.com/embed/q6B2ngysQTU"
    assert fetch.embed_url("https://example.com") == ""


@pytest.mark.parametrize("info, url, handle", [
    ({"extractor_key": "TikTok", "uploader": "maria.k", "uploader_id": "6801"}, "https://www.tiktok.com/@maria.k/video/1", "@maria.k"),
    ({"extractor_key": "TikTok", "uploader": "maria.k", "uploader_id": "6801"}, "https://vm.tiktok.com/ZMabc/", "@maria.k"),
    ({"extractor_key": "Youtube", "uploader_id": "@RiskAndReward", "uploader": "Risk & Reward"}, "https://youtu.be/x", "@RiskAndReward"),
    ({"extractor_key": "Youtube", "uploader_id": "UCabc", "uploader": "Risk & Reward"}, "https://youtu.be/x", ""),
])
def test_handle_of(info, url, handle):
    assert fetch.handle_of(info, url) == handle


def test_file_name_is_safe_and_carries_handle_and_slot():
    assert fetch.file_name("@maria.k", "s2", "7412") == "@maria.k s2 7412.mp4"
    assert fetch.file_name("", "", 'a/b:c*?"<>|') == "abc.mp4"


GOOD = "https://www.tiktok.com/@maria.k/video/7412345678901234567"
GONE = "https://www.tiktok.com/@ghost/video/7000000000000000000"
CANDIDATES = [
    {"url": "https://www.tiktok.com/@teach.mo/video/7111111111111111111", "text": "@teach.mo my contract got non-renewed #teacher", "thumb": "t1"},
    {"url": GOOD + "?is_from_webapp=1", "text": "@maria.k State Farm sent me THIS letter. never filed a claim #california", "thumb": "t2"},
    {"url": GONE, "text": "@ghost insurance dropped me", "thumb": "t3"},
    {"url": GOOD, "text": "duplicate of maria", "thumb": "t2"},
]


@respx.mock
def test_find_tiktok_lets_ai_pick_matching_videos_from_real_tiktok_results(cfg):
    respx.get("https://www.tiktok.com/oembed", params={"url": GOOD}).mock(return_value=httpx.Response(200, json={
        "title": "State Farm sent me THIS letter", "author_unique_id": "maria.k", "author_name": "Maria",
        "thumbnail_url": "https://p.tiktokcdn.com/t.jpg"}))
    respx.get("https://www.tiktok.com/oembed", params={"url": GONE}).mock(return_value=httpx.Response(404))
    seen, asked = {}, []

    def ask(prompt, **kw):
        seen.update(kw, prompt=prompt)
        return {"picks": [{"n": 2, "why": "she reads the letter"}, {"n": 3, "why": "x"}, {"n": 99, "why": "bad"}]}

    with httpx.Client() as http:
        out = fetch.find_tiktok("non renewal letter", cfg, describe="A homeowner reads the letter",
                                topic="Home insurance non-renewals", log=lambda m: None, ask=ask, http=http,
                                collect=lambda q: asked.append(q) or CANDIDATES)
    assert asked == ["non renewal letter"]
    assert not seen.get("tools")  # AI chỉ đọc chú thích, không lên web
    p = seen["prompt"]
    assert "Home insurance non-renewals" in p and "A homeowner reads the letter" in p
    assert "1. @teach.mo my contract" in p and "2. @maria.k State Farm" in p and "duplicate of maria" not in p
    assert out == [{"platform": "TikTok", "url": GOOD, "id": "7412345678901234567", "title": "State Farm sent me THIS letter",
                    "author": "Maria", "handle": "@maria.k", "duration": None, "thumb": "https://p.tiktokcdn.com/t.jpg",
                    "embed": "https://www.tiktok.com/embed/v2/7412345678901234567", "why": "she reads the letter",
                    "posted": time.strftime("%Y-%m-%d", time.localtime(7412345678901234567 >> 32))}]


def test_download_puts_clip_in_folder_with_handle_and_source(video, cfg, sample_clips, ydl):
    url = "https://www.tiktok.com/@maria.k/video/7412345678901234567"
    ydl.info = {"id": "7412345678901234567", "extractor_key": "TikTok", "uploader": "maria.k", "title": "letter",
                "webpage_url": url}
    ydl.source = sample_clips["doc"]
    out = fetch.download(url + "?is_from_webapp=1", video, slot="s2", ydl_cls=ydl, log=lambda m: None)
    assert out["file"] == "clips/@maria.k s2 7412345678901234567.mp4"
    assert (video.folder / out["file"]).is_file()
    assert not (video.folder / fetch.TEMP).exists() or not any((video.folder / fetch.TEMP).iterdir())
    opts = ydl.calls[0][2]
    assert opts["noplaylist"] is True and opts["merge_output_format"] == "mp4"

    again = fetch.download(url, video, slot="s2", ydl_cls=ydl, log=lambda m: None)
    assert again["file"] == out["file"] and again["already"] is True and len(ydl.calls) == 1

    scan_clips(video, cfg, log=lambda _: None, transcribe=lambda p, c: [], sheet=lambda *a, **k: None)
    c = read_index(video)["clips"][0]
    assert (c["handle"], c["handle_from"], c["source_url"]) == ("@maria.k", "link", url)


@pytest.mark.parametrize(("track", "artist", "kept"), [
    ("Goodies (Instrumental)", "Ciara", "Goodies (Instrumental) của Ciara"),
    ("Morning cafe jazz", None, "Morning cafe jazz"),
    ("original sound - maria.k", "maria.k", ""),
    ("sonido original", "Estefany", ""),
    ("เสียงต้นฉบับ - kittikmr", "veesun95", ""),
    ("原聲 - mei", "mei", ""),
    (None, None, ""),
])
def test_download_remembers_the_song_but_not_the_own_voice(video, sample_clips, ydl, track, artist, kept):
    """TikTok ghi bài hát gắn kèm: phải nhớ để báo bản quyền; tiếng gốc của người quay thì không phải bài hát."""
    url = "https://www.tiktok.com/@maria.k/video/7412345678901234567"
    ydl.info = {"id": "7412345678901234567", "extractor_key": "TikTok", "uploader": "maria.k", "webpage_url": url,
                "track": track, "artist": artist}
    ydl.source = sample_clips["doc"]
    out = fetch.download(url, video, slot="s2", ydl_cls=ydl, log=lambda m: None)
    assert fetch.source_for(video, out["file"])["music"] == kept


def test_download_refuses_non_web_links(video, ydl):
    with pytest.raises(fetch.UserError):
        fetch.download("file:///C:/Windows/win.ini", video, slot="", ydl_cls=ydl, log=lambda m: None)
    assert ydl.calls == []


def test_queue_runs_downloads_and_reports_state(video, sample_clips, ydl):
    url = "https://youtu.be/q6B2ngysQTU"
    ydl.info = {"id": "q6B2ngysQTU", "extractor_key": "Youtube", "uploader_id": "@RiskAndReward", "webpage_url": url}
    ydl.source = sample_clips["doc"]
    q = fetch.Fetcher(inline=True)
    item = q.download(video, url, slot="s1", ydl_cls=ydl)
    assert item["status"] == "xong" and item["file"] == "clips/@RiskAndReward s1 q6B2ngysQTU.mp4"
    assert q.state(video)["downloads"][0]["status"] == "xong"

    ydl.source = None
    ydl.info = {"id": "zzz", "extractor_key": "Youtube", "webpage_url": "https://youtu.be/zzzzzzzzzzz"}
    bad = q.download(video, "https://youtu.be/zzzzzzzzzzz", slot="", ydl_cls=ydl)
    assert bad["status"] == "loi" and bad["error"]


def _tiktok_http():
    def reply(request):
        return httpx.Response(200, json={"title": "cap", "author_unique_id": "maria.k", "author_name": "Maria"})
    return httpx.Client(transport=httpx.MockTransport(reply))


def _ask_one(prompt, **kw):
    return {"picks": [{"n": 1, "why": "reads it"}]}


def _collect_one(query):
    return [{"url": GOOD, "text": "@maria.k letter", "thumb": ""}]


def test_queue_saves_search_results_per_slot(video, cfg):
    q = fetch.Fetcher(inline=True)
    with _tiktok_http() as http:
        q.search(video, cfg=cfg, slot="s1", query="letter", ask=_ask_one, http=http, collect=_collect_one)
    again = fetch.Fetcher(inline=True).state(video)  # đọc lại từ đĩa sau khi mở lại app
    assert again["searches"]["s1"]["status"] == "xong"
    assert again["searches"]["s1"]["results"][0]["id"] == "7412345678901234567"
    assert "TikTok trả 1 video, AI chọn 1" in again["searches"]["s1"]["note"]


def test_search_explains_why_nothing_was_kept(video, cfg):
    q = fetch.Fetcher(inline=True)
    with _tiktok_http() as http:
        out = q.search(video, cfg=cfg, slot="s1", query="letter", ask=_ask_one, http=http, collect=lambda q: [])
        assert out["results"] == [] and "đăng nhập" in out["note"]
        out = q.search(video, cfg=cfg, slot="s2", query="letter", ask=lambda p, **k: {"picks": []}, http=http,
                       collect=_collect_one)
        assert "AI thấy không video nào dùng được cho ô này" in out["note"]


def test_peek_fetches_a_light_copy_once_and_keeps_it_out_of_clips(video, sample_clips, ydl):
    url = "https://www.tiktok.com/@maria.k/video/7412345678901234567"
    ydl.info = {"id": "7412345678901234567", "extractor_key": "TikTok", "uploader": "maria.k", "webpage_url": url}
    ydl.source = sample_clips["doc"]
    p = fetch.peek(url + "?lang=en", video, ydl_cls=ydl)
    assert p == video.folder / fetch.PEEK / "7412345678901234567.mp4" and p.is_file()
    assert not any(video.clips_dir.iterdir())
    opts = ydl.calls[0][2]
    assert opts["format_sort"][0] == "vcodec:h264" and opts["noplaylist"] is True  # trình duyệt nào cũng phát được
    assert fetch.peek(url, video, ydl_cls=ydl) == p and len(ydl.calls) == 1


def test_peek_only_takes_tiktok_video_links(video, ydl):
    with pytest.raises(fetch.UserError):
        fetch.peek("https://example.com/a.mp4", video, ydl_cls=ydl)
    assert ydl.calls == []


def test_find_tiktok_searches_every_keyword_of_the_slot_and_merges(cfg):
    asked, seen = [], {}
    pages = {
        "letter": [{"url": GOOD, "text": "@maria.k letter", "thumb": ""}],
        "dropped": [{"url": GOOD, "text": "@maria.k again", "thumb": ""},
                    {"url": "https://www.tiktok.com/@joe/video/7222222222222222222", "text": "@joe dropped", "thumb": ""}],
        "fair plan": [],
    }

    def ask(prompt, **kw):
        seen["prompt"] = prompt
        return {"picks": []}

    with _tiktok_http() as http:
        fetch.find_tiktok(["letter", "dropped", "letter", " ", "fair plan"], cfg, log=lambda m: None, ask=ask, http=http,
                          collect=lambda q: asked.append(q) or pages[q])
    assert asked == ["letter", "dropped", "fair plan"]
    assert "1. @maria.k letter" in seen["prompt"] and "2. @joe dropped" in seen["prompt"] and "again" not in seen["prompt"]
    assert "letter · dropped · fair plan" in seen["prompt"]


def test_queue_reports_progress_then_done(video, sample_clips, ydl):
    url = "https://www.tiktok.com/@maria.k/video/7412345678901234567"
    ydl.info = {"id": "7412345678901234567", "extractor_key": "TikTok", "uploader": "maria.k", "webpage_url": url}
    ydl.source = sample_clips["doc"]
    seen = []
    item = fetch.Fetcher(inline=True).download(video, url, slot="s1", ydl_cls=ydl,
                                               on_change=lambda it: seen.append((it["status"], it["percent"])))
    assert item["status"] == "xong" and item["percent"] == 100
    assert seen == [("dang-tai", 30), ("dang-tai", 80), ("xong", 100)]  # 31% gần 30% nên không báo lại


def test_queue_reports_failure_to_listener(video, ydl):
    ydl.info = {"id": "zzz", "extractor_key": "TikTok"}
    seen = []
    item = fetch.Fetcher(inline=True).download(video, "https://www.tiktok.com/@a/video/123456789", ydl_cls=ydl,
                                               on_change=lambda it: seen.append(it["status"]))
    assert item["status"] == "loi" and seen == ["loi"]


def test_pick_falls_back_to_link_and_caption_when_oembed_is_empty(cfg):
    lazy = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP"
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    out = fetch.find_tiktok("letter", cfg, log=lambda m: None, ask=_ask_one, http=http,
                            collect=lambda q: [{"url": GOOD, "text": "  @maria.k  my insurer dropped me  ", "thumb": lazy}])
    assert out[0]["handle"] == "@maria.k"
    assert out[0]["title"] == "@maria.k my insurer dropped me"
    assert out[0]["thumb"] == ""


def _many(prefix, n):
    return [{"url": f"https://www.tiktok.com/@{prefix}{i}/video/7{prefix_num(prefix)}{i:017d}", "text": f"@{prefix}{i} clip", "thumb": ""}
            for i in range(n)]


def prefix_num(prefix):
    return {"a": 1, "b": 2, "c": 3, "d": 4}[prefix]


def test_find_tiktok_keeps_at_most_three_and_sends_ai_a_short_list(cfg):
    seen, steps = {}, []
    pages = {"q1": _many("a", 20), "q2": _many("b", 20), "q3": _many("c", 20), "q4": _many("d", 20)}

    def ask(prompt, **kw):
        seen["prompt"] = prompt
        return {"picks": [{"n": n, "why": "ok"} for n in (1, 11, 21, 2, 3)]}

    with _tiktok_http() as http:
        out = fetch.find_tiktok(["q1", "q2", "q3", "q4"], cfg, log=lambda m: None, ask=ask, http=http,
                                collect=lambda q: pages[q], step=steps.append)
    assert len(out) == 3                                     # tối đa 3 ứng viên
    listed = [l for l in seen["prompt"].splitlines() if l[:1].isdigit() and ". @" in l]
    assert len(listed) == 30                                 # 3 từ khoá × 10 video, từ khoá thứ 4 không tìm
    assert "@a0" in seen["prompt"] and "@b0" in seen["prompt"] and "@c0" in seen["prompt"] and "@d0" not in seen["prompt"]
    assert "up to 6" in seen["prompt"]                      # xin dư để bù video chỉ có nhạc
    assert steps[0].startswith("Đang tìm “q1” trên TikTok (1/3)") and any(s.startswith("AI đang chọn") for s in steps)


def test_search_state_shows_the_current_step(video, cfg):
    f = fetch.Fetcher(inline=False)
    gate = threading.Event()
    f._run = lambda work: threading.Thread(target=work, daemon=True).start()

    def collect(q):
        gate.wait(5)
        return []
    with _tiktok_http() as http:
        f.search(video, cfg=cfg, slot="s1", query="letter", collect=collect, ask=_ask_one, http=http)
        for _ in range(100):
            st = f.state(video)["searches"]["s1"]
            if st.get("step", "").startswith("Đang tìm"):
                break
            time.sleep(0.02)
        assert st["status"] == "dang-tim" and st["step"].startswith("Đang tìm “letter”")
        gate.set()


def test_stop_cancels_queued_searches_and_the_running_one_before_ai(video, cfg):
    f = fetch.Fetcher()
    started, gate, asked = threading.Event(), threading.Event(), []

    def collect(q):
        started.set()
        gate.wait(5)
        return [{"url": GOOD, "text": "@maria.k letter", "thumb": ""}]

    def ask(prompt, **kw):
        asked.append(prompt)
        return {"picks": []}

    with _tiktok_http() as http:
        f.search(video, cfg=cfg, slot="s1", query="q1", more=["q1b"], collect=collect, ask=ask, http=http)
        f.search(video, cfg=cfg, slot="s2", query="q2", collect=collect, ask=ask, http=http)
        assert started.wait(5)
        assert f.stop(video) == 2
        gate.set()
        f.search_pool.shutdown(wait=True)
    assert asked == []                                   # không gọi AI sau khi bấm dừng
    assert all(s.get("status") != "dang-tim" for s in f.state(video)["searches"].values())


# ---------- TikTok để riêng bài hát gắn kèm: phải lấy tiếng thật của video ----------

def _music_ydl(ydl, wrong, real):
    """yt-dlp ghép hình với file tiếng riêng của TikTok (chỉ có bài hát); bản gộp mới có tiếng người nói."""
    class MusicYDL(ydl):
        def extract_info(self, url, download=True):
            combined = self.opts["format"].startswith("b[")
            if combined and real is None:
                raise RuntimeError("HTTP Error 403")
            ydl.source = real if combined else wrong
            return super().extract_info(url, download)
    url = "https://www.tiktok.com/@chef/video/7549364159834606903"
    ydl.info = {"id": "7549364159834606903", "extractor_key": "TikTok", "uploader": "chef", "title": "wings",
                "webpage_url": url, "requested_formats": [{"vcodec": "h265", "acodec": "none"},
                                                          {"vcodec": "none", "acodec": "aac"}]}
    return MusicYDL, url


def _wrong_sound(sample_clips, folder):
    from dclip.media import run_tool

    out = folder / "nham nhac.mp4"
    run_tool(["ffmpeg", "-y", "-i", str(sample_clips["doc"]), "-f", "lavfi", "-i", "sine=frequency=900:duration=8",
              "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", str(out)])
    return out


def _audio_seconds(path):
    from dclip.media import run_tool

    return float(run_tool(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=duration",
                           "-of", "csv=p=0", str(path)]).stdout.strip())


def test_download_takes_the_spoken_sound_not_the_attached_song(video, sample_clips, ydl, tmp_path):
    wrong = _wrong_sound(sample_clips, tmp_path)
    assert _audio_seconds(wrong) > 7
    cls, url = _music_ydl(ydl, wrong, sample_clips["doc"])
    out = fetch.download(url, video, slot="s1", ydl_cls=cls, log=lambda m: None)
    got = video.folder / out["file"]
    assert _audio_seconds(got) < 3.5  # tiếng của bản gộp (3 giây), không phải bài hát 8 giây
    assert [p.name for p in video.clips_dir.iterdir() if p.suffix == ".mp4"] == [got.name]


def test_download_keeps_the_clip_and_says_so_when_the_real_sound_is_unavailable(video, sample_clips, ydl, tmp_path):
    cls, url = _music_ydl(ydl, _wrong_sound(sample_clips, tmp_path), None)
    said = []
    out = fetch.download(url, video, slot="s1", ydl_cls=cls, log=said.append)
    assert (video.folder / out["file"]).is_file()
    assert any("tiếng" in m and "nhạc" in m for m in said)


def test_find_tiktok_marks_near_matches_so_the_owner_watches_them_first(cfg):
    def ask(prompt, **kw):
        assert "fit" in kw["schema"]["properties"]["picks"]["items"]["properties"]
        return {"picks": [{"n": 1, "why": "đọc thư", "fit": "dung"}, {"n": 2, "why": "cùng chủ đề", "fit": "gan"}]}

    logs = []
    with _tiktok_http() as http:
        out = fetch.find_tiktok("letter", cfg, log=logs.append, ask=ask, http=http, collect=lambda q: _many("a", 5))
    assert "AI chọn 2 video, trong đó 1 video chỉ gần đúng ô" in logs[-1]
    assert [r["why"] for r in out] == ["đọc thư", "Gần đúng ô, xem thử trước khi tải: cùng chủ đề"]


# ---------------- clip chỉ có nhạc, không ai nói ----------------

def _capped(ydl, track, subs):
    ydl.info = {"id": "7412345678901234567", "track": track, "artist": "Daddy Yankee" if track else None,
                "duration": 21, "subtitles": subs}


@pytest.mark.parametrize(("track", "subs", "want"), [
    ("Gasolina", {}, {"song": "Gasolina của Daddy Yankee", "speech": False}),
    ("Gasolina", {"eng-US": [{}]}, {"song": "Gasolina của Daddy Yankee", "speech": True}),
    (None, {}, {"song": "", "speech": False}),
])
def test_hear_tells_song_and_speech_without_downloading(ydl, track, subs, want):
    _capped(ydl, track, subs)
    assert fetch.hear(GOOD, ydl_cls=ydl) == want
    _, downloaded, opts = ydl.calls[0]
    assert downloaded is False and opts["writesubtitles"] is True  # yt-dlp chỉ đọc phụ đề TikTok khi bật cờ này


def _find_hearing(cfg, sounds, picks):
    logs, heard = [], []

    def hear(url):
        heard.append(url)
        got = sounds[int(url[-2:])]
        if isinstance(got, Exception):
            raise got
        return got

    with _tiktok_http() as http:
        out = fetch.find_tiktok("letter", cfg, log=logs.append, http=http, collect=lambda q: _many("a", 9), hear=hear,
                                ask=lambda p, **k: {"picks": [{"n": n, "why": "đúng ý"} for n in picks]})
    return out, logs[-1], heard


TALK, DANCE = {"song": "", "speech": True}, {"song": "Gasolina của Daddy Yankee", "speech": False}


def test_find_tiktok_drops_music_only_videos_and_takes_the_next_pick(cfg):
    out, note, heard = _find_hearing(cfg, [DANCE, TALK, DANCE, TALK, TALK, TALK], [1, 2, 3, 4, 5, 6])
    assert [r["id"][-1] for r in out] == ["1", "3", "4"]
    assert "bỏ 2 video chỉ có nhạc, không có lời nói" in note
    assert len(heard) == 5  # đủ 3 thì thôi, không hỏi thêm


def test_find_tiktok_says_when_every_pick_is_music_only(cfg):
    out, note, _ = _find_hearing(cfg, [DANCE], [1])
    assert out == [] and "chỉ có nhạc" in note and "từ khoá khác" in note


def test_find_tiktok_warns_about_background_songs_and_unclear_sound(cfg):
    sounds = [{"song": "Goodies của Ciara", "speech": True}, {"song": "", "speech": False}, RuntimeError("HTTP Error 403")]
    out, _, _ = _find_hearing(cfg, sounds, [1, 2, 3])
    assert "Goodies của Ciara" in out[0]["why"] and "bản quyền" in out[0]["why"]
    assert "chưa chắc có lời nói" in out[2]["why"]  # xếp cuối
    assert out[1]["why"] == "đúng ý"  # không kiểm được thì giữ, không đoán


def test_find_tiktok_asks_ai_for_spares_to_replace_music_only_videos(cfg):
    seen = {}

    def ask(prompt, **kw):
        seen["p"] = prompt
        return {"picks": []}

    with _tiktok_http() as http:
        fetch.find_tiktok("letter", cfg, log=lambda m: None, ask=ask, http=http, collect=lambda q: _many("a", 9))
    assert f"up to {fetch.ASK_PICKS} videos" in seen["p"] and fetch.ASK_PICKS > fetch.MAX_PICKS


def test_find_tiktok_puts_videos_with_speech_before_unclear_ones(cfg):
    unclear = {"song": "", "speech": False}
    out, _, _ = _find_hearing(cfg, [unclear, TALK, TALK, unclear], [1, 2, 3, 4])
    assert [r["id"][-1] for r in out] == ["1", "2", "0"]


# ---------------- video mới, và không lấy hoạt hình ----------------

def _aged(name, days):
    """Video TikTok đăng cách đây `days` ngày: 32 bit đầu của mã video là giờ đăng."""
    vid = (int(time.time() - days * 86400) << 32) + 5
    return {"url": f"https://www.tiktok.com/@{name}/video/{vid}", "text": f"@{name} no buy", "thumb": ""}


def test_posted_at_reads_the_time_inside_a_tiktok_id():
    assert abs(fetch.posted_at(_aged("a", 3)["url"].rsplit("/", 1)[1]) - (time.time() - 3 * 86400)) < 5
    assert fetch.posted_at("123456789") is None and fetch.posted_at("abc") is None


def test_find_tiktok_keeps_only_videos_posted_within_the_days_asked(cfg):
    seen, logs = {}, []

    def ask(prompt, **kw):
        seen["prompt"] = prompt
        return {"picks": [{"n": 1, "why": "ok", "fit": "dung"}]}

    with _tiktok_http() as http:
        out = fetch.find_tiktok("no buy", cfg, log=logs.append, ask=ask, http=http, days=7,
                                collect=lambda q: [_aged("old", 40), _aged("fresh", 2)])
    assert "@fresh" in seen["prompt"] and "@old" not in seen["prompt"] and "posted 2 days ago" in seen["prompt"]
    assert len(out) == 1 and out[0]["posted"] == time.strftime("%Y-%m-%d", time.localtime(time.time() - 2 * 86400))
    assert "bỏ 1 video đăng quá 7 ngày" in logs[-1]


def test_find_tiktok_says_when_no_video_is_new_enough(cfg):
    logs = []

    def ask(prompt, **kw):
        raise AssertionError("không có video thì không hỏi AI")

    with _tiktok_http() as http:
        assert fetch.find_tiktok("no buy", cfg, log=logs.append, ask=ask, http=http, days=7,
                                 collect=lambda q: [_aged("old", 40)]) == []
    assert "7 ngày" in logs[-1] and "nới" in logs[-1].lower()


def test_queue_uses_the_age_limit_saved_with_the_video(video, cfg):
    video.clip_days = 7
    q = fetch.Fetcher(inline=True)
    with _tiktok_http() as http:
        out = q.search(video, cfg=cfg, slot="s1", query="no buy", ask=_ask_one, http=http,
                       collect=lambda q: [_aged("old", 40), _aged("fresh", 2)])
    assert len(out["results"]) == 1 and "/@fresh/" in out["results"][0]["url"]


def test_ai_sees_numbered_covers_so_it_can_leave_out_cartoons(cfg):
    from io import BytesIO

    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (300, 400), (200, 30, 30)).save(buf, "JPEG")
    seen = {}

    def reply(request):
        if "cdn" in request.url.host:
            return httpx.Response(200, content=buf.getvalue())
        return httpx.Response(200, json={"title": "cap", "author_unique_id": "a", "thumbnail_url": "https://cdn.test/o.jpg"})

    def ask(prompt, **kw):
        label, path = kw["images"][0]
        with Image.open(path) as im:
            seen.update(size=im.size, label=label)
        seen["system"] = kw["system"]
        return {"picks": []}

    items = [{**_aged("a", 1), "thumb": "https://cdn.test/a.jpg"}, {**_aged("b", 2), "thumb": "data:image/gif;base64,x"}]
    with httpx.Client(transport=httpx.MockTransport(reply)) as http:
        fetch.find_tiktok("no buy", cfg, log=lambda m: None, ask=ask, http=http, collect=lambda q: items)
    assert seen["size"][0] > 300 and "cover" in seen["label"]
    for word in ("cartoon", "infographic", "AI-generated", "text slide"):
        assert word in seen["system"]


def test_find_tiktok_still_works_when_no_cover_can_be_loaded(cfg):
    kws = []
    with _tiktok_http() as http:
        out = fetch.find_tiktok("letter", cfg, log=lambda m: None, http=http, collect=_collect_one,
                                ask=lambda p, **k: kws.append(k) or {"picks": [{"n": 1, "why": "ok"}]})
    assert len(out) == 1 and not kws[0].get("images")


def test_every_prompt_that_picks_clips_refuses_drawn_pictures():
    from dclip import prompts

    for name in ("pick-tiktok", "inspect", "outline", "topic", "rival"):
        text = " ".join(prompts.load(name))
        assert "cartoon" in text and "infographic" in text and "AI-generated" in text, name
