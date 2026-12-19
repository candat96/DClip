"""Phản hồi khi xem video thật: mở đầu phải vào clip ngay; thẻ chữ động vẽ thành ảnh, nền tối, chữ có gạch nối."""

from __future__ import annotations

from PIL import Image

from dclip.captions import join_words
from dclip.edit import validate
from tests.test_edit import CLIPS, OUTLINE


def _board(*segs):
    return {"segments": list(segs)}


NARR = {"id": "n1", "kind": "narration", "text": "It arrives in a plain envelope.", "visual": "kinetic"}
CH = {"id": "c1", "kind": "chapter", "number": 1, "title": "One"}


def test_ai_board_opens_on_a_hook_clip():
    late_hook = {"id": "x", "kind": "clip", "clip": "k02", "in": 3, "out": 9, "hook": True}
    out, warnings = validate(_board(NARR, CH, late_hook), CLIPS, OUTLINE, renumber=True)
    assert out["segments"][0]["kind"] == "clip" and out["segments"][0]["clip"] == "k02"
    assert [s["kind"] for s in out["segments"]] == ["clip", "narration", "chapter"]
    assert any("mở" in w for w in warnings)


def test_ai_board_without_hook_gets_a_short_teaser():
    body = {"id": "x", "kind": "clip", "clip": "k01", "in": 10, "out": 40}
    out, warnings = validate(_board(NARR, CH, body), CLIPS, OUTLINE, renumber=True)
    first = out["segments"][0]
    assert first["kind"] == "clip" and first["clip"] == "k01" and first["hook"] is True
    assert first["in"] == 10 and first["out"] - first["in"] <= 6.0
    assert len(out["segments"]) == 4 and any("mở" in w for w in warnings)


def test_owner_board_order_is_kept():
    body = {"id": "x", "kind": "clip", "clip": "k01", "in": 10, "out": 40}
    out, _ = validate(_board(NARR, body), CLIPS, OUTLINE, fill_gaps=False)
    assert [s["kind"] for s in out["segments"]] == ["narration", "clip"]


def test_join_words_keeps_hyphens_and_contractions():
    assert join_words(["Insurers", "call", "this", "a", "non", "-renewal."]) == "Insurers call this a non-renewal."
    assert join_words(["a", "well-", "known", "fact"]) == "a well-known fact"
    assert join_words(["they", "don", "'t", "care"]) == "they don't care"


def test_kinetic_card_is_dark_and_draws_text(tmp_path):
    from dclip import graphics

    lines = ["Insurers call this a non-renewal.", "It is not a cancellation for a missed payment."]
    p1 = graphics.kinetic_card("Non-renewal", lines, shown=1, chapter=1, accent="#E8833A", out_dir=tmp_path)
    p2 = graphics.kinetic_card("Non-renewal", lines, shown=2, chapter=1, accent="#E8833A", out_dir=tmp_path)
    a, b = Image.open(p1).convert("RGB"), Image.open(p2).convert("RGB")
    assert a.size == (1920, 1080) and p1 != p2
    corner = a.getpixel((20, 1060))
    assert sum(corner) < 120  # nền tối
    bright = lambda img: sum(1 for px in img.get_flattened_data() if sum(px) > 600)
    assert bright(b) > bright(a) > 2000  # câu thứ hai hiện thêm chữ sáng


def test_kinetic_lines_are_whole_sentences():
    from dclip.captions import Cue, sentence_lines

    cues = [Cue(0.0, 1.0, "It arrives in a plain envelope, a"), Cue(1.0, 2.0, "few weeks before the policy ends."),
            Cue(2.2, 3.0, "No claim was filed."), Cue(3.1, 4.0, "No payment was")]
    assert sentence_lines(cues) == [(0.0, "It arrives in a plain envelope, a few weeks before the policy ends."),
                                    (2.2, "No claim was filed."), (3.1, "No payment was")]
