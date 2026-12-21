from __future__ import annotations

from fastapi.testclient import TestClient
from PIL import Image

from dclip import brand
from dclip.channels import create_channel
from dclip.web import create_app


def test_initials():
    assert brand.initials("Front Porch Report") == "FPR"
    assert brand.initials("kênh") == "K"


def test_render_makes_youtube_sizes(cfg):
    ch = create_channel(cfg, "Front Porch Report")
    paths = brand.render(ch, "The stories Americans are filming this week.")
    assert Image.open(paths["avatar"]).size == (800, 800)
    assert Image.open(paths["banner"]).size == (2560, 1440)
    mark = Image.open(paths["watermark"])
    assert mark.size == (150, 150) and mark.mode == "RGBA" and mark.getpixel((0, 0))[3] == 0  # góc trong suốt


def test_brand_page_api(cfg):
    with TestClient(create_app(cfg), base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Front Porch Report"}).json()
        base = f"/api/channels/{ch['id']}/brand"
        assert c.get(base).json()["files"] == {}
        c.put(base, json={"tagline": "Real people. Real bills.", "handle": "@FrontPorchReport"})
        out = c.post(f"{base}/render").json()
        assert set(out["files"]) == {"avatar", "banner", "watermark"} and out["text"]["handle"] == "@FrontPorchReport"
        img = c.get(out["files"]["avatar"])
        assert img.status_code == 200 and img.headers["content-type"] == "image/png"
        assert c.get(f"{base}/file/..%2Fchannel.json").status_code == 404


def test_brand_file_refuses_other_names(cfg):
    with TestClient(create_app(cfg), base_url="http://127.0.0.1") as c:
        ch = c.post("/api/channels", json={"name": "Kênh"}).json()
        assert c.get(f"/api/channels/{ch['id']}/brand/file/channel.json").status_code == 404
        assert c.get(f"/api/channels/{ch['id']}/brand/file/anh-bia.png").status_code == 404  # chưa vẽ
