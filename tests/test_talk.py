"""Sau mỗi clip chỉ khoảng nửa phút lời bình rồi vào clip tiếp; thiếu clip thì bỏ bớt câu chứ không nói dài."""

from __future__ import annotations

from dclip.edit import TALK_MAX, validate
from tests.test_edit import CLIPS, OUTLINE

TWENTY = " ".join(["word"] * 19) + " end."  # 20 chữ, khoảng 8 giây


def _clip(sid, clip="k01", a=0, b=5, hook=False):
    return {"id": sid, "kind": "clip", "clip": clip, "in": a, "out": b, "hook": hook}


def _talk(sid, text=TWENTY):
    return {"id": sid, "kind": "narration", "text": text, "visual": "kinetic"}


def test_long_talk_between_clips_is_cut_to_half_a_minute():
    board = {"segments": [_clip("a", hook=True), *[_talk(f"n{i}") for i in range(5)], _clip("b", "k02", 3, 9),
                          *[_talk(f"m{i}") for i in range(4)]]}
    out, warnings = validate(board, CLIPS, OUTLINE, renumber=True)
    kinds = [s["kind"] for s in out["segments"]]
    assert kinds == ["clip", "narration", "narration", "narration", "clip", "narration", "narration", "narration"]
    assert TALK_MAX == 30.0
    assert sum("30 giây" in w for w in warnings) == 2


def test_cut_keeps_chapter_cards_and_their_opening_line():
    board = {"segments": [{"id": "c1", "kind": "chapter", "number": 1, "title": "One"}, _clip("a", hook=True),
                          _talk("n0"), _talk("n1"), _talk("n2"), _talk("n3"),
                          {"id": "c2", "kind": "chapter", "number": 2, "title": "Two"}, _talk("n4"),
                          _clip("b", "k02", 3, 9), {"id": "c3", "kind": "chapter", "number": 3, "title": "Three"},
                          _talk("n5")]}
    out, _ = validate(board, CLIPS, OUTLINE, renumber=True)
    kinds = [s["kind"] for s in out["segments"]]
    assert kinds == ["clip", "chapter", "narration", "narration", "chapter", "narration", "clip", "chapter", "narration"]
    assert [s["number"] for s in out["segments"] if s["kind"] == "chapter"] == [1, 2, 3]
    kept = [s["text"] for s in out["segments"] if s["kind"] == "narration"]
    assert len(kept) == 4  # n0, n1 (còn chỗ), n4 (câu mở chương Two), n5; n2, n3 bị bỏ


def test_owner_script_lines_can_be_skipped_and_are_named():
    script = [f"Line {i} " + " ".join(["word"] * 17) + " end." for i in range(1, 7)]
    board = {"segments": [_clip("a", hook=True),
                          *[{"id": f"n{i}", "kind": "narration", "visual": "kinetic", "lines": {"from": i, "to": i}}
                            for i in (1, 2, 3, 5)],
                          _clip("b", "k02", 3, 9)]}
    out, warnings = validate(board, CLIPS, OUTLINE, renumber=True, script=script)
    lines = [s["lines"]["from"] for s in out["segments"] if s["kind"] == "narration"]
    assert lines == [1, 2, 3]  # câu 4, 6 AI bỏ; câu 5 bị cắt vì quá nửa phút
    assert not any("đã thêm" in w for w in warnings)
    assert any("L4–L6" in w for w in warnings)


def test_owner_edited_board_is_not_cut():
    board = {"segments": [_clip("a"), *[_talk(f"n{i}") for i in range(6)], _clip("b", "k02", 3, 9)]}
    out, _ = validate(board, CLIPS, OUTLINE, fill_gaps=False)
    assert len(out["segments"]) == 8


def test_cut_keeps_the_closing_line_of_the_video():
    texts = [f"Line {i} " + " ".join(["word"] * 17) + " end." for i in range(6)]
    board = {"segments": [_clip("a", hook=True), _clip("b", "k02", 3, 9),
                          *[_talk(f"n{i}", t) for i, t in enumerate(texts)]]}
    out, warnings = validate(board, CLIPS, OUTLINE, renumber=True)
    kept = [s["text"] for s in out["segments"] if s["kind"] == "narration"]
    assert kept == [texts[0], texts[1], texts[5]]  # bỏ câu giữa, giữ câu kết
    assert any("30 giây" in w for w in warnings)
