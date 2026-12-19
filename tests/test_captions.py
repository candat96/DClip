from __future__ import annotations

from dclip.captions import clip_cues, text_cues
from dclip.whisper import Word


def _words(text, start=0.0, step=0.5):
    return [Word(w, round(start + i * step, 2), round(start + i * step + 0.4, 2)) for i, w in enumerate(text.split())]


def test_clip_cues_group_and_clean():
    words = _words("um so I went to uh Walmert and the price was wrong", start=10.0)
    cues = clip_cues(words, 10.0, 16.0, [{"from": "Walmert", "to": "Walmart"}])
    text = " ".join(c.text for c in cues)
    assert "um" not in text.split() and "uh" not in text.split()
    assert "Walmart" in text and "Walmert" not in text
    for c in cues:
        assert len(c.text.split()) <= 7
        assert c.end - c.start <= 2.5 + 1e-6
        assert 0 <= c.start < c.end <= 6.0
    assert cues[0].start == 0.5  # "so" lúc 10,5 → 0,5 tính từ đầu đoạn


def test_clip_cues_only_inside_range():
    words = _words("one two three four five six seven eight", start=0.0, step=1.0)
    cues = clip_cues(words, 2.0, 5.0, [])
    assert " ".join(c.text for c in cues) == "three four five"


def test_clip_cues_break_on_sentence_and_gap():
    words = [Word("Stop.", 0.0, 0.3), Word("Look", 0.4, 0.6), Word("here", 2.0, 2.3)]
    cues = clip_cues(words, 0.0, 3.0, [])
    assert [c.text for c in cues] == ["Stop.", "Look", "here"]


def test_text_cues_no_offset():
    cues = text_cues(_words("Nobody prints that loss on the receipt", start=0.05, step=0.3))
    assert cues[0].start == 0.05
    assert " ".join(c.text for c in cues) == "Nobody prints that loss on the receipt"
