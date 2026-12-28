"""Chạy một bước, hoặc chạy tiếp các bước còn lại của một video, trong hàng việc của kênh."""

from __future__ import annotations

import inspect
import time
from collections.abc import Callable

from dclip.clips import lock_info, run_clips
from dclip.config import Config
from dclip.edit import run_edit
from dclip.errors import Stopped, UserError
from dclip.export import run_capcut
from dclip.jobs import UNEXPECTED, Job, Jobs
from dclip.log import get_logger
from dclip.outline import run_outline
from dclip.publish import run_publish
from dclip.videos import STEP_NAMES, STEPS, Video, mark_later_stale, read_state, set_step, stops_after
from dclip.voice import run_voice

_log = get_logger("steps")
RUNNERS: dict[str, Callable[..., object]] = {"outline": run_outline, "clips": run_clips, "edit": run_edit,
                                             "voice": run_voice, "capcut": run_capcut}
PUBLISH = run_publish  # video A–Z: sau CapCut thì AI viết luôn thẻ Đăng
APPROVABLE = {"edit": "edit.json"}
WAIT_AFTER = {"outline": ("clips", "Tải clip vào thư mục clips rồi bấm Nhận clip.")}


def job_key(v: Video) -> str:
    return f"{v.channel.id}/{v.id}"


def _call(step: str, v: Video, cfg: Config, job: Job, fakes: dict | None, **more) -> None:
    runner = RUNNERS[step]
    accepted = inspect.signature(runner).parameters
    extra = {k: val for k, val in (fakes or {}).items() if k in accepted}
    if "stop" in accepted:
        extra["stop"] = job.stop
    extra.update(more)
    job.log(f"— {STEP_NAMES[step]} —")
    try:
        runner(v, cfg, log=job.log, **extra)
    except Stopped:
        set_step(v, step, "da-dung")
        raise
    except UserError as exc:
        if read_state(v)["steps"][step]["status"] not in ("cho-ban", "loi"):
            set_step(v, step, "loi", error=str(exc))
        raise
    except Exception:
        set_step(v, step, "loi", error=UNEXPECTED)
        raise


def _publish(v: Video, cfg: Config, job: Job, fakes: dict | None) -> None:
    job.log("— Đăng —")
    try:
        PUBLISH(v, cfg, log=job.log, ask=(fakes or {}).get("ask"))
    except UserError as exc:  # thẻ Đăng hỏng không làm hỏng video: bấm Viết lại ở thẻ Đăng
        job.log(f"Chưa viết được thẻ Đăng: {exc}")


def _log_path(v: Video, what: str):
    return v.folder / "log" / f"{what}-{time.strftime('%Y%m%d-%H%M%S')}.log"


def run_step(v: Video, cfg: Config, step: str, *, jobs: Jobs, fakes: dict | None = None, **more) -> Job:
    """Chạy một bước; `more` là tham số riêng của bước (vd `only` của Nhận clip)."""
    if step not in RUNNERS:
        raise UserError(f"Không có bước '{step}'.")
    return jobs.submit(v.channel.id, job_key(v), lambda job: _call(step, v, cfg, job, fakes, **more),
                       log_path=_log_path(v, step), title=STEP_NAMES[step])


def run_preview_job(v: Video, cfg: Config, *, jobs: Jobs) -> Job:
    """🎬 Ghép bản xem thử chạy nền, chung hàng đợi với các bước của video (không chạy chồng lên nhau)."""
    from dclip.preview import run_preview

    def fn(job: Job) -> None:
        job.log("— Xem thử —")
        run_preview(v, cfg, log=job.log, stop=job.stop)

    return jobs.submit(v.channel.id, job_key(v), fn, log_path=_log_path(v, "xem-thu"), title="Xem thử")


def approve(v: Video, step: str, drop: list[str] | None = None) -> None:
    """Chủ kênh duyệt bước đang chờ (chốt clip, bảng dựng): đánh dấu xong để chạy tiếp không làm lại bước đó."""
    if step == "clips":
        from dclip.clips import lock_clips

        lock_clips(v, drop)
        return
    if step not in APPROVABLE or not v.path(APPROVABLE[step]).is_file():
        raise UserError("Bước này chưa có gì để duyệt.")
    if step == "edit":
        from dclip.edit import NO_CLIP_ON_BOARD, board_clip_count

        if board_clip_count(v) == 0:
            raise UserError(NO_CLIP_ON_BOARD)
    set_step(v, step, "xong")


def mark_step(v: Video, step: str, status: str) -> None:
    """Chủ kênh tự đổi trạng thái: `xong` = giữ kết quả đang có, không làm lại; `can-chay-lai` = cho làm lại.
    Chỉ nhận `xong` khi kết quả của bước thật sự có và dùng được."""
    if step not in RUNNERS:
        raise UserError(f"Không có bước '{step}'.")
    name = STEP_NAMES[step]
    if status == "can-chay-lai":
        if read_state(v)["steps"][step]["status"] == "chua-chay":
            raise UserError(f"Bước {name} chưa làm lần nào nên chưa có gì để làm lại.")
        set_step(v, step, "can-chay-lai", why="Bạn đánh dấu bước này cần làm lại.")
        mark_later_stale(v, step)
        return
    if status != "xong":
        raise UserError("Chỉ đổi được sang Xong hoặc Cần chạy lại.")
    if step == "outline" and not v.path("outline.json").is_file():
        raise UserError("Chưa có dàn ý nào để giữ. Bấm Chạy lại để AI viết dàn ý.")
    if step == "clips":
        from dclip.clips import read_index, unseen_count

        left = unseen_count(v)
        if left:
            raise UserError(f"Còn {left} clip AI chưa xem. Bấm Chạy lại để AI xem, hoặc tích Bỏ các clip đó.")
        if lock_info(v)["ready"]:
            raise UserError("Clip đang chờ bạn chốt. Bấm Chốt clip ở thẻ Clip.")
        if not any(c["status"] == "da-xem" and not c.get("skip") for c in read_index(v)["clips"]):
            raise UserError("Chưa có clip nào dùng được nên chưa đánh dấu xong được. Tải clip trước.")
    if step == "edit":
        approve(v, "edit")
        return
    if step == "voice":
        from dclip.voice import voice_gaps

        gaps = voice_gaps(v)
        if gaps:
            raise UserError(f"Đoạn {', '.join(gaps)} chưa có giọng đúng với lời hiện tại. Bấm Chạy lại: "
                            "DClip chỉ đọc các đoạn này.")
    if step == "capcut" and not v.path("capcut.json").is_file():
        raise UserError("Chưa xuất bản nháp CapCut lần nào. Bấm Chạy lại để xuất.")
    set_step(v, step, "xong")


def _settle_voice(v: Video) -> None:
    """Bảng dựng đổi mà lời bình nào cũng đã có giọng đọc đúng lời hiện tại → giọng vẫn xong, không bắt đọc lại.
    Chủ kênh tự đánh dấu cần làm lại (có `why`) thì giữ nguyên ý họ."""
    from dclip.voice import voice_gaps

    steps = read_state(v)["steps"]
    if (steps["voice"]["status"] == "can-chay-lai" and not steps["voice"].get("why")
            and v.path("edit.json").is_file() and all(steps[s]["status"] == "xong" for s in STEPS[:STEPS.index("voice")])
            and not voice_gaps(v, strict=True)):
        set_step(v, "voice", "xong")


def next_step(v: Video) -> str | None:
    """Bước đầu tiên chưa xong. Thư mục clip có file mới chưa nhận thì quay về Nhận clip (và các bước sau
    thành cần chạy lại), để ▶ Chạy tiếp không bỏ qua clip vừa tải."""
    from dclip.clips import waiting_files

    if read_state(v)["steps"]["clips"]["status"] == "xong" and waiting_files(v):
        mark_later_stale(v, "outline")
    _settle_voice(v)
    state = read_state(v)["steps"]
    return next((s for s in STEPS if state[s]["status"] != "xong"), None)


def continue_video(v: Video, cfg: Config, *, jobs: Jobs, fakes: dict | None = None, start: str | None = None) -> Job | None:
    """Chạy lần lượt từ bước đầu tiên chưa xong (hoặc chạy lại từ `start`); dừng khi một bước chờ chủ kênh, lỗi,
    hoặc ở bước có trong `stop_after`."""
    if start is not None and start not in RUNNERS:
        raise UserError(f"Không có bước '{start}'.")
    if start is None:
        step = next_step(v)
        if step is None:
            return None
        if step == "clips" and lock_info(v)["ready"]:
            raise UserError("Clip đang chờ bạn chốt. Xem nhận xét của AI ở thẻ Clip rồi bấm Chốt clip; "
                            "chốt xong AI mới viết lời và đọc giọng.")
        if step in APPROVABLE and read_state(v)["steps"][step]["status"] == "cho-ban" and v.path(APPROVABLE[step]).is_file():
            raise UserError(f"{STEP_NAMES[step]} đang chờ bạn duyệt. Bấm Duyệt & chạy tiếp ở thẻ {STEP_NAMES[step]}, "
                            f"hoặc chọn Chạy lại từ {STEP_NAMES[step]} để AI làm lại.")
    first = [start] if start else []

    def fn(job: Job) -> None:
        ran: set[str] = set()
        while True:
            if job.stop.is_set():
                job.log("Đã dừng.")
                return
            step = first.pop() if first else next_step(v)
            if step in ran:  # chặn lặp vòng: một lượt chạy không làm lại bước vừa xong
                job.log(f"Dừng: bước {STEP_NAMES[step]} vừa chạy xong lại báo cần chạy lại. Xem thẻ {STEP_NAMES[step]}.")
                return
            if step is not None:
                ran.add(step)
            if step is None:
                if v.auto:
                    _publish(v, cfg, job, fakes)
                job.log("Đã xong mọi bước.")
                return
            _call(step, v, cfg, job, fakes)
            status = read_state(v)["steps"][step]["status"]
            if status != "xong":
                return
            if stops_after(v, step):
                nxt, why = WAIT_AFTER.get(step, (None, ""))
                if nxt is not None:
                    set_step(v, nxt, "cho-ban", why=why)
                job.log(f"Dừng sau bước {STEP_NAMES[step]} để chủ kênh xem.")
                return

    title = f"Chạy lại từ {STEP_NAMES[start]}" if start else "Chạy tiếp"
    return jobs.submit(v.channel.id, job_key(v), fn, log_path=_log_path(v, "chay-tiep"), title=title)
