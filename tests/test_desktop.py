"""Cửa sổ app (`desktop.py`): chọn trình duyệt, vòng đời máy chủ, biểu tượng, lối tắt; chặn trang lạ.

Phỏng theo tests/test_desktop.py của DVideoPro (D:\\Tools, commit c313984).
"""

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from dclip import desktop
from dclip.jobs import Jobs
from dclip.web import create_app


def _exe(folder: Path, *parts: str) -> Path:
    path = folder.joinpath(*parts)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"")
    return path


# ---------- trình duyệt, lệnh mở cửa sổ, chỗ để ----------


def test_find_browser_prefers_chrome_over_edge(tmp_path):
    chrome = _exe(tmp_path / "pf", "Google", "Chrome", "Application", "chrome.exe")
    _exe(tmp_path / "x86", "Microsoft", "Edge", "Application", "msedge.exe")
    environ = {"ProgramFiles": str(tmp_path / "pf"), "ProgramFiles(x86)": str(tmp_path / "x86")}
    assert desktop.find_browser(environ=environ, which=lambda _: None) == chrome


def test_find_browser_uses_edge_when_chrome_is_missing(tmp_path):
    edge = _exe(tmp_path / "x86", "Microsoft", "Edge", "Application", "msedge.exe")
    assert desktop.find_browser(environ={"ProgramFiles(x86)": str(tmp_path / "x86")}, which=lambda _: None) == edge


def test_find_browser_none(tmp_path):
    assert desktop.find_browser(environ={"ProgramFiles": str(tmp_path)}, which=lambda _: None) is None


def test_window_command_and_profile(tmp_path):
    env = {"LOCALAPPDATA": str(tmp_path)}
    assert desktop.profile_dir(env, Path("C:/g/chrome.exe")) == tmp_path / "DClip" / "cua-so-chrome"
    assert desktop.profile_dir(env, Path("C:/e/msedge.exe")) == tmp_path / "DClip" / "cua-so"
    assert desktop.log_path(env) == tmp_path / "DClip" / "dclip.log"
    command = desktop.window_command(Path("C:/edge/msedge.exe"), "http://127.0.0.1:8790/", tmp_path / "p")
    assert "--app=http://127.0.0.1:8790/" in command and f"--user-data-dir={tmp_path / 'p'}" in command


# ---------- máy chủ biết cửa sổ còn mở; chỉ máy này gọi được ----------


def test_ping_and_bye(cfg):
    app = create_app(cfg)
    client = TestClient(app, base_url="http://127.0.0.1:8790")
    assert client.post("/app/ping").json()["app"] == "DClip"
    assert client.get("/app/ping").json()["app"] == "DClip"
    assert client.post("/app/bye").status_code == 204
    assert app.state.last_bye >= app.state.last_ping
    assert desktop.jobs_busy(app) is False


def test_other_hosts_and_foreign_pages_refused(cfg):
    app = create_app(cfg)
    bad_host = TestClient(app, base_url="http://evil.example")
    out = bad_host.get("/api/channels")
    assert out.status_code == 403 and "chính máy" in out.json()["error"]
    local = TestClient(app, base_url="http://localhost:8790")
    assert local.get("/api/channels", headers={"Origin": "https://evil.example"}).status_code == 403
    assert local.get("/api/channels", headers={"Origin": "http://127.0.0.1:8790"}).status_code == 200


def test_jobs_busy_while_a_job_runs(cfg, tmp_path):
    jobs = Jobs()
    app = create_app(cfg, jobs=jobs)
    gate = threading.Event()
    job = jobs.submit("c1", "c1/v1", lambda j: gate.wait(5), log_path=tmp_path / "log.txt", title="t")
    assert desktop.jobs_busy(app) is True
    gate.set()
    job.done.wait(5)
    assert desktop.jobs_busy(app) is False


# ---------- vòng đời ----------


class FakeState:
    def __init__(self):
        self.last_ping = 0.0
        self.last_bye = -1e9


class FakeApp:
    def __init__(self):
        self.state = FakeState()


class FakeServer:
    def __init__(self):
        self.started = None
        self.stopped = False

    def start(self, app, host, port):
        self.started = (app, host, port)

    def stop(self):
        self.stopped = True


class FakeProcess:
    def __init__(self, alive_polls):
        self.left = alive_polls

    def poll(self):
        if self.left > 0:
            self.left -= 1
            return None
        return 0


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def _run(tmp_path, **over):
    args = dict(port=8790, browser=Path("edge.exe"), open_url=lambda url: None, probe=lambda port: False,
                focus=lambda: False, busy=lambda a: False, notify=lambda text: None,
                environ={"LOCALAPPDATA": str(tmp_path)}, code=lambda: "same", running_code=lambda port: "same",
                ask_quit=lambda port: False)
    args.update(over)
    return desktop.run_app(tmp_path, **args)


def test_closing_the_window_stops_the_server(tmp_path):
    process, app, server, clock = FakeProcess(10), FakeApp(), FakeServer(), Clock()
    launched = []

    def sleep(seconds):
        clock.sleep(seconds)
        if process.left == 0 and app.state.last_bye < 0:
            app.state.last_bye = clock()

    code = _run(tmp_path, make_app=lambda: app, server=server, launch=lambda cmd: launched.append(cmd) or process,
                listening=lambda port: server.started is not None, clock=clock, sleep=sleep)
    assert code == 0
    assert server.started[1:] == ("127.0.0.1", 8790)
    assert len(launched) == 1 and any(a.startswith("--app=file:") and a.endswith("port=8790") for a in launched[0])
    assert server.stopped and clock() - 1000.0 < 60


def test_running_jobs_keep_the_server_alive(tmp_path):
    process, app, server, clock = FakeProcess(2), FakeApp(), FakeServer(), Clock()
    remaining = {"busy": 30}

    def busy(_app):
        remaining["busy"] -= 1
        return remaining["busy"] > 0

    def sleep(seconds):
        clock.sleep(seconds)
        if app.state.last_bye < 0:
            app.state.last_bye = clock()

    assert _run(tmp_path, make_app=lambda: app, server=server, launch=lambda cmd: process, busy=busy,
                listening=lambda port: server.started is not None, clock=clock, sleep=sleep) == 0
    assert remaining["busy"] <= 0 and server.stopped


def test_second_launch_focuses_the_open_window(tmp_path):
    server, focused = FakeServer(), []
    code = _run(tmp_path, make_app=FakeApp, server=server, listening=lambda port: True, probe=lambda port: True,
                focus=lambda: focused.append(True) or True, clock=Clock(), sleep=lambda s: None,
                launch=lambda cmd: (_ for _ in ()).throw(AssertionError("không mở cửa sổ thứ hai")))
    assert code == 0 and focused == [True] and server.started is None


def test_port_used_by_another_program_is_skipped(tmp_path):
    process, app, server, clock = FakeProcess(0), FakeApp(), FakeServer(), Clock()

    def sleep(seconds):
        clock.sleep(seconds)
        if app.state.last_bye < 0:
            app.state.last_bye = clock()

    _run(tmp_path, make_app=lambda: app, server=server, launch=lambda cmd: process, clock=clock, sleep=sleep,
         listening=lambda port: port == 8790 or (server.started is not None and port == server.started[2]))
    assert server.started[2] == 8791


def test_all_ports_busy_reported_in_vietnamese(tmp_path):
    messages = []
    code = _run(tmp_path, make_app=FakeApp, server=FakeServer(), listening=lambda port: True, clock=Clock(),
                sleep=lambda s: None, launch=lambda cmd: None, notify=messages.append)
    assert code == 1 and "Không tìm được cổng trống" in messages[0]


def test_server_that_never_comes_up_is_reported(tmp_path):
    messages, server, clock = [], FakeServer(), Clock()
    code = _run(tmp_path, make_app=FakeApp, server=server, launch=lambda cmd: FakeProcess(0),
                listening=lambda port: False, clock=clock, sleep=clock.sleep, notify=messages.append)
    assert code == 1 and "không khởi động" in messages[0].lower() and server.stopped


def test_without_browser_the_default_browser_is_used(tmp_path):
    app, server, clock, opened = FakeApp(), FakeServer(), Clock(), []

    def sleep(seconds):
        clock.sleep(seconds)
        if app.state.last_bye < 0:
            app.state.last_bye = clock()

    assert _run(tmp_path, make_app=lambda: app, server=server, browser=None, open_url=opened.append,
                launch=lambda cmd: (_ for _ in ()).throw(AssertionError("không có trình duyệt app")),
                listening=lambda port: server.started is not None, clock=clock, sleep=sleep) == 0
    assert opened == ["http://127.0.0.1:8790/"] and server.stopped


# ---------- biểu tượng và lối tắt ----------


def test_icon_drawn(tmp_path):
    ico = desktop.write_icon(tmp_path / "dclip.ico")
    with Image.open(ico) as picture:
        assert picture.size[0] >= 32


def test_shortcut_script(tmp_path):
    script = desktop.shortcut_script(target=Path("E:/DClip/.venv/Scripts/pythonw.exe"),
                                     arguments='-m dclip app --root "E:\\DClip"', workdir=Path("E:/O'Neil"),
                                     icon=Path("E:/DClip/dclip.ico"))
    assert "GetFolderPath('Desktop')" in script and "GetFolderPath('Programs')" in script
    assert "DClip.lnk" in script and "-m dclip app" in script and "O''Neil" in script


def test_create_shortcuts_runs_powershell(tmp_path):
    calls = []

    class Done:
        returncode, stdout, stderr = 0, "", ""

    desktop.create_shortcuts(tmp_path, python=tmp_path / "python.exe", run=lambda cmd, **kw: calls.append(cmd) or Done())
    assert (tmp_path / "dclip.ico").is_file()
    assert calls[0][0].lower().startswith("powershell") and any("pythonw.exe" in part for part in calls[0])


def test_app_command_logs_unexpected_errors(tmp_path, monkeypatch):
    from dclip import __main__ as entry

    def boom(root, **kw):
        raise RuntimeError("hỏng bất ngờ")

    shown = []
    monkeypatch.setattr(desktop, "run_app", boom)
    monkeypatch.setattr(desktop, "message_box", shown.append)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "lad"))
    assert entry.main(["app", "--root", str(tmp_path)]) == 1
    log = (tmp_path / "lad" / "DClip" / "dclip.log").read_text(encoding="utf-8")
    assert "RuntimeError: hỏng bất ngờ" in log
    assert shown and "dclip.log" in shown[0]


# ---------- mở lại luôn chạy code mới nhất ----------


def test_code_stamp_changes_when_code_changes(tmp_path):
    (tmp_path / "a.py").write_text("x = 1", encoding="utf-8")
    first = desktop.code_stamp(tmp_path)
    assert first == desktop.code_stamp(tmp_path)
    (tmp_path / "a.py").write_text("x = 22", encoding="utf-8")
    assert desktop.code_stamp(tmp_path) != first
    assert len(desktop.code_stamp()) >= 8  # mặc định: code của chính gói dclip


def test_ping_reports_code_and_quit(cfg):
    app = create_app(cfg)
    client = TestClient(app, base_url="http://127.0.0.1:8790")
    assert client.get("/app/ping").json()["code"] == app.state.code == desktop.code_stamp()
    assert getattr(app.state, "quit", False) is False
    assert client.post("/app/quit").status_code == 204
    assert app.state.quit is True


def test_old_code_is_replaced_on_the_same_port(tmp_path):
    server, focused, quits = FakeServer(), [], []
    old_alive = {"on": True}

    def listening(port):
        if port == 8790 and old_alive["on"]:
            return True
        return server.started is not None and port == server.started[2]

    def ask_quit(port):
        quits.append(port)
        old_alive["on"] = False
        return True

    app = FakeApp()
    app.state.quit = True  # để vòng chờ kết thúc ngay trong test
    code = _run(tmp_path, make_app=lambda: app, server=server, listening=listening, probe=lambda port: True,
                code=lambda: "new", running_code=lambda port: "old", ask_quit=ask_quit,
                focus=lambda: focused.append(True) or True, clock=Clock(), sleep=lambda s: None,
                launch=lambda cmd: (_ for _ in ()).throw(AssertionError("cửa sổ cũ tự tải lại, không mở thêm")))
    assert code == 0 and quits == [8790]
    assert server.started[2] == 8790 and focused == [True] and server.stopped


def test_old_code_kept_while_it_is_busy(tmp_path):
    server, focused = FakeServer(), []
    code = _run(tmp_path, make_app=FakeApp, server=server, listening=lambda port: True, probe=lambda port: True,
                code=lambda: "new", running_code=lambda port: "old", ask_quit=lambda port: False,
                focus=lambda: focused.append(True) or True, clock=Clock(), sleep=lambda s: None,
                launch=lambda cmd: None)
    assert code == 0 and focused == [True] and server.started is None


def test_quit_request_stops_the_server_even_with_the_window_open(tmp_path):
    process, app, server, clock = FakeProcess(10_000), FakeApp(), FakeServer(), Clock()

    def sleep(seconds):
        clock.sleep(seconds)
        if clock() > 1005:
            app.state.quit = True

    code = _run(tmp_path, make_app=lambda: app, server=server, launch=lambda cmd: process,
                listening=lambda port: server.started is not None, clock=clock, sleep=sleep)
    assert code == 0 and server.stopped and clock() < 1010


def test_quiet_window_is_not_closed():
    """Cửa sổ bị che hay thu nhỏ lâu: trình duyệt ngừng nhắn vài phút. Chỉ tắt khi cửa sổ báo đóng (bye) hoặc im rất lâu."""
    from types import SimpleNamespace

    st = SimpleNamespace(last_ping=1000.0, last_bye=0.0)
    assert desktop._window_still_open(st, 1000.0 + 10 * 60)  # im 10 phút: vẫn mở
    assert not desktop._window_still_open(st, 1000.0 + desktop.PING_GRACE + 1)
    assert desktop.PING_GRACE >= 30 * 60
    st.last_bye = 1500.0  # đóng cửa sổ thật: tắt sau BYE_GRACE
    assert desktop._window_still_open(st, 1500.0 + 1)
    assert not desktop._window_still_open(st, 1500.0 + desktop.BYE_GRACE + 1)


# ---------- mở lại mượt, luôn code mới ----------


def test_closed_port_is_checked_fast():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    start = time.perf_counter()
    assert desktop.is_listening(port) is False
    assert time.perf_counter() - start < 0.2


def test_window_shows_a_loading_page_before_the_server_is_up(tmp_path):
    process, app, server, clock = FakeProcess(0), FakeApp(), FakeServer(), Clock()
    order = []

    def make_app():
        order.append("server")
        return app

    def sleep(seconds):
        clock.sleep(seconds)
        if app.state.last_bye < 0:
            app.state.last_bye = clock()

    _run(tmp_path, make_app=make_app, server=server, launch=lambda cmd: order.append(cmd) or process,
         listening=lambda port: server.started is not None, clock=clock, sleep=sleep)
    assert isinstance(order[0], list) and order[1] == "server"
    page = [a for a in order[0] if a.startswith("--app=")][0]
    assert page.startswith("--app=file:") and "port=8790" in page
    html = (tmp_path / "DClip" / "dang-mo.html").read_text(encoding="utf-8")
    assert "Đang mở DClip" in html and "<title>DClip</title>" in html


def test_reopen_while_the_old_server_is_closing_starts_a_fresh_one(tmp_path):
    server, quits = FakeServer(), []
    old = {"on": True}

    def listening(port):
        return old["on"] if port == 8790 and old["on"] else server.started is not None and port == server.started[2]

    def ask_quit(port):
        quits.append(port)
        old["on"] = False
        return True

    process, app, clock = FakeProcess(0), FakeApp(), Clock()

    def sleep(seconds):
        clock.sleep(seconds)
        if server.started and app.state.last_bye < 0:
            app.state.last_bye = clock()

    launched = []
    code = _run(tmp_path, make_app=lambda: app, server=server, listening=listening, probe=lambda port: True,
                running_code=lambda port: "", ask_quit=ask_quit, clock=clock, sleep=sleep,
                launch=lambda cmd: launched.append(cmd) or process)
    assert code == 0 and quits == [8790] and server.started[2] == 8790 and len(launched) == 1


def test_busy_old_server_updates_itself_once_idle_with_the_window_open(tmp_path):
    process, app, server, clock = FakeProcess(10_000), FakeApp(), FakeServer(), Clock()
    app.state.update_after = True
    left = {"busy": 5}
    relaunched = []

    def busy(_app):
        left["busy"] -= 1
        return left["busy"] > 0

    code = _run(tmp_path, make_app=lambda: app, server=server, launch=lambda cmd: process, busy=busy,
                listening=lambda port: server.started is not None, clock=clock, sleep=clock.sleep,
                relaunch=lambda: relaunched.append(True))
    assert code == 0 and relaunched == [True] and server.stopped and app.state.closing is True


def test_second_click_while_starting_waits_instead_of_starting_twice(tmp_path):
    held = desktop.startup_lock({"LOCALAPPDATA": str(tmp_path)})
    assert held is not None
    assert desktop.startup_lock({"LOCALAPPDATA": str(tmp_path)}) is None
    server, focused, waited = FakeServer(), [], []

    def sleep(seconds):
        waited.append(seconds)
        held.release()

    code = _run(tmp_path, make_app=FakeApp, server=server, listening=lambda port: True, probe=lambda port: True,
                focus=lambda: focused.append(True) or True, clock=Clock(), sleep=sleep,
                launch=lambda cmd: (_ for _ in ()).throw(AssertionError("không bật DClip thứ hai")))
    assert code == 0 and waited and focused == [True] and server.started is None


def test_quit_while_busy_is_remembered_and_shown_to_the_window(cfg, tmp_path):
    jobs = Jobs()
    app = create_app(cfg, jobs=jobs)
    client = TestClient(app, base_url="http://127.0.0.1:8790")
    gate = threading.Event()
    job = jobs.submit("c1", "c1/v1", lambda j: gate.wait(5), log_path=tmp_path / "log.txt", title="t")
    out = client.post("/app/quit")
    assert out.status_code == 202 and app.state.update_after is True and app.state.quit is False
    assert client.post("/app/ping").json()["update_pending"] is True
    gate.set()
    job.done.wait(5)


def test_closing_server_reports_no_code_so_the_next_launch_replaces_it(cfg):
    app = create_app(cfg)
    client = TestClient(app, base_url="http://127.0.0.1:8790")
    app.state.closing = True
    before = app.state.last_ping
    assert client.get("/app/ping").json()["code"] == ""
    assert app.state.last_ping == before


def test_downloads_and_searches_count_as_busy(cfg):
    from dclip import fetch

    app = create_app(cfg)
    f = app.state.dclip.fetcher
    assert desktop.jobs_busy(app) is False
    f.items["x"] = [{"status": "dang-tai"}]
    assert f.busy() and desktop.jobs_busy(app) is True
    f.items["x"] = [{"status": "xong"}]
    f.searching[("x", "s1")] = {"status": "dang-tim"}
    assert desktop.jobs_busy(app) is True
    f.searching.clear()
    assert isinstance(f, fetch.Fetcher) and desktop.jobs_busy(app) is False
