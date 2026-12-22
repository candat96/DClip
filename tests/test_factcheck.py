from __future__ import annotations

import zlib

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


def _pdf(*rows: str) -> bytes:
    """PDF một trang, mỗi dòng chữ một hàng, nội dung nén như PDF thật."""
    text = "BT /F1 12 Tf 14 TL 40 760 Td " + " ".join(f"({r}) Tj T*" for r in rows) + " ET"
    packed = zlib.compress(text.encode("ascii")).hex() + ">"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(packed)} /Filter [/ASCIIHexDecode /FlateDecode] >>\nstream\n{packed}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, at = b"%PDF-1.4\n", []
    for n, body in enumerate(objs, start=1):
        at.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n".encode("ascii")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{a:010d} 00000 n \n".encode() for a in at)
    return out + f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


def test_check_fact_reads_a_pdf_source(net):
    doc = _pdf("Shoppers were overcharged at 1 in 4 stores in-", "spected by the state in 2025, officials said.")
    net.get(URL).respond(200, content=doc, headers={"content-type": "application/pdf"})
    with httpx.Client() as http:
        assert check_fact(_fact(), http=http) == "da-kiem"
        assert check_fact(_fact("The company paid a record fine of nine million dollars last spring."), http=http) == "chua-khop"


def test_check_fact_unreadable_pdf_is_not_called_a_mismatch(net):
    net.get(URL).respond(200, content=b"%PDF-1.7 hong", headers={"content-type": "application/pdf"})
    with httpx.Client() as http:
        assert check_fact(_fact(), http=http) == "khong-mo-duoc"


def test_check_fact_opens_a_shared_source_once(net):
    route = net.get(URL).respond(200, html=f"<p>{QUOTE}</p>")
    pages: dict = {}
    with httpx.Client() as http:
        assert [check_fact(_fact(), http=http, pages=pages) for _ in range(3)] == ["da-kiem"] * 3
    assert route.call_count == 1
