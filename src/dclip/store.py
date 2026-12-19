"""Đọc/ghi JSON nguyên tử, tạo slug, băm file."""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import unicodedata
from pathlib import Path
from typing import Any


_TRIES = 40
_WAIT = 0.025


def _retry(fn):
    """Windows: file đang bị luồng khác thay (os.replace) hay đang mở thì báo PermissionError trong chốc lát; thử lại."""
    import time

    for attempt in range(_TRIES):
        try:
            return fn()
        except PermissionError:
            if attempt == _TRIES - 1:
                raise
            time.sleep(_WAIT)
    return None


def read_json(path: Path, default: Any = None) -> Any:
    """Đọc JSON UTF-8. File không có → `default`. File hỏng → ValueError."""
    try:
        text = _retry(lambda: Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    return json.loads(text)


def write_json_atomic(path: Path, data: Any) -> None:
    """Ghi JSON vào `path.tmp` rồi thay file thật, để không bao giờ còn file ghi dở."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    _retry(lambda: os.replace(tmp, path))


def write_bytes_atomic(path: Path, data: bytes) -> None:
    """Như write_json_atomic nhưng cho dữ liệu nhị phân (file giọng)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    tmp.write_bytes(data)
    _retry(lambda: os.replace(tmp, path))


def write_text_atomic(path: Path, text: str) -> None:
    """Như write_json_atomic nhưng cho văn bản."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    _retry(lambda: os.replace(tmp, path))


def slugify(text: str, limit: int = 48) -> str:
    """Chuỗi chữ thường không dấu nối bằng '-', dài tối đa `limit`. Rỗng → 'khong-ten'."""
    text = (text or "").replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"['’`]", "", text.lower())
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    if len(text) > limit:
        cut = text[:limit]
        text = cut.rsplit("-", 1)[0] if "-" in cut else cut
    return text.strip("-") or "khong-ten"


def sha1_file(path: Path) -> str:
    """SHA-1 của nội dung file."""
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def sha1_text(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def set_aside(path: Path, trash: Path) -> Path:
    """Chuyển file/thư mục vào thùng rác của kênh (không xoá hẳn), tên kèm giờ để không đè nhau."""
    import shutil
    import time

    trash.mkdir(parents=True, exist_ok=True)
    target = trash / f"{time.strftime('%Y%m%d-%H%M%S')}-{path.name}"
    n = 1
    while target.exists():
        n += 1
        target = trash / f"{time.strftime('%Y%m%d-%H%M%S')}-{n}-{path.name}"
    shutil.move(str(path), str(target))
    return target
