"""Cửa sổ TikTok có nút ⤓ Tải vào DClip.

DClip mở Edge (hoặc Chrome, chọn ở trang Cài đặt) với một hồ sơ riêng trong thư mục dữ liệu DClip, không đụng trình duyệt và tài khoản
thường ngày của bạn. Cổng gỡ lỗi chỉ nghe trên máy này (127.0.0.1, số cổng ngẫu nhiên). Qua cổng đó DClip gắn
nút "⤓ Tải vào DClip" lên mỗi video TikTok; bấm nút thì link video được gửi về DClip để tải.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urlencode

from dclip.errors import UserError
from dclip.log import get_logger

logger = get_logger("browse")

__all__ = ["BINDING", "Cdp", "UserError", "close_all", "collect_tiktok", "find_browser", "launch_args", "open_everyday", "open_login",
           "open_window", "own_browser", "read_port"]

BINDING = "dclipTai"
_TIKTOK = re.compile(r"^https://(?:www\.|m\.)?tiktok\.com/@([\w.\-]+)/video/(\d+)")

CANDIDATES = [  # nơi thường cài Chrome và Edge
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
]

# Chạy trong trang TikTok. Gắn nút lên mỗi ô video và một nút nổi khi đang xem một video.
INJECT = r"""
(() => {
  if (window.__dclipOn) return;
  window.__dclipOn = true;
  const RX = /^https:\/\/(?:www\.|m\.)?tiktok\.com\/@([\w.\-]+)\/video\/(\d+)/;
  const canon = (href) => { const m = RX.exec(href || ""); return m ? `https://www.tiktok.com/@${m[1]}/video/${m[2]}` : null; };
  const MARK = {};  // url → {text, state}: busy (đang tải), done (xong), err (lỗi, bấm lại được)
  const paint = (b, m) => {
    b.textContent = m.text;
    b.classList.toggle("dclip-busy", m.state === "busy");
    b.classList.toggle("dclip-done", m.state === "done");
    b.classList.toggle("dclip-err", m.state === "err");
  };
  window.__dclipMark = (url, text, state) => {
    if (MARK[url] && MARK[url].state === "done" && state !== "done") return;  // xong rồi thì giữ dấu xong
    MARK[url] = { text, state };
    document.querySelectorAll("button.dclip-btn").forEach((b) => { if (b.dataset.dclipUrl === url) paint(b, MARK[url]); });
  };
  const mk = (url, cls, label) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "dclip-btn " + cls; b.dataset.dclipUrl = url;
    b.textContent = label;
    if (MARK[url]) paint(b, MARK[url]);
    const go = (e) => { e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
      if (b.classList.contains("dclip-done") || b.classList.contains("dclip-busy")) return;
      window.__dclipMark(url, "⏳ Đang gửi…", "busy"); window.dclipTai(JSON.stringify({ url })); };
    b.addEventListener("click", go, true);
    ["mousedown", "pointerdown", "touchstart"].forEach((t) => b.addEventListener(t, (e) => e.stopPropagation(), true));
    return b;
  };
  const style = () => {
    if (document.getElementById("dclip-style")) return;
    const s = document.createElement("style"); s.id = "dclip-style";
    s.textContent = `
      .dclip-btn{z-index:2147483000;font:700 12px/1 system-ui,sans-serif;color:#fff;background:#e8344e;border:0;
        border-radius:999px;padding:6px 9px;cursor:pointer;box-shadow:0 2px 8px #0006}
      .dclip-btn:hover{background:#c41d38}
      .dclip-btn.tile{position:absolute;top:6px;right:6px}
      .dclip-btn.here{position:fixed;left:24px;bottom:24px;font-size:16px;padding:13px 20px}
      .dclip-btn.dclip-busy{background:#e08a00;cursor:progress}
      .dclip-btn.dclip-done{background:#2e7d32;cursor:default}
      .dclip-btn.dclip-err{background:#7a1020}
      html.dclip-viewing .dclip-btn.tile{display:none}`;
    (document.head || document.documentElement).appendChild(s);
  };
  const scan = () => {
    if (!document.body) return;
    style();
    const here = canon(location.href);
    document.documentElement.classList.toggle("dclip-viewing", !!here);
    document.querySelectorAll('a[href*="/video/"]').forEach((a) => {
      if (a.dataset.dclip) return;
      const url = canon(a.href); if (!url) return;
      if (!a.querySelector("img, video") || a.offsetWidth < 100) return;  // chỉ thẻ video có ảnh, không phải link chữ
      a.dataset.dclip = "1";
      const host = a.parentElement || a;
      if (host.querySelector(`:scope > .dclip-btn[data-dclip-url="${url}"]`)) return;
      if (getComputedStyle(host).position === "static") host.style.position = "relative";
      host.appendChild(mk(url, "tile", "⤓ DClip"));
    });
    let fixed = document.getElementById("dclip-here");
    if (here && (!fixed || fixed.dataset.dclipUrl !== here)) {
      if (fixed) fixed.remove();
      const who = "@" + RX.exec(here)[1];
      fixed = mk(here, "here", `⤓ Tải video này vào DClip (${who})`); fixed.id = "dclip-here"; document.body.appendChild(fixed);
    } else if (!here && fixed) fixed.remove();
  };
  let t = 0;
  const soon = () => { clearTimeout(t); t = setTimeout(scan, 300); };
  const start = () => { scan(); new MutationObserver(soon).observe(document.documentElement, { childList: true, subtree: true });
    setInterval(scan, 1500); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
"""


# Đọc các video đang hiện trên trang tìm TikTok: link, chữ trên thẻ (người đăng, chú thích, hashtag), ảnh.
COLLECT = r"""
(() => {
  const RX = /^https:\/\/(?:www\.|m\.)?tiktok\.com\/@([\w.\-]+)\/video\/(\d+)/;
  const out = [], seen = new Set();
  document.querySelectorAll('a[href*="/video/"]').forEach((a) => {
    const m = RX.exec(a.href || ""); if (!m) return;
    const url = `https://www.tiktok.com/@${m[1]}/video/${m[2]}`;
    if (seen.has(url)) return; seen.add(url);
    let box = a;
    for (let i = 0; i < 4 && box.parentElement; i++) { box = box.parentElement; if ((box.innerText || "").length > 40) break; }
    const img = a.querySelector("img") || box.querySelector("img");
    const text = ["@" + m[1], (img && img.alt) || "", box.innerText || ""].join(" ")
      .replace(/⤓ Tải vào DClip|Đang gửi…|✓ Đã[^\n]*/g, "").replace(/\s+/g, " ").trim().slice(0, 500);
    out.push({ url, text, thumb: (img && img.src) || "" });
  });
  return out;
})()
"""


# TikTok cuộn trong khung riêng, không cuộn cả trang; trang kiểu cũ thì cuộn cả trang.
SCROLL = r"""
(() => {
  const m = document.querySelector("#grid-main") || document.scrollingElement;
  m.scrollTop = m.scrollHeight; m.dispatchEvent(new Event("scroll", { bubbles: true }));
})()
"""


# TikTok đang che trang bằng ô "kéo thanh trượt cho khớp hình"?
VERIFY = r"""
(() => !!document.querySelector('#captcha-verify-container-main-page, [class*="captcha" i], [id*="captcha" i]')
  || /drag the slider|verify to continue|kéo thanh trượt/i.test((document.body && document.body.innerText) || ""))()
"""
VERIFY_MSG = ("TikTok chưa cho xem kết quả, thường là do bắt kéo thanh trượt để xác minh. Trang đó đã mở trong cửa sổ TikTok "
              "của DClip: kéo thanh trượt cho khớp hình, thấy video hiện ra rồi bấm tìm lại. Đừng đóng cửa sổ đó.")


def find_browser(candidates: list[Path] | None = None) -> Path | None:
    for p in candidates if candidates is not None else CANDIDATES:
        if Path(p).is_file():
            return Path(p)
    return None


EVERYDAY = {"edge": ("msedge.exe", "Microsoft Edge"), "chrome": ("chrome.exe", "Google Chrome")}


def open_everyday(url: str, which: str, *, candidates: list[Path] | None = None, popen=subprocess.Popen) -> None:
    """Mở `url` trong Edge/Chrome hằng ngày của chủ kênh (đã đăng nhập sẵn). DClip không điều khiển được trình duyệt này
    nên không có nút ⤓: chủ kênh chép link rồi dán về DClip."""
    if which not in EVERYDAY:
        raise UserError("Chưa chọn đúng trình duyệt để mở TikTok.")
    name, label = EVERYDAY[which]
    exe = find_browser([p for p in (candidates if candidates is not None else CANDIDATES) if Path(p).name.lower() == name])
    if not exe:
        raise UserError(f"Không thấy {label} trên máy này. Chọn trình duyệt khác ở trang Cài đặt, mục TikTok.")
    popen([str(exe), url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


OWN_PROFILE = {"msedge.exe": "trinh-duyet-tiktok-edge", "chrome.exe": "trinh-duyet-tiktok-chrome"}
LOGIN_URL = "https://www.tiktok.com/login"


def own_browser(which: str, data_dir: Path, *, candidates: list[Path] | None = None) -> dict:
    """{exe, profile} của cửa sổ TikTok riêng: trình duyệt chủ kênh chọn, máy không có thì dùng cái còn lại.
    Mỗi trình duyệt một hồ sơ riêng, vì Edge và Chrome không dùng chung hồ sơ được."""
    places = candidates if candidates is not None else CANDIDATES
    want = EVERYDAY.get(which, EVERYDAY["edge"])[0]
    exe = find_browser([p for p in places if Path(p).name.lower() == want]) or find_browser(places)
    if not exe:
        raise UserError("Không thấy Microsoft Edge hay Google Chrome trên máy. Cài một trong hai rồi bấm lại.")
    return {"exe": exe, "profile": data_dir / OWN_PROFILE.get(exe.name.lower(), "trinh-duyet-tiktok-chrome")}


def open_login(*, profile: Path, exe: str | Path, popen=subprocess.Popen, connect=None) -> None:
    """Mở trang đăng nhập TikTok trong hồ sơ của cửa sổ riêng, để lần tìm sau đã đăng nhập sẵn.
    Mở như trình duyệt thường, không bật cổng điều khiển: chủ kênh tự đăng nhập, DClip không đụng vào trang này."""
    key = str(profile)
    with _lock:
        w = _windows.pop(key, None)
    port = read_port(profile)
    if (w is None or not w.alive()) and port:  # cửa sổ tìm còn mở từ lần chạy DClip trước
        try:
            w = Window(None, Cdp((connect or _connect)(port), lambda u, s: ""), profile)
        except Exception:  # noqa: BLE001 - cửa sổ đó đã đóng rồi
            w = None
    if w is not None and w.alive():
        w.quit()  # một hồ sơ chỉ mở được một lần
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "DevToolsActivePort").unlink(missing_ok=True)
    _logins[key] = popen([str(exe), f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                          "--disable-sync", "--disable-background-mode", "--new-window", "--window-size=1300,950", LOGIN_URL],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def launch_args(exe: str | Path, profile: Path, url: str) -> list[str]:
    return [str(exe), f"--user-data-dir={profile}", "--remote-debugging-port=0", "--no-first-run",
            "--no-default-browser-check", "--disable-sync", "--disable-background-mode",
            # Cửa sổ khác che lên thì Chrome cho trang "ngủ", DClip tìm ở tab nền không đọc được: giữ trang luôn chạy.
            "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
            "--disable-background-timer-throttling", "--new-window", "--window-size=1300,950", url]


def read_port(profile: Path) -> str | None:
    """Địa chỉ websocket của trình duyệt từ file DevToolsActivePort (trình duyệt ghi khi đã sẵn sàng)."""
    try:
        port, path = (profile / "DevToolsActivePort").read_text(encoding="utf-8").split()[:2]
    except (OSError, ValueError):
        return None
    return f"ws://127.0.0.1:{int(port)}{path}" if port.isdigit() else None


def canonical(url: str) -> str | None:
    m = _TIKTOK.match((url or "").strip())
    return f"https://www.tiktok.com/@{m.group(1)}/video/{m.group(2)}" if m else None


class Cdp:
    """Nói chuyện với trình duyệt qua Chrome DevTools Protocol: gắn nút vào từng trang, nhận link khi bấm."""

    def __init__(self, conn, on_pick: Callable[[str, str], str], *, slot: str = ""):
        self.conn = conn
        self.on_pick = on_pick
        self.slot = slot
        self.n = 0
        self.lock = threading.RLock()
        self.pending: dict[int, Callable[[dict], None]] = {}
        self.attached: set[str] = set()
        self.slot_of_target: dict[str, str] = {}
        self.pick_of_target: dict[str, Callable[[str, str], str]] = {}  # tab → video (kênh) đã mở nó
        self.target_of_session: dict[str, str] = {}
        self.verify_tab = ""  # trang đã mở cho chủ kênh kéo thanh trượt
        self.closed = False

    def send(self, method: str, params: dict | None = None, *, session: str | None = None,
             then: Callable[[dict], None] | None = None) -> None:
        with self.lock:
            self.n += 1
            msg: dict = {"id": self.n, "method": method, "params": params or {}}
            if session:
                msg["sessionId"] = session
            if then:
                self.pending[self.n] = then
            self.conn.send(json.dumps(msg))

    def call(self, method: str, params: dict | None = None, *, session: str | None = None, timeout: float = 20) -> dict:
        """Gửi lệnh và chờ trả lời (cần luồng đọc đang chạy, hoặc kết nối trả lời ngay)."""
        done = threading.Event()
        box: dict = {}

        def got(r: dict) -> None:
            box.update(r)
            done.set()
        self.send(method, params, session=session, then=got)
        if not done.wait(timeout):
            raise UserError("Cửa sổ TikTok của DClip không trả lời. Đóng cửa sổ đó rồi bấm lại.")
        return box

    def collect(self, url: str, *, max_items: int = 16, rounds: int = 6, pause: float = 1.5, first_wait: float = 30.0,
                sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> list[dict]:
        """Mở `url` ở tab nền, chờ TikTok hiện video (tối đa `first_wait` giây — cửa sổ vừa mở lại thì trang chậm),
        cuộn để tải thêm, đọc các video, rồi đóng tab."""
        tid = self.call("Target.createTarget", {"url": url, "background": True}).get("targetId")
        if not tid:
            raise UserError("Cửa sổ TikTok của DClip không mở được tab tìm. Đóng cửa sổ đó rồi bấm lại.")
        items: list[dict] = []
        try:
            sid = self.call("Target.attachToTarget", {"targetId": tid, "flatten": True}).get("sessionId")

            def read() -> list[dict]:
                r = self.call("Runtime.evaluate", {"expression": COLLECT, "returnByValue": True}, session=sid)
                return (r.get("result") or {}).get("value") or []

            end, froze, front = clock() + first_wait, None, False
            while not items and clock() < end:  # chờ video đầu tiên hiện
                sleep(1.0)
                try:
                    items, froze = read(), None
                except UserError as exc:  # máy chậm hoặc Chrome cho tab nền ngủ: đưa tab ra trước rồi chờ thêm
                    if froze is None and not front:
                        front, end = True, max(end, clock() + first_wait / 2)
                        self.send("Target.activateTarget", {"targetId": tid})
                    froze = exc
            if froze:  # tab nền bị ô xác minh làm treo thì không đọc được gì: cho chủ kênh nhìn trang
                logger.info("Trang tìm TikTok không trả lời: %s", froze)
                self.ask_verify(url)
            if not items and (self.call("Runtime.evaluate", {"expression": VERIFY, "returnByValue": True}, session=sid)
                              .get("result") or {}).get("value"):
                self.ask_verify(url)
            if items:  # tab nền: trang tưởng đang bị ẩn thì không tải thêm video khi cuộn
                try:
                    self.call("Emulation.setFocusEmulationEnabled", {"enabled": True}, session=sid)
                except UserError as exc:
                    logger.info("Không bật được chế độ đang xem cho tab tìm: %s", exc)
            last, stable = len(items), 0
            for _ in range(rounds if items else 0):  # có video rồi thì cuộn lấy thêm
                if len(items) >= max_items:
                    break
                try:
                    self.call("Runtime.evaluate", {"expression": SCROLL}, session=sid)
                    sleep(pause)
                    items = read() or items
                except UserError:  # đang cuộn thì trang đứng: dùng những video đã đọc được
                    break
                stable = stable + 1 if len(items) == last else 0
                if stable >= 2:
                    break
                last = len(items)
        finally:
            self.send("Target.closeTarget", {"targetId": tid})
        return items[:max_items]

    def ask_verify(self, url: str) -> None:
        """Mở `url` ở tab nhìn thấy được (đã mở rồi thì đưa tab đó lên) và báo chủ kênh kéo thanh trượt."""
        tabs = {t.get("targetId") for t in self.call("Target.getTargets").get("targetInfos", [])}
        if self.verify_tab in tabs:
            self.send("Target.activateTarget", {"targetId": self.verify_tab})
        else:
            self.verify_tab = self.call("Target.createTarget", {"url": url}).get("targetId") or ""
        raise UserError(VERIFY_MSG)

    def start(self) -> None:
        self.send("Target.setDiscoverTargets", {"discover": True})
        self.send("Target.getTargets", then=lambda r: [self.attach(t) for t in r.get("targetInfos", [])])

    def open_tab(self, url: str, *, slot: str, on_pick: Callable[[str, str], str] | None = None) -> None:
        self.slot = slot
        self.on_pick = pick = on_pick or self.on_pick

        def remember(r: dict) -> None:
            if r.get("targetId"):
                self.slot_of_target[r["targetId"]] = slot
                self.pick_of_target[r["targetId"]] = pick
        self.send("Target.createTarget", {"url": url}, then=remember)

    def attach(self, info: dict) -> None:
        tid = info.get("targetId")
        if info.get("type") != "page" or not tid or tid in self.attached:
            return
        self.attached.add(tid)
        opener = info.get("openerId")
        self.slot_of_target.setdefault(tid, self.slot_of_target.get(opener, self.slot) if opener else self.slot)
        self.pick_of_target.setdefault(tid, self.pick_of_target.get(opener, self.on_pick) if opener else self.on_pick)

        def ready(r: dict) -> None:
            sid = r.get("sessionId")
            if not sid:
                return
            self.target_of_session[sid] = tid
            self.send("Runtime.enable", session=sid)
            self.send("Page.enable", session=sid)
            self.send("Runtime.addBinding", {"name": BINDING}, session=sid)
            self.send("Page.addScriptToEvaluateOnNewDocument", {"source": INJECT}, session=sid)
            self.send("Runtime.evaluate", {"expression": INJECT}, session=sid)
        self.send("Target.attachToTarget", {"targetId": tid, "flatten": True}, then=ready)

    def handle(self, raw: str | bytes) -> None:
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        if "id" in msg:
            with self.lock:
                cb = self.pending.pop(msg["id"], None)
            if cb and isinstance(msg.get("result"), dict):
                cb(msg["result"])
            return
        method, params = msg.get("method"), msg.get("params") or {}
        if method == "Target.targetCreated":
            self.attach(params.get("targetInfo") or {})
        elif method == "Runtime.bindingCalled" and params.get("name") == BINDING:
            self.picked(msg.get("sessionId"), str(params.get("payload") or ""))

    def picked(self, sid: str | None, payload: str) -> None:
        try:
            url = canonical(str(json.loads(payload).get("url") or ""))
        except (ValueError, AttributeError):
            return
        if not url:
            return
        tid = self.target_of_session.get(sid or "", "")
        slot = self.slot_of_target.get(tid, self.slot)
        on_pick = self.pick_of_target.get(tid, self.on_pick)
        self.mark(url, "⏳ Đang gửi về DClip…", "busy", also=sid)

        def mark(text: str, state: str = "") -> None:
            self.mark(url, text, state, also=sid)
        try:
            text = on_pick(url, slot, mark)
        except Exception as exc:  # noqa: BLE001 - báo lên nút, không làm sập cửa sổ
            logger.info("Gửi %s về DClip lỗi: %s", url, exc)
            text = "✗ Lỗi — xem DClip"
        if text:
            self.mark(url, text, also=sid)

    def mark(self, url: str, text: str, state: str = "", *, also: str | None = None) -> None:
        """Đổi chữ/màu nút của video `url` trên mọi tab: busy (đang tải), done (xong), err (lỗi, bấm lại được)."""
        state = state or ("done" if text.startswith("✓") else "err" if text.startswith("✗") else "busy")
        expr = (f"window.__dclipMark && window.__dclipMark({json.dumps(url)}, {json.dumps(text)}, "
                f"{json.dumps(state)})")
        for sid in {*self.target_of_session, *([also] if also else [])}:
            self.send("Runtime.evaluate", {"expression": expr}, session=sid)

    def run(self) -> None:
        self.start()
        try:
            for raw in self.conn:
                self.handle(raw)
        except Exception as exc:  # noqa: BLE001 - trình duyệt đóng thì kết nối đứt
            logger.info("Cửa sổ TikTok đã đóng: %s", exc)
        finally:
            self.closed = True


class Window:
    def __init__(self, proc, cdp: Cdp, profile: Path):
        self.proc, self.cdp, self.profile = proc, cdp, profile

    def alive(self) -> bool:
        return not self.cdp.closed and (self.proc is None or self.proc.poll() is None)

    def quit(self, timeout: float = 10) -> None:
        """Đóng hẳn cửa sổ này và chờ trình duyệt nhả hồ sơ ra."""
        try:
            self.cdp.send("Browser.close")
        except Exception:  # noqa: BLE001 - vừa đóng xong
            pass
        end = time.monotonic() + timeout
        while time.monotonic() < end and (self.proc.poll() is None if self.proc else not self.cdp.closed):
            time.sleep(0.2)
        time.sleep(1.0)


_windows: dict[str, Window] = {}
_logins: dict[str, subprocess.Popen] = {}  # hồ sơ → cửa sổ đăng nhập đã mở
_lock = threading.Lock()


def close_all() -> None:
    """Quên các cửa sổ đã mở (không tắt trình duyệt)."""
    with _lock:
        for w in _windows.values():
            try:
                w.cdp.conn.close()
            except Exception:  # noqa: BLE001
                pass
        _windows.clear()


def _connect(url: str, **kw):
    from websockets.sync.client import connect

    # Không ping: trình duyệt trên cùng máy, lúc bận trả lời chậm thì ping làm đứt kết nối oan.
    return connect(url, max_size=None, open_timeout=10, ping_interval=None, **kw)


def _window(profile: Path, *, slot: str, on_pick: Callable[[str, str], str], launch_url: str,
            exe: str | Path | None = None, candidates: list[Path] | None = None, popen=subprocess.Popen,
            connect=_connect, listen: bool = True, timeout: float = 20) -> tuple[Window, bool]:
    """Cửa sổ TikTok của DClip: dùng lại, nối lại (DClip vừa khởi động lại) hoặc mở mới ở `launch_url`.
    Trả (cửa sổ, mới_mở)."""
    key = str(profile)
    with _lock:
        login = _logins.get(key)
        if login is not None and login.poll() is None:
            raise UserError("Cửa sổ đăng nhập TikTok còn đang mở. Đóng cửa sổ đăng nhập đó rồi bấm tìm lại.")
        _logins.pop(key, None)
        w = _windows.get(key)
        if w and w.alive():
            return w, False
        _windows.pop(key, None)
        old = read_port(profile)  # cửa sổ còn mở từ lần chạy DClip trước: nối lại, không mở trình duyệt mới
        conn = None
        if old:
            try:
                conn = connect(old)
            except Exception:  # noqa: BLE001 - cửa sổ cũ đã đóng
                conn = None
        w = None
        if conn is not None:
            w = Window(None, Cdp(conn, on_pick, slot=slot), profile)
            _windows[key] = w
    fresh = w is None
    if fresh:
        w = _launch(launch_url, key=key, profile=profile, slot=slot, on_pick=on_pick, exe=exe, candidates=candidates,
                    popen=popen, connect=connect, timeout=timeout)
    cdp = w.cdp
    if listen:
        def loop() -> None:
            cdp.run()
            with _lock:
                if _windows.get(key) is w:
                    _windows.pop(key, None)
        threading.Thread(target=loop, name="cua-so-tiktok", daemon=True).start()
    else:
        cdp.start()
    return w, fresh


def open_window(url: str, *, profile: Path, slot: str, on_pick: Callable[[str, str], str], **kw) -> Window:
    """Mở `url` trong cửa sổ TikTok của DClip (tab mới nếu cửa sổ đã mở); bấm nút trên video → on_pick(link, ô)."""
    w, fresh = _window(profile, slot=slot, on_pick=on_pick, launch_url=url, **kw)
    if not fresh:
        w.cdp.open_tab(url, slot=slot, on_pick=on_pick)
    return w


def collect_tiktok(query: str, *, profile: Path, on_pick: Callable[[str, str], str], deep: bool = False, **kw) -> list[dict]:
    """Tìm `query` trên TikTok trong tab nền của cửa sổ TikTok của DClip; trả [{url, text, thumb}].
    `deep`: cuộn sâu hơn, dùng khi chỉ lấy video mới (TikTok web không lọc theo ngày, video cũ bị bỏ bớt sau)."""
    w, _ = _window(profile, slot="", on_pick=on_pick, launch_url="https://www.tiktok.com/", **kw)
    return w.cdp.collect("https://www.tiktok.com/search/video?" + urlencode({"q": query}),
                         **({"max_items": 72, "rounds": 10} if deep else {}))


def _launch(url: str, *, key: str, profile: Path, slot: str, on_pick, exe, candidates, popen, connect,
            timeout: float) -> Window:
    with _lock:
        exe = exe or find_browser(candidates)
        if not exe:
            raise UserError("Không thấy Google Chrome (hay Microsoft Edge) trên máy. Cài Chrome rồi bấm lại.")
        profile.mkdir(parents=True, exist_ok=True)
        port_file = profile / "DevToolsActivePort"
        old = port_file.read_text(encoding="utf-8") if port_file.is_file() else ""
        port_file.unlink(missing_ok=True)
        proc = popen(launch_args(exe, profile, url), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        end = time.monotonic() + timeout
        ws = read_port(profile)
        while ws is None:
            if old and proc.poll() is not None:  # Chrome giao cho cửa sổ đang mở rồi thoát: nối vào cửa sổ đó
                port_file.write_text(old, encoding="utf-8")
                proc, ws = None, read_port(profile)
                break
            if time.monotonic() > end or proc.poll() is not None:
                raise UserError("Trình duyệt không mở được cửa sổ TikTok. Đóng các cửa sổ TikTok cũ của DClip rồi bấm lại.")
            time.sleep(0.2)
            ws = read_port(profile)
        try:
            conn = connect(ws)
        except OSError:
            raise UserError("Trình duyệt không mở được cửa sổ TikTok. Đóng các cửa sổ TikTok cũ của DClip rồi bấm lại.") from None
        w = Window(proc, Cdp(conn, on_pick, slot=slot), profile)
        _windows[key] = w
        return w
