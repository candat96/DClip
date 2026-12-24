"""Hàng việc: mỗi kênh chạy một việc một lúc (các kênh song song), dừng được, có nhật ký từng lượt."""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from dclip.errors import Stopped, UserError
from dclip.log import RunLog, get_logger

_log = get_logger("jobs")
UNEXPECTED = ("Lỗi không mong đợi trong DClip. Bấm thử lại một lần. Vẫn lỗi thì bấm 📦 Gói báo lỗi "
              "rồi gửi file đó cho người hỗ trợ.")


class StopFlag:
    def __init__(self) -> None:
        self._event = threading.Event()

    def set(self) -> None:
        self._event.set()

    def is_set(self) -> bool:
        return self._event.is_set()

    def raise_if_set(self) -> None:
        if self._event.is_set():
            raise Stopped()


@dataclass
class Job:
    key: str
    channel_id: str
    fn: Callable[[Job], object]
    log: RunLog
    title: str = ""
    status: str = "cho"  # cho | chay | xong | loi | da-dung
    error: str = ""
    started: float = 0.0
    ended: float = 0.0
    stop: StopFlag = field(default_factory=StopFlag)
    done: threading.Event = field(default_factory=threading.Event)

    def to_json(self) -> dict:
        return {"key": self.key, "title": self.title, "status": self.status, "error": self.error,
                "started": self.started, "ended": self.ended}


class Jobs:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._queues: dict[str, queue.Queue[Job]] = {}
        self._jobs: dict[str, Job] = {}

    def submit(self, channel_id: str, key: str, fn: Callable[[Job], object], *, log_path: Path | None = None,
               title: str = "") -> Job:
        with self._lock:
            old = self._jobs.get(key)
            if old is not None and old.status in ("cho", "chay"):
                return old
            job = Job(key=key, channel_id=channel_id, fn=fn, log=RunLog(log_path), title=title)
            self._jobs[key] = job
            q = self._queues.get(channel_id)
            if q is None:
                q = self._queues[channel_id] = queue.Queue()
                threading.Thread(target=self._worker, args=(q,), name=f"kenh-{channel_id}", daemon=True).start()
            q.put(job)
            return job

    def get(self, key: str) -> Job | None:
        with self._lock:
            return self._jobs.get(key)

    def running(self) -> list[Job]:
        with self._lock:
            return [j for j in self._jobs.values() if j.status in ("cho", "chay")]

    def stop(self, key: str) -> None:
        job = self.get(key)
        if job is not None:
            job.stop.set()

    def _worker(self, q: queue.Queue[Job]) -> None:
        while True:
            job = q.get()
            if job.stop.is_set():
                job.status = "da-dung"
                job.done.set()
                continue
            job.status, job.started = "chay", time.time()
            try:
                job.fn(job)
                job.status = "xong"
            except Stopped:
                job.status = "da-dung"
                job.log("Đã dừng theo yêu cầu.")
            except UserError as exc:
                job.status, job.error = "loi", str(exc)
                job.log(f"Lỗi: {exc}")
            except Exception:  # lỗi lạ: chi tiết chỉ vào file nhật ký app
                _log.exception("Việc %s lỗi", job.key)
                job.status, job.error = "loi", UNEXPECTED
                job.log(UNEXPECTED)
            finally:
                job.ended = time.time()
                job.done.set()
