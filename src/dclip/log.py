"""Nhật ký app (file theo ngày) và nhật ký từng lượt chạy bước."""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from pathlib import Path

_FORMAT = "%(asctime)s %(levelname)s [%(threadName)s] %(name)s: %(message)s"
TAIL = 500


def setup_logging(log_dir: Path, *, level: int = logging.INFO) -> Path:
    """Ghi nhật ký app vào `log_dir/app.log`."""
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / "app.log"
    root = logging.getLogger("dclip")
    if not any(isinstance(h, logging.FileHandler) for h in root.handlers):
        handler = logging.FileHandler(path, encoding="utf-8")
        handler.setFormatter(logging.Formatter(_FORMAT))
        root.addHandler(handler)
    root.setLevel(level)
    return path


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name if name.startswith("dclip") else f"dclip.{name}")


class RunLog:
    """Nhật ký một lượt chạy: gọi như hàm `log("câu")`, ghi kèm giờ vào file và giữ 500 dòng cuối."""

    def __init__(self, path: Path | None):
        self.path = Path(path) if path else None
        self._tail: deque[str] = deque(maxlen=TAIL)
        self._lock = threading.Lock()
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, message: str) -> None:
        line = f"{time.strftime('%H:%M:%S')} {message}"
        with self._lock:
            self._tail.append(line)
            if self.path:
                with open(self.path, "a", encoding="utf-8") as fh:
                    fh.write(line + "\n")

    def lines(self) -> list[str]:
        with self._lock:
            return list(self._tail)
