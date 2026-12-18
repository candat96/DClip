"""Bước CapCut: vẽ đồ hoạ, dựng dòng thời gian, ghi bản nháp ở chỗ tạm rồi đặt vào CapCut."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from dclip.capcut.install import CAPCUT_OPEN, NO_CAPCUT, CapCutHome, capcut_running, draft_of, find_capcut, install
from dclip.capcut.writer import write_draft
from dclip.clips import read_index
from dclip.config import Config
from dclip.edit import read_edit
from dclip.errors import CapCutOpen, UserError
from dclip.store import read_json, sha1_text, write_json_atomic
from dclip.timeline import build_timeline
from dclip.videos import Video, set_step
from dclip.voice import read_voice_index

Log = Callable[[str], None]
STAGING = "capcut-tam"


def capcut_home(cfg: Config) -> CapCutHome | None:
    """CapCut trên máy; trang Cài đặt có thể chỉ thư mục bản nháp khác."""
    root = str((cfg.raw.get("capcut") or {}).get("draft_root") or "").strip()
    if root:
        r = Path(root)
        meta = r / "root_meta_info.json"
        return CapCutHome(r.parent.parent.parent.parent / "Apps" / "CapCut.exe", r, meta) if meta.is_file() else None
    return find_capcut()


def fingerprint(v: Video) -> str:
    parts = [json.dumps(read_json(v.path(name)) or {}, sort_keys=True, ensure_ascii=False)
             for name in ("edit.json", "voice/index.json", "clips/index.json")]
    return sha1_text("|".join(parts))


def exported_draft(v: Video, cfg: Config) -> Path | None:
    """Thư mục bản nháp CapCut đã xuất của video này (nếu còn)."""
    home = capcut_home(cfg)
    return draft_of(home, v.channel.id, v.id) if home else None


def run_capcut(v: Video, cfg: Config, *, log: Log, home: CapCutHome | None = None,
               running: Callable[[], bool] | None = None, stop=None) -> dict:
    set_step(v, "capcut", "dang-chay")
    if (running or capcut_running)():
        set_step(v, "capcut", "cho-ban", why=CAPCUT_OPEN)
        raise CapCutOpen(CAPCUT_OPEN)
    home = home or capcut_home(cfg)
    if home is None:
        set_step(v, "capcut", "loi", error=NO_CAPCUT)
        raise UserError(NO_CAPCUT)
    try:
        log("Vẽ đồ hoạ và xếp dòng thời gian…")
        timeline = build_timeline(read_edit(v), read_index(v), read_voice_index(v), folder=v.folder, channel=v.channel,
                                  graphics_dir=v.folder / "graphics", outline=read_json(v.path("outline.json")))
        staging = v.folder / STAGING
        shutil.rmtree(staging, ignore_errors=True)
        built = staging / v.id
        title = v.topic[:80]
        log("Ghi bản nháp CapCut…")
        notes = write_draft(timeline, built, name=title, draft_root=home.draft_root)
        if stop is not None:
            stop.raise_if_set()
        target = install(built, home, channel_id=v.channel.id, slug=v.id, title=title, trash=v.channel.trash / "capcut",
                         log=log)
        shutil.rmtree(staging, ignore_errors=True)
    except UserError as exc:
        set_step(v, "capcut", "loi", error=str(exc))
        raise
    result = {"exported_at": datetime.now().isoformat(timespec="seconds"), "draft": target.as_posix(), "notes": notes,
              "fingerprint": fingerprint(v)}
    write_json_atomic(v.path("capcut.json"), result)
    for line in notes:
        log(line)
    log(f"Đã đặt bản nháp vào CapCut: {target.name}. Mở CapCut để chỉnh và xuất video.")
    set_step(v, "capcut", "xong")
    return result
