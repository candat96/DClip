from __future__ import annotations

import pytest
from PIL import Image

from dclip import graphics
from dclip.graphics import (NUMBER_WORDS, article_card, chapter_card, chapter_kicker, fit_text, font,
                            kinetic_card, quote_card)

FACT = {"id": "f1", "claim": "1 in 4 stores overcharged", "source_name": "State audit finds price errors at grocery chain",
        "url": "https://www.news-example.com/2025/06/audit", "date": "2025-06-03",
        "quote": "Inspectors found shoppers were overcharged at one in four stores they visited."}


def _cards(out):
    return [
        lambda: article_card(FACT, accent="#F5C518", out_dir=out),
        lambda: quote_card("It's a scam, plain and simple.", "Local shopper on TikTok", accent="#F5C518", out_dir=out),
        lambda: chapter_card(3, "When the plug says no", out_dir=out),
        lambda: kinetic_card("OHIO", ["One line.", "Two lines."], shown=1, chapter=2, accent="#F5C518", out_dir=out),
    ]


def test_cards_size_and_cache(tmp_path):
    out = tmp_path / "đồ hoạ"
    for make in _cards(out):
        p = make()
        assert p.parent == out and p.suffix == ".png" and len(p.stem) == 12
        assert Image.open(p).size == (1920, 1080)
        mtime = p.stat().st_mtime_ns
        assert make() == p
        assert p.stat().st_mtime_ns == mtime


def test_different_params_different_files(tmp_path):
    a = chapter_card(1, "One", out_dir=tmp_path)
    b = chapter_card(2, "One", out_dir=tmp_path)
    assert a != b


def test_article_card_long_quote_wraps(tmp_path):
    fact = {**FACT, "quote": ("Inspectors said the problem was widespread and persistent across the region. " * 6)[:400]}
    p = article_card(fact, accent="#F5C518", out_dir=tmp_path)
    assert p.is_file()
    size, lines = fit_text(fact["quote"], "segoeui.ttf", 900, 330, start=44, smallest=22)
    f = font("segoeui.ttf", size)
    assert all(f.getlength(line) <= 900 for line in lines)
    assert len(lines) * size * 1.35 <= 330 + 1


def test_chapter_card_number_words():
    assert chapter_kicker(3) == "CHAPTER THREE"
    assert chapter_kicker(12) == "CHAPTER TWELVE"
    assert chapter_kicker(13) == "CHAPTER 13"
    assert NUMBER_WORDS[1] == "ONE"


def test_unicode_and_missing_font(tmp_path):
    f = font("khong-co-phong-nay.ttf", 40)
    assert f.getlength("Kênh") > 0
    p = quote_card("Giá “không” đúng — thật sự", "Người mua · Texas", accent="#3BA3FF", out_dir=tmp_path)
    assert p.is_file()


def test_bad_accent_falls_back(tmp_path):
    assert kinetic_card("", ["A line."], shown=1, chapter=1, accent="nope", out_dir=tmp_path).is_file()
    assert graphics.hex_rgb("not a colour") == graphics.hex_rgb(graphics.DEFAULT_ACCENT)


def test_quote_card_drops_the_comma_left_from_the_article(tmp_path):
    """Câu trích giữa bài báo hay dính dấu phẩy cuối: trên thẻ đứng riêng thì thừa."""
    cut = graphics.quote_card("Our goal is accuracy in every store,", "CBS News", accent="#2dd4a0", out_dir=tmp_path)
    clean = graphics.quote_card("Our goal is accuracy in every store", "CBS News", accent="#2dd4a0", out_dir=tmp_path)
    asked = graphics.quote_card("Is it accurate?", "CBS News", accent="#2dd4a0", out_dir=tmp_path)
    plain = graphics.quote_card("Is it accurate", "CBS News", accent="#2dd4a0", out_dir=tmp_path)
    assert cut == clean and asked != plain


@pytest.mark.parametrize("claim, shown", [
    ("Demolition could begin as soon as December 2026, a September report said; check for a newer update before saying "
     "it has started.", "Demolition could begin as soon as December 2026, a September report said."),
    ("In a 2026 study, 12% of owners reported a charging failure, down from 14%. The narrator should say this is improving.",
     "In a 2026 study, 12% of owners reported a charging failure, down from 14%."),
    ("KEY NUMBER: at 20°F, EVs cost $36.19 less per 1,000 miles.", "At 20°F, EVs cost $36.19 less per 1,000 miles."),
    ("Class C malls are 72% occupied; the same page puts Class A malls at about 95%.",
     "Class C malls are 72% occupied; the same page puts Class A malls at about 95%."),
    ("Owners say the U.S. price fell 4.5% in St. Louis.", "Owners say the U.S. price fell 4.5% in St. Louis."),
    ("Do not say it has closed.", ""),
    ("A post had 640,500 likes. The outlet could not independently verify her account.",
     "A post had 640,500 likes. The outlet could not independently verify her account."),
    ("Returned items do not make their way to another consumer.", "Returned items do not make their way to another consumer."),
    ("Owners say that prices fell in May. Critics say it is early.", "Owners say that prices fell in May. Critics say it is early."),
    ("iSeeCars puts it at 57.2% in 2026.", "iSeeCars puts it at 57.2% in 2026."),
    ("Mailing costs $9.99. Recheck the store's own page on the day of the edit.", "Mailing costs $9.99."),
])
def test_article_card_never_shows_notes_meant_for_the_writer(claim, shown):
    assert graphics._article_params({**FACT, "claim": claim}, "#F5C518")["claim"] == shown
