"""Máy chủ web cục bộ của DClip: API JSON cho giao diện + phục vụ file tĩnh."""

from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from dclip import brand, browse, fetch, graphics, looks, photos, props, rival, sources, vi
from dclip.channels import Channel, create_channel, list_channels, load_channel, save_channel
from dclip.clips import lock_info, read_index, save_index, unseen_count, waiting_files, work_dir
from dclip.config import KNOWN_KEYS, Config, load_config, save_config, set_secret
from dclip.edit import read_edit, rewrite_segment, save_edit, stats
from dclip.errors import UserError
from dclip.capcut.install import draft_of
from dclip.export import capcut_home
from dclip.jobs import Jobs
from dclip.links import search_links
from dclip.log import get_logger
from dclip.media import VIDEO_EXTS
from dclip.outline import all_facts, all_slots
from dclip import preview
from dclip.guide import next_action, step_info
from dclip.publish import publish_state
from dclip.steps import RUNNERS, approve, continue_video, job_key, mark_step, next_step, run_preview_job, run_step
from dclip.codestamp import code_stamp
from dclip.store import read_json, write_json_atomic, write_text_atomic
from dclip.timeline import freeze_png, side_preview
from dclip.videos import CLIP_DAYS, STEP_NAMES, STEPS, Video, create_video, list_videos, load_video, mark_later_stale, read_state
from dclip.voice import read_voice_index, save_upload

STATIC = Path(__file__).parent / "static"
_log = get_logger("web")
_NAME_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def open_path(path: Path) -> None:
    """Mở thư mục/file bằng Explorer."""
    os.startfile(str(path))  # noqa: S606 — chỉ mở đường dẫn trong thư mục dữ liệu của app


def to_recycle_bin(path: Path) -> None:
    """Đưa thư mục vào Thùng rác của Windows (khôi phục được), không xoá hẳn."""
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    op = SHFILEOPSTRUCTW(None, 3, str(Path(path).resolve()) + "\0\0", None,
                         0x4000 | 0x0040 | 0x0010 | 0x0004 | 0x0400, False, None, None)
    # WANTNUKEWARNING (lớn hơn Thùng rác thì Windows hỏi trước khi xoá hẳn)|ALLOWUNDO|NOCONFIRMATION|SILENT|NOERRORUI
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if code != 0 or op.fAnyOperationsAborted or Path(path).exists():
        raise UserError(f"Không đưa được thư mục vào Thùng rác (mã {code}). Đóng file hoặc cửa sổ đang mở thư mục đó rồi thử lại.")


def _safe_name(name: str) -> str:
    base = Path(str(name or "").replace("\\", "/")).name
    base = _NAME_BAD.sub("_", base).strip(" .")
    if not base or Path(base).suffix.lower() not in VIDEO_EXTS:
        raise UserError(f"“{name}” không phải file video ({', '.join(VIDEO_EXTS)}).")
    return base


class State:
    def __init__(self, cfg: Config, jobs: Jobs, fakes: dict):
        self.cfg = cfg
        self.jobs = jobs
        self.fakes = fakes
        self.lock = threading.Lock()
        self.fetcher = fetch.Fetcher(inline=bool(fakes.get("inline_fetch")))

    def reload(self) -> None:
        self.cfg = load_config(self.cfg.root)


LOCAL_NAMES = {"127.0.0.1", "localhost", "::1"}
NOT_LOCAL = "Giao diện này chỉ dùng được trên chính máy đang chạy DClip."
APP_NAME = "DClip"  # /app/ping trả tên này để lần mở sau nhận ra DClip đang chạy


def _host_name(value: str) -> str:
    """'127.0.0.1:8790' thành '127.0.0.1'; '[::1]:8790' thành '::1'."""
    return urlsplit(f"//{value.strip()}").hostname or ""


def create_app(cfg: Config, *, jobs: Jobs | None = None, fakes: dict | None = None) -> FastAPI:
    app = FastAPI(title="DClip", docs_url=None, redoc_url=None)
    st = State(cfg, jobs or Jobs(), dict(fakes or {}))
    app.state.dclip = st

    # Chỉ máy này gọi được: chặn trang web lạ trỏ tên miền về 127.0.0.1 hay gửi yêu cầu từ trang khác.
    @app.middleware("http")
    async def _only_this_machine(request: Request, call_next):
        origin = request.headers.get("origin")
        foreign = origin is not None and (urlsplit(origin).hostname or "") not in LOCAL_NAMES
        if foreign or _host_name(request.headers.get("host", "")) not in LOCAL_NAMES:
            return JSONResponse({"error": NOT_LOCAL}, status_code=403)
        return await call_next(request)

    # Cửa sổ app nhắn đều rằng nó còn mở và báo khi đóng, để máy chủ biết lúc nào tắt.
    app.state.last_ping = time.monotonic()
    app.state.last_bye = -1e9
    # Dấu code lúc máy chủ bật: lần mở sau thấy code đã đổi thì xin tắt bản này để bật bản mới,
    # còn trang đang mở thấy dấu đổi thì tự tải lại.
    app.state.code = code_stamp()
    app.state.quit = False
    app.state.update_after = False  # có bản code mới nhưng đang bận: xong việc thì tự bật bản mới
    app.state.closing = False  # đã quyết định tắt: lần mở sau phải chờ tắt hẳn rồi bật bản mới
    app.state.lock = threading.Lock()

    def busy() -> bool:
        return bool(app.state.dclip.jobs.running()) or app.state.dclip.fetcher.busy()

    @app.get("/app/ping")
    @app.post("/app/ping")
    def _window_ping() -> dict:
        with app.state.lock:
            if app.state.closing:
                return {"app": APP_NAME, "code": "", "closing": True}
            app.state.last_ping = time.monotonic()
        return {"app": APP_NAME, "code": app.state.code, "update_pending": bool(app.state.update_after)}

    @app.post("/app/quit")
    def _quit() -> Response:
        if busy():
            app.state.update_after = True  # chưa tắt được: nhớ lại, xong việc thì tự cập nhật
            return Response(status_code=202)
        app.state.quit = True
        return Response(status_code=204)

    @app.post("/app/bye", status_code=204)
    def _window_bye() -> Response:
        app.state.last_bye = time.monotonic()
        return Response(status_code=204)

    @app.exception_handler(UserError)
    async def _user_error(_request: Request, exc: UserError) -> JSONResponse:
        return JSONResponse({"error": str(exc)}, status_code=400)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        _log.error("Lỗi lạ ở %s %s", request.method, request.url.path, exc_info=exc)
        return JSONResponse({"error": "DClip gặp lỗi lạ khi làm việc này. Thử lại một lần; vẫn lỗi thì vào Cài đặt, "
                             "bấm 📦 Gói báo lỗi rồi gửi file đó cho người hỗ trợ."}, status_code=500)

    # ---------- helpers ----------

    def channel(cid: str) -> Channel:
        return load_channel(st.cfg, cid)

    def video(cid: str, vid: str) -> Video:
        return load_video(channel(cid), vid)

    def clip_entry(v: Video, kid: str) -> tuple[dict, dict]:
        index = read_index(v)
        for c in index["clips"]:
            if c["id"] == kid:
                return index, c
        raise UserError(f"Không có clip {kid}.")

    def settings_view() -> dict:
        return {"config": st.cfg.raw, "keys": {k: st.cfg.has_secret(k) for k in KNOWN_KEYS},
                "fake": bool(st.fakes), "root": str(st.cfg.root)}

    def video_summary(v: Video) -> dict:
        step = next_step(v)  # gọi trước: có thể vừa sửa lại trạng thái bước Giọng
        state = read_state(v)["steps"]
        return {**v.to_json(), "step": step, "step_status": state[step]["status"] if step else "xong"}

    # ---------- cài đặt ----------

    @app.get("/api/settings")
    def get_settings() -> dict:
        return settings_view()

    @app.post("/api/settings")
    def post_settings(patch: dict) -> dict:
        patch.pop("keys", None)
        st.cfg = save_config(st.cfg, patch)
        return settings_view()

    @app.get("/api/machine")
    def get_machine() -> list[dict]:
        """Tự kiểm máy: ffmpeg, mô hình chép lời, CLI AI, CapCut, trình duyệt, khoá giọng."""
        from dclip import machine

        return machine.check(st.cfg)

    def local_ai(body: dict) -> dict:
        """AI nội bộ như đang điền trên trang Cài đặt (chưa cần lưu); khoá lấy từ .env."""
        return {**{k: str(body.get(k) or "").strip() for k in ("url", "model", "vision_model")},
                "key": st.cfg.local_ai()["key"]}

    @app.post("/api/ai/local/models")
    def post_local_models(body: dict) -> dict:
        from dclip import localai

        return localai.models(local_ai(body))

    @app.post("/api/ai/local/test")
    def post_local_test(body: dict) -> dict:
        """Hỏi thử một câu ngắn, để biết địa chỉ, khoá và mô hình dùng được."""
        from dclip import localai

        started = time.monotonic()
        localai.ask('Reply with {"answer": "ready"}.', system="You are a connection test.", local=local_ai(body), timeout=300,
                    schema={"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]})
        return {"ok": True, "seconds": round(time.monotonic() - started, 1)}

    @app.post("/api/report")
    def post_report(body: dict | None = None) -> dict:
        """📦 Gói nhật ký và trạng thái thành file zip (không có khoá) rồi mở thư mục chứa nó."""
        from dclip.report import make_report

        body = body or {}
        path = make_report(st.cfg, video(body["cid"], body["vid"]) if body.get("vid") else None)
        open_path(path.parent)
        return {"file": str(path)}

    @app.post("/api/settings/key")
    def post_key(body: dict) -> dict:
        name = str(body.get("name") or "")
        set_secret(st.cfg.root, name, str(body.get("value") or ""))
        st.reload()
        return {"name": name, "has": st.cfg.has_secret(name)}

    # ---------- kênh ----------

    @app.get("/api/channels")
    def get_channels() -> list[dict]:
        return [c.to_json() for c in list_channels(st.cfg)]

    @app.post("/api/channels")
    def post_channel(body: dict) -> dict:
        return create_channel(st.cfg, str(body.get("name") or ""), niche=str(body.get("niche") or "")).to_json()

    @app.get("/api/channels/{cid}")
    def get_channel(cid: str) -> dict:
        return channel(cid).to_json()

    @app.delete("/api/channels/{cid}")
    def delete_channel(cid: str) -> dict:
        """Xoá kênh: đưa cả thư mục kênh (mọi video, clip, giọng, sổ phong cách) vào Thùng rác."""
        ch = channel(cid)
        if any(j.channel_id == ch.id for j in st.jobs.running()):
            raise UserError("Kênh này có video đang chạy. Bấm ⏸ Tạm dừng ở video đó, đợi dừng hẳn rồi xoá kênh.")
        if st.fetcher.working_in(ch.folder):
            raise UserError("Kênh này đang tìm hoặc tải clip. Bấm ⏹ Dừng tìm hoặc đợi tải xong rồi xoá kênh.")
        (st.fakes.get("trash") or to_recycle_bin)(ch.folder)
        return {"ok": True, "trash": True}

    # ---------- bộ nhận diện kênh (ảnh đại diện, ảnh bìa, hình mờ, chữ giới thiệu) ----------

    def brand_out(ch: Channel) -> dict:
        folder = ch.folder / brand.FOLDER
        files = {}
        for key, name in brand.FILES.items():
            f = folder / name
            if f.is_file():
                files[key] = f"/api/channels/{ch.id}/brand/file/{name}?t={f.stat().st_mtime_ns}"
        return {"files": files, "text": brand.read_text(ch), "folder": str(folder)}

    @app.get("/api/channels/{cid}/brand")
    def get_brand(cid: str) -> dict:
        return brand_out(channel(cid))

    @app.put("/api/channels/{cid}/brand")
    def put_brand(cid: str, body: dict) -> dict:
        ch = channel(cid)
        brand.save_text(ch, body)
        return brand_out(ch)

    @app.post("/api/channels/{cid}/brand/render")
    def render_brand(cid: str) -> dict:
        """Vẽ lại ảnh đại diện, ảnh bìa, hình mờ theo tên kênh, màu nhấn và câu giới thiệu ngắn."""
        ch = channel(cid)
        brand.render(ch, brand.read_text(ch)["tagline"])
        return brand_out(ch)

    @app.get("/api/channels/{cid}/brand/file/{name}")
    def brand_file(cid: str, name: str) -> FileResponse:
        if name not in brand.FILES.values():
            raise HTTPException(404)
        path = channel(cid).folder / brand.FOLDER / name
        if not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.post("/api/channels/{cid}/brand/open-folder")
    def open_brand_folder(cid: str) -> dict:
        folder = channel(cid).folder / brand.FOLDER
        folder.mkdir(parents=True, exist_ok=True)
        open_path(folder)
        return {"ok": True}

    @app.put("/api/channels/{cid}")
    def put_channel(cid: str, body: dict) -> dict:
        from dclip.voice import keep_old_voice

        ch = channel(cid)
        old_voice = ch.voice
        if "name" in body:
            name = str(body["name"]).strip()
            if not name:
                raise UserError("Nhập tên kênh.")
            ch.name = name
        if "niche" in body:
            ch.niche = str(body["niche"] or "").strip()
        if isinstance(body.get("voice"), dict):
            voice = {**ch.voice, **body["voice"]}
            if voice.get("provider") not in ("ai33", "minimax", "upload"):
                raise UserError("Nhà cung cấp giọng phải là ai33, minimax hoặc upload.")
            try:
                voice["speed"] = max(0.5, min(1.5, float(voice.get("speed") or 1.0)))
            except (TypeError, ValueError):
                raise UserError("Tốc độ giọng phải là số (0,5–1,5).") from None
            voice["voice_id"] = str(voice.get("voice_id") or "").strip()
            ch.voice = voice
        if isinstance(body.get("brand"), dict):
            ch.brand = {**ch.brand, **{k: str(v) for k, v in body["brand"].items()}}
        if "rivals" in body:
            ch.rivals = [str(x).strip() for x in body["rivals"] if str(x).strip()]
        if "target_minutes" in body:
            try:
                lo, hi = (int(x) for x in body["target_minutes"])
            except (TypeError, ValueError):
                raise UserError("Độ dài mục tiêu là hai số phút, ví dụ 18 và 22.") from None
            if not 1 <= lo <= hi <= 120:
                raise UserError("Độ dài mục tiêu không hợp lệ.")
            ch.target_minutes = [lo, hi]
        if "disclaimer" in body:
            ch.disclaimer = str(body["disclaimer"])
        if "stop_after" in body:
            bad = [s for s in body["stop_after"] if s not in STEPS]
            if bad:
                raise UserError(f"Không có bước {', '.join(map(str, bad))}.")
            ch.stop_after = [s for s in STEPS if s in body["stop_after"]]
        if ch.voice != old_voice:  # video đã đọc giữ giọng cũ, giọng mới chỉ dùng cho video sau
            keep_old_voice(ch, old_voice)
        save_channel(ch)
        return ch.to_json()

    @app.get("/api/channels/{cid}/style")
    def get_style(cid: str) -> dict:
        return {"text": channel(cid).style()}

    @app.put("/api/channels/{cid}/style")
    def put_style(cid: str, body: dict) -> dict:
        ch = channel(cid)
        write_text_atomic(ch.style_path, str(body.get("text") or ""))
        return {"text": ch.style()}

    # ---------- video ----------

    @app.get("/api/channels/{cid}/videos")
    def get_videos(cid: str) -> list[dict]:
        return [video_summary(v) for v in list_videos(channel(cid))]

    @app.post("/api/channels/{cid}/videos")
    def post_video(cid: str, body: dict) -> dict:
        links = body.get("links") or []
        if isinstance(links, str):
            links = links.splitlines()
        v = create_video(channel(cid), str(body.get("topic") or ""), [str(x) for x in links], str(body.get("notes") or ""),
                         today=date.today(), voice_mode=str(body.get("voice_mode") or ""),
                         title=str(body.get("title") or ""), look=str(body.get("look") or looks.DEFAULT))
        return video_summary(v)

    @app.post("/api/channels/{cid}/videos/auto")
    def post_auto_video(cid: str, body: dict | None = None) -> dict:
        """✨ AI làm từ A–Z: tạo video, AI chọn chủ đề và chạy đến khi cần chủ kênh tải clip."""
        body = body or {}
        v = create_video(channel(cid), "", [], "", today=date.today(), auto=True,
                         voice_mode=str(body.get("voice_mode") or ""), hint=str(body.get("hint") or ""),
                         look=str(body.get("look") or looks.DEFAULT))
        job = continue_video(v, st.cfg, jobs=st.jobs, fakes=st.fakes)
        return {"video": video_summary(v), "job": job.to_json() if job else None}

    @app.post("/api/channels/{cid}/videos/from-link")
    def post_link_video(cid: str, body: dict) -> dict:
        """🔗 Từ link YouTube: AI phân tích video của kênh khác, chọn chủ đề tương tự rồi lập dàn ý."""
        v = create_video(channel(cid), "", [], "", today=date.today(), auto=bool(body.get("auto")),
                         voice_mode=str(body.get("voice_mode") or ""), hint=str(body.get("hint") or ""),
                         rival=str(body.get("url") or "").strip() or "-", look=str(body.get("look") or looks.DEFAULT),
                         same=bool(body.get("same")))
        job = continue_video(v, st.cfg, jobs=st.jobs, fakes=st.fakes)
        return {"video": video_summary(v), "job": job.to_json() if job else None}

    def idle(v: Video) -> None:
        job = st.jobs.get(job_key(v))
        if job is not None and job.status in ("cho", "chay"):
            raise UserError("Video này đang chạy một bước. Đợi xong hoặc bấm Dừng rồi thử lại.")

    @app.post("/api/channels/{cid}/videos/{vid}/new-topic")
    def post_new_topic(cid: str, vid: str, body: dict | None = None) -> dict:
        from dclip.videos import save_video, youtube_link

        v = video(cid, vid)
        idle(v)
        if not v.auto and not v.rival:
            raise UserError("Chỉ video AI làm từ A–Z hoặc làm từ link YouTube mới đổi chủ đề tự động được. "
                            "Bấm Sửa chủ đề để tự gõ chủ đề.")
        if body and "hint" in body:
            link, v.hint = youtube_link(str(body.get("hint") or ""))
            v.rival = link or v.rival
        if body and "same" in body:
            v.same = bool(body["same"] and v.rival)
        v.topic, v.links, v.notes = "", [], ""
        save_video(v)
        job = continue_video(v, st.cfg, jobs=st.jobs, fakes=st.fakes, start="outline")
        return {"job": job.to_json() if job else None}

    @app.get("/api/channels/{cid}/videos/{vid}")
    def get_video(cid: str, vid: str) -> dict:
        v = video(cid, vid)
        job = st.jobs.get(job_key(v))
        running = bool(job and job.status in ("cho", "chay"))
        step = next_step(v)  # gọi trước khi đọc trạng thái: có thể vừa sửa lại bước Giọng
        return {"video": v.to_json(), "state": read_state(v), "job": job.to_json() if job else None,
                "capcut": read_json(v.path("capcut.json")), "folder": str(v.folder), "step_names": STEP_NAMES,
                "next": step, "vi": vi.read(v), "rival": rival.read(v),
                "action": next_action(v, running=running), "publish": publish_state(v),
                "steps_info": {s: step_info(v, s, running=running) for s in STEPS},
                "preview": preview.read_preview(v),
                "clips_seen": sum(c["status"] == "da-xem" for c in read_index(v)["clips"])}

    @app.delete("/api/channels/{cid}/videos/{vid}")
    def delete_video(cid: str, vid: str) -> dict:
        """Xoá video: đưa cả thư mục video (clip, giọng, bảng dựng…) vào Thùng rác. Bản nháp CapCut không đụng tới."""
        v = video(cid, vid)
        job = st.jobs.get(job_key(v))
        if job is not None and job.status in ("cho", "chay"):
            raise UserError("Video đang chạy một bước. Bấm ⏸ Tạm dừng, đợi dừng hẳn rồi xoá.")
        if st.fetcher.working_in(v.folder):
            raise UserError("Video đang tìm hoặc tải clip. Bấm ⏹ Dừng tìm hoặc đợi tải xong rồi xoá.")
        (st.fakes.get("trash") or to_recycle_bin)(v.folder)
        return {"ok": True, "trash": True}

    @app.get("/api/channels/{cid}/videos/{vid}/vi")
    def get_vi(cid: str, vid: str) -> Any:
        return vi.read(video(cid, vid))

    @app.post("/api/channels/{cid}/videos/{vid}/vi")
    def post_vi(cid: str, vid: str) -> dict:
        """AI dịch chủ đề, hướng kể, tên chương và mô tả ô clip sang tiếng Việt (không tìm web, rẻ)."""
        v = video(cid, vid)
        vi.translate(v, st.cfg, log=lambda m: None, ask=st.fakes.get("ask"))
        return vi.read(v)

    @app.put("/api/channels/{cid}/videos/{vid}")
    def put_video(cid: str, vid: str, body: dict) -> dict:
        from dclip.videos import save_video

        v = video(cid, vid)
        if "topic" in body and str(body["topic"]).strip():
            v.topic = str(body["topic"]).strip()
        if "title" in body:
            v.title = str(body["title"] or "").strip()
        if "notes" in body:
            v.notes = str(body["notes"])
        if "posted" in body:
            v.posted = (v.posted or datetime.now().isoformat(timespec="seconds")) if body["posted"] else ""
        if "clip_days" in body:
            if body["clip_days"] not in CLIP_DAYS:
                raise UserError("Khoảng ngày của clip không hợp lệ.")
            v.clip_days = body["clip_days"]
        if "links" in body:
            links = body["links"]
            v.links = [s.strip() for s in (links.splitlines() if isinstance(links, str) else links) if str(s).strip()]
        if "voice_mode" in body and str(body["voice_mode"] or "") != v.voice_mode:
            from dclip.videos import VOICE_MODES

            if str(body["voice_mode"] or "") not in VOICE_MODES:
                raise UserError("Cách đọc giọng không hợp lệ.")
            v.voice_mode = str(body["voice_mode"] or "")
            mark_later_stale(v, "edit")
        if "look" in body and looks.check(str(body["look"])) != looks.of(v.look):
            idle(v)
            v.look = str(body["look"])
            mark_later_stale(v, "voice")  # lời và giọng giữ nguyên, chỉ hình đổi
        save_video(v)
        return v.to_json()

    @app.post("/api/channels/{cid}/videos/{vid}/run/{step}")
    def post_run(cid: str, vid: str, step: str) -> dict:
        if step not in RUNNERS:
            raise UserError(f"Không có bước '{step}'.")
        return run_step(video(cid, vid), st.cfg, step, jobs=st.jobs, fakes=st.fakes).to_json()

    @app.post("/api/channels/{cid}/videos/{vid}/status/{step}")
    def post_status(cid: str, vid: str, step: str, body: dict) -> dict:
        """Chủ kênh tự đổi trạng thái một bước (giữ kết quả cũ, hoặc cho làm lại)."""
        v = video(cid, vid)
        idle(v)
        mark_step(v, step, str(body.get("status") or ""))
        return step_info(v, step)

    @app.post("/api/channels/{cid}/videos/{vid}/continue")
    def post_continue(cid: str, vid: str, body: dict | None = None) -> dict:
        start = (body or {}).get("from") or None
        job = continue_video(video(cid, vid), st.cfg, jobs=st.jobs, fakes=st.fakes, start=start)
        return {"job": job.to_json() if job else None}

    @app.post("/api/channels/{cid}/videos/{vid}/approve/{step}")
    def post_approve(cid: str, vid: str, step: str, body: dict | None = None) -> dict:
        v = video(cid, vid)
        drop = (body or {}).get("drop")
        approve(v, step, drop=None if drop is None else [str(k) for k in drop])
        job = continue_video(v, st.cfg, jobs=st.jobs, fakes=st.fakes)
        return {"job": job.to_json() if job else None}

    @app.post("/api/channels/{cid}/videos/{vid}/stop")
    def post_stop(cid: str, vid: str) -> dict:
        st.jobs.stop(job_key(video(cid, vid)))
        return {"ok": True}

    @app.get("/api/channels/{cid}/videos/{vid}/log")
    def get_log(cid: str, vid: str) -> dict:
        v = video(cid, vid)
        job = st.jobs.get(job_key(v))
        if job is not None:
            return {"lines": job.log.lines()}
        logs = sorted((v.folder / "log").glob("*.log"), key=lambda p: p.stat().st_mtime) if (v.folder / "log").is_dir() else []
        if not logs:
            return {"lines": []}
        return {"lines": logs[-1].read_text(encoding="utf-8", errors="replace").splitlines()[-500:]}

    # ---------- dàn ý ----------

    def _with_links(outline: dict) -> dict:
        for s in all_slots(outline):
            s["search"] = [{"query": q, "links": search_links(q)} for q in s.get("queries", [])]
        return outline

    @app.get("/api/channels/{cid}/videos/{vid}/outline")
    def get_outline(cid: str, vid: str) -> Any:
        outline = read_json(video(cid, vid).path("outline.json"))
        return _with_links(outline) if outline else None

    @app.put("/api/channels/{cid}/videos/{vid}/outline")
    def put_outline(cid: str, vid: str, body: dict) -> dict:
        v = video(cid, vid)
        outline = read_json(v.path("outline.json"))
        if outline is None:
            raise UserError("Chưa có dàn ý.")
        keep = {f["id"]: f.get("keep") for f in all_facts(body)}
        for f in all_facts(outline):
            if f["id"] in keep and keep[f["id"]] in (True, False, None):
                f["keep"] = keep[f["id"]]
        new_slots = {s["id"]: s for s in all_slots(body)}
        for s in all_slots(outline):
            ns = new_slots.get(s["id"])
            if ns:
                s["describe"] = str(ns.get("describe", s["describe"]))
                s["queries"] = [str(q).strip() for q in ns.get("queries", s["queries"]) if str(q).strip()]
        write_json_atomic(v.path("outline.json"), outline)
        mark_later_stale(v, "outline")
        return _with_links(outline)

    # ---------- clip ----------

    @app.get("/api/channels/{cid}/videos/{vid}/clips")
    def get_clips(cid: str, vid: str) -> dict:
        v = video(cid, vid)
        index = read_index(v)
        outline = read_json(v.path("outline.json")) or {}
        used = {c.get("slot_guess") for c in index["clips"] if not c.get("skip")}
        missing = [{"id": s["id"], "describe": s.get("describe", ""),
                    "search": [{"query": q, "links": search_links(q)} for q in s.get("queries", [])]}
                   for s in all_slots(outline) if s["id"] not in used]
        waiting = waiting_files(v)
        vi_slots = (vi.read(v) or {}).get("slots") or {}
        slots = [{"id": s["id"], "describe": s.get("describe", ""), "describe_vi": vi_slots.get(s["id"], ""),
                  "queries": list(s.get("queries", [])), "has_clip": s["id"] in used} for s in all_slots(outline)]
        posted = {c["id"]: d.isoformat() for c in index["clips"] if (d := sources.posted_on(c))}
        from dclip import music

        sounds = {c["id"]: {"use": music.treatment(c), "clean": music.clean_file(v.folder, c).is_file()}
                  for c in index["clips"] if c.get("has_audio")}
        songs = {c["id"]: m for c in index["clips"] if (m := fetch.source_for(v, c["file"]).get("music"))}
        return {"clips": index["clips"], "posted": posted, "songs": songs, "sounds": sounds, "missing_slots": missing, "new_files": waiting, "folder": str(v.clips_dir),
                "slots": slots, "lock": lock_info(v), "unseen": unseen_count(v), "tiktok_browser": tiktok_browser(),
                "clip_days": v.clip_days}

    def tiktok_browser() -> str:
        which = str((st.cfg.raw.get("tiktok") or {}).get("browser") or "")
        return which if which in (*browse.EVERYDAY, "dclip") else "edge"

    # ---------- tìm & tải clip ----------

    def pick_for(v: Video):
        """Bấm ⤓ Tải vào DClip trong cửa sổ TikTok → đưa link vào hàng tải của video này."""
        def label(it: dict) -> str:
            if it["status"] == "loi":
                return "✗ " + it["error"][:60]
            if it["status"] == "xong":
                return "✓ Đã có sẵn trong DClip" if it.get("already") else "✓ Đã tải vào DClip"
            return f"⏳ Đang tải {it.get('percent', 0)}%"

        def pick(link: str, slot: str, mark=None) -> str:
            item = st.fetcher.download(v, link, slot=slot, ydl_cls=st.fakes.get("ydl"),
                                       on_change=(lambda it: mark(label(it))) if mark else None)
            return label(item)
        return pick

    @app.get("/api/channels/{cid}/videos/{vid}/fetch")
    def get_fetch(cid: str, vid: str) -> dict:
        return st.fetcher.state(video(cid, vid))

    @app.post("/api/channels/{cid}/videos/{vid}/find")
    def post_find(cid: str, vid: str, body: dict) -> dict:
        v = video(cid, vid)
        query = str(body.get("query") or "").strip()
        if not query:
            raise UserError("Gõ từ khoá để tìm clip.")
        slot = str(body.get("slot") or "tu-do")
        outline = read_json(v.path("outline.json")) or {}
        found = next((s for s in all_slots(outline) if s["id"] == slot), {})
        describe = found.get("describe", "")
        more = [] if body.get("only") else list(found.get("queries", []))  # tìm cả các từ khoá khác của ô
        return st.fetcher.search(v, cfg=st.cfg, slot=slot, query=query, describe=describe, collect=collector(v),
                                 more=more, hear=hearer(), ask=st.fakes.get("ask"), http=st.fakes.get("http"))

    def collector(v):
        return st.fakes.get("collect") or (lambda q: browse.collect_tiktok(q, on_pick=pick_for(v), deep=bool(v.clip_days),
                                                                             **own_window()))

    def hearer():
        return st.fakes.get("hear") if "collect" in st.fakes else fetch.hear

    def own_window() -> dict:
        return browse.own_browser(str((st.cfg.raw.get("tiktok") or {}).get("search") or ""), st.cfg.data_dir())

    @app.post("/api/tiktok-login")
    def post_tiktok_login() -> dict:
        """Mở cửa sổ TikTok riêng ở trang đăng nhập; đăng nhập một lần, các lần AI tìm sau dùng lại."""
        (st.fakes.get("open_login") or browse.open_login)(**own_window())
        return {"ok": True, "message": "Đã mở cửa sổ TikTok riêng. Đăng nhập xong thì đóng cửa sổ đó lại rồi bấm AI tìm."}

    @app.post("/api/channels/{cid}/videos/{vid}/clips/review")
    def post_clips_review(cid: str, vid: str, body: dict | None = None) -> dict:
        """AI xem lại các clip trong `ids` (không gửi thì mọi clip chưa bị Bỏ) và nhận xét bằng tiếng Việt (dùng được / tạm / không nên dùng)."""
        from dclip.clips import review_again

        v = video(cid, vid)
        job = st.jobs.get(job_key(v))
        if job is not None and job.status in ("cho", "chay"):
            raise UserError("Video đang chạy một bước. Đợi xong hoặc bấm ⏸ Tạm dừng rồi cho AI xem lại clip.")
        ids = [str(k) for k in body["ids"]] if body and "ids" in body else None
        n = review_again(v, ids)
        if not n:
            raise UserError("Chưa có clip nào AI đã xem. Bỏ clip vào thư mục rồi bấm Nhận clip & AI xem.")
        return {"count": n, "job": run_step(v, st.cfg, "clips", jobs=st.jobs, fakes=st.fakes, only=ids).to_json()}

    @app.post("/api/channels/{cid}/videos/{vid}/find-stop")
    def post_find_stop(cid: str, vid: str) -> dict:
        n = st.fetcher.stop(video(cid, vid))
        return {"stopped": n, "message": f"Đã dừng {n} ô đang tìm." if n else "Không có ô nào đang tìm."}

    @app.post("/api/channels/{cid}/videos/{vid}/find-all")
    def post_find_all(cid: str, vid: str, body: dict | None = None) -> dict:
        """Tìm lần lượt mọi ô còn thiếu clip mà chưa có kết quả; bạn vẫn tự chọn clip nào tải."""
        v = video(cid, vid)
        outline = read_json(v.path("outline.json")) or {}
        used = {c.get("slot_guess") for c in read_index(v)["clips"] if not c.get("skip")}
        done = st.fetcher.state(v)["searches"]
        queued = []
        for s in all_slots(outline):
            prev = done.get(s["id"]) or {}
            if s["id"] in used or not s.get("queries") or prev.get("status") == "dang-tim" or prev.get("results"):
                continue
            q = list(s["queries"])
            st.fetcher.search(v, cfg=st.cfg, slot=s["id"], query=q[0], more=q[1:], describe=s.get("describe", ""),
                              collect=collector(v), hear=hearer(), ask=st.fakes.get("ask"), http=st.fakes.get("http"))
            queued.append(s["id"])
        msg = (f"Đã xếp {len(queued)} ô vào hàng tìm, DClip tìm lần lượt (mỗi ô 1–2 phút)." if queued
               else "Không còn ô nào cần tìm: các ô đã có clip hoặc đã có kết quả.")
        return {"queued": queued, "message": msg}

    @app.get("/api/channels/{cid}/videos/{vid}/peek")
    def get_peek(cid: str, vid: str, url: str) -> FileResponse:
        v = video(cid, vid)
        try:
            path = fetch.peek(url, v, ydl_cls=st.fakes.get("ydl"))
        except UserError:
            raise
        except Exception as exc:  # noqa: BLE001 - yt-dlp lỗi → báo dễ hiểu
            raise UserError(fetch._error_text(exc).replace("Không tải được", "Không xem được")) from exc
        return FileResponse(path, media_type="video/mp4")

    @app.post("/api/channels/{cid}/videos/{vid}/download")
    def post_download(cid: str, vid: str, body: dict) -> dict:
        v = video(cid, vid)
        url = str(body.get("url") or "").strip()
        if not url.startswith(("https://", "http://")):
            raise UserError("Dán link video (https://…).")
        return st.fetcher.download(v, url, slot=str(body.get("slot") or ""), ydl_cls=st.fakes.get("ydl"))

    @app.post("/api/channels/{cid}/videos/{vid}/download-all")
    def post_download_all(cid: str, vid: str) -> dict:
        """Tải hết clip AI đã tìm thấy mà chưa tải."""
        n = st.fetcher.download_all(video(cid, vid), ydl_cls=st.fakes.get("ydl"))
        return {"queued": n, "message": f"Đang tải {n} clip. Tải xong bấm Nhận clip để AI xem." if n
                else "Không còn clip nào để tải. Bấm Tìm tất cả ô còn thiếu trước."}

    @app.post("/api/channels/{cid}/videos/{vid}/tiktok-window")
    def post_tiktok_window(cid: str, vid: str, body: dict) -> dict:
        v = video(cid, vid)
        query = str(body.get("query") or "").strip()
        url = f"https://www.tiktok.com/search/video?{urlencode({'q': query})}" if query else "https://www.tiktok.com/"

        which = tiktok_browser()
        if which != "dclip":
            (st.fakes.get("open_everyday") or browse.open_everyday)(url, which)
            return {"ok": True, "url": url}
        opener = st.fakes.get("open_window") or browse.open_window
        opener(url, slot=str(body.get("slot") or ""), on_pick=pick_for(v), **own_window())
        return {"ok": True, "url": url}

    @app.put("/api/channels/{cid}/videos/{vid}/clips/{kid}")
    def put_clip(cid: str, vid: str, kid: str, body: dict) -> dict:
        v = video(cid, vid)
        index, c = clip_entry(v, kid)
        if "handle" in body:
            handle = str(body["handle"] or "").strip()
            if handle and not handle.startswith("@"):
                handle = "@" + handle
            c["handle"], c["handle_from"] = handle, "tay" if handle else ""
        if "source_url" in body:
            c["source_url"] = str(body["source_url"] or "").strip()
        if "sound" in body:
            from dclip import music

            if body["sound"] not in music.CHOICES:
                raise UserError("Chỉ chọn được: tự động, tách nhạc, tắt tiếng hoặc tiếng gốc.")
            c["sound"] = body["sound"]
            c.pop("lufs", None)  # tiếng khác thì đo lại độ to
        skip_changed = "skip" in body and bool(body["skip"]) != bool(c.get("skip"))
        if "skip" in body:
            c["skip"] = bool(body["skip"])
        save_index(v, index)
        # Bỏ/dùng lại clip đổi bảng dựng; @tên, link nguồn chỉ hiện trên bản CapCut nên chỉ CapCut cần xuất lại.
        mark_later_stale(v, "clips" if skip_changed else "voice")
        return c

    @app.post("/api/channels/{cid}/videos/{vid}/clips/{kid}/source")
    def post_clip_source(cid: str, vid: str, kid: str, body: dict) -> dict:
        v = video(cid, vid)
        index, c = clip_entry(v, kid)
        url = str(body.get("url") or "").strip()
        c["source_url"] = url
        http = st.fakes.get("http")
        own = http is None
        http = http or httpx.Client()
        try:
            handle, how = sources.handle_from_url(url, http=http)
        finally:
            if own:
                http.close()
        if handle and c.get("handle_from") != "tay":
            c["handle"], c["handle_from"] = handle, how
        save_index(v, index)
        return c

    @app.post("/api/channels/{cid}/videos/{vid}/clips/upload")
    async def post_clip_upload(cid: str, vid: str, files: list[UploadFile] = File(...)) -> dict:
        v = video(cid, vid)
        names = [_safe_name(f.filename or "") for f in files]
        saved = []
        for f, name in zip(files, names):
            target = v.clips_dir / name
            stem, suffix, n = target.stem, target.suffix, 1
            while target.exists():
                n += 1
                target = v.clips_dir / f"{stem} ({n}){suffix}"
            with open(target, "wb") as out:
                while chunk := await f.read(1 << 20):
                    out.write(chunk)
            saved.append(target.name)
        return {"saved": saved}

    @app.get("/api/channels/{cid}/videos/{vid}/media/{kid}")
    def get_media(cid: str, vid: str, kid: str, clean: bool = False) -> FileResponse:
        """File clip; `clean`: bản đã tách nhạc để nghe so với bản gốc."""
        from dclip import music

        v = video(cid, vid)
        _, c = clip_entry(v, kid)
        if clean:
            path = music.clean_file(v.folder, c)
            if not path.is_file():
                raise UserError("Clip này chưa có bản đã tách nhạc.")
            return FileResponse(path)
        return FileResponse(v.folder / c["file"])

    @app.get("/api/channels/{cid}/videos/{vid}/sheet/{kid}")
    def get_sheet(cid: str, vid: str, kid: str) -> FileResponse:
        v = video(cid, vid)
        clip_entry(v, kid)
        path = work_dir(v, kid) / "sheet.jpg"
        if not path.is_file():
            raise UserError("Clip này chưa có bảng khung hình.")
        return FileResponse(path, media_type="image/jpeg")

    # ---------- bảng dựng ----------

    @app.get("/api/channels/{cid}/videos/{vid}/edit")
    def get_edit(cid: str, vid: str) -> Any:
        return read_json(video(cid, vid).path("edit.json"))

    @app.put("/api/channels/{cid}/videos/{vid}/edit")
    def put_edit(cid: str, vid: str, body: dict) -> dict:
        return save_edit(video(cid, vid), body)

    @app.post("/api/channels/{cid}/videos/{vid}/edit/{gid}/rewrite")
    def post_rewrite(cid: str, vid: str, gid: str, body: dict) -> dict:
        v = video(cid, vid)
        logs: list[str] = []
        return rewrite_segment(v, st.cfg, gid, str(body.get("note") or ""), log=logs.append, ask=st.fakes.get("ask"))

    @app.post("/api/channels/{cid}/videos/{vid}/edit/review")
    def post_review(cid: str, vid: str) -> dict:
        from dclip.edit import review_board

        v = video(cid, vid)
        idle(v)
        edit = review_board(v, st.cfg, log=lambda m: None, ask=st.fakes.get("ask"))
        if edit.get("review"):
            mark_later_stale(v, "edit")
        return edit

    @app.post("/api/channels/{cid}/videos/{vid}/edit/summaries")
    def post_summaries(cid: str, vid: str) -> dict:
        """📝 AI viết tóm tắt cạnh clip cho các đoạn chưa có."""
        from dclip.edit import write_summaries

        v = video(cid, vid)
        idle(v)
        return write_summaries(v, st.cfg, log=lambda m: None, ask=st.fakes.get("ask"))

    @app.get("/api/channels/{cid}/videos/{vid}/publish")
    def get_publish(cid: str, vid: str) -> Any:
        from dclip.publish import read_publish

        return read_publish(video(cid, vid))

    @app.post("/api/channels/{cid}/videos/{vid}/publish")
    def post_publish(cid: str, vid: str) -> dict:
        from dclip.publish import run_publish

        return run_publish(video(cid, vid), st.cfg, log=lambda m: None, ask=st.fakes.get("ask"))

    @app.post("/api/channels/{cid}/videos/{vid}/publish/keep")
    def post_publish_keep(cid: str, vid: str) -> dict:
        from dclip.publish import keep_publish

        return keep_publish(video(cid, vid))

    @app.post("/api/channels/{cid}/videos/{vid}/edit/trim")
    def post_trim(cid: str, vid: str) -> dict:
        from dclip.edit import trim_board

        v = video(cid, vid)
        idle(v)
        return trim_board(v)

    @app.get("/api/channels/{cid}/videos/{vid}/edit/stats")
    def get_edit_stats(cid: str, vid: str) -> dict:
        v = video(cid, vid)
        return stats(read_edit(v), read_index(v), read_voice_index(v), read_json(v.path("outline.json")))

    @app.get("/api/channels/{cid}/videos/{vid}/edit/{gid}/preview.png")
    def get_preview(cid: str, vid: str, gid: str) -> FileResponse:
        v = video(cid, vid)
        edit = read_edit(v)
        seg = next((s for s in edit["segments"] if s["id"] == gid), None)
        out = v.folder / "graphics"
        accent = str(v.channel.brand.get("accent") or graphics.DEFAULT_ACCENT)
        modern = looks.of(v.look) == looks.NOTES
        if seg is not None and seg["kind"] == "clip" and modern:
            c = next((c for c in read_index(v).get("clips", []) if c["id"] == seg["clip"]), None)
            path = side_preview(v.folder, seg, c, accent=accent, graphics_dir=out) if c else None
            if path is not None:
                return FileResponse(path, media_type="image/png")
        if seg is None or seg["kind"] == "clip":
            raise UserError("Đoạn này không có đồ hoạ.")
        chapter = 1
        for s in edit["segments"]:
            if s["kind"] == "chapter":
                chapter = int(s.get("number") or chapter)
            if s["id"] == gid:
                break
        facts = {f["id"]: f for f in all_facts(read_json(v.path("outline.json")) or {})}
        clips_by_id = {c["id"]: c for c in read_index(v).get("clips", [])}
        frozen = (seg.get("freeze") or {}).get("clip") in clips_by_id
        if seg["kind"] == "chapter":
            path = (graphics.chapter_light(chapter, seg["title"], accent=accent, out_dir=out) if modern
                    else graphics.chapter_card(chapter, seg["title"], out_dir=out))
        elif seg.get("visual") == "freeze" and frozen:
            path = freeze_png(v.folder, clips_by_id[seg["freeze"]["clip"]], seg["freeze"]["at"],
                              style="mono" if modern else str(v.channel.brand.get("freeze") or "dim"), graphics_dir=out)
        elif seg.get("visual") == "article" and seg.get("fact") in facts:
            path = graphics.article_card(facts[seg["fact"]], accent=accent, out_dir=out)
        elif seg.get("visual") == "quote" and seg.get("fact") in facts:
            f = facts[seg["fact"]]
            path = graphics.quote_card(f["quote"], f["source_name"], accent=accent, out_dir=out)
        elif seg.get("visual") == "number" and seg.get("fact") in facts and seg.get("big"):
            path = graphics.number_card(seg["big"], seg.get("note", ""), facts[seg["fact"]]["source_name"], accent=accent, out_dir=out)
        else:
            lines = [x for x in re.split(r"(?<=[.!?])\s+", str(seg.get("text") or "").strip()) if x][:4]
            path = graphics.kinetic_card(seg.get("label", ""), lines, shown=len(lines) or 1, chapter=chapter,
                                         accent=accent, out_dir=out, light=modern)
        return FileResponse(path, media_type="image/png")

    # ---------- hình minh hoạ cạnh clip ----------

    def _pixabay(run):
        """Gọi `run(http)` bằng kết nối thật, hoặc kết nối giả khi test."""
        if st.fakes.get("http") is not None:
            return run(st.fakes["http"])
        with httpx.Client() as http:
            return run(http)

    def _photos_for(q: str) -> list[dict]:
        key = st.cfg.secret(photos.KEY)
        return _pixabay(lambda http: photos.search(q, key=key, cache=photos.cache_dir(st.cfg), http=http))

    @app.get("/api/channels/{cid}/videos/{vid}/prop.png")
    def get_prop_png(cid: str, vid: str, icon: str = "", text: str = "", note: str = "", image: str = "") -> FileResponse:
        v = video(cid, vid)
        p = props.shape({"icon": icon, "text": text, "note": note, "image": image})
        path = graphics.prop_card(p["icon"], p["text"], p["note"], image=props.photo_path(v.folder, p),
                                  out_dir=v.folder / "graphics")
        return FileResponse(path, media_type="image/png")

    @app.get("/api/channels/{cid}/videos/{vid}/photos")
    def get_photos(cid: str, vid: str, q: str = "") -> list[dict]:
        video(cid, vid)
        return _photos_for(q)

    @app.post("/api/channels/{cid}/videos/{vid}/photos")
    def post_photo(cid: str, vid: str, body: dict) -> dict:
        v = video(cid, vid)
        hit = next((x for x in _photos_for(str(body.get("q") or "")) if x["id"] == str(body.get("id"))), None)
        if hit is None:
            raise UserError("Ảnh này không còn trong kết quả. Tìm lại rồi chọn.")
        return _pixabay(lambda http: photos.fetch(hit, v.folder / props.FOLDER, http=http))

    @app.post("/api/channels/{cid}/videos/{vid}/photos/upload")
    async def post_photo_upload(cid: str, vid: str, file: UploadFile = File(...)) -> dict:
        v = video(cid, vid)
        data = await file.read(photos.BIGGEST + 1)
        if len(data) > photos.BIGGEST:
            raise UserError("Ảnh nặng quá 15 MB. Chọn ảnh nhỏ hơn.")
        ext = photos.check_image(data)
        folder = v.folder / props.FOLDER
        folder.mkdir(parents=True, exist_ok=True)
        name = f"may-{hashlib.sha1(data).hexdigest()[:12]}.{ext}"
        (folder / name).write_bytes(data)
        return {"image": name, "credit": ""}

    @app.post("/api/channels/{cid}/videos/{vid}/photos/fill")
    def post_photos_fill(cid: str, vid: str) -> dict:
        v = video(cid, vid)
        idle(v)
        edit = read_edit(v)
        st.cfg.secret(photos.KEY)
        notes = _pixabay(lambda http: photos.fill(v, st.cfg, edit["segments"], http=http))
        edit["warnings"] = [w for w in edit.get("warnings") or [] if "hình vẽ" not in w] + notes
        write_json_atomic(v.path("edit.json"), edit)
        mark_later_stale(v, "voice")
        return {"edit": edit, "notes": notes}

    # ---------- giọng ----------

    @app.get("/api/channels/{cid}/videos/{vid}/voice")
    def get_voice(cid: str, vid: str) -> dict:
        from dclip.voice import voice_of

        v = video(cid, vid)
        return {**read_voice_index(v), "voice": voice_of(v)}

    @app.post("/api/channels/{cid}/videos/{vid}/voice/use-channel")
    def post_use_channel_voice(cid: str, vid: str) -> dict:
        from dclip.voice import use_channel_voice

        v = video(cid, vid)
        idle(v)
        use_channel_voice(v)
        return get_voice(cid, vid)

    @app.post("/api/channels/{cid}/videos/{vid}/voice/{gid}/upload")
    async def post_voice_upload(cid: str, vid: str, gid: str, file: UploadFile = File(...)) -> dict:
        v = video(cid, vid)
        data = await file.read()
        return save_upload(v, gid, data, Path(file.filename or "").suffix)

    @app.post("/api/channels/{cid}/videos/{vid}/voice/{gid}/redo")
    def post_voice_redo(cid: str, vid: str, gid: str, body: dict | None = None) -> dict:
        from dclip.voice import redo_segment

        v = video(cid, vid)
        idle(v)
        text = (body or {}).get("text")
        return redo_segment(v, st.cfg, gid, text=str(text) if text is not None else None,
                            client=st.fakes.get("client"), transcribe=st.fakes.get("transcribe"))

    # ---------- kịch bản và giọng của chủ kênh ----------

    def own_state(v: Video) -> dict:
        from dclip import own

        from dclip import script_review

        text = own.read_script(v)
        return {"script": text, "lines": len(own.script_lines(text)) if text else 0,
                "voice_files": [p.name for p in own.voice_parts(v)], "locked": bool(text) and own.has_own_voice(v),
                "review": script_review.read(v) if text else None, "title": v.title}

    @app.get("/api/channels/{cid}/videos/{vid}/own")
    def get_own(cid: str, vid: str) -> dict:
        return own_state(video(cid, vid))

    @app.put("/api/channels/{cid}/videos/{vid}/script")
    def put_script(cid: str, vid: str, body: dict) -> dict:
        from dclip import own

        v = video(cid, vid)
        own.save_script(v, str(body.get("text") or ""))
        mark_later_stale(v, "clips")  # bảng dựng, giọng, CapCut phải làm lại theo kịch bản mới
        return own_state(v)

    @app.post("/api/channels/{cid}/videos/{vid}/script/restore")
    def post_script_restore(cid: str, vid: str) -> dict:
        """Dùng lại kịch bản gốc chủ kênh dán vào (bỏ các chỗ AI đã sửa)."""
        from dclip import script_review

        v = video(cid, vid)
        if not v.path(script_review.ORIGINAL).is_file():
            raise UserError("Không có bản gốc: AI chưa sửa kịch bản này.")
        script_review.restore(v)
        mark_later_stale(v, "clips")
        return own_state(v)

    @app.post("/api/channels/{cid}/videos/{vid}/own-voice")
    async def post_own_voice(cid: str, vid: str, files: list[UploadFile] = File(...)) -> dict:
        from dclip import own

        v = video(cid, vid)
        parts = [(Path(str(f.filename or "giong.mp3").replace("\\", "/")).name, await f.read()) for f in files]
        own.save_voice_parts(v, parts)
        mark_later_stale(v, "edit")
        return own_state(v)

    @app.delete("/api/channels/{cid}/videos/{vid}/own-voice")
    def delete_own_voice(cid: str, vid: str) -> dict:
        import shutil

        from dclip import own

        v = video(cid, vid)
        shutil.rmtree(v.folder / own.OWN_DIR, ignore_errors=True)
        mark_later_stale(v, "edit")
        return own_state(v)

    @app.get("/api/channels/{cid}/videos/{vid}/voice/{gid}/audio")
    def get_voice_audio(cid: str, vid: str, gid: str) -> FileResponse:
        v = video(cid, vid)
        item = read_voice_index(v)["items"].get(gid)
        if not item or not (v.folder / item["file"]).is_file():
            raise UserError("Đoạn này chưa có giọng.")
        return FileResponse(v.folder / item["file"])

    # ---------- CapCut, thư mục ----------

    @app.get("/api/channels/{cid}/videos/{vid}/capcut")
    def get_capcut(cid: str, vid: str) -> dict:
        v = video(cid, vid)
        home = st.fakes.get("home") or capcut_home(st.cfg)
        draft = draft_of(home, v.channel.id, v.id) if home else None
        return {"result": read_json(v.path("capcut.json")), "has_capcut": home is not None,
                "draft": draft.as_posix() if draft else None}

    @app.get("/api/channels/{cid}/videos/{vid}/preview")
    def get_preview(cid: str, vid: str) -> dict:
        return preview.read_preview(video(cid, vid))

    @app.post("/api/channels/{cid}/videos/{vid}/preview")
    def post_preview(cid: str, vid: str) -> dict:
        v = video(cid, vid)
        idle(v)
        return run_preview_job(v, st.cfg, jobs=st.jobs).to_json()

    @app.get("/api/channels/{cid}/videos/{vid}/preview.mp4")
    def get_preview_file(cid: str, vid: str) -> FileResponse:
        path = video(cid, vid).path(preview.FILE)
        if not path.is_file():
            raise UserError("Chưa có bản xem thử. Bấm 🎬 Ghép bản xem thử.")
        return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "no-store"})

    @app.post("/api/open-capcut")
    def post_open_capcut() -> dict:
        home = st.fakes.get("home") or capcut_home(st.cfg)
        if home is None or not home.exe.is_file():
            raise UserError("Không thấy CapCut trên máy. Mở CapCut bằng tay.")
        open_path(home.exe)
        return {"ok": True}

    @app.post("/api/channels/{cid}/videos/{vid}/open-folder/{what}")
    def post_open_folder(cid: str, vid: str, what: str) -> dict:
        v = video(cid, vid)
        targets = {"clips": v.clips_dir, "video": v.folder}
        if what not in targets:
            raise UserError("Không mở được thư mục này.")
        open_path(targets[what])
        return {"ok": True}

    # ---------- trang ----------

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})

    @app.middleware("http")
    async def _no_cache(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
