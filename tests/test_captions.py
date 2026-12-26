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


def _heard(text, step=0.4):
    from dclip.whisper import Word
    return [Word(w, round(i * step, 2), round(i * step + 0.3, 2)) for i, w in enumerate(text.split())]


def _shown(text, heard):
    from dclip.captions import script_words, sentence_lines, text_cues
    return " ".join(line for _, line in sentence_lines(text_cues(script_words(text, _heard(heard)))))


def test_names_on_screen_come_from_the_script_not_from_what_was_heard():
    assert _shown("A 59-year-old named Jeff Charron went to a job fair.",
                  "A 59 -year -old named Jeff Sharon went to a job fair.") == "A 59-year-old named Jeff Charron went to a job fair."
    assert _shown("Joanne Dority worked in sales.", "Joanne Doherty worked in sales.") == "Joanne Dority worked in sales."
    assert _shown("A company called iTutorGroup. It paid.", "A company called Itutor Group. It paid.") == \
        "A company called iTutorGroup. It paid."


def test_numbers_stay_as_digits_and_quotes_come_back():
    assert _shown("Some seven hundred and fifty roles.", "Some 750 roles.") == "Some 750 roles."
    assert _shown("It paid three hundred sixty-five thousand dollars to settle.", "It paid $365,000 to settle.") == \
        "It paid $365,000 to settle."
    assert _shown('He said: "It\'s 54 percent of it." Then left.', "He said, it's 54 % of it. Then left.") == \
        'He said: "It\'s 54% of it." Then left.'


def test_script_words_keep_the_voice_timing():
    from dclip.captions import script_words
    out = script_words("Meet Jeff Charron today.", _heard("Meet Jeff Sharon today."))
    assert [(w.w, w.s) for w in out] == [("Meet", 0.0), ("Jeff", 0.4), ("Charron", 0.8), ("today.", 1.2)]
    longer = script_words("Meet Leif van Pettersen today.", _heard("Meet Leif Peterson today."))
    assert [w.w for w in longer] == ["Meet", "Leif", "van", "Pettersen", "today."]
    assert all(a.e <= b.s + 1e-6 for a, b in zip(longer, longer[1:]))


def test_unrelated_text_falls_back_to_what_was_heard():
    from dclip.captions import script_words
    heard = _heard("completely different words here")
    assert script_words("Nothing alike at all.", heard) == heard and script_words("", heard) == heard


def test_a_number_is_never_split_between_two_captions():
    from dclip.captions import text_cues
    cues = [c.text for c in text_cues(_heard("The company said it paid them $365 ,000 to settle, and 72 .9 % agreed."))]
    assert any("$365,000" in c for c in cues) and not any(c[0] in ",.%-" for c in cues)


def test_a_fix_works_when_the_phrase_falls_across_two_captions():
    words = _words("it is more like about three hundred dollars maybe all sudden done, if you are lucky.")
    cues = clip_cues(words, 0.0, 10.0, [{"from": "all sudden done", "to": "all said and done"}])
    text = " ".join(c.text for c in cues)
    assert "all said and done, if" in text and "sudden" not in text
    assert all(a.end <= b.start + 1e-6 for a, b in zip(cues, cues[1:]))


def test_a_fix_matches_a_number_whisper_split_in_two():
    words = [Word("a", 0.0, 0.2), Word("bill", 0.2, 0.5), Word("of", 0.5, 0.6), Word("$5", 0.6, 0.9),
             Word(".27.", 0.9, 1.4)]
    cues = clip_cues(words, 0.0, 2.0, [{"from": "$5 .27", "to": "$527"}])
    assert [c.text for c in cues] == ["a bill of $527."]


def test_a_fix_is_applied_to_every_place_and_can_remove_words():
    words = _words("the prong table was a Prong table you know yes")
    cues = clip_cues(words, 0.0, 9.0, [{"from": "prong", "to": "prom"}, {"from": "you know", "to": ""}])
    assert " ".join(c.text for c in cues) == "the prom table was a prom table yes"


def test_a_short_title_like_st_does_not_end_a_sentence():
    from dclip.captions import script_words, sentence_lines, text_cues
    text = "In St. Louis, before that cutoff, one woman counts the stores. Is it over? No. Dr. Hill stays."
    lines = [line for _, line in sentence_lines(text_cues(script_words(text, _heard(text))))]
    assert lines == ["In St. Louis, before that cutoff, one woman counts the stores.", "Is it over?", "No.",
                     "Dr. Hill stays."]
