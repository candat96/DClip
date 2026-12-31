"""Tự kiểm máy: thứ gì đã có, thiếu gì và cách cài (trang Cài đặt, hữu ích nhất khi mới cài sang máy khác)."""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable
from pathlib import Path

from dclip.ai import NAMES
from dclip.config import ENGINES, Config

CLAUDE_FIX = ("Mở PowerShell, dán lệnh `irm https://claude.ai/install.ps1 | iex` để cài. Cài xong gõ `claude` rồi đăng nhập, "
              "sau đó tắt và mở lại DClip.")
ANY_AI = "Chỉ cần một trong ba: Claude, Antigravity hoặc AI nội bộ."


def _model_ready(name: str) -> bool:
    from dclip.tools import whisper_model

    if whisper_model(name) != name:
        return True
    cache = Path(os.environ.get("HF_HUB_CACHE") or Path.home() / ".cache" / "huggingface" / "hub")
    return any(cache.glob(f"models--Systran--faster-whisper-{name}/snapshots/*/model.bin"))


def check(cfg: Config, *, which: Callable[[str], str | None] = shutil.which, capcut: Callable | None = None,
          browser: Callable | None = None, model_ready: Callable[[str], bool] = _model_ready,
          local: Callable[[dict], str | None] | None = None) -> list[dict]:
    if capcut is None:
        from dclip.capcut.install import find_capcut as capcut
    if browser is None:
        from dclip.desktop import find_browser as browser
    if local is None:
        from dclip.localai import problem as local
    rows: list[dict] = []

    def row(id: str, name: str, ok: bool, detail: str, fix: str = "") -> None:
        rows.append({"id": id, "name": name, "ok": bool(ok), "detail": detail, "fix": "" if ok else fix})

    used = {cfg.engine_for(step) for step in cfg.raw["ai"]["engine_by_step"]}
    has = bool(which("ffmpeg") and which("ffprobe"))
    row("ffmpeg", "ffmpeg (cắt, ghép clip)", has, "Đã có" if has else "Chưa có",
        "Mở PowerShell, dán lệnh `winget install Gyan.FFmpeg` rồi tắt và mở lại DClip.")
    model = str(cfg.raw["whisper"]["model"])
    has = model_ready(model)
    row("whisper", f"Mô hình chép lời {model}", has, "Đã có" if has else "Chưa có trên máy",
        "Không cần làm gì: DClip tự tải ở lần chép lời đầu tiên (cần mạng, có thể vài phút).")
    from dclip.music import models_ready

    has = models_ready(cfg)
    row("nhac", "Bộ nhận nhạc và tách giọng", has, "Đã có" if has else "Chưa có trên máy",
        "Không cần làm gì: DClip tự tải khoảng 37 MB ở lần Nhận clip đầu tiên (cần mạng).")
    mine = cfg.local_ai()
    trouble = local(mine) if mine["model"] else "Chưa chọn mô hình. Chọn ở mục AI nội bộ bên dưới."
    here = {"claude": bool(which("claude")), "antigravity": bool(which("agy")), "local": trouble is None}
    instead = next((NAMES[e] for e in ENGINES if here[e]), "")
    login = "Đã cài. Phải đăng nhập một lần thì mới dùng được"

    def engine(id: str, name: str, key: str, good: str, bad: str, fix: str) -> None:
        if here[key] or key in used or (not instead and key != "local"):
            row(id, name, here[key], good if here[key] else bad,
                f"Không bắt buộc: DClip tự dùng {instead} thay. Bấm Dùng {instead} cho mọi việc để khỏi hiện dòng này."
                if instead else fix)

    engine("claude", "Claude (lệnh claude)", "claude", login, "Chưa cài", CLAUDE_FIX + " " + ANY_AI)
    engine("agy", "Antigravity (lệnh agy)", "antigravity", login, "Chưa cài",
           "Mở PowerShell, dán lệnh `irm https://antigravity.google/cli/install.ps1 | iex` để cài. Cài xong gõ `agy` rồi "
           "đăng nhập, sau đó tắt và mở lại DClip. " + ANY_AI)
    if mine["model"] or "local" in used:
        row("local", "AI nội bộ (Ollama hoặc máy chủ riêng)", here["local"],
            f"Nối được, mô hình {mine['model']}" if here["local"] else "Chưa dùng được", trouble or "")
    draft_root = str(cfg.raw["capcut"].get("draft_root") or "")
    has = bool(capcut()) or bool(draft_root and Path(draft_root).is_dir())
    row("capcut", "CapCut", has, "Đã thấy thư mục bản nháp" if has else "Chưa thấy",
        "Cài CapCut PC, mở nó một lần cho hiện màn hình chính rồi đóng lại.")
    has = browser() is not None
    row("browser", "Chrome hoặc Edge", has, "Đã có" if has else "Chưa có", "Cài Google Chrome.")
    has = cfg.has_secret("AI33_API_KEY") or cfg.has_secret("MINIMAX_API_KEY")
    row("voice", "Khoá giọng đọc AI", has, "Đã có" if has else "Chưa có",
        "Dán khoá ai33 hoặc MiniMax ở mục Khoá dịch vụ bên dưới. Dùng file giọng của bạn thì không cần.")
    return rows
