"""Kiểu dựng "Ghi chú bên": tóm tắt cạnh clip, thẻ con số lớn, chọn kiểu cho từng video."""

from __future__ import annotations

import copy
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dclip import graphics, looks, sidenote
from dclip.clips import read_index, work_dir
from dclip.config import load_config
from dclip.edit import SUMMARY_SCHEMA, rewrite_segment, run_edit, save_edit, trim_dead, validate, write_summaries
from dclip.export import fingerprint
from dclip.preview import render
from dclip.store import read_json, write_json_atomic
from dclip.timeline import build_timeline
from dclip.videos import load_video, read_state, save_video, set_step
from dclip.voice import read_voice_index
from dclip.web import create_app
from tests.capcut_helpers import EDIT, fake_capcut, make_video
from tests.test_edit import OUTLINE, _clip
from tests.test_voice import mp3_bytes  # noqa: F401 (fixture)


@pytest.fixture
def video(cfg, sample_clips, tmp_path, mp3_bytes):  # noqa: F811
    mp3 = tmp_path / "v.mp3"
    mp3.write_bytes(mp3_bytes)
    v = make_video(cfg, sample_clips, mp3)
    write_json_atomic(work_dir(v, "k01") / "words.json", {"words": [
        {"w": "cakes", "s": 0.6, "e": 0.8}, {"w": "went", "s": 0.9, "e": 1.0}, {"w": "up", "s": 1.0, "e": 1.1},
        {"w": "30%", "s": 1.8, "e": 2.0}]})
    v.look = looks.NOTES
    save_video(v)
    return v


def _board(*points):
    edit = copy.deepcopy(EDIT)
    edit["segments"][1]["summary"] = list(points)
    return edit


def _build(v, edit, look=looks.NOTES):
    return build_timeline(edit, read_index(v), read_voice_index(v), folder=v.folder, channel=v.channel,
                          graphics_dir=v.folder / "graphics", outline=read_json(v.path("outline.json")), look=look)


# ---------- kiểm bảng dựng ----------


def test_validate_cleans_points():
    clips = {"clips": [_clip("k01", 41.2), _clip("k02", 30.0, width=1280, height=720)]}
    segs = [
        {"id": "g01", "kind": "clip", "clip": "k01", "in": 5, "out": 30, "summary": [
            {"text": "  second   point ", "at": 14}, {"text": "First *point", "at": 12}, "rác", {"text": "**", "at": 9},
            {"text": "Third", "at": 14.2}, {"text": "Fourth", "at": 25}]},
        {"id": "g02", "kind": "clip", "clip": "k02", "in": 0, "out": 9, "summary": [{"text": "Wide", "at": 2}]}]
    out, warnings = validate({"segments": segs}, clips, OUTLINE)
    a, b = out["segments"]
    assert a["summary"] == [{"text": "First point", "at": 6.5}, {"text": "second point", "at": 14.0}, {"text": "Third", "at": 15.2}]
    assert "summary" not in b and any("g02" in w for w in warnings) and any("g01" in w for w in warnings)


def test_long_point_is_cut_at_a_word():
    text = sidenote._tidy("word " * 40)
    assert len(text) <= sidenote.TEXT_MOST and text.endswith("word")


def test_ai_number_nobody_said_is_dropped_and_real_one_waits_for_the_word(video):
    edit = _board({"text": "Cakes cost *30%* more", "at": 0.6})
    assert sidenote.settle(video, edit["segments"], strict=True) == []
    assert edit["segments"][1]["summary"][0]["at"] == 1.8
    edit = _board({"text": "Cakes cost *45%* more", "at": 0.6})
    notes = sidenote.settle(video, edit["segments"], strict=True)
    assert "summary" not in edit["segments"][1] and "45%" in notes[0]


def test_owner_edit_is_kept_with_a_warning(video):
    saved = save_edit(video, _board({"text": "Up 45%", "at": 0.9}))
    assert saved["segments"][1]["summary"][0]["text"] == "Up 45%"
    assert any("45%" in w and "g02" in w for w in saved["warnings"])


def test_trim_keeps_points_inside(video, monkeypatch):
    monkeypatch.setattr("dclip.edit.media.dead_ends", lambda *a: (0.4, 0.0))
    edit = _board({"text": "Cakes", "at": 0.6})
    trim_dead(video, edit, read_index(video))
    assert edit["segments"][1]["summary"][0]["at"] >= edit["segments"][1]["in"]


@pytest.mark.parametrize("big, visual", [("1 in 4", "number"), ("1 in 5", "article"), ("", "article"), ("many", "article")])
def test_big_number_must_be_in_the_fact(big, visual):
    fact = {"id": "f1", "claim": "1 in 4 stores", "quote": "x", "source_name": "News", "check": "da-kiem", "keep": None}
    outline = {"chapters": [{"id": "c1", "facts": [fact]}]}
    seg = {"id": "g01", "kind": "narration", "text": "A line.", "visual": "number", "fact": "f1", "big": big, "note": "stores"}
    out, warnings = validate({"segments": [seg]}, {"clips": []}, outline)
    assert out["segments"][0]["visual"] == visual and bool(warnings) == (visual != "number")


def test_big_number_without_fact_becomes_text():
    seg = {"id": "g01", "kind": "narration", "text": "A line.", "visual": "number", "fact": "zz", "big": "4", "note": ""}
    out, _ = validate({"segments": [seg]}, {"clips": []}, OUTLINE)
    assert out["segments"][0]["visual"] == "kinetic"


# ---------- vẽ ----------


@pytest.mark.parametrize("side", ["left", "right"])
def test_panel_covers_all_but_the_clip(tmp_path, side):
    box = graphics.side_box(720, 1280, side)
    pts = [{"text": "Same cart, *$40 more* than last year"}, {"text": "They stopped buying meat"}]
    one = Image.open(graphics.side_panel(pts, 1, box=box, kicker="Ohio", source="@a", accent="#3BE89D", out_dir=tmp_path))
    two = Image.open(graphics.side_panel(pts, 2, box=box, kicker="Ohio", source="@a", accent="#3BE89D", out_dir=tmp_path))
    x0, y0, x1, y1 = box
    assert one.size == (1920, 1080) and one.getpixel(((x0 + x1) // 2, 540))[3] == 0
    alpha = one.getchannel("A")
    for spot in ((2, 2), (1917, 1077), (x0 - 10, 540), (x1 + 10, 540)):
        assert alpha.getpixel(spot) == 255
    white = lambda im: sum(1 for p in im.get_flattened_data() if p[3] == 255 and min(p[:3]) > 200)  # noqa: E731
    assert white(one) > 2000 and one.tobytes() != two.tobytes()


def test_panel_long_words_stay_off_the_clip(tmp_path):
    box = graphics.side_box(720, 1280, "right")
    pts = [{"text": "Unbelievably complicated reimbursement paperwork " * 2}] * 3
    img = Image.open(graphics.side_panel(pts, 3, box=box, kicker="A very long place name · Massachusetts · December 2024",
                                         source="@someone", accent="#3BE89D", out_dir=tmp_path)).convert("RGB")
    gutter = img.crop((box[0] - 60, 0, box[0] - 8, 1080))
    assert gutter.getcolors() == [(52 * 1080, graphics.SIDE_BG)]


@pytest.mark.parametrize("accent", ["#3BE89D", "#F5C518", "#FFFFFF", "#102040"])
def test_accent_on_light_cards_is_readable(accent):
    r, g, b = graphics.ink_accent(accent)
    assert 0.2126 * (r / 255) ** 2.2 + 0.7152 * (g / 255) ** 2.2 + 0.0722 * (b / 255) ** 2.2 < 0.2


def test_light_cards(tmp_path):
    for path in (graphics.chapter_light(2, "The bill", accent="#3BE89D", out_dir=tmp_path),
                 graphics.number_card("$1,808 → $28", "one card", "TCG", accent="#3BE89D", out_dir=tmp_path),
                 graphics.kinetic_card("", ["It cost $40."], shown=1, chapter=1, accent="#3BE89D", out_dir=tmp_path, light=True)):
        img = Image.open(path).convert("RGB")
        assert img.size == (1920, 1080) and min(img.getpixel((960, 20))) > 220


# ---------- dòng thời gian ----------


def test_timeline_side_clip_without_photos(video):
    edit = _board({"text": "Cakes cost more", "at": 0.9}, {"text": "Up *30%*", "at": 1.8})
    edit["segments"][1]["props"] = [{"icon": "🎂", "text": "+30%", "note": "", "at": 1.2, "seconds": 1.0}]
    tl = _build(video, edit)
    clip = next(c for c in tl.clips if c.track == "hinh" and c.name == "g02")
    panels = sorted((c for c in tl.clips if c.track == "the" and c.name == "g02"), key=lambda c: c.start)
    assert clip.background is None and clip.offset_x > 0.2 and clip.scale >= 1.0
    assert panels[0].start == pytest.approx(clip.start) and panels[0].keys == {}  # che kín từ hình đầu tiên
    for a, b in zip(panels, panels[1:]):
        assert a.start + a.duration == pytest.approx(b.start)
    assert panels[-1].start + panels[-1].duration == pytest.approx(clip.start + clip.duration)
    assert any(p.start == pytest.approx(clip.start + 1.8 - 0.5) for p in panels)
    assert not any("minh" in c.id for c in tl.clips) and not any(c.id == "g02-ten" for c in tl.clips)
    cues = [c for c in tl.captions if clip.start <= c["start"] < clip.start + clip.duration]
    assert cues and all(c["x"] == clip.offset_x and c["width"] < 0.4 for c in cues)
    assert clip.transition_in is None


def test_sides_alternate(video):
    edit = _board({"text": "One", "at": 0.6})
    edit["segments"].insert(2, {**copy.deepcopy(edit["segments"][1]), "id": "g09"})
    tl = _build(video, edit)
    a, b = (next(c for c in tl.clips if c.track == "hinh" and c.name == g).offset_x for g in ("g02", "g09"))
    assert a == pytest.approx(-b)


def test_old_look_ignores_the_summary(video):
    plain = _build(video, EDIT, looks.PHOTO)
    noted = _build(video, _board({"text": "One", "at": 0.6}), looks.PHOTO)
    strip = lambda tl: [(c.id, c.media, c.start, c.offset_x) for c in tl.clips]  # noqa: E731
    assert strip(plain) == strip(noted) and plain.captions == noted.captions


def test_old_pull_quote_stands_in_until_summaries_are_written(video):
    edit = copy.deepcopy(EDIT)
    edit["segments"][1]["pull_quote"] = {"text": "cakes went up", "start": 0.6, "end": 1.1}
    tl = _build(video, edit)
    assert next(c for c in tl.clips if c.track == "hinh" and c.name == "g02").offset_x > 0.2


def test_capcut_draft_moves_clip_and_captions(video, tmp_path):
    from dclip.capcut.writer import write_draft

    tl = _build(video, _board({"text": "One", "at": 0.6}))
    want = next(c for c in tl.clips if c.track == "hinh" and c.name == "g02")
    x, scale, start = want.offset_x, want.scale, want.start
    write_draft(tl, tmp_path / "nhap", name="Thử", draft_root=fake_capcut(tmp_path).draft_root)
    draft = json.loads((tmp_path / "nhap" / "draft_content.json").read_text(encoding="utf-8"))
    at = [s for t in draft["tracks"] for s in t["segments"] if s["clip"] and abs(s["clip"]["transform"]["x"] - 2 * x) < 1e-3]
    videos = {m["id"] for m in draft["materials"]["videos"]}
    texts = {m["id"]: m for m in draft["materials"]["texts"]}
    moved = [s for s in at if s["material_id"] in videos]
    assert len(moved) == 1 and moved[0]["target_timerange"]["start"] == pytest.approx(start * 1e6, abs=40000)
    assert moved[0]["clip"]["scale"]["x"] == pytest.approx(scale)
    cues = [texts[s["material_id"]] for s in at if s["material_id"] in texts]
    assert cues and all(m["line_max_width"] < 0.4 for m in cues)


def test_preview_puts_the_clip_inside_the_window(video, tmp_path):
    """Khung xem thử thật: ô clip có hình, phần còn lại là khung chữ tối."""
    from dclip import media

    edit = _board({"text": "One", "at": 0.6})
    edit["segments"] = edit["segments"][1:2]
    tl = _build(video, edit)
    out = render(tl, tmp_path / "x.mp4", work=tmp_path / "w", log=lambda m: None)
    png = tmp_path / "f.png"
    media.freeze_frame(out, 1.0, png, style="goc")
    img = Image.open(png).convert("RGB")
    x0, y0, x1, y1 = (round(n * 2 / 3) for n in graphics.side_box(720, 1280, "right"))
    window = img.crop((x0 + 20, y0 + 20, x1 - 20, y1 - 20)).resize((40, 60))
    black = sum(1 for p in window.get_flattened_data() if max(p) < 6)
    assert black < 60  # không hở mép đen: clip lấp kín ô
    assert max(img.getpixel((20, 20))) < 40


# ---------- AI viết ----------


def _ask(points, seen):
    def ask(prompt, *, schema=None, **kw):
        seen.append(prompt)
        assert schema is SUMMARY_SCHEMA
        return {"items": [{"id": "g02", "points": points}, {"id": "g99", "points": [{"text": "x", "at": 1}]}]}
    return ask


def test_write_summaries_for_an_old_board_keeps_voice(video, cfg):
    edit = copy.deepcopy(EDIT)
    edit["segments"][1].update({"in": 0.0, "out": 3.0})
    write_json_atomic(video.path("edit.json"), edit)
    for s in ("outline", "clips", "edit", "voice", "capcut"):
        set_step(video, s, "xong")
    seen = []
    out = write_summaries(video, cfg, log=lambda m: None, ask=_ask([{"text": "Cakes cost more", "at": 0.6}, {"text": "Up $9", "at": 1}], seen))
    assert [p["text"] for p in out["segments"][1]["summary"]] == ["Cakes cost more"]
    assert "cakes went up" in seen[0] and any("$9" in w for w in out["warnings"])
    state = {k: s["status"] for k, s in read_state(video)["steps"].items()}
    assert state["voice"] == "xong" and state["capcut"] == "can-chay-lai"
    write_summaries(video, cfg, log=lambda m: None, ask=_ask([], seen))
    assert len(seen) == 1  # đoạn đã có tóm tắt thì không hỏi AI lại


def test_run_edit_follows_the_look(video, cfg):
    raw = {"segments": [{"id": "g01", "kind": "clip", "clip": "k01", "in": 0.5, "out": 2.5,
                         "summary": [{"text": "Cakes cost more", "at": 0.6}],
                         "props": [{"icon": "🎂", "photo": "cake", "text": "+30%", "said": "30%", "at": 1.8}]}]}
    seen = []

    def ask(prompt, **kw):
        seen.append(prompt)
        return copy.deepcopy(raw)
    seg = run_edit(video, cfg, log=lambda m: None, ask=ask)["segments"][0]
    assert "summary" in seg and "props" not in seg and "`summary`" in seen[0] and "`props`" not in seen[0]
    video.look = ""
    seg = run_edit(video, cfg, log=lambda m: None, ask=ask)["segments"][0]
    assert "props" in seg and "summary" not in seg and "`props`" in seen[1] and "`summary`" not in seen[1]


def test_rewrite_prompt_has_no_empty_slots(video, cfg):
    seen = []

    def ask(prompt, **kw):
        seen.append(prompt)
        return {"segment": {"kind": "narration", "text": "New.", "visual": "kinetic"}}
    rewrite_segment(video, cfg, "g03", "", log=lambda m: None, ask=ask)
    assert "{{" not in seen[0] and "`summary`" in seen[0]


# ---------- chọn kiểu ----------


def test_old_video_stays_as_it_was(video):
    data = read_json(video.path("video.json"))
    data.pop("look")
    write_json_atomic(video.path("video.json"), data)
    v = load_video(video.channel, video.id)
    assert looks.of(v.look) == looks.PHOTO


def test_changing_look_makes_the_export_old(video):
    a = fingerprint(video)
    video.look = looks.PHOTO
    assert fingerprint(video) != a


def test_web_pick_and_change_look(video, cfg):
    app = create_app(load_config(cfg.root), fakes={"ask": _ask([{"text": "Cakes cost more", "at": 0.6}], [])})
    root = f"/api/channels/{video.channel.id}/videos"
    base = f"{root}/{video.id}"
    with TestClient(app, base_url="http://127.0.0.1") as c:
        assert c.post(root, json={"topic": "A"}).json()["look"] == looks.NOTES
        assert c.post(root, json={"topic": "B", "look": looks.PHOTO}).json()["look"] == looks.PHOTO
        assert c.post(root, json={"topic": "C", "look": "la"}).status_code == 400
        for s in ("outline", "clips", "edit", "voice", "capcut"):
            set_step(video, s, "xong")
        assert c.put(base, json={"look": looks.PHOTO}).json()["look"] == looks.PHOTO
        state = read_state(video)["steps"]
        assert state["voice"]["status"] == "xong" and state["capcut"]["status"] == "can-chay-lai"
        assert c.get(f"{base}/edit/g02/preview.png").status_code == 400
        c.put(base, json={"look": looks.NOTES})
        out = c.post(f"{base}/edit/summaries").json()
        assert out["segments"][1]["summary"]
        for gid in ("g01", "g02", "g03", "g04"):
            r = c.get(f"{base}/edit/{gid}/preview.png")
            assert r.status_code == 200 and r.headers["content-type"] == "image/png"
