"""Hình minh hoạ chữ nổi cạnh clip: ảnh thật (Pixabay hoặc của chủ kênh) hay hình vẽ, kèm con số người trong clip vừa nói."""

from __future__ import annotations

import copy
import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dclip import graphics, photos, props
from dclip.clips import read_index, work_dir
from dclip.config import load_config, set_secret
from dclip.edit import _hook_first, run_edit, save_edit, trim_dead, validate
from dclip.errors import UserError
from dclip.store import read_json, write_json_atomic
from dclip.timeline import build_timeline
from dclip.voice import read_voice_index
from dclip.web import create_app
from dclip.whisper import Word
from tests.capcut_helpers import EDIT, make_video
from tests.test_edit import OUTLINE, _clip
from tests.test_voice import mp3_bytes  # noqa: F401 (fixture)


def _words(text: str, at: float = 0.0, step: float = 0.5) -> list[Word]:
    return [Word.from_dict({"w": w, "s": round(at + i * step, 2), "e": round(at + i * step + 0.4, 2)})
            for i, w in enumerate(text.split())]


def _jpg(color=(200, 30, 30), size=(640, 420)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def video(cfg, sample_clips, tmp_path, mp3_bytes):  # noqa: F811
    mp3 = tmp_path / "v.mp3"
    mp3.write_bytes(mp3_bytes)
    v = make_video(cfg, sample_clips, mp3)
    write_json_atomic(work_dir(v, "k01") / "words.json", {"words": [
        {"w": "cakes", "s": 0.6, "e": 0.8}, {"w": "went", "s": 0.9, "e": 1.0}, {"w": "up", "s": 1.0, "e": 1.1},
        {"w": "30%", "s": 1.2, "e": 1.6}]})
    return v


def _board(*items, seg=1):
    edit = copy.deepcopy(EDIT)
    edit["segments"][seg]["props"] = list(items)
    return edit


CAKE = {"icon": "🎂", "photo": "birthday cake", "text": "+30%", "note": "birthday cake", "said": "30%", "at": 0.7}


def _build(v, edit):
    return build_timeline(edit, read_index(v), read_voice_index(v), folder=v.folder, channel=v.channel,
                          graphics_dir=v.folder / "graphics", outline=read_json(v.path("outline.json")))


def pixabay(calls: list, hits=None, status=200, body=None):
    default = [
        {"id": 1, "tags": "woman, birthday, cake", "user": "ann", "pageURL": "https://pixabay.com/photos/1/",
         "previewURL": "https://cdn.pixabay.com/1_150.jpg", "webformatURL": "https://cdn.pixabay.com/1_640.jpg"},
        {"id": 2, "tags": "cake, birthday cake, candles", "user": "bob", "pageURL": "https://pixabay.com/photos/2/",
         "previewURL": "https://cdn.pixabay.com/2_150.jpg", "webformatURL": "https://cdn.pixabay.com/2_640.jpg"}]

    def handle(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        if req.url.host == "pixabay.com":
            if status != 200:
                return httpx.Response(status, text=body or "")
            return httpx.Response(200, json={"totalHits": 2, "hits": default if hits is None else hits})
        return httpx.Response(200, content=_jpg())
    return httpx.Client(transport=httpx.MockTransport(handle))


# ---------- số người ta nói ----------


@pytest.mark.parametrize("said, text", [
    ("it went up 30% again", "+30%"), ("I owe $2,000 now", "$2,000"), ("I owe $2 ,000 now", "$2,000"),
    ("about seventy four thousand dollars", "$74K"), ("paid off 74 thousand", "$74,000"),
    ("two hundred points gone", "-200 points"), ("settle for a thousand dollars less", "$1,000"), ("a hundred bucks", "$100"), ("no numbers here", "PAST DUE"), ("a 1.5 million bill", "$1.5M")])
def test_number_was_said(said, text):
    assert props.number_time(text, _words(said), near=0) is not None


@pytest.mark.parametrize("said, text", [("it went up 13% again", "+30%"), ("I owe $200", "$2,000"), ("nothing", "50")])
def test_number_was_not_said(said, text):
    assert props.number_time(text, _words(said), near=0) is None


@pytest.mark.parametrize("said, text", [
    ("came out to eighty eight dollars and sixty seven cents if", "$88.67"), ("a total of twenty nine ninety And", "$29.90"),
    ("twenty dollars with forty cents our", "$20.40"), ("on the app at 225 so", "$2.25"), ("I paid just 1750 plus tax", "$17.50"),
    ("it was 5 dollars and 48 cents,", "$5.48"), ("two dollars and five cents", "$2.05")])
def test_price_with_cents_was_said_in_words(said, text):
    words = _words(said)
    first = next(w.s for w in words if w.w.strip(" ,").lower() in props._SMALL or w.w.strip(" ,").lower() in props._TENS
                 or w.w.strip(" ,").isdigit())
    assert props.number_time(text, words, near=0) == first


@pytest.mark.parametrize("said, text", [
    ("twenty nine ninety", "$29.19"), ("I had 1750 points", "1,751"), ("two dollars and fifty cents", "$2.05"),
    ("it cost 225", "225.5"), ("eighty eight dollars", "$88.67")])
def test_price_with_cents_was_not_said(said, text):
    assert props.number_time(text, _words(said), near=0) is None


# ---------- kiểm bảng dựng ----------


def test_validate_keeps_and_cleans_props():
    clips = {"clips": [_clip("k01", 41.2), _clip("k02", 30.0, width=1280, height=720)]}
    segs = [
        {"id": "g01", "kind": "clip", "clip": "k01", "in": 5, "out": 20, "props": [
            {"icon": "A", "text": " $50 ", "at": 14}, {"icon": "🚑🏽", "text": "$9", "note": "x", "at": 6},
            {"icon": "", "text": "", "at": 8}, {"icon": "🚗", "text": "", "at": 40}, "rác"]},
        {"id": "g02", "kind": "clip", "clip": "k02", "in": 0, "out": 9, "props": [{"icon": "🚗", "text": "1", "at": 2}]},
        {"id": "g03", "kind": "clip", "clip": "k01", "in": 21, "out": 40, "props": [
            {"icon": "🚗", "text": str(i), "at": 22 + 4 * i} for i in range(5)]}]
    out, warnings = validate({"segments": segs}, clips, OUTLINE)
    a, b, c = out["segments"]
    assert [(p["icon"], p["text"], p["at"], p["seconds"]) for p in a["props"]] == [("🚑", "$9", 6.0, 3.0), ("", "$50", 14.0, 3.0)]
    assert "props" not in b and any("g02" in w for w in warnings)
    assert len(c["props"]) == props.MOST and any("g03" in w for w in warnings)


def test_props_never_overlap_each_other_or_pull_quote():
    clips = {"clips": [_clip("k01", 41.2)]}
    seg = {"id": "g01", "kind": "clip", "clip": "k01", "in": 0, "out": 30,
           "pull_quote": {"text": "I am done", "start": 20, "end": 24},
           "props": [{"icon": "🚗", "text": "1", "at": 5}, {"icon": "🚗", "text": "2", "at": 7},
                     {"icon": "🚗", "text": "3", "at": 7.4}, {"icon": "🚗", "text": "4", "at": 22}]}
    out, _ = validate({"segments": [seg]}, clips, OUTLINE)
    got = [(p["text"], p["at"], p["seconds"]) for p in out["segments"][0]["props"]]
    assert got == [("1", 5.0, 2.0), ("2", 7.0, 3.0)]


def test_hook_copy_and_trim_drop_props(video, monkeypatch):
    segs = [{"id": "", "kind": "narration", "text": "x"}, {"id": "", "kind": "clip", "clip": "k01", "in": 0, "out": 9, "props": [CAKE]}]
    _hook_first(segs, [])
    assert "props" not in segs[0]
    monkeypatch.setattr("dclip.edit.media.dead_ends", lambda *a: (0.3, 0.0))
    edit = _board({**CAKE, "at": 0.6, "seconds": 3.0})
    trim_dead(video, edit, read_index(video))
    assert "props" not in edit["segments"][1]


def test_settle_snaps_ai_time_to_the_word_and_drops_invented(video):
    edit = _board(CAKE, {"icon": "🚗", "photo": "car", "text": "$9,000", "said": "9000", "at": 1.0},
                  {"icon": "🏠", "photo": "house", "text": "HOME", "said": "my house", "at": 1.0})
    notes = props.settle(video, edit["segments"], strict=True)
    assert [(p["text"], p["at"]) for p in edit["segments"][1]["props"]] == [("+30%", 1.2)]
    assert any("$9,000" in n for n in notes) and any("HOME" in n for n in notes)


def test_save_keeps_owner_time_and_only_warns(video):
    saved = save_edit(video, _board({**CAKE, "text": "+45%", "at": 0.8}))
    assert saved["segments"][1]["props"][0]["at"] == 0.8
    assert any("+45%" in w and "g02" in w for w in saved["warnings"])


# ---------- vẽ ----------


def test_prop_card_left_side_clear_of_name_and_captions(tmp_path):
    img = Image.open(graphics.prop_card("🎂", "+30%", "birthday cake", out_dir=tmp_path))
    x0, y0, x1, y1 = img.getchannel("A").getbbox()
    assert img.size == (1920, 1080) and img.mode == "RGBA"
    assert x0 >= 20 and x1 <= 650 and y0 >= 180 and y1 <= 890
    yellow = sum(1 for p in img.get_flattened_data() if p[3] == 255 and p[0] > 240 and 200 < p[1] < 225 and p[2] < 40)
    assert yellow > 3000


def test_prop_card_uses_photo_and_changes_with_it(tmp_path):
    photo = tmp_path / "a.jpg"
    photo.write_bytes(_jpg((10, 200, 10)))
    one = graphics.prop_card("🎂", "+30%", "", image=photo, out_dir=tmp_path / "g")
    r, g, b, a = Image.open(one).getpixel((328, 380))
    assert g > 180 and r < 40 and a == 255
    photo.write_bytes(_jpg((10, 10, 200)))
    assert graphics.prop_card("🎂", "+30%", "", image=photo, out_dir=tmp_path / "g") != one


def test_prop_card_long_text_stays_inside(tmp_path):
    img = Image.open(graphics.prop_card("", "$1,234,567 A YEAR!", "x" * props.NOTE_MOST, out_dir=tmp_path))
    x0, _, x1, _ = img.getchannel("A").getbbox()
    assert x0 >= 10 and x1 <= 650


def test_timeline_shows_prop_when_said(video):
    tl = _build(video, _board({"icon": "🎂", "text": "+30%", "note": "", "at": 1.2, "seconds": 3.0}))
    clip = next(c for c in tl.clips if c.track == "hinh" and c.name == "g02")
    card, = [c for c in tl.clips if c.track == "the" and c.name == "g02"]
    assert clip.offset_x == 0.0
    assert card.start == pytest.approx(clip.start + 0.7)
    assert card.start + card.duration == pytest.approx(clip.start + clip.duration)  # không tràn sang đoạn sau
    assert tl.media[card.media].path.is_file()


def test_timeline_missing_photo_falls_back_to_icon(video):
    tl = _build(video, _board({"icon": "🎂", "text": "+30%", "note": "", "at": 1.2, "seconds": 1.0, "image": "mat.jpg"}))
    assert any(c.track == "the" and c.name == "g02" for c in tl.clips)


# ---------- Pixabay ----------


def test_search_sends_key_and_caches_a_day(tmp_path):
    calls = []
    http = pixabay(calls)
    a = photos.search("birthday cake", key="K", cache=tmp_path, http=http)
    b = photos.search("Birthday  Cake", key="K", cache=tmp_path, http=http)
    assert a == b and len(calls) == 1
    q = dict(calls[0].url.params)
    assert (q["key"], q["q"], q["image_type"], q["safesearch"]) == ("K", "birthday cake", "photo", "true")
    assert a[0]["id"] == "2"  # ảnh có người xếp sau: không gán mặt người lạ vào chuyện nợ nần
    assert "K" not in [json.dumps(x) for x in a]


@pytest.mark.parametrize("status, body, say", [(400, "[ERROR 400] Invalid or missing API key", "Khoá Pixabay"),
                                               (429, "API rate limit exceeded", "Pixabay đang giới hạn")])
def test_search_errors_in_vietnamese_without_key(tmp_path, status, body, say):
    with pytest.raises(UserError) as e:
        photos.search("cake", key="BIMAT", cache=tmp_path, http=pixabay([], status=status, body=body))
    assert say in str(e.value) and "BIMAT" not in str(e.value)


def test_fetch_refuses_other_hosts(tmp_path):
    with pytest.raises(UserError):
        photos.fetch({"id": "1", "url": "http://127.0.0.1/x.jpg"}, tmp_path, http=pixabay([]))


def test_fill_photos_downloads_once_and_records_source(video, cfg):
    set_secret(cfg.root, "PIXABAY_API_KEY", "K")
    edit = _board({**CAKE, "at": 1.2, "seconds": 1.0})
    calls = []
    notes = photos.fill(video, load_config(cfg.root), edit["segments"], http=pixabay(calls))
    p = edit["segments"][1]["props"][0]
    assert notes == [] and p["image"] == "pixabay-2.jpg" and p["credit"] == "bob · https://pixabay.com/photos/2/"
    assert (video.folder / props.FOLDER / "pixabay-2.jpg").is_file()
    n = len(calls)
    photos.fill(video, load_config(cfg.root), edit["segments"], http=pixabay(calls))
    assert len(calls) == n


def test_fill_photos_without_key_or_result_keeps_icon(video, cfg):
    edit = _board({**CAKE, "at": 1.2, "seconds": 1.0})
    assert "Pixabay" in photos.fill(video, cfg, edit["segments"], http=pixabay([]))[0]
    set_secret(cfg.root, "PIXABAY_API_KEY", "K")
    notes = photos.fill(video, load_config(cfg.root), edit["segments"], http=pixabay([], hits=[]))
    assert "birthday cake" in notes[0] and "image" not in edit["segments"][1]["props"][0]


def _busy(calls, ok):
    """Pixabay bận: chỉ những địa chỉ chứa một chuỗi trong `ok` là tải được."""
    real = pixabay([])

    def handle(req):
        calls.append(str(req.url))
        if req.url.host == "pixabay.com" or any(x in str(req.url) for x in ok):
            return real._transport.handler(req)
        return httpx.Response(429, text="Rate limit exceeded")
    return httpx.Client(transport=httpx.MockTransport(handle))


def test_fill_tries_smaller_size_then_next_photo_when_busy(video, cfg, monkeypatch):
    waits = []
    monkeypatch.setattr(photos.time, "sleep", waits.append)
    set_secret(cfg.root, "PIXABAY_API_KEY", "K")
    edit = _board({**CAKE, "at": 1.2, "seconds": 1.0})
    calls = []
    assert photos.fill(video, load_config(cfg.root), edit["segments"], http=_busy(calls, ["2_340"])) == []
    assert edit["segments"][1]["props"][0]["image"] == "pixabay-2.jpg"
    edit = _board({**CAKE, "at": 1.2, "seconds": 1.0})
    (video.folder / props.FOLDER / "pixabay-2.jpg").unlink()
    assert photos.fill(video, load_config(cfg.root), edit["segments"], http=_busy(calls, ["1_640"])) == []
    assert edit["segments"][1]["props"][0]["image"] == "pixabay-1.jpg" and waits


def test_fill_one_busy_photo_does_not_stop_the_rest(video, cfg, monkeypatch):
    monkeypatch.setattr(photos.time, "sleep", lambda s: None)
    set_secret(cfg.root, "PIXABAY_API_KEY", "K")
    edit = _board({**CAKE, "at": 0.6, "seconds": 1.0}, {**CAKE, "photo": "tow truck", "at": 1.8, "seconds": 1.0})
    monkeypatch.setattr(photos, "search", lambda q, **kw: [{"id": "9" if "cake" in q else "8", "user": "", "page": "",
                                                            "url": f"https://cdn.pixabay.com/{'bad' if 'cake' in q else 'good'}_640.jpg"}])
    notes = photos.fill(video, load_config(cfg.root), edit["segments"], http=_busy([], ["good"]))
    a, b = edit["segments"][1]["props"]
    assert "image" not in a and b["image"] == "pixabay-8.jpg"
    assert len(notes) == 1 and "1 hình" in notes[0] and "Tìm ảnh thật" in notes[0]


def test_settle_reads_numbers_after_caption_fixes(video):
    write_json_atomic(work_dir(video, "k01") / "words.json", {"words": [
        {"w": "a", "s": 0.8, "e": 0.9}, {"w": "$7", "s": 1.0, "e": 1.2}, {"w": ".43", "s": 1.2, "e": 1.5}]})
    edit = _board({**CAKE, "text": "743", "said": "$7 .43", "at": 1.0, "seconds": 1.0})
    edit["segments"][1]["fixes"] = [{"from": "$7 .43", "to": "743"}]
    assert props.settle(video, edit["segments"], strict=True) == []
    assert edit["segments"][1]["props"][0]["text"] == "743"


def test_run_edit_settles_and_fills(video, cfg):
    set_secret(cfg.root, "PIXABAY_API_KEY", "K")
    raw = {"segments": [{"id": "g01", "kind": "clip", "clip": "k01", "in": 0.5, "out": 2.5, "props": [CAKE]}]}
    seen = []

    def ask(prompt, **kw):
        seen.append(prompt)
        return raw
    out = run_edit(video, load_config(cfg.root), log=lambda m: None, ask=ask, http=pixabay([]))
    p = out["segments"][0]["props"][0]
    assert p["at"] == 1.2 and p["image"] == "pixabay-2.jpg"
    assert "`props`" in seen[0]


# ---------- web ----------


def test_web_props(video, cfg):
    set_secret(cfg.root, "PIXABAY_API_KEY", "K")
    app = create_app(load_config(cfg.root), fakes={"http": pixabay([])})
    base = f"/api/channels/{video.channel.id}/videos/{video.id}"
    with TestClient(app, base_url="http://127.0.0.1") as c:
        assert c.get("/api/settings").json()["keys"]["PIXABAY_API_KEY"] is True
        r = c.get(f"{base}/prop.png", params={"icon": "🎂", "text": "+30%", "note": "cake"})
        assert r.status_code == 200 and r.headers["content-type"] == "image/png"
        found = c.get(f"{base}/photos", params={"q": "birthday cake"}).json()
        assert found[0]["id"] == "2" and found[0]["page"].startswith("https://pixabay.com/")
        got = c.post(f"{base}/photos", json={"q": "birthday cake", "id": "2"}).json()
        assert got["image"] == "pixabay-2.jpg"
        up = c.post(f"{base}/photos/upload", files={"file": ("..\\bánh.png", _jpg(), "image/png")}).json()
        assert (video.folder / props.FOLDER / up["image"]).is_file() and "\\" not in up["image"]
        assert c.post(f"{base}/photos/upload", files={"file": ("a.jpg", b"khong phai anh", "image/jpeg")}).status_code == 400
        assert c.get(f"{base}/prop.png", params={"text": "x", "image": "../video.json"}).status_code == 200
        c.put(f"{base}/edit", json=_board({**CAKE, "at": 1.2}))
        filled = c.post(f"{base}/photos/fill").json()
        assert filled["edit"]["segments"][1]["props"][0]["image"] == "pixabay-2.jpg"


def test_capcut_draft_has_prop_on_its_own_layer(video, tmp_path):
    from dclip.capcut.writer import write_draft
    from tests.capcut_helpers import fake_capcut

    folder = tmp_path / "nhap"
    tl = _build(video, _board({"icon": "🎂", "text": "+30%", "note": "", "at": 1.2, "seconds": 1.0}))
    card, = [c for c in tl.clips if c.track == "the" and c.name == "g02"]
    write_draft(tl, folder, name="Thử", draft_root=fake_capcut(tmp_path).draft_root)
    draft = json.loads((folder / "draft_content.json").read_text(encoding="utf-8"))
    mats = {m["id"]: m for m in draft["materials"]["videos"]}
    spots = [s["target_timerange"] for t in draft["tracks"] for s in t["segments"]
             if tl.media[card.media].path.name in str(mats.get(s["material_id"], {}).get("path", ""))]
    assert spots and spots[0]["start"] == pytest.approx(card.start * 1e6, abs=40000)
    assert spots[0]["duration"] == pytest.approx(1e6, abs=40000)


def test_price_split_by_the_transcriber_is_still_heard():
    """Whisper hay tách "$73.19" thành "$73" + ".19": vẫn phải nhận ra con số người đó nói."""
    from dclip.props import number_time
    from dclip.whisper import Word

    words = [Word(w="is", s=75.8, e=76.0), Word(w="$73", s=76.0, e=76.5), Word(w=".19.", s=76.5, e=77.2),
             Word(w="We", s=77.4, e=77.6)]
    assert number_time("$73.19", words, near=76.0) == 76.0
    assert number_time("$73", words, near=76.0) is None


def test_drawings_are_never_offered_as_photos(tmp_path):
    """Pixabay xếp cả hình vẽ vào mục ảnh chụp; chủ kênh không dùng hình vẽ nên bỏ theo nhãn và địa chỉ trang."""
    from dclip import photos

    def hit(n, tags, slug):
        return {"id": n, "tags": tags, "user": "u", "pageURL": f"https://pixabay.com/photos/{slug}-{n}/",
                "previewURL": f"https://cdn.pixabay.com/{n}_150.jpg", "webformatURL": f"https://cdn.pixabay.com/{n}_640.jpg"}

    hits = [hit(1, "shopping bag, empty", "shopping-bag-simple-line-art-empty"), hit(2, "eye, sketch", "eye-to-look"),
            hit(3, "shopping bag, illustration", "bag"), hit(4, "shopping bag, paper", "bag-paper")]
    with pixabay([], hits=hits) as http:
        found = photos.search("shopping bag", key="k", cache=tmp_path, http=http)
    assert [h["id"] for h in found] == ["4"]


def test_search_puts_photos_whose_main_subject_matches_first(tmp_path):
    """Nhãn phụ hay lạc đề: ảnh chèo thuyền cũng có nhãn "sunglasses". Tên trang nói đúng chủ đề chính của ảnh."""
    def hit(i, slug, tags):
        return {"id": i, "tags": tags, "pageURL": f"https://pixabay.com/photos/{slug}-{i}/",
                "webformatURL": f"https://cdn.pixabay.com/{i}_640.jpg"}

    hits = [hit(1, "rafting-water-sports", "rafting, water, sunglasses"), hit(2, "sunglasses-fashion", "fashion, sunglasses")]
    found = photos.search("sunglasses", key="BIMAT", cache=tmp_path, http=pixabay([], hits=hits))
    assert [h["id"] for h in found] == ["2", "1"]
