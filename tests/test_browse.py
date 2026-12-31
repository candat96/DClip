"""Cửa sổ TikTok có nút ⤓ Tải vào DClip: mở trình duyệt hồ sơ riêng, gắn nút qua cổng gỡ lỗi chỉ trên máy."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dclip import browse


class FakeConn:
    def __init__(self, incoming=()):
        self.sent: list[dict] = []
        self.incoming = list(incoming)

    def send(self, raw):
        self.sent.append(json.loads(raw))

    def __iter__(self):
        return iter(self.incoming)

    def close(self):
        pass


def _by(conn, method):
    return [m for m in conn.sent if m["method"] == method]


def test_launch_args_use_own_profile_and_local_debug_port(tmp_path):
    args = browse.launch_args("C:/Edge/msedge.exe", tmp_path / "hs", "https://www.tiktok.com/search/video?q=a")
    assert args[0] == "C:/Edge/msedge.exe"
    assert f"--user-data-dir={tmp_path / 'hs'}" in args
    assert "--remote-debugging-port=0" in args and "--remote-debugging-address=127.0.0.1" not in args
    assert args[-1] == "https://www.tiktok.com/search/video?q=a"


def test_read_port_file(tmp_path):
    assert browse.read_port(tmp_path) is None
    (tmp_path / "DevToolsActivePort").write_text("51234\n/devtools/browser/abc-123\n")
    assert browse.read_port(tmp_path) == "ws://127.0.0.1:51234/devtools/browser/abc-123"


def test_find_browser_takes_the_first_that_exists(tmp_path):
    edge = tmp_path / "msedge.exe"
    edge.write_text("")
    assert browse.find_browser([tmp_path / "chrome.exe", edge]) == edge
    assert browse.find_browser([tmp_path / "none.exe"]) is None


def test_chrome_comes_before_edge():
    names = [p.name for p in browse.CANDIDATES]
    assert names.index("chrome.exe") < names.index("msedge.exe")


def test_session_injects_button_into_each_page_and_forwards_picks():
    picked = []
    conn = FakeConn()
    cdp = browse.Cdp(conn, lambda url, slot, *_: picked.append((url, slot)) or "⏳ Đang tải vào DClip", slot="s2")
    cdp.start()
    assert _by(conn, "Target.setDiscoverTargets")
    get = _by(conn, "Target.getTargets")[0]
    cdp.handle(json.dumps({"id": get["id"], "result": {"targetInfos": [
        {"targetId": "T1", "type": "page", "url": "https://www.tiktok.com/"},
        {"targetId": "W1", "type": "service_worker", "url": "x"}]}}))
    attach = _by(conn, "Target.attachToTarget")
    assert [a["params"]["targetId"] for a in attach] == ["T1"] and attach[0]["params"]["flatten"] is True
    cdp.handle(json.dumps({"id": attach[0]["id"], "result": {"sessionId": "S1"}}))
    on_page = [m for m in conn.sent if m.get("sessionId") == "S1"]
    assert {m["method"] for m in on_page} >= {"Page.enable", "Runtime.addBinding", "Page.addScriptToEvaluateOnNewDocument", "Runtime.evaluate"}
    assert _by(conn, "Runtime.addBinding")[0]["params"]["name"] == browse.BINDING
    assert "vào DClip" in _by(conn, "Page.addScriptToEvaluateOnNewDocument")[0]["params"]["source"]

    url = "https://www.tiktok.com/@maria.k/video/7412345678901234567"
    cdp.handle(json.dumps({"method": "Runtime.bindingCalled", "sessionId": "S1",
                           "params": {"name": browse.BINDING, "payload": json.dumps({"url": url + "?lang=en"})}}))
    assert picked == [(url, "s2")]
    mark = _by(conn, "Runtime.evaluate")[-1]
    assert mark["sessionId"] == "S1" and "__dclipMark" in mark["params"]["expression"] and url in mark["params"]["expression"]

    cdp.handle(json.dumps({"method": "Runtime.bindingCalled", "sessionId": "S1",
                           "params": {"name": browse.BINDING, "payload": json.dumps({"url": "https://evil.example/x"})}}))
    cdp.handle(json.dumps({"method": "Runtime.bindingCalled", "sessionId": "S1",
                           "params": {"name": browse.BINDING, "payload": "not json"}}))
    assert len(picked) == 1


def test_new_tab_attaches_and_keeps_the_slot_it_was_opened_for():
    picked = []
    conn = FakeConn()
    cdp = browse.Cdp(conn, lambda url, slot, *_: picked.append(slot) or "ok", slot="s1")
    cdp.open_tab("https://www.tiktok.com/search/video?q=b", slot="s3")
    create = _by(conn, "Target.createTarget")[0]
    cdp.handle(json.dumps({"id": create["id"], "result": {"targetId": "T9"}}))
    cdp.handle(json.dumps({"method": "Target.targetCreated", "params": {"targetInfo": {"targetId": "T9", "type": "page", "url": ""}}}))
    cdp.handle(json.dumps({"method": "Target.targetCreated", "params": {"targetInfo": {"targetId": "T9", "type": "page", "url": ""}}}))
    attach = _by(conn, "Target.attachToTarget")
    assert len(attach) == 1
    cdp.handle(json.dumps({"id": attach[0]["id"], "result": {"sessionId": "S9"}}))
    cdp.handle(json.dumps({"method": "Runtime.bindingCalled", "sessionId": "S9", "params": {
        "name": browse.BINDING, "payload": json.dumps({"url": "https://www.tiktok.com/@a/video/123456789"})}}))
    assert picked == ["s3"]


def test_open_window_launches_once_then_reuses(tmp_path, monkeypatch):
    launched, conns = [], []

    class Proc:
        def __init__(self, args, **kw):
            launched.append(args)
            prof = Path(next(a for a in args if a.startswith("--user-data-dir=")).split("=", 1)[1])
            prof.mkdir(parents=True, exist_ok=True)
            (prof / "DevToolsActivePort").write_text("5555\n/devtools/browser/x\n")

        def poll(self):
            return None

    def connect(url, **kw):
        assert url == "ws://127.0.0.1:5555/devtools/browser/x"
        conns.append(FakeConn())
        return conns[-1]

    browse.close_all()
    w = browse.open_window("https://www.tiktok.com/search/video?q=a", profile=tmp_path / "hs", slot="s1",
                           on_pick=lambda u, s, *_: "ok", exe="C:/Edge/msedge.exe", popen=Proc, connect=connect, listen=False)
    again = browse.open_window("https://www.tiktok.com/search/video?q=b", profile=tmp_path / "hs", slot="s2",
                               on_pick=lambda u, s, *_: "ok", exe="C:/Edge/msedge.exe", popen=Proc, connect=connect, listen=False)
    assert again is w and len(launched) == 1 and len(conns) == 1
    assert _by(conns[0], "Target.createTarget")[0]["params"]["url"].endswith("q=b")
    browse.close_all()


def test_open_window_without_browser_says_what_to_install(tmp_path):
    browse.close_all()
    with pytest.raises(browse.UserError, match="Edge|Chrome"):
        browse.open_window("https://www.tiktok.com/", profile=tmp_path / "hs", slot="", on_pick=lambda u, s, *_: "",
                           exe=None, candidates=[tmp_path / "none.exe"])


def test_open_window_reconnects_to_a_window_left_open(tmp_path):
    prof = tmp_path / "hs"
    prof.mkdir()
    (prof / "DevToolsActivePort").write_text("6000\n/devtools/browser/old\n")
    conns = []

    def connect(url, **kw):
        conns.append(FakeConn())
        return conns[-1]

    def no_launch(*a, **kw):
        raise AssertionError("không được mở trình duyệt mới")

    browse.close_all()
    browse.open_window("https://www.tiktok.com/search/video?q=c", profile=prof, slot="s4", on_pick=lambda u, s, *_: "ok",
                       exe="C:/Edge/msedge.exe", popen=no_launch, connect=connect, listen=False)
    assert _by(conns[0], "Target.createTarget")[0]["params"]["url"].endswith("q=c")
    browse.close_all()


def test_window_counts_as_closed_when_connection_ends():
    cdp = browse.Cdp(FakeConn(), lambda u, s, *_: "", slot="")
    assert not cdp.closed
    cdp.run()
    assert cdp.closed


class ScriptedConn(FakeConn):
    """Trình duyệt giả: trả lời ngay mỗi lệnh theo `answers` (method → result hoặc hàm(params) → result)."""

    def __init__(self, answers):
        super().__init__()
        self.answers = answers
        self.cdp = None

    def send(self, raw):
        super().send(raw)
        msg = json.loads(raw)
        ans = self.answers.get(msg["method"], {})
        result = ans(msg["params"]) if callable(ans) else ans
        self.cdp.handle(json.dumps({"id": msg["id"], "result": result}))


def test_collect_reads_search_results_in_a_background_tab_then_closes_it():
    pages = iter([[], [{"url": "https://www.tiktok.com/@a/video/1", "text": "@a hi", "thumb": ""}],
                  [{"url": "https://www.tiktok.com/@a/video/1", "text": "@a hi", "thumb": ""},
                   {"url": "https://www.tiktok.com/@b/video/2", "text": "@b letter", "thumb": "x"}]] + [None] * 20)
    last = []

    def evaluate(params):
        if browse.SCROLL in params["expression"]:
            return {"result": {"type": "undefined"}}
        value = next(pages)
        last[:] = value if value is not None else last
        return {"result": {"type": "object", "value": list(last)}}

    conn = ScriptedConn({"Target.createTarget": {"targetId": "BG"}, "Target.attachToTarget": {"sessionId": "SB"},
                         "Runtime.evaluate": evaluate})
    cdp = browse.Cdp(conn, lambda u, s, *_: "", slot="")
    conn.cdp = cdp
    items = cdp.collect("https://www.tiktok.com/search/video?q=letter", sleep=lambda s: None)
    assert [i["url"] for i in items] == ["https://www.tiktok.com/@a/video/1", "https://www.tiktok.com/@b/video/2"]
    create = _by(conn, "Target.createTarget")[0]["params"]
    assert create == {"url": "https://www.tiktok.com/search/video?q=letter", "background": True}
    assert _by(conn, "Target.closeTarget")[0]["params"] == {"targetId": "BG"}
    assert any(browse.SCROLL in m["params"]["expression"] for m in _by(conn, "Runtime.evaluate"))


def test_call_gives_up_when_browser_never_answers():
    cdp = browse.Cdp(FakeConn(), lambda u, s, *_: "", slot="")
    with pytest.raises(browse.UserError, match="TikTok"):
        cdp.call("Target.getTargets", timeout=0.05)


def test_collect_tiktok_uses_the_open_window_without_a_new_visible_tab(tmp_path, monkeypatch):
    seen = {}

    class W:
        class cdp:
            @staticmethod
            def collect(url, **kw):
                seen["url"] = url
                return [{"url": "https://www.tiktok.com/@a/video/1", "text": "t", "thumb": ""}]

    monkeypatch.setattr(browse, "_window", lambda profile, **kw: (seen.update(kw) or W, False))
    out = browse.collect_tiktok("non renewal letter", profile=tmp_path, on_pick=lambda u, s, *_: "")
    assert seen["url"] == "https://www.tiktok.com/search/video?q=non+renewal+letter"
    assert seen["launch_url"] == "https://www.tiktok.com/"
    assert out[0]["url"].endswith("/video/1")


def test_inject_shows_one_big_button_while_watching_and_small_ones_on_cards():
    js = browse.INJECT
    assert "Tải video này vào DClip" in js           # nút lớn khi đang xem một video
    assert "dclip-viewing" in js                     # lúc đó ẩn nút nhỏ của lưới phía sau
    assert 'querySelector("img, video")' in js       # chỉ gắn nút lên thẻ có ảnh/video, không gắn vào link bình luận


def test_pick_can_update_the_button_later_on_every_tab():
    marks = []
    conn = FakeConn()
    cdp = browse.Cdp(conn, lambda url, slot, mark: marks.append(mark) or "⏳ Đang tải vào DClip", slot="s1")
    cdp.target_of_session.update({"S1": "T1", "S2": "T2"})
    url = "https://www.tiktok.com/@a/video/123456789"
    cdp.handle(json.dumps({"method": "Runtime.bindingCalled", "sessionId": "S1",
                           "params": {"name": browse.BINDING, "payload": json.dumps({"url": url})}}))
    first = _by(conn, "Runtime.evaluate")[-1]["params"]["expression"]
    assert '"busy"' in first
    marks[0]("✓ Đã tải vào DClip", "done")
    later = [m for m in _by(conn, "Runtime.evaluate") if '"done"' in m["params"]["expression"]]
    assert {m["sessionId"] for m in later} == {"S1", "S2"} and url in later[0]["params"]["expression"]


def test_collect_waits_for_a_slow_search_page_before_giving_up():
    # TikTok vừa mở lại: 12 lần đọc đầu trang chưa có video nào, sau đó mới hiện.
    calls = {"read": 0}
    clock = {"t": 0.0}

    def evaluate(params):
        if browse.SCROLL in params["expression"]:
            return {"result": {"type": "undefined"}}
        calls["read"] += 1
        found = [{"url": "https://www.tiktok.com/@a/video/1", "text": "@a bill", "thumb": ""}] if calls["read"] > 12 else []
        return {"result": {"type": "object", "value": found}}

    conn = ScriptedConn({"Target.createTarget": {"targetId": "BG"}, "Target.attachToTarget": {"sessionId": "SB"},
                         "Runtime.evaluate": evaluate})
    cdp = browse.Cdp(conn, lambda u, s, *_: "", slot="")
    conn.cdp = cdp
    items = cdp.collect("https://www.tiktok.com/search/video?q=bill", sleep=lambda s: clock.update(t=clock["t"] + s),
                        clock=lambda: clock["t"])
    assert [i["url"] for i in items] == ["https://www.tiktok.com/@a/video/1"]


def test_collect_stops_waiting_after_the_limit_when_nothing_shows():
    clock = {"t": 0.0}
    conn = ScriptedConn({"Target.createTarget": {"targetId": "BG"}, "Target.attachToTarget": {"sessionId": "SB"},
                         "Runtime.evaluate": lambda p: {"result": {"type": "object", "value": []}}})
    cdp = browse.Cdp(conn, lambda u, s, *_: "", slot="")
    conn.cdp = cdp
    assert cdp.collect("https://www.tiktok.com/search/video?q=x", sleep=lambda s: clock.update(t=clock["t"] + s),
                       clock=lambda: clock["t"]) == []
    assert 28 <= clock["t"] <= 34
    assert _by(conn, "Target.closeTarget")


def _tab(conn, cdp, tid, sid):
    """Tab vừa mở bằng open_tab: trình duyệt trả lời, DClip gắn nút vào."""
    create = _by(conn, "Target.createTarget")[-1]
    cdp.handle(json.dumps({"id": create["id"], "result": {"targetId": tid}}))
    cdp.handle(json.dumps({"method": "Target.targetCreated", "params": {"targetInfo": {"targetId": tid, "type": "page", "url": ""}}}))
    cdp.handle(json.dumps({"id": _by(conn, "Target.attachToTarget")[-1]["id"], "result": {"sessionId": sid}}))


def _click(cdp, sid, n):
    cdp.handle(json.dumps({"method": "Runtime.bindingCalled", "sessionId": sid, "params": {
        "name": browse.BINDING, "payload": json.dumps({"url": f"https://www.tiktok.com/@a/video/{n}"})}}))


def test_each_tab_sends_clips_to_the_video_it_was_opened_for(tmp_path, monkeypatch):
    """Hai kênh chạy song song dùng chung một cửa sổ TikTok: tab của kênh nào thì clip về kênh đó."""
    prof = tmp_path / "hs"
    prof.mkdir()
    (prof / "DevToolsActivePort").write_text("6000\n/devtools/browser/old\n")
    conn, got = FakeConn(), []
    kw = {"profile": prof, "connect": lambda url, **k: conn, "listen": False}
    browse.close_all()
    w = browse.open_window("https://www.tiktok.com/a", slot="s1", on_pick=lambda u, s, *_: got.append(("A", s)) or "ok", **kw)
    _tab(conn, w.cdp, "TA", "SA")
    browse.open_window("https://www.tiktok.com/b", slot="s2", on_pick=lambda u, s, *_: got.append(("B", s)) or "ok", **kw)
    _tab(conn, w.cdp, "TB", "SB")
    monkeypatch.setattr(browse.Cdp, "collect", lambda self, url, **k: [])
    browse.collect_tiktok("x", on_pick=lambda u, s, *_: got.append(("C", s)) or "ok", **kw)  # kênh thứ ba tìm ở tab nền
    _click(w.cdp, "SA", 123456789)
    _click(w.cdp, "SB", 123456780)
    # tab mở ra từ một tab khác (bấm vào video) thuộc cùng kênh với tab đó
    w.cdp.handle(json.dumps({"method": "Target.targetCreated", "params": {"targetInfo": {
        "targetId": "TA2", "type": "page", "url": "", "openerId": "TA"}}}))
    w.cdp.handle(json.dumps({"id": _by(conn, "Target.attachToTarget")[-1]["id"], "result": {"sessionId": "SA2"}}))
    _click(w.cdp, "SA2", 123456781)
    browse.close_all()
    assert got == [("A", "s1"), ("B", "s2"), ("A", "s1")]


def test_reconnects_when_chrome_hands_over_to_the_window_already_open(tmp_path, monkeypatch):
    """Nối lại hụt một lần (máy chậm) rồi mở Chrome: Chrome giao cho cửa sổ đang mở và thoát ngay, không ghi cổng mới."""
    profile = tmp_path / "hs"
    profile.mkdir()
    (profile / "DevToolsActivePort").write_text("5555\n/devtools/browser/abc", encoding="utf-8")
    exe = tmp_path / "chrome.exe"
    exe.write_bytes(b"")
    tries = []

    def connect(url):
        tries.append(url)
        if len(tries) == 1:
            raise OSError("chậm")
        return FakeConn()

    class Gone:
        def poll(self):
            return 0

    monkeypatch.setattr(browse, "_windows", {})
    w = browse.open_window("https://www.tiktok.com/", profile=profile, slot="s1", on_pick=lambda u, s: "", exe=exe,
                           popen=lambda *a, **k: Gone(), connect=connect, listen=False, timeout=2)
    assert tries == ["ws://127.0.0.1:5555/devtools/browser/abc"] * 2
    assert w.alive() and browse.read_port(profile)


def test_connection_is_not_dropped_when_the_browser_is_busy(monkeypatch):
    import websockets.sync.client as client

    seen = {}
    monkeypatch.setattr(client, "connect", lambda url, **kw: seen.update(kw))
    browse._connect("ws://127.0.0.1:1/x")
    assert seen["ping_interval"] is None


def test_collect_survives_a_page_that_freezes_while_loading(monkeypatch):
    conn = ScriptedConn({"Target.createTarget": {"targetId": "T"}, "Target.attachToTarget": {"sessionId": "S"}})
    cdp = conn.cdp = browse.Cdp(conn, lambda u, s: "")
    real, froze = cdp.call, []

    def call(method, params=None, **kw):
        if method == "Runtime.evaluate" and not froze:
            froze.append(1)
            raise browse.UserError("không trả lời")
        if method == "Runtime.evaluate":
            return {"result": {"value": [{"url": "https://www.tiktok.com/@a/video/1", "text": "a", "thumb": ""}]}}
        return real(method, params, **kw)

    monkeypatch.setattr(cdp, "call", call)
    assert len(cdp.collect("https://x", sleep=lambda s: None)) == 1


def _verify_conn(evaluate, open_tabs=()):
    made = []

    def create(params):
        made.append(params)
        return {"targetId": f"T{len(made)}"}

    conn = ScriptedConn({"Target.createTarget": create, "Target.attachToTarget": {"sessionId": "SB"},
                         "Target.getTargets": lambda p: {"targetInfos": [{"targetId": t, "type": "other"} for t in open_tabs]},
                         "Runtime.evaluate": evaluate})
    cdp = browse.Cdp(conn, lambda u, s, *_: "", slot="")
    conn.cdp = cdp
    return conn, cdp, made


def _collect(cdp):
    clock = {"t": 0.0}
    return cdp.collect("https://www.tiktok.com/search/video?q=x", sleep=lambda s: clock.update(t=clock["t"] + s),
                       clock=lambda: clock["t"])


def test_collect_says_verify_and_shows_the_page_when_tiktok_asks_for_a_slider():
    def evaluate(params):
        if params["expression"] == browse.VERIFY:
            return {"result": {"value": True}}
        return {"result": {"value": []}}
    conn, cdp, made = _verify_conn(evaluate)
    with pytest.raises(browse.UserError, match="thanh trượt"):
        _collect(cdp)
    assert [bool(m.get("background")) for m in made] == [True, False]  # tab thứ hai hiện ra cho chủ kênh kéo


def test_collect_says_verify_when_the_hidden_page_freezes_and_opens_only_one_page(monkeypatch):
    conn, cdp, made = _verify_conn(lambda p: {"result": {"value": []}}, open_tabs=("T2",))
    real = cdp.call

    def call(method, params=None, **kw):
        if method == "Runtime.evaluate":
            raise browse.UserError("không trả lời")
        return real(method, params, **kw)
    monkeypatch.setattr(cdp, "call", call)
    for _ in range(2):
        with pytest.raises(browse.UserError, match="thanh trượt") as err:
            _collect(cdp)
        assert "Đừng đóng" in str(err.value)
    assert [bool(m.get("background")) for m in made] == [True, False, True]  # lần hai dùng lại trang đã mở


def test_window_keeps_working_when_other_windows_cover_it():
    args = browse.launch_args("chrome.exe", browse.Path("p"), "https://www.tiktok.com/")
    assert "--disable-backgrounding-occluded-windows" in args
    assert "--disable-renderer-backgrounding" in args
    assert "--disable-background-timer-throttling" in args


def _freezing(monkeypatch, frozen):
    """Tab trả lời theo `frozen(biểu thức, đã đưa ra trước chưa)` → True thì treo."""
    conn, cdp, made = _verify_conn(lambda p: {"result": {"value": []}})
    real = cdp.call
    video = [{"url": "https://www.tiktok.com/@a/video/1", "text": "a", "thumb": ""}]

    def call(method, params=None, **kw):
        if method != "Runtime.evaluate":
            return real(method, params, **kw)
        if frozen(params["expression"], bool(_by(conn, "Target.activateTarget"))):
            raise browse.UserError("không trả lời")
        return {"result": {"value": video}}
    monkeypatch.setattr(cdp, "call", call)
    return conn, cdp


def test_collect_brings_a_frozen_tab_forward_and_reads_it(monkeypatch):
    conn, cdp = _freezing(monkeypatch, lambda expr, front: not front)
    assert len(_collect(cdp)) == 1
    assert _by(conn, "Target.activateTarget")[0]["params"] == {"targetId": "T1"}


def test_collect_keeps_videos_already_read_when_scrolling_freezes(monkeypatch):
    conn, cdp = _freezing(monkeypatch, lambda expr, front: browse.SCROLL in expr)
    assert len(_collect(cdp)) == 1


def test_open_everyday_browser_has_no_dclip_profile_or_control_port(tmp_path):
    """Edge hằng ngày đã đăng nhập sẵn: chỉ mở trang, không đụng hồ sơ, không bật chế độ điều khiển."""
    exe = tmp_path / "msedge.exe"
    exe.write_text("x")
    seen = []
    browse.open_everyday("https://www.tiktok.com/", "edge", candidates=[tmp_path / "chrome.exe", exe], popen=lambda a, **k: seen.append(a))
    assert seen == [[str(exe), "https://www.tiktok.com/"]]
    with pytest.raises(browse.UserError, match="Google Chrome"):
        browse.open_everyday("https://www.tiktok.com/", "chrome", candidates=[tmp_path / "chrome.exe", exe], popen=lambda a, **k: None)
    with pytest.raises(browse.UserError):
        browse.open_everyday("https://www.tiktok.com/", "calc", candidates=[exe], popen=lambda a, **k: None)


# ---------- cửa sổ riêng bằng Edge, đăng nhập một lần ----------

def _two_browsers(tmp_path):
    chrome, edge = tmp_path / "chrome.exe", tmp_path / "msedge.exe"
    chrome.write_bytes(b"")
    edge.write_bytes(b"")
    return chrome, edge


def test_own_browser_uses_the_chosen_one_with_its_own_profile(tmp_path):
    chrome, edge = _two_browsers(tmp_path)
    both = [chrome, edge]
    assert browse.own_browser("edge", tmp_path, candidates=both) == {"exe": edge, "profile": tmp_path / "trinh-duyet-tiktok-edge"}
    assert browse.own_browser("chrome", tmp_path, candidates=both) == {"exe": chrome, "profile": tmp_path / "trinh-duyet-tiktok-chrome"}
    assert browse.own_browser("edge", tmp_path, candidates=[chrome])["exe"] == chrome  # máy không có Edge thì dùng Chrome
    with pytest.raises(browse.UserError, match="Edge|Chrome"):
        browse.own_browser("edge", tmp_path, candidates=[tmp_path / "none.exe"])


class _LoginProc:
    def __init__(self, args, **kw):
        self.args, self.code = args, None

    def poll(self):
        return self.code


def test_login_window_uses_the_search_profile_without_remote_control(tmp_path, monkeypatch):
    monkeypatch.setattr(browse, "_windows", {})
    monkeypatch.setattr(browse, "_logins", {})
    procs = []
    browse.open_login(profile=tmp_path / "hs", exe=tmp_path / "msedge.exe",
                      popen=lambda *a, **k: procs.append(_LoginProc(*a, **k)) or procs[-1])
    args = procs[0].args
    assert f"--user-data-dir={tmp_path / 'hs'}" in args and args[-1] == "https://www.tiktok.com/login"
    assert not any("remote-debugging" in a for a in args)
    assert "--disable-background-mode" in args  # đóng cửa sổ là trình duyệt tắt hẳn, DClip mới mở lại hồ sơ này được


def test_search_asks_to_close_the_login_window_first(tmp_path, monkeypatch):
    monkeypatch.setattr(browse, "_windows", {})
    monkeypatch.setattr(browse, "_logins", {})
    procs = []
    browse.open_login(profile=tmp_path / "hs", exe=tmp_path / "msedge.exe",
                      popen=lambda *a, **k: procs.append(_LoginProc(*a, **k)) or procs[-1])

    def no_launch(*a, **k):
        raise AssertionError("không được mở trình duyệt khi cửa sổ đăng nhập còn mở")

    with pytest.raises(browse.UserError, match="Đóng cửa sổ đăng nhập"):
        browse.open_window("https://www.tiktok.com/", profile=tmp_path / "hs", slot="", on_pick=lambda u, s: "",
                           exe=tmp_path / "msedge.exe", popen=no_launch)
    procs[0].code = 0  # đóng rồi: mở lại bình thường

    def launch(args, **k):
        (tmp_path / "hs").mkdir(exist_ok=True)
        (tmp_path / "hs" / "DevToolsActivePort").write_text("5555\n/devtools/browser/x\n")
        return _LoginProc(args)

    w = browse.open_window("https://www.tiktok.com/", profile=tmp_path / "hs", slot="", on_pick=lambda u, s: "",
                           exe=tmp_path / "msedge.exe", popen=launch, connect=lambda u: FakeConn(), listen=False)
    assert w.alive()


def test_login_closes_the_search_window_that_holds_the_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(browse, "_logins", {})
    order = []

    class Search:
        proc = None

        def alive(self):
            return True

        def quit(self):
            order.append("tắt cửa sổ tìm")

    monkeypatch.setattr(browse, "_windows", {str(tmp_path / "hs"): Search()})
    browse.open_login(profile=tmp_path / "hs", exe=tmp_path / "msedge.exe",
                      popen=lambda *a, **k: order.append("mở đăng nhập") or _LoginProc(*a, **k))
    assert order == ["tắt cửa sổ tìm", "mở đăng nhập"]
    assert not browse._windows


def test_collect_scrolls_the_results_box_and_keeps_a_hidden_tab_loading():
    """TikTok cuộn trong khung #grid-main chứ không cuộn cả trang, và tab nền không tải thêm nếu trang biết mình bị ẩn."""
    shown = {"n": 12}

    def evaluate(params):
        if params["expression"] == browse.SCROLL:
            shown["n"] += 12
            return {"result": {"type": "undefined"}}
        return {"result": {"type": "object", "value": [
            {"url": f"https://www.tiktok.com/@a/video/{i}", "text": "", "thumb": ""} for i in range(shown["n"])]}}

    conn = ScriptedConn({"Target.createTarget": {"targetId": "BG"}, "Target.attachToTarget": {"sessionId": "SB"},
                         "Runtime.evaluate": evaluate})
    cdp = browse.Cdp(conn, lambda u, s, *_: "", slot="")
    conn.cdp = cdp
    items = cdp.collect("https://www.tiktok.com/search/video?q=x", max_items=48, sleep=lambda s: None)
    assert len(items) == 48 and "#grid-main" in browse.SCROLL
    assert _by(conn, "Emulation.setFocusEmulationEnabled")[0]["params"] == {"enabled": True}
