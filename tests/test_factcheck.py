from __future__ import annotations

import httpx

from dclip.factcheck import check_fact

URL = "https://news.example.com/a"
QUOTE = "Shoppers were overcharged at 1 in 4 stores inspected by the state in 2025, officials said."


def _fact(quote=QUOTE):
    return {"id": "f1", "claim": "c", "source_name": "News", "url": URL, "date": "2025-06-03", "quote": quote}


def test_check_fact_found(net):
    page = ("<html><head><script>var x=1;</script></head><body><p>Intro.</p><p>Shoppers were&nbsp;overcharged "
            "at 1 in 4 stores <b>inspected</b> by the state in 2025, officials said.</p></body></html>")
    net.get(URL).respond(200, html=page)
    with httpx.Client() as http:
        assert check_fact(_fact(), http=http) == "da-kiem"


def test_check_fact_curly_quotes_and_dashes(net):
    net.get(URL).respond(200, html="<p>He said: \u201cIt\u2019s a scam \u2014 plain and simple.\u201d</p>")
    with httpx.Client() as http:
        assert check_fact(_fact("\"It's a scam - plain and simple.\""), http=http) == "da-kiem"


def test_check_fact_partial_words_in_order(net):
    words = QUOTE.split()
    near = list(words)
    near[3] = "billed"  # khác 2 từ trên 16
    near[9] = "audited"
    filler = "lorem ipsum dolor sit amet " * 50
    net.get(URL).respond(200, html=f"<p>{filler}</p><p>{' '.join(near)}</p><p>{filler}</p>")
    with httpx.Client() as http:
        assert check_fact(_fact(), http=http) == "da-kiem"


def test_check_fact_mostly_missing(net):
    words = QUOTE.split()
    partial = " ".join(words[:6]) + " and then the article talks about something else entirely now."
    net.get(URL).respond(200, html=f"<p>{partial}</p>")
    with httpx.Client() as http:
        assert check_fact(_fact(), http=http) == "chua-khop"


def test_check_fact_http_error(net):
    net.get(URL).respond(404)
    with httpx.Client() as http:
        assert check_fact(_fact(), http=http) == "khong-mo-duoc"


def test_check_fact_timeout(net):
    net.get(URL).mock(side_effect=httpx.ConnectTimeout("timeout"))
    with httpx.Client() as http:
        assert check_fact(_fact(), http=http) == "khong-mo-duoc"


def test_check_fact_no_url():
    with httpx.Client() as http:
        assert check_fact({**_fact(), "url": ""}, http=http) == "khong-mo-duoc"
