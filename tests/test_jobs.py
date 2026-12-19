from __future__ import annotations

import threading
import time

from dclip.errors import Stopped, UserError
from dclip.jobs import Jobs, StopFlag


def _wait(job, timeout=10):
    assert job.done.wait(timeout), "việc chưa xong"


def test_jobs_one_at_a_time_per_channel(tmp_path):
    jobs = Jobs()
    spans = {}

    def work(name):
        def fn(job):
            spans[name] = [time.monotonic()]
            time.sleep(0.2)
            spans[name].append(time.monotonic())
        return fn

    a = jobs.submit("kenh1", "v1", work("a"))
    b = jobs.submit("kenh1", "v2", work("b"))
    c = jobs.submit("kenh2", "v3", work("c"))
    for j in (a, b, c):
        _wait(j)
    assert spans["b"][0] >= spans["a"][1] - 1e-3  # cùng kênh: nối tiếp
    assert spans["c"][0] < spans["a"][1]  # khác kênh: song song
    assert a.status == b.status == c.status == "xong"


def test_jobs_same_key_not_added_twice():
    jobs = Jobs()
    gate = threading.Event()
    first = jobs.submit("k", "v", lambda job: gate.wait(5))
    again = jobs.submit("k", "v", lambda job: None)
    assert again is first
    gate.set()
    _wait(first)
    third = jobs.submit("k", "v", lambda job: None)
    assert third is not first
    _wait(third)


def test_jobs_stop_running_job():
    jobs = Jobs()
    started = threading.Event()

    def fn(job):
        started.set()
        for _ in range(100):
            job.stop.raise_if_set()
            time.sleep(0.02)

    job = jobs.submit("k", "v", fn)
    started.wait(5)
    jobs.stop("v")
    _wait(job)
    assert job.status == "da-dung"


def test_jobs_stop_waiting_job_never_runs():
    jobs = Jobs()
    gate = threading.Event()
    ran = []
    first = jobs.submit("k", "v1", lambda job: gate.wait(5))
    second = jobs.submit("k", "v2", lambda job: ran.append(1))
    jobs.stop("v2")
    gate.set()
    _wait(first)
    _wait(second)
    assert second.status == "da-dung" and ran == []


def test_jobs_errors(tmp_path):
    jobs = Jobs()

    def user(job):
        raise UserError("Thiếu khoá ai33.")

    def boom(job):
        raise RuntimeError("traceback bí mật")

    a = jobs.submit("k", "a", user, log_path=tmp_path / "a.log")
    b = jobs.submit("k", "b", boom, log_path=tmp_path / "b.log")
    _wait(a)
    _wait(b)
    assert a.status == "loi" and a.error == "Thiếu khoá ai33."
    assert b.status == "loi" and "Lỗi không mong đợi" in b.error and "bí mật" not in b.error
    assert any("Thiếu khoá" in line for line in a.log.lines())


def test_stop_flag():
    f = StopFlag()
    f.raise_if_set()
    f.set()
    try:
        f.raise_if_set()
    except Stopped:
        pass
    else:
        raise AssertionError("phải dừng")
