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


def test_concurrent_read_while_replacing(tmp_path):
    """Windows: đọc đúng lúc file đang bị thay (os.replace) không được lỗi PermissionError."""
    import threading
    import time

    path = tmp_path / "state.json"
    write_json_atomic(path, {"n": 0})
    errors: list[BaseException] = []
    stop = time.monotonic() + 1.5

    def writer():
        n = 0
        while time.monotonic() < stop:
            n += 1
            try:
                write_json_atomic(path, {"n": n, "pad": "x" * 2000})
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)
                return

    def reader():
        while time.monotonic() < stop:
            try:
                assert "n" in read_json(path)
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)
                return
            time.sleep(0.005)  # giao diện hỏi ~1 lần/giây; ở đây dày hơn nhiều

    threads = [threading.Thread(target=writer)] + [threading.Thread(target=reader) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
