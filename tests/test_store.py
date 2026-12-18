from __future__ import annotations

from dclip.store import read_json, sha1_file, slugify, write_json_atomic


def test_write_json_atomic_unicode_path(tmp_path):
    path = tmp_path / "Dữ liệu có dấu" / "a b.json"
    data = {"tên": "Kênh mẫu", "số": [1, 2.5], "câu": "“nháy cong”"}
    write_json_atomic(path, data)
    assert read_json(path) == data
    assert "Kênh mẫu" in path.read_text(encoding="utf-8")
    assert not list(path.parent.glob("*.tmp"))


def test_read_json_missing_returns_default(tmp_path):
    assert read_json(tmp_path / "khong-co.json", {"x": 1}) == {"x": 1}


def test_slugify():
    assert slugify("Walmart's NEW Price Tags — 2027!") == "walmarts-new-price-tags-2027"
    assert slugify("Kênh Mẫu") == "kenh-mau"
    assert slugify("Đường đi") == "duong-di"
    assert slugify("!!!") == "khong-ten"
    assert len(slugify("a" * 30 + " " + "b" * 30, limit=40)) <= 40


def test_sha1_file(tmp_path):
    p = tmp_path / "x.bin"
    p.write_bytes(b"abc")
    assert sha1_file(p) == "a9993e364706816aba3e25717850c26c9cd0d89d"
