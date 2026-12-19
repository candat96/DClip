"""Dấu của code đang chạy: đổi khi có file .py nào của gói dclip được sửa, thêm hay xoá."""

from __future__ import annotations

import hashlib
from pathlib import Path

PACKAGE = Path(__file__).parent


def code_stamp(folder: Path | None = None) -> str:
    folder = Path(folder or PACKAGE)
    h = hashlib.sha1()
    for path in sorted(folder.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        st = path.stat()
        h.update(f"{path.relative_to(folder).as_posix()}|{st.st_mtime_ns}|{st.st_size}\n".encode())
    return h.hexdigest()[:12]
