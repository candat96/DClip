"""Cửa sổ app: mở DClip trong một cửa sổ riêng thay vì một thẻ trình duyệt.

Chép từ DVideoPro `src/dungphim/desktop.py` (D:\\Tools, commit c313984), đổi tên, chỗ để và cách xem việc đang chạy.

Cửa sổ là Google Chrome (máy không có Chrome thì Microsoft Edge) ở chế độ ứng dụng (`--app=`), dùng hồ sơ riêng
trong %LOCALAPPDATA%\\DClip (cua-so-chrome, hoặc cua-so với Edge) nên không lẫn với trình duyệt bạn đang dùng.
Máy chủ chạy ngầm trong cùng tiến trình và tắt khi cửa sổ đóng; còn việc đang chạy thì chờ việc xong rồi mới tắt.
Mở lần thứ hai khi đã có cửa sổ thì chỉ đưa cửa sổ đó lên trước.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageDraw

from dclip.codestamp import code_stamp
from dclip.errors import UserError

APP_TITLE = "DClip"  # tiêu đề cửa sổ, đúng bằng <title> của trang
HOST = "127.0.0.1"
PORT_TRIES = 10  # cổng mặc định bận vì chương trình khác: thử thêm chừng này cổng kế tiếp
STARTUP_TIMEOUT = 30.0  # giây chờ máy chủ lên
BYE_GRACE = 8.0  # cửa sổ báo đóng: chờ chừng này giây xem có cửa sổ nào khác còn nhắn không
# Không nghe cửa sổ nhắn trong chừng này giây thì coi như đã đóng. Để dài: cửa sổ bị che hay thu nhỏ lâu thì Chrome
# ngừng chạy trang (đóng băng), không nhắn nữa. Đóng cửa sổ thật thì trang báo "bye" và DClip tắt sau BYE_GRACE.
PING_GRACE = 30 * 60.0
ICON_NAME = "dclip.ico"
SHORTCUT_NAME = "DClip.lnk"

_AUTO = object()


# ---------- chỗ để của ứng dụng ----------


def _app_data(environ=None) -> Path:
    environ = os.environ if environ is None else environ
    base = environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "DClip"


def profile_dir(environ=None, browser: Path | None = None) -> Path:
    """Hồ sơ riêng của cửa sổ DClip (cookie, bộ nhớ đệm), tách khỏi trình duyệt của bạn.

    Chrome và Edge không dùng chung được một hồ sơ, nên Chrome có thư mục riêng.
    """
    is_chrome = browser is not None and Path(browser).name.lower() == "chrome.exe"
    return _app_data(environ) / ("cua-so-chrome" if is_chrome else "cua-so")


def log_path(environ=None) -> Path:
    """Nhật ký của bản desktop: chạy không có cửa sổ lệnh nên lỗi được ghi vào đây."""
    return _app_data(environ) / "dclip.log"


# ---------- trình duyệt mở cửa sổ: Chrome, không có thì Edge ----------


def find_edge(environ=None, which=shutil.which) -> Path | None:
    """msedge.exe ở chỗ bộ cài của Microsoft đặt, hoặc trên PATH."""
    environ = os.environ if environ is None else environ
    for variable in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = environ.get(variable)
        if not base:
            continue
        candidate = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        if candidate.is_file():
            return candidate
    found = which("msedge")
    return Path(found) if found else None


def find_chrome(environ=None, which=shutil.which) -> Path | None:
    """chrome.exe ở chỗ bộ cài của Google đặt (cho mọi người dùng hoặc riêng bạn), hoặc trên PATH."""
    environ = os.environ if environ is None else environ
    for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = environ.get(variable)
        if not base:
            continue
        candidate = Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"
        if candidate.is_file():
            return candidate
    found = which("chrome")
    return Path(found) if found else None


def find_browser(environ=None, which=shutil.which) -> Path | None:
    """Trình duyệt mở cửa sổ ứng dụng: Chrome nếu máy có, không thì Edge (Windows luôn có sẵn)."""
    return find_chrome(environ, which) or find_edge(environ, which)


def window_command(browser: Path, url: str, profile: Path) -> list[str]:
    """Lệnh mở một cửa sổ ứng dụng (không thanh địa chỉ, không thẻ) với hồ sơ riêng."""
    return [
        str(browser),
        f"--app={url}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate,msEdgeSidebarV2",
        "--window-size=1440,920",
    ]


# ---------- máy chủ chạy ngầm ----------


class ServerThread:
    """Máy chủ uvicorn chạy trên một luồng nền, tắt được từ ngoài."""

    def __init__(self):
        self._server = None
        self._thread: threading.Thread | None = None

    def start(self, app, host: str, port: int) -> None:
        import uvicorn

        config = uvicorn.Config(app, host=host, port=port, log_level="warning", log_config=None)
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, name="dclip-server", daemon=True)
        self._thread.start()

    def ready(self) -> bool:
        """uvicorn đã mở cổng và nhận yêu cầu (nhanh hơn thử kết nối vào cổng)."""
        return bool(self._server is not None and self._server.started)

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=15)


def is_listening(port: int) -> bool:
    """Có chương trình nào đang mở cổng này. Thử chiếm cổng trước (tức thì); chỉ khi không chiếm được mới thử
    kết nối, vì trên Windows kết nối vào cổng trống phải chờ hết hạn (khoảng nửa giây)."""
    with socket.socket() as trial:
        try:
            trial.bind((HOST, port))
            return False
        except OSError:
            pass
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex((HOST, port)) == 0


def is_dclip(port: int) -> bool:
    """Cổng này đang là DClip (trả lời /app/ping)."""
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/app/ping", timeout=1.5) as reply:
            return json.loads(reply.read().decode("utf-8")).get("app") == APP_TITLE
    except Exception:
        return False


def running_code(port: int) -> str | None:
    """Dấu code của DClip đang chạy ở cổng này (None nếu không đọc được)."""
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/app/ping", timeout=1.5) as reply:
            return json.loads(reply.read().decode("utf-8")).get("code")
    except Exception:
        return None


def ask_quit(port: int) -> bool:
    """Xin DClip ở cổng này tắt để bật bản code mới. Đang chạy việc thì nó từ chối."""
    try:
        request = urllib.request.Request(f"http://{HOST}:{port}/app/quit", method="POST", data=b"")
        with urllib.request.urlopen(request, timeout=3) as reply:
            return reply.status == 204
    except Exception:
        return False


def focus_window(title: str = APP_TITLE) -> bool:
    """Đưa cửa sổ DClip đang mở lên trước. Không thấy cửa sổ nào thì trả False."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        text = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, text, length + 1)
        if text.value != title:
            return True
        kind = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, kind, 64)
        if kind.value.startswith("Chrome_WidgetWin"):
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(each, 0)
    if not found:
        return False
    handle = found[0]
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, 9)  # SW_RESTORE
    user32.SetForegroundWindow(handle)
    return True


def message_box(text: str) -> None:
    """Báo lỗi bằng hộp thoại Windows (bản desktop không có cửa sổ lệnh để in ra)."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, APP_TITLE, 0x10)
    else:
        print(text, file=sys.stderr)


def jobs_busy(app) -> bool:
    """Còn việc nào đang chạy hoặc đang chờ: các bước của video, clip đang tải, ô đang tìm."""
    st = getattr(app.state, "dclip", None)
    if st is None:
        return False
    fetcher = getattr(st, "fetcher", None)
    return bool(st.jobs.running()) or bool(fetcher is not None and fetcher.busy())


class _Lock:
    def __init__(self, handle):
        self._handle = handle

    def release(self) -> None:
        if self._handle is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt

                self._handle.seek(0)
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        self._handle.close()
        self._handle = None


def startup_lock(environ=None) -> _Lock | None:
    """Khoá lúc đang bật DClip: bấm biểu tượng lần nữa trong lúc đó thì lần sau chờ, không bật DClip thứ hai.
    None = một lần bật khác đang giữ khoá. Hệ điều hành tự nhả khoá khi tiến trình tắt."""
    folder = _app_data(environ)
    folder.mkdir(parents=True, exist_ok=True)
    handle = open(folder / "dang-mo.lock", "a+b")
    try:
        if sys.platform == "win32":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return _Lock(handle)


LOADING_PAGE = """<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8"><title>DClip</title>
<style>
html,body{height:100%;margin:0;background:#171b21;color:#e6e9ee;font:16px/1.5 "Segoe UI",system-ui,sans-serif}
body{display:flex;align-items:center;justify-content:center;flex-direction:column;gap:14px}
.spin{width:34px;height:34px;border:4px solid #2b333d;border-top-color:#f0b429;border-radius:50%;animation:s .8s linear infinite}
@keyframes s{to{transform:rotate(360deg)}}
.small{color:#8b95a3;font-size:13px;max-width:440px;text-align:center}
</style></head>
<body><div class="spin"></div><div>Đang mở DClip…</div><div class="small" id="note"></div>
<script>
const port = new URLSearchParams(location.search).get("port") || "8790";
const url = "http://127.0.0.1:" + port + "/";
const started = Date.now();
function check() {
  fetch(url + "app/ping", { mode: "no-cors", cache: "no-store" })
    .then(() => location.replace(url))
    .catch(() => {
      if (Date.now() - started > 40000) {
        document.getElementById("note").textContent =
          "DClip mở lâu hơn bình thường. Nếu có hộp thoại báo lỗi, làm theo hướng dẫn trong đó rồi bấm lại biểu tượng DClip.";
      }
      setTimeout(check, 150);
    });
}
check();
</script></body></html>
"""


def loading_url(port: int, environ=None) -> str:
    """Trang "Đang mở DClip…" hiện ngay khi bấm biểu tượng; máy chủ lên thì trang tự chuyển vào DClip."""
    folder = _app_data(environ)
    folder.mkdir(parents=True, exist_ok=True)
    page = folder / "dang-mo.html"
    if not page.exists() or page.read_text(encoding="utf-8") != LOADING_PAGE:
        page.write_text(LOADING_PAGE, encoding="utf-8", newline="\n")
    return f"{page.as_uri()}?port={port}"


def _window_still_open(state, now: float) -> bool:
    """Theo nhịp nhắn của trang: cửa sổ đã báo đóng thì chờ BYE_GRACE, im lặng quá PING_GRACE thì coi như đóng."""
    if state.last_bye >= state.last_ping:
        return now - state.last_bye < BYE_GRACE
    return now - state.last_ping < PING_GRACE


# ---------- vòng đời ----------


def run_app(
    root: Path,
    *,
    port: int = 8790,
    fake: bool = False,
    make_app: Callable[[], object] | None = None,
    server=None,
    browser=_AUTO,
    launch: Callable[[list[str]], object] | None = None,
    open_url: Callable[[str], object] = webbrowser.open,
    listening: Callable[[int], bool] = is_listening,
    probe: Callable[[int], bool] = is_dclip,
    focus: Callable[[], bool] = focus_window,
    busy: Callable[[object], bool] = jobs_busy,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    notify: Callable[[str], None] = message_box,
    environ=None,
    code: Callable[[], str] = code_stamp,
    running_code: Callable[[int], str | None] = running_code,
    ask_quit: Callable[[int], bool] = ask_quit,
    relaunch: Callable[[], object] | None = None,
) -> int:
    """Mở DClip trong cửa sổ riêng và giữ máy chủ chạy tới khi cửa sổ đóng và không còn việc nào."""
    if browser is _AUTO:
        browser = find_browser(environ)
    if launch is None:

        def launch(command: list[str]):
            return subprocess.Popen(command, close_fds=True)

    if relaunch is None:

        def relaunch():
            """Bật lại DClip bằng đúng lệnh này (bản code mới); cửa sổ đang mở tự tải lại khi thấy code đổi."""
            flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0  # DETACHED_PROCESS | NEW_PROCESS_GROUP
            return subprocess.Popen([sys.executable, "-m", "dclip", "app", "--root", str(root), "--port", str(port)],
                                    cwd=str(root), close_fds=True, creationflags=flags)

    lock = startup_lock(environ)
    deadline = clock() + STARTUP_TIMEOUT
    while lock is None and clock() < deadline:  # một lần bấm khác đang bật DClip: chờ nó bật xong
        sleep(0.2)
        lock = startup_lock(environ)
    try:
        return _start(root, port=port, fake=fake, make_app=make_app, server=server, browser=browser, launch=launch,
                      open_url=open_url, listening=listening, probe=probe, focus=focus, busy=busy, clock=clock,
                      sleep=sleep, notify=notify, environ=environ, code=code, running_code=running_code,
                      ask_quit=ask_quit, relaunch=relaunch, lock=lock)
    finally:
        if lock is not None:
            lock.release()


def _start(root, *, port, fake, make_app, server, browser, launch, open_url, listening, probe, focus, busy, clock,
           sleep, notify, environ, code, running_code, ask_quit, relaunch, lock) -> int:
    # 1. Chọn cổng; DClip đã chạy sẵn thì chỉ đưa cửa sổ lên hoặc mở thêm cửa sổ tới nó,
    #    trừ khi nó chạy code cũ và đang rảnh: khi đó tắt nó và bật bản mới trên đúng cổng đó.
    chosen = None
    replaced = False
    for candidate in range(port, port + PORT_TRIES):
        if not listening(candidate):
            chosen = candidate
            break
        if probe(candidate):
            if running_code(candidate) != code() and ask_quit(candidate):
                deadline = clock() + STARTUP_TIMEOUT
                while listening(candidate) and clock() < deadline:
                    sleep(0.2)
                if not listening(candidate):
                    chosen, replaced = candidate, True
                    break
            if not focus():
                url = f"http://{HOST}:{candidate}/"
                if browser is not None:
                    folder = profile_dir(environ, browser)
                    folder.mkdir(parents=True, exist_ok=True)
                    launch(window_command(browser, url, folder))
                else:
                    open_url(url)
            return 0
    if chosen is None:
        notify(f"Không tìm được cổng trống cho {APP_TITLE} (đã thử từ {port} tới {port + PORT_TRIES - 1}).")
        return 1

    # 2. Mở cửa sổ ngay với trang "Đang mở DClip…" (thay bản cũ mà cửa sổ cũ còn mở thì chỉ đưa nó lên,
    #    nó tự tải lại khi thấy code đổi); máy chủ bật song song, lên rồi trang tự chuyển vào DClip.
    url = f"http://{HOST}:{chosen}/"
    process = None
    reuse_window = replaced and focus()
    if not reuse_window and browser is not None:
        folder = profile_dir(environ, browser)
        folder.mkdir(parents=True, exist_ok=True)
        process = launch(window_command(browser, loading_url(chosen, environ), folder))

    # 3. Bật máy chủ ngầm.
    if make_app is None:
        def make_app():
            return build_app(root, fake=fake)

    app = make_app()
    server = server or ServerThread()
    server.start(app, HOST, chosen)
    ready = getattr(server, "ready", None)
    deadline = clock() + STARTUP_TIMEOUT
    while not (ready() if callable(ready) else listening(chosen)):
        if clock() > deadline:
            server.stop()
            notify(f"{APP_TITLE} không khởi động được máy chủ của giao diện. Xem nhật ký trong " + str(log_path(environ)))
            return 1
        sleep(0.05)
    app.state.last_ping = clock()
    if not reuse_window and browser is None:
        open_url(url)
    if lock is not None:
        lock.release()  # đã bật xong: lần bấm sau chỉ cần đưa cửa sổ lên

    # 4. Chờ cửa sổ đóng và mọi việc chạy xong. Quyết định tắt dưới khoá của máy chủ, để một lần mở mới
    #    chen vào đúng lúc này thấy "đang tắt" và bật bản mới thay vì mở cửa sổ tới máy chủ sắp tắt.
    state_lock = getattr(app.state, "lock", None) or threading.Lock()
    update = False
    while True:
        sleep(1.0)
        with state_lock:
            window_open = (process is not None and process.poll() is None) or _window_still_open(app.state, clock())
            if getattr(app.state, "quit", False) and not busy(app):
                pass  # lần mở sau xin tắt để bật bản code mới
            elif getattr(app.state, "update_after", False) and not busy(app):
                update = window_open  # có bản mới, việc đã xong: còn cửa sổ thì bật bản mới cho nó
            elif window_open or busy(app):
                continue
            app.state.closing = True
        break
    if update:
        relaunch()
    server.stop()
    return 0


# ---------- biểu tượng ----------


def draw_icon(size: int = 256) -> Image.Image:
    """Biểu tượng DClip: tam giác phát màu vàng trên nền tối bo góc."""
    scale = 4
    big = size * scale
    picture = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(picture)
    pad = round(big * 0.04)
    draw.rounded_rectangle((pad, pad, big - pad, big - pad), radius=round(big * 0.22), fill=(23, 27, 33, 255))
    draw.rounded_rectangle(
        (pad, pad, big - pad, big - pad), radius=round(big * 0.22), outline=(43, 51, 61, 255), width=max(1, round(big * 0.025))
    )
    left, top, bottom, right = big * 0.36, big * 0.26, big * 0.74, big * 0.76
    draw.polygon([(left, top), (right, big / 2), (left, bottom)], fill=(240, 180, 41, 255))
    return picture.resize((size, size), Image.Resampling.LANCZOS)


def write_icon(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    draw_icon(256).save(path, format="ICO", sizes=sizes)
    return path


# ---------- lối tắt Desktop và Start Menu ----------


def _ps(value) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def shortcut_script(*, target: Path, arguments: str, workdir: Path, icon: Path) -> str:
    """Lệnh PowerShell tạo lối tắt DClip.lnk trên Desktop và trong Start Menu."""
    lines = ["$ErrorActionPreference = 'Stop'", "$shell = New-Object -ComObject WScript.Shell"]
    for folder in ("Desktop", "Programs"):
        lines += [
            f"$dir = [Environment]::GetFolderPath('{folder}')",
            f"$lnk = $shell.CreateShortcut((Join-Path $dir {_ps(SHORTCUT_NAME)}))",
            f"$lnk.TargetPath = {_ps(target)}",
            f"$lnk.Arguments = {_ps(arguments)}",
            f"$lnk.WorkingDirectory = {_ps(workdir)}",
            f"$lnk.IconLocation = {_ps(str(icon) + ',0')}",
            f"$lnk.Description = '{APP_TITLE}: video tổng hợp clip và bình luận'",
            "$lnk.WindowStyle = 1",
            "$lnk.Save()",
        ]
    return "\n".join(lines)


def create_shortcuts(root: Path, *, python: Path | None = None, run=subprocess.run) -> Path:
    """Vẽ biểu tượng rồi tạo lối tắt trên Desktop và Start Menu, chạy không hiện cửa sổ lệnh."""
    root = Path(root).resolve()
    icon = write_icon(root / ICON_NAME)
    if python is None and getattr(sys, "frozen", False):
        target = Path(sys.executable).resolve()
        arguments = f'app --root "{root}"'
    else:
        exe = Path(python or sys.executable)
        target = exe.with_name("pythonw.exe")
        arguments = f'-m dclip app --root "{root}"'
    script = shortcut_script(
        target=target,
        arguments=arguments,
        workdir=root,
        icon=icon,
    )
    done = run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        raise UserError(f"Không tạo được lối tắt: {(done.stderr or done.stdout or '').strip()[:300]}")
    return icon


def build_app(root: Path, *, fake: bool = False):
    """Ứng dụng web của DClip cho thư mục `root` (có config.yaml, .env)."""
    from dclip.config import load_config
    from dclip.log import setup_logging
    from dclip.web import create_app

    cfg = load_config(Path(root))
    setup_logging(cfg.data_dir() / "log")
    fakes = None
    if fake:
        from dclip.fake import fakes as make_fakes

        fakes = make_fakes(cfg)
    return create_app(cfg, fakes=fakes)
