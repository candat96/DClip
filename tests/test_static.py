from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dclip.web import STATIC, create_app

PAGES = ["app.js", "style.css", "pages/videos.js", "pages/video.js", "pages/outline.js", "pages/clips.js",
         "pages/edit.js", "pages/voice.js", "pages/capcut.js", "pages/channels.js", "pages/settings.js"]


@pytest.fixture
def client(cfg):
    with TestClient(create_app(cfg), base_url="http://127.0.0.1") as c:
        yield c


def test_every_page_file_served(client):
    for name in PAGES:
        r = client.get(f"/static/{name}")
        assert r.status_code == 200, name
        assert len(r.text) > 100, name


def test_index_references_exist(client):
    html = client.get("/").text
    refs = re.findall(r'(?:src|href)="/static/([^"?]+)', html)
    assert "app.js" in refs and "style.css" in refs
    for ref in refs:
        assert (STATIC / ref).is_file(), ref


def test_js_imports_resolve():
    for js in STATIC.rglob("*.js"):
        text = js.read_text(encoding="utf-8")
        for target in re.findall(r'''^\s*import\s+[^'"]*['"](\.{1,2}/[^'"]+)['"]''', text, flags=re.M):
            assert (js.parent / target).resolve().is_file(), f"{js.name} → {target}"


def test_ui_text_is_vietnamese():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'lang="vi"' in html
    for word in ("Video", "Kênh", "Cài đặt"):
        assert word in html


def test_fake_mode_banner(cfg):
    from dclip.fake import fakes

    with TestClient(create_app(cfg, fakes=fakes(cfg)), base_url="http://127.0.0.1") as c:
        assert c.get("/api/settings").json()["fake"] is True
