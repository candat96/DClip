from __future__ import annotations

import copy
import shutil
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dclip.web import create_app
from dclip.whisper import Word


def fake_transcribe(path, cfg):
    return [Word("hello", 0.1, 0.5)]


def fake_ask(prompt, **kw):
    return {"clips": []}


@pytest.fixture
def client(cfg):
    app = create_app(cfg, fakes={"transcribe": fake_transcribe, "ask": fake_ask})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        yield c


def _wait_idle(client, base):
    for _ in range(200):
        data = client.get(base).json()
        if not data["job"] or data["job"]["status"] not in ("cho", "chay"):
            return data
        time.sleep(0.05)
    raise AssertionError("việc chưa xong")


@pytest.fixture
def video_url(client):
    ch = client.post("/api/channels", json={"name": "Kênh thử"}).json()
    v = client.post(f"/api/channels/{ch['id']}/videos", json={"topic": "Walmart tags", "links": "https://a.example\n",
                                                             "notes": ""}).json()
    return f"/api/channels/{ch['id']}/videos/{v['id']}"


def test_settings_key_never_returned(client):
    r = client.post("/api/settings/key", json={"name": "AI33_API_KEY", "value": "sieu-bi-mat-123"})
    assert r.status_code == 200 and r.json() == {"name": "AI33_API_KEY", "has": True}
    body = client.get("/api/settings").text
    assert "sieu-bi-mat-123" not in body
    assert client.get("/api/settings").json()["keys"]["AI33_API_KEY"] is True


def test_settings_patch(client):
    out = client.post("/api/settings", json={"ai": {"inspect_batch": 3}}).json()
    assert out["config"]["ai"]["inspect_batch"] == 3


def test_create_channel_and_video_flow(client, video_url):
    data = client.get(video_url).json()
    assert data["video"]["topic"] == "Walmart tags"
    assert data["video"]["links"] == ["https://a.example"]
    assert list(data["state"]["steps"]) == ["outline", "clips", "edit", "voice", "capcut"]
    cid = video_url.split("/")[3]
    listed = client.get(f"/api/channels/{cid}/videos").json()
    assert listed[0]["id"] == data["video"]["id"] and listed[0]["step"] == "outline"
    assert client.get("/api/channels").json()[0]["name"] == "Kênh thử"


def test_user_error_is_400_vietnamese(client):
    r = client.post("/api/channels", json={"name": "  "})
    assert r.status_code == 400 and r.json()["error"] == "Nhập tên kênh."
    r = client.get("/api/channels/khongco")
    assert r.status_code == 400 and "Không tìm thấy kênh" in r.json()["error"]


def test_channel_update_and_style(client):
    ch = client.post("/api/channels", json={"name": "K"}).json()
    out = client.put(f"/api/channels/{ch['id']}", json={"voice": {"voice_id": "minimax_x", "speed": 1.2},
                                                       "target_minutes": [15, 20], "stop_after": ["edit"]}).json()
    assert out["voice"]["voice_id"] == "minimax_x" and out["voice"]["provider"] == "ai33"
    assert out["target_minutes"] == [15, 20] and out["stop_after"] == ["edit"]
    r = client.put(f"/api/channels/{ch['id']}", json={"stop_after": ["render"]})
    assert r.status_code == 400
    client.put(f"/api/channels/{ch['id']}/style", json={"text": "# Sổ mới"})
    assert client.get(f"/api/channels/{ch['id']}/style").json()["text"] == "# Sổ mới"


def test_upload_clip_unicode_name(client, video_url, sample_clips):
    data = sample_clips["doc"].read_bytes()
    r = client.post(f"{video_url}/clips/upload", files=[("files", ("clip của tôi.mp4", data, "video/mp4"))])
    assert r.status_code == 200 and r.json()["saved"] == ["clip của tôi.mp4"]
    r = client.post(f"{video_url}/clips/upload", files=[("files", ("clip của tôi.mp4", data, "video/mp4"))])
    assert r.json()["saved"] == ["clip của tôi (2).mp4"]
    r = client.post(f"{video_url}/clips/upload", files=[("files", ("..\\..\\x.exe", b"x", "application/octet-stream"))])
    assert r.status_code == 400
    client.post(f"{video_url}/run/clips")
    _wait_idle(client, video_url)
    got = client.get(f"{video_url}/clips").json()
    assert [c["file"] for c in got["clips"]] == ["clips/clip của tôi (2).mp4"]  # hai file trùng nội dung: giữ một
    assert got["new_files"] == []  # file trùng đã nhận (bỏ qua), không còn là "clip mới chờ nhận"


def test_media_range_request(client, video_url, sample_clips):
    client.post(f"{video_url}/clips/upload", files=[("files", ("a.mp4", sample_clips["doc"].read_bytes(), "video/mp4"))])
    client.post(f"{video_url}/run/clips")
    _wait_idle(client, video_url)
    kid = client.get(f"{video_url}/clips").json()["clips"][0]["id"]
    r = client.get(f"{video_url}/media/{kid}", headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.content) == 100
    assert client.get(f"{video_url}/sheet/{kid}").status_code == 200
    assert client.get(f"{video_url}/media/k99").status_code == 400


def test_put_clip_manual_handle(client, video_url, sample_clips):
    client.post(f"{video_url}/clips/upload", files=[("files", ("a.mp4", sample_clips["doc"].read_bytes(), "video/mp4"))])
    client.post(f"{video_url}/run/clips")
    _wait_idle(client, video_url)
    out = client.put(f"{video_url}/clips/k01", json={"handle": "thatguy", "skip": True}).json()
    assert out["handle"] == "@thatguy" and out["handle_from"] == "tay" and out["skip"] is True


OUTLINE = {"topic": "T", "angle": "a", "thesis": [], "hook_slots": [
    {"id": "s1", "describe": "d", "want_seconds": [10, 20], "queries": ["walmart price"], "stance": "complain"}],
    "chapters": [{"id": "c1", "title": "One", "point": "p", "slots": [], "facts": [
        {"id": "f1", "claim": "c", "source_name": "S", "url": "https://real.example", "date": "", "quote": "q",
         "check": "chua-khop", "keep": None}]}]}


def _put_outline(client, video_url):
    from dclip.store import write_json_atomic
    from pathlib import Path

    folder = Path(client.get(video_url).json()["folder"])
    write_json_atomic(folder / "outline.json", OUTLINE)
    return folder


def test_get_outline_adds_links(client, video_url):
    _put_outline(client, video_url)
    out = client.get(f"{video_url}/outline").json()
    links = out["hook_slots"][0]["search"][0]
    assert links["query"] == "walmart price" and links["links"][0]["platform"] == "TikTok"


def test_put_outline_only_keep_and_slot_text(client, video_url):
    folder = _put_outline(client, video_url)
    changed = copy.deepcopy(OUTLINE)
    changed["chapters"][0]["facts"][0].update(keep=True, url="https://evil.example", quote="khác")
    changed["hook_slots"][0].update(describe="mô tả mới", queries=["new query"])
    out = client.put(f"{video_url}/outline", json=changed).json()
    fact = out["chapters"][0]["facts"][0]
    assert fact["keep"] is True and fact["url"] == "https://real.example" and fact["quote"] == "q"
    assert out["hook_slots"][0]["describe"] == "mô tả mới" and out["hook_slots"][0]["queries"] == ["new query"]
    from dclip.store import read_json
    assert read_json(folder / "outline.json")["chapters"][0]["facts"][0]["keep"] is True


def test_put_edit_validates(client, video_url, sample_clips):
    from dclip.store import read_json, write_json_atomic

    client.post(f"{video_url}/clips/upload", files=[("files", ("a.mp4", sample_clips["doc"].read_bytes(), "video/mp4"))])
    client.post(f"{video_url}/run/clips")
    _wait_idle(client, video_url)
    folder = _put_outline(client, video_url)
    index = read_json(folder / "clips" / "index.json")
    index["clips"][0]["status"] = "da-xem"
    write_json_atomic(folder / "clips" / "index.json", index)
    edit = {"segments": [{"id": "g01", "kind": "clip", "clip": "k01", "in": 0, "out": 99},
                         {"id": "g02", "kind": "chapter", "number": 1, "title": "One"}]}
    out = client.put(f"{video_url}/edit", json=edit).json()
    assert out["segments"][0]["out"] == 3.0 or out["segments"][0]["out"] < 3.2
    assert out["warnings"]
    assert read_json(folder / "edit.json")["segments"][0]["out"] < 99
    s = client.get(f"{video_url}/edit/stats").json()
    assert s["segments"] == 2
    png = client.get(f"{video_url}/edit/g02/preview.png")
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"


def test_run_unknown_step_400(client, video_url):
    assert client.post(f"{video_url}/run/render").status_code == 400


def test_open_folder(client, video_url, monkeypatch):
    opened = []
    monkeypatch.setattr("dclip.web.open_path", lambda p: opened.append(p))
    assert client.post(f"{video_url}/open-folder/clips").status_code == 200
    assert opened and opened[0].name == "clips"
    assert client.post(f"{video_url}/open-folder/windows").status_code == 400


def test_index_page(client):
    r = client.get("/")
    assert r.status_code == 200 and "DClip" in r.text


def test_continue_from_step(client, video_url):
    r = client.post(f"{video_url}/continue", json={"from": "outline"})
    assert r.status_code == 200 and r.json()["job"]["title"] == "Chạy lại từ Dàn ý"
    _wait_idle(client, video_url)
    assert client.post(f"{video_url}/continue", json={"from": "render"}).status_code == 400


def test_capcut_status_uses_injected_home(cfg, tmp_path):
    from tests.capcut_helpers import fake_capcut

    home = fake_capcut(tmp_path / "cc")
    with TestClient(create_app(cfg, fakes={"home": home}), base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "K"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "T"}).json()
        draft = home.draft_root / f"{v['id']}-dclip"
        draft.mkdir()
        (draft / "dclip.json").write_text(f'{{"channel": "{ch["id"]}", "slug": "{v["id"]}"}}', encoding="utf-8")
        out = c.get(f"/api/channels/{ch['id']}/videos/{v['id']}/capcut").json()
        assert out["has_capcut"] is True
        assert out["draft"] == draft.as_posix()


def test_preview_freeze_shows_clip_frame(client, video_url, sample_clips):
    import io

    from PIL import Image

    from dclip.store import read_json, write_json_atomic

    client.post(f"{video_url}/clips/upload", files=[("files", ("a.mp4", sample_clips["doc"].read_bytes(), "video/mp4"))])
    client.post(f"{video_url}/run/clips")
    _wait_idle(client, video_url)
    folder = _put_outline(client, video_url)
    index = read_json(folder / "clips" / "index.json")
    index["clips"][0]["status"] = "da-xem"
    write_json_atomic(folder / "clips" / "index.json", index)
    edit = {"segments": [{"id": "g01", "kind": "clip", "clip": "k01", "in": 0, "out": 2},
                         {"id": "g02", "kind": "narration", "text": "Frozen.", "visual": "freeze"}]}
    out = client.put(f"{video_url}/edit", json=edit).json()
    assert out["segments"][1]["freeze"] == {"clip": "k01", "at": 1.9}
    png = client.get(f"{video_url}/edit/g02/preview.png")
    assert png.status_code == 200
    assert Image.open(io.BytesIO(png.content)).size == (720, 1280)


def test_web_script_and_own_voice(client, video_url, tmp_path):
    from tests.conftest import _ff

    assert client.get(f"{video_url}/own").json() == {"script": None, "lines": 0, "voice_files": [], "locked": False,
                                                       "review": None, "title": ""}
    out = client.put(f"{video_url}/script", json={"text": "First line. Second line!"}).json()
    assert out["script"] == "First line. Second line!" and out["lines"] == 2
    tone = tmp_path / "t.mp3"
    _ff("-f", "lavfi", "-i", "sine=frequency=300:duration=1", "-c:a", "libmp3lame", str(tone))
    files = [("files", ("phan 2.mp3", tone.read_bytes(), "audio/mpeg")), ("files", ("phan 1.mp3", tone.read_bytes(), "audio/mpeg"))]
    r = client.post(f"{video_url}/own-voice", files=files)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["voice_files"] == ["01.mp3", "02.mp3"] and out["locked"] is True
    bad = client.post(f"{video_url}/own-voice", files=[("files", ("x.txt", b"no", "text/plain"))])
    assert bad.status_code == 400 and "File giọng" in bad.json()["error"]
    out = client.delete(f"{video_url}/own-voice").json()
    assert out["voice_files"] == [] and out["locked"] is False
    assert client.put(f"{video_url}/script", json={"text": ""}).json()["script"] is None


@pytest.fixture
def fake_client(cfg):
    """App ở chế độ giả đầy đủ (AI, lời chép, giọng, trang web đều giả)."""
    from dclip.fake import fakes

    with TestClient(create_app(cfg, fakes=fakes(cfg)), base_url="http://127.0.0.1") as c:
        yield c


def test_web_auto_video_runs_until_clips(fake_client):
    client = fake_client
    ch = client.post("/api/channels", json={"name": "Kênh A-Z"}).json()
    base = f"/api/channels/{ch['id']}/videos"
    r = client.post(f"{base}/auto", json={"voice_mode": "segments", "hint": "renters"})
    assert r.status_code == 200, r.text
    vid = r.json()["video"]["id"]
    data = _wait_idle(client, f"{base}/{vid}")
    assert data["video"]["auto"] is True and data["video"]["voice_mode"] == "segments"
    assert "renters" in data["video"]["topic"]
    steps = data["state"]["steps"]
    assert steps["outline"]["status"] == "xong" and steps["clips"]["status"] == "cho-ban"
    # Chủ đề khác: chạy lại từ dàn ý với chủ đề mới
    client.put(f"{base}/{vid}", json={"topic": "Old topic"})
    r = client.post(f"{base}/{vid}/new-topic", json={"hint": "landlords"})
    assert r.status_code == 200, r.text
    data = _wait_idle(client, f"{base}/{vid}")
    assert "landlords" in data["video"]["topic"] and data["video"]["hint"] == "landlords"


def test_web_video_voice_mode(client):
    ch = client.post("/api/channels", json={"name": "Kênh thử"}).json()
    base = f"/api/channels/{ch['id']}/videos"
    v = client.post(base, json={"topic": "T", "voice_mode": "tts"}).json()
    assert v["voice_mode"] == "tts"
    r = client.put(f"{base}/{v['id']}", json={"voice_mode": "segments"})
    assert r.json()["voice_mode"] == "segments"
    assert client.put(f"{base}/{v['id']}", json={"voice_mode": "x"}).status_code == 400


def test_web_review_publish_redo(cfg, tmp_path):
    from dclip.fake import FakeVoice, fake_ask, fake_transcribe
    from dclip.store import write_json_atomic

    app = create_app(cfg, fakes={"transcribe": fake_transcribe, "ask": fake_ask, "client": FakeVoice()})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        c.put(f"/api/channels/{ch['id']}", json={"voice": {"provider": "ai33", "voice_id": "v1", "speed": 1}})
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "Big topic"}).json()
        url = f"/api/channels/{ch['id']}/videos/{v['id']}"
        folder = Path(c.get(url).json()["folder"])
        write_json_atomic(folder / "outline.json", {"topic": "Big topic", "angle": "", "thesis": [], "hook_slots": [], "chapters": []})
        write_json_atomic(folder / "edit.json", {"version": 1, "warnings": [], "segments": [
            {"id": "g01", "kind": "narration", "text": "One. Two more words.", "visual": "kinetic"}]})
        r = c.post(f"{url}/edit/review")
        assert r.status_code == 200, r.text
        assert r.json()["segments"][0]["text"] == "One." and r.json()["review"][0]["id"] == "g01"
        assert c.get(f"{url}/publish").json() is None
        pub = c.post(f"{url}/publish").json()
        assert "Big topic" in pub["titles"][0] and c.get(f"{url}/publish").json() == pub
        r = c.post(f"{url}/voice/g01/redo", json={"text": "A new line here."})
        assert r.status_code == 200, r.text
        assert r.json()["items"]["g01"]["check"] == ""
        assert c.get(url + "/edit").json()["segments"][0]["text"] == "A new line here."
        # kênh đổi giọng: video đã đọc giữ giọng cũ, chủ kênh bấm mới đổi
        c.put(f"/api/channels/{ch['id']}", json={"voice": {"voice_id": "v2"}})
        assert c.get(f"{url}/voice").json()["voice"]["voice_id"] == "v1"
        later = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "Next topic"}).json()
        assert c.get(f"/api/channels/{ch['id']}/videos/{later['id']}/voice").json()["voice"]["voice_id"] == "v2"
        assert c.post(f"{url}/voice/use-channel").json()["voice"]["voice_id"] == "v2"


def test_typing_a_handle_does_not_rebuild_the_board(cfg, client, video_url, sample_clips):
    from dclip.channels import load_channel
    from dclip.videos import load_video, set_step

    client.post(f"{video_url}/clips/upload", files=[("files", ("a.mp4", sample_clips["doc"].read_bytes(), "video/mp4"))])
    client.post(f"{video_url}/run/clips")
    _wait_idle(client, video_url)
    _, _, _, cid, _, vid = video_url.split("/")
    v = load_video(load_channel(cfg, cid), vid)
    for step in ("edit", "voice", "capcut"):
        set_step(v, step, "xong")
    client.put(f"{video_url}/clips/k01", json={"handle": "thatguy", "source_url": "https://t.example/1"})
    steps = client.get(video_url).json()["state"]["steps"]
    assert [steps[s]["status"] for s in ("edit", "voice", "capcut")] == ["xong", "xong", "can-chay-lai"]
    client.put(f"{video_url}/clips/k01", json={"skip": True})
    steps = client.get(video_url).json()["state"]["steps"]
    assert steps["edit"]["status"] == "can-chay-lai"


def test_find_and_download_clip_from_the_app(cfg, sample_clips):
    from tests.test_fetch import FakeYDL

    from tests.test_fetch import _ask_one, _collect_one, _tiktok_http

    FakeYDL.calls, FakeYDL.source = [], None
    http = _tiktok_http()
    app = create_app(cfg, fakes={"ydl": FakeYDL, "inline_fetch": True, "ask": _ask_one, "http": http,
                                 "collect": _collect_one})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "T", "links": "", "notes": ""}).json()
        base = f"/api/channels/{ch['id']}/videos/{v['id']}"
        out = c.post(f"{base}/find", json={"slot": "s1", "query": "letter"}).json()
        assert out["status"] == "xong" and out["results"][0]["embed"].endswith("/embed/v2/7412345678901234567")

        FakeYDL.info = {"id": "q6B2ngysQTU", "extractor_key": "Youtube", "uploader_id": "@RiskAndReward",
                        "webpage_url": "https://www.youtube.com/watch?v=q6B2ngysQTU"}
        FakeYDL.source = sample_clips["doc"]
        item = c.post(f"{base}/download", json={"url": "https://youtu.be/q6B2ngysQTU", "slot": "s1"}).json()
        assert item["status"] == "xong" and item["handle"] == "@RiskAndReward"
        state = c.get(f"{base}/fetch").json()
        assert state["searches"]["s1"]["results"][0]["handle"] == "@maria.k"
        assert state["downloads"][0]["file"] == "clips/@RiskAndReward s1 q6B2ngysQTU.mp4"
        assert c.get(f"{base}/clips").json()["new_files"] == ["@RiskAndReward s1 q6B2ngysQTU.mp4"]
        bad = c.post(f"{base}/find", json={"slot": "s1", "query": " "})
        assert bad.status_code == 400
    http.close()


def test_download_all_takes_each_found_clip_once(cfg, sample_clips):
    from dclip.store import write_json_atomic
    from tests.test_fetch import FakeYDL

    class Ydl(FakeYDL):  # mỗi link một video riêng; link có số 9 ở cuối bị TikTok chặn
        def extract_info(self, url, download=True):
            if url.endswith("9"):
                raise RuntimeError("blocked")
            FakeYDL.info = {"id": url.rsplit("/", 1)[1], "extractor_key": "TikTok", "uploader": "a", "webpage_url": url}
            return super().extract_info(url, download=download)

    FakeYDL.calls, FakeYDL.source = [], sample_clips["doc"]
    link = lambda n: f"https://www.tiktok.com/@a/video/741234567890123456{n}"  # noqa: E731
    app = create_app(cfg, fakes={"ydl": Ydl, "inline_fetch": True})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "T", "links": "", "notes": ""}).json()
        base = f"/api/channels/{ch['id']}/videos/{v['id']}"
        assert c.post(f"{base}/download-all").json()["queued"] == 0
        found = lambda *ns: {"status": "xong", "results": [{"url": link(n), "id": f"741234567890123456{n}"} for n in ns]}  # noqa: E731
        write_json_atomic(Path(c.get(f"{base}/clips").json()["folder"]).parent / "tim-clip.json",
                          {"s1": found(1, 2), "s2": found(2, 3), "s3": found(9)})
        c.post(f"{base}/download", json={"url": link(1), "slot": "s1"})
        assert c.get(f"{base}/fetch").json()["left"] == 3  # clip 1 đã tải; clip 2 nằm ở hai ô chỉ tính một
        out = c.post(f"{base}/download-all").json()
        assert out["queued"] == 3 and "3 clip" in out["message"]
        state = c.get(f"{base}/fetch").json()
        assert sorted((d["slot"], d["url"][-1], d["status"]) for d in state["downloads"]) == [
            ("s1", "1", "xong"), ("s1", "2", "xong"), ("s2", "3", "xong"), ("s3", "9", "loi")]
        assert state["left"] == 1  # clip lỗi còn tải lại được
        assert c.post(f"{base}/download-all").json()["queued"] == 1


def test_tiktok_window_sends_picks_to_the_download_queue(cfg, sample_clips, monkeypatch):
    from tests.test_fetch import FakeYDL

    opened = {}

    def fake_open(url, *, profile, slot, on_pick, **kw):
        opened.update(url=url, profile=profile, slot=slot, on_pick=on_pick)

    FakeYDL.calls = []
    FakeYDL.info = {"id": "7412345678901234567", "extractor_key": "TikTok", "uploader": "maria.k",
                    "webpage_url": "https://www.tiktok.com/@maria.k/video/7412345678901234567"}
    FakeYDL.source = sample_clips["doc"]
    app = create_app(cfg, fakes={"ydl": FakeYDL, "inline_fetch": True, "open_window": fake_open})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "T", "links": "", "notes": ""}).json()
        base = f"/api/channels/{ch['id']}/videos/{v['id']}"
        everyday = []  # mặc định và khi chọn Chrome: mở trình duyệt hằng ngày đã đăng nhập, không mở cửa sổ riêng
        monkeypatch.setattr("dclip.browse.open_everyday", lambda url, which: everyday.append((url, which)))
        assert c.get(f"{base}/clips").json()["tiktok_browser"] == "edge"
        assert c.post(f"{base}/tiktok-window", json={"slot": "s2", "query": "a b"}).status_code == 200
        c.post("/api/settings", json={"tiktok": {"browser": "chrome"}})
        assert c.post(f"{base}/tiktok-window", json={"slot": "s2", "query": ""}).status_code == 200
        assert everyday == [("https://www.tiktok.com/search/video?q=a+b", "edge"), ("https://www.tiktok.com/", "chrome")]
        assert not opened
        c.post("/api/settings", json={"tiktok": {"browser": "dclip"}})
        assert c.get(f"{base}/clips").json()["tiktok_browser"] == "dclip"
        assert c.post(f"{base}/tiktok-window", json={"slot": "s2", "query": "non renewal letter"}).status_code == 200
        assert opened["url"] == "https://www.tiktok.com/search/video?q=non+renewal+letter"
        assert opened["slot"] == "s2" and opened["profile"].parent == cfg.data_dir()
        assert opened["profile"].name in ("trinh-duyet-tiktok-edge", "trinh-duyet-tiktok-chrome")
        text = opened["on_pick"]("https://www.tiktok.com/@maria.k/video/7412345678901234567", "s2")
        assert "DClip" in text
        assert c.get(f"{base}/fetch").json()["downloads"][0]["file"] == "clips/@maria.k s2 7412345678901234567.mp4"


def test_peek_route_serves_the_light_copy(cfg, sample_clips):
    from tests.test_fetch import FakeYDL

    FakeYDL.calls = []
    FakeYDL.info = {"id": "7412345678901234567", "extractor_key": "TikTok", "uploader": "maria.k"}
    FakeYDL.source = sample_clips["doc"]
    app = create_app(cfg, fakes={"ydl": FakeYDL})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "T", "links": "", "notes": ""}).json()
        base = f"/api/channels/{ch['id']}/videos/{v['id']}"
        r = c.get(f"{base}/peek", params={"url": "https://www.tiktok.com/@maria.k/video/7412345678901234567"})
        assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
        assert r.content == sample_clips["doc"].read_bytes()
        assert c.get(f"{base}/peek", params={"url": "https://example.com/x"}).status_code == 400


def test_find_all_searches_every_missing_slot_once(cfg):
    from tests.test_fetch import _ask_one, _tiktok_http
    from dclip.store import write_json_atomic
    from pathlib import Path

    asked = []
    http = _tiktok_http()
    app = create_app(cfg, fakes={"inline_fetch": True, "ask": _ask_one, "http": http,
                                 "collect": lambda q: asked.append(q) or [
                                     {"url": "https://www.tiktok.com/@maria.k/video/7412345678901234567", "text": "@maria.k", "thumb": ""}]})
    outline = {**OUTLINE, "hook_slots": [
        {"id": "s1", "describe": "d1", "want_seconds": [5, 9], "queries": ["a1", "a2"]},
        {"id": "s2", "describe": "d2", "want_seconds": [5, 9], "queries": ["b1"]},
        {"id": "s3", "describe": "d3", "want_seconds": [5, 9], "queries": []}]}
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "T", "links": "", "notes": ""}).json()
        base = f"/api/channels/{ch['id']}/videos/{v['id']}"
        folder = Path(c.get(base).json()["folder"])
        write_json_atomic(folder / "outline.json", outline)
        write_json_atomic(folder / "tim-clip.json", {"s2": {"status": "xong", "query": "b1", "results": [{"id": "x"}]}})
        out = c.post(f"{base}/find-all", json={}).json()
        assert out["queued"] == ["s1"]                      # s2 đã có kết quả, s3 không có từ khoá
        assert asked == ["a1", "a2"]
        again = c.post(f"{base}/find-all", json={}).json()
        assert again["queued"] == [] and "Không còn ô" in again["message"]
    http.close()


def test_searches_run_one_at_a_time():
    from dclip import fetch
    f = fetch.Fetcher()
    assert f.search_pool._max_workers == 1 and f.search_pool is not f.pool


def test_find_stop_route_answers_when_nothing_runs(cfg):
    app = create_app(cfg, fakes={"inline_fetch": True})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "T", "links": "", "notes": ""}).json()
        out = c.post(f"/api/channels/{ch['id']}/videos/{v['id']}/find-stop").json()
        assert out == {"stopped": 0, "message": "Không có ô nào đang tìm."}


def test_clip_review_needs_clips_ai_has_seen(cfg):
    app = create_app(cfg, fakes={"inline_fetch": True})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "T", "links": "", "notes": ""}).json()
        r = c.post(f"/api/channels/{ch['id']}/videos/{v['id']}/clips/review")
        assert r.status_code == 400 and "Nhận clip" in r.json()["error"]


def test_vietnamese_version_of_topic_and_slots(cfg):
    from tests.test_vi import _ask as vi_ask, OUTLINE as VI_OUTLINE
    from dclip.store import write_json_atomic
    from pathlib import Path

    app = create_app(cfg, fakes={"ask": vi_ask})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos",
                   json={"topic": "Olive Garden pasta deal", "links": "", "notes": "Why now: Darden results.\nMore."}).json()
        base = f"/api/channels/{ch['id']}/videos/{v['id']}"
        write_json_atomic(Path(c.get(base).json()["folder"]) / "outline.json", VI_OUTLINE)
        assert c.get(base).json()["vi"] is None
        out = c.post(f"{base}/vi").json()
        assert out["topic"] == "Mì Olive Garden" and out["stale"] is False
        assert c.get(base).json()["vi"]["topic"] == "Mì Olive Garden"
        assert c.get(f"{base}/vi").json()["angle"] == "Khách thử giới hạn."
        slots = {s["id"]: s for s in c.get(f"{base}/clips").json()["slots"]}
        assert slots["s2"]["describe_vi"] == "Mì trong túi."


def test_video_page_says_what_to_do_next(client, video_url):
    a = client.get(video_url).json()["action"]
    assert a["primary"]["do"] == "continue" and a["title"] and a["detail"]


def test_delete_video_moves_it_to_the_recycle_bin(cfg, tmp_path):
    trashed = []
    app = create_app(cfg, fakes={"trash": lambda p: trashed.append(p)})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "Chủ đề", "links": "", "notes": ""}).json()
        folder = c.get(f"/api/channels/{ch['id']}/videos/{v['id']}").json()["folder"]
        assert c.delete(f"/api/channels/{ch['id']}/videos/{v['id']}").json() == {"ok": True, "trash": True}
        assert [str(p) for p in trashed] == [folder]


def test_delete_refused_while_the_video_is_running(cfg, tmp_path):
    import threading

    gate = threading.Event()
    app = create_app(cfg, fakes={"trash": lambda p: None})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "Chủ đề", "links": "", "notes": ""}).json()
        st = app.state.dclip
        st.jobs.submit(ch["id"], f"{ch['id']}/{v['id']}", lambda j: gate.wait(5), log_path=tmp_path / "l.txt", title="t")
        r = c.delete(f"/api/channels/{ch['id']}/videos/{v['id']}")
        assert r.status_code == 400 and "đang chạy" in r.json()["error"]
        gate.set()


def test_new_video_with_own_title_script_review_and_restore(cfg, tmp_path):
    from dclip import own, script_review

    app = create_app(cfg)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos",
                   json={"topic": "", "title": "My Title", "links": "", "notes": ""}).json()
        assert v["topic"] == "My Title"
        base = f"/api/channels/{ch['id']}/videos/{v['id']}"
        c.put(f"{base}/script", json={"text": "Old text here. Second line here."})
        st = app.state.dclip
        vid = next(x for x in __import__("dclip.videos", fromlist=["list_videos"]).list_videos(
            __import__("dclip.channels", fromlist=["load_channel"]).load_channel(cfg, ch["id"])))
        script_review.review(vid, st.cfg, log=lambda m: None, ask=lambda p, **k: {
            "script": "New text here. Second line here.", "changes": [{"before": "Old", "after": "New", "why_vi": "Hay hơn."}],
            "summary_vi": "Tóm tắt.", "title_vi": "Tiêu đề", "notes_vi": []})
        got = c.get(f"{base}/own").json()
        assert got["review"]["changes"][0]["why_vi"] == "Hay hơn." and got["review"]["has_original"]
        assert c.post(f"{base}/script/restore").json()["script"] == "Old text here. Second line here."
        assert own.read_script(vid) == "Old text here. Second line here."


def test_machine_check_route(client):
    rows = client.get("/api/machine").json()
    assert {"ffmpeg", "whisper", "claude", "capcut", "browser", "voice"} <= {r["id"] for r in rows}
    assert all(set(r) == {"id", "name", "ok", "detail", "fix"} for r in rows)


def test_channel_niche_can_be_set_and_changed(client):
    ch = client.post("/api/channels", json={"name": "Kênh B", "niche": "chuyện đi làm"}).json()
    assert ch["niche"] == "chuyện đi làm"
    out = client.put(f"/api/channels/{ch['id']}", json={"niche": " thú cưng "}).json()
    assert out["niche"] == "thú cưng"
    assert "thú cưng" not in client.get(f"/api/channels/{ch['id']}/style").json()["text"]


def test_local_ai_models_and_test_button(client, net):
    net.get("http://127.0.0.1:11434/api/version").respond(json={"version": "1"})
    net.get("http://127.0.0.1:11434/api/tags").respond(json={"models": [{"name": "m"}]})
    net.post("http://127.0.0.1:11434/api/show").respond(json={"model_info": {"x.context_length": 32768}})
    net.post("http://127.0.0.1:11434/api/chat").respond(json={"message": {"content": '{"answer": "ready"}'}})
    body = {"url": "http://127.0.0.1:11434", "model": "m", "vision_model": ""}
    assert client.post("/api/ai/local/models", json=body).json()["models"] == ["m"]
    assert client.post("/api/ai/local/test", json=body).json()["ok"] is True
    bad = client.post("/api/ai/local/test", json={**body, "model": ""})
    assert bad.status_code == 400 and "mô hình" in bad.json()["error"]


def test_delete_channel_moves_it_to_the_recycle_bin(cfg):
    import shutil

    from dclip.channels import load_channel

    app = create_app(cfg, fakes={"trash": shutil.rmtree})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        keep = c.post("/api/channels", json={"name": "Giữ lại"}).json()
        ch = c.post("/api/channels", json={"name": "Kênh test"}).json()
        vid = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "T", "links": [], "notes": ""}).json()["id"]
        folder = load_channel(cfg, ch["id"]).folder
        go = threading.Event()
        jobs = app.state.dclip.jobs
        job = jobs.submit(ch["id"], f"{ch['id']}/{vid}", lambda j: go.wait(10))
        busy = c.delete(f"/api/channels/{ch['id']}")
        assert busy.status_code == 400 and "đang chạy" in busy.json()["error"] and folder.is_dir()
        go.set()
        job.done.wait(10)
        searching = app.state.dclip.fetcher.searching
        searching[(str(folder / "video" / vid), "s1")] = {"status": "dang-tim"}
        assert "tìm hoặc tải clip" in c.delete(f"/api/channels/{ch['id']}").json()["error"]
        searching[(str(folder / "video" / vid), "s1")] = {"status": "loi"}  # tìm hỏng từ trước thì không cản xoá
        assert c.delete(f"/api/channels/{ch['id']}").json() == {"ok": True, "trash": True}
        assert not folder.exists() and [x["id"] for x in c.get("/api/channels").json()] == [keep["id"]]


def test_mark_a_video_as_posted_and_undo(client, video_url):
    channel_videos = video_url.rsplit("/", 1)[0]
    assert client.get(video_url).json()["video"]["posted"] == ""
    out = client.put(video_url, json={"posted": True}).json()
    assert out["posted"][:4].isdigit()
    first = out["posted"]
    assert client.put(video_url, json={"posted": True, "notes": "n"}).json()["posted"] == first  # bấm lại không đổi ngày
    assert client.put(video_url, json={"notes": "khác"}).json()["posted"] == first  # sửa thứ khác không mất dấu
    assert client.get(channel_videos).json()[0]["posted"] == first
    assert client.put(video_url, json={"posted": False}).json()["posted"] == ""


def test_search_window_and_login_use_the_browser_chosen_in_settings(cfg, tmp_path, monkeypatch):
    edge, chrome = tmp_path / "msedge.exe", tmp_path / "chrome.exe"
    edge.write_bytes(b"")
    chrome.write_bytes(b"")
    monkeypatch.setattr("dclip.browse.CANDIDATES", [chrome, edge])
    searched, logins = [], []
    monkeypatch.setattr("dclip.browse.collect_tiktok", lambda q, **kw: searched.append((kw["profile"].name, kw["exe"])) or [])
    app = create_app(cfg, fakes={"inline_fetch": True, "open_login": lambda **kw: logins.append((kw["profile"].name, kw["exe"]))})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "T", "links": "", "notes": ""}).json()
        find = f"/api/channels/{ch['id']}/videos/{v['id']}/find"
        c.post(find, json={"query": "a"})                                   # mặc định: Edge riêng
        assert "đăng nhập" in c.post("/api/tiktok-login").json()["message"].lower()
        c.post("/api/settings", json={"tiktok": {"search": "chrome"}})
        c.post(find, json={"query": "b"})
        c.post("/api/tiktok-login")
    want = [("trinh-duyet-tiktok-edge", edge), ("trinh-duyet-tiktok-chrome", chrome)]
    assert searched == want and logins == want


def test_clip_table_gets_the_attached_song_of_each_clip(client, video_url, sample_clips):
    from dclip.fetch import SOURCES
    from dclip.store import write_json_atomic

    for name, key in (("a.mp4", "doc"), ("b.mp4", "ngang")):
        if key in sample_clips:
            client.post(f"{video_url}/clips/upload", files=[("files", (name, sample_clips[key].read_bytes(), "video/mp4"))])
    folder = Path(client.get(video_url).json()["folder"])
    write_json_atomic(folder / SOURCES, {"clips/a.mp4": {"music": "Goodies của Ciara"}, "clips/b.mp4": {"music": ""}})
    client.post(f"{video_url}/run/clips")
    _wait_idle(client, video_url)
    got = client.get(f"{video_url}/clips").json()
    kid = next(c["id"] for c in got["clips"] if c["file"] == "clips/a.mp4")
    assert got["songs"] == {kid: "Goodies của Ciara"}


def test_find_checks_the_sound_of_the_picks(cfg):
    import httpx

    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"title": "t"})))
    url = "https://www.tiktok.com/@maria.k/video/7412345678901234567"
    app = create_app(cfg, fakes={"inline_fetch": True, "http": http, "collect": lambda q: [{"url": url, "text": "dance", "thumb": ""}],
                                 "ask": lambda p, **k: {"picks": [{"n": 1, "why": "x"}]},
                                 "hear": lambda u: {"song": "Gasolina", "speech": False}})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "T", "links": "", "notes": ""}).json()
        out = c.post(f"/api/channels/{ch['id']}/videos/{v['id']}/find", json={"slot": "s1", "query": "letter"}).json()
        assert out["results"] == [] and "chỉ có nhạc" in out["note"]
    http.close()


def test_owner_limits_tiktok_search_to_recent_videos(cfg):
    from tests.test_fetch import _aged, _ask_one, _tiktok_http

    http = _tiktok_http()
    app = create_app(cfg, fakes={"inline_fetch": True, "ask": _ask_one, "http": http,
                                 "collect": lambda q: [_aged("old", 40), _aged("fresh", 2)]})
    with TestClient(app, base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh thử"}).json()
        v = c.post(f"/api/channels/{ch['id']}/videos", json={"topic": "T", "links": "", "notes": ""}).json()
        base = f"/api/channels/{ch['id']}/videos/{v['id']}"
        assert c.get(f"{base}/clips").json()["clip_days"] == 0
        assert c.put(base, json={"clip_days": 7}).json()["clip_days"] == 7
        assert c.put(base, json={"clip_days": 5}).status_code == 400
        assert c.get(f"{base}/clips").json()["clip_days"] == 7
        out = c.post(f"{base}/find", json={"slot": "s1", "query": "no buy"}).json()
        assert len(out["results"]) == 1 and "/@fresh/" in out["results"][0]["url"]
    http.close()


def test_owner_can_choose_the_clip_sound_and_listen_to_the_clean_copy(client, video_url, sample_clips):
    from dclip import music

    client.post(f"{video_url}/clips/upload", files=[("files", ("a.mp4", sample_clips["doc"].read_bytes(), "video/mp4"))])
    client.post(f"{video_url}/run/clips")
    _wait_idle(client, video_url)
    got = client.get(f"{video_url}/clips").json()
    c = got["clips"][0]
    assert got["sounds"][c["id"]] == {"use": "goc", "clean": False}
    assert client.get(f"{video_url}/media/{c['id']}?clean=true").status_code == 400
    clean = music.clean_file(Path(client.get(video_url).json()["folder"]), c)
    clean.write_bytes(b"da tach")
    assert client.get(f"{video_url}/media/{c['id']}?clean=true").content == b"da tach"
    assert client.put(f"{video_url}/clips/{c['id']}", json={"sound": "tat"}).json()["sound"] == "tat"
    assert client.get(f"{video_url}/clips").json()["sounds"][c["id"]]["use"] == "tat"
    assert client.put(f"{video_url}/clips/{c['id']}", json={"sound": "bay"}).status_code == 400
