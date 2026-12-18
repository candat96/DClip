"""Lời nhắc AI: mỗi file .md có phần `## system` và `## task`, chèn giá trị bằng {{tên}}."""

from __future__ import annotations

import re
from pathlib import Path

_DIR = Path(__file__).parent
_SLOT = re.compile(r"\{\{(\w+)\}\}")


def load(name: str) -> tuple[str, str]:
    text = (_DIR / f"{name}.md").read_text(encoding="utf-8")
    parts = re.split(r"^## (system|task)\s*$", text, flags=re.M)
    found = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}
    return found.get("system", ""), found.get("task", "")


def fill(text: str, **values: object) -> str:
    def sub(m: re.Match) -> str:
        key = m.group(1)
        if key not in values:
            raise KeyError(f"Thiếu giá trị {key} cho lời nhắc")
        return str(values[key])

    return _SLOT.sub(sub, text)
