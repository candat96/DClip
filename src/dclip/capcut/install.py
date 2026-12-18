"""Đặt bản nháp vừa ghi vào thư mục bản nháp của CapCut và danh sách dự án của nó (chép từ DVideoPro `capcut.py`).

Chỉ đụng thư mục có file dấu `dclip.json` khớp kênh + video; bản nháp của người dùng trùng tên không bao giờ bị ghi đè.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from dclip.capcut import khung
from dclip.capcut.writer import US, WRITER_VERSION
from dclip.errors import UserError


MARK = "dclip.json"
NO_CAPCUT = "Không thấy CapCut trên máy này. Cài CapCut PC rồi mở nó một lần, sau đó bấm lại."
CAPCUT_OPEN = "CapCut đang mở. Đóng CapCut rồi bấm Xuất sang CapCut lại."


_NAME_MOST = 60


@dataclass
class CapCutHome:
    exe: Path
    draft_root: Path
    meta: Path


def find_capcut(local_appdata: Path | None = None) -> CapCutHome | None:
    """CapCut PC trên máy: thư mục bản nháp đọc từ `root_path` của `root_meta_info.json`. Thiếu hoặc hỏng thì None."""
    base = Path(local_appdata) if local_appdata is not None else Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    meta = base / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft" / "root_meta_info.json"
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
        root = Path(data["root_path"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(data.get("all_draft_store"), list) or not root.is_dir():
        return None
    return CapCutHome(base / "CapCut" / "Apps" / "CapCut.exe", root, root / "root_meta_info.json")


def capcut_running() -> bool:
    try:
        shown = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq CapCut.exe", "/NH"], capture_output=True, text=True, timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "capcut.exe" in shown.lower()


def _mark(folder: Path) -> dict | None:
    try:
        data = json.loads((folder / MARK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _ours(folder: Path, channel_id: str, slug: str) -> bool:
    mark = _mark(folder)
    return mark is not None and mark.get("channel") == channel_id and mark.get("slug") == slug


def draft_of(home: CapCutHome, channel_id: str, slug: str) -> Path | None:
    """Thư mục bản nháp của đúng video này (file dấu khớp kênh và slug), hoặc None."""
    try:
        children = sorted(home.draft_root.iterdir())
    except OSError:
        return None
    for child in children:
        if child.is_dir() and not child.name.startswith(".") and _ours(child, channel_id, slug):
            return child
    return None


def _folder_name(home: CapCutHome, channel_id: str, slug: str) -> Path:
    stem = (slug[:_NAME_MOST].rstrip("-") or "video") + "-dclip"
    candidate, number = home.draft_root / stem, 1
    while candidate.exists() and not _ours(candidate, channel_id, slug):
        number += 1
        candidate = home.draft_root / f"{stem}-{number}"
    return candidate


def _set_aside(folder: Path, trash: Path, name: str) -> Path:
    """Cất bản nháp cũ vào thùng rác của kênh với tên `name` kèm giờ. Khác ổ đĩa thì shutil.move tự chép rồi xoá."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target, count = trash / f"{name}-{stamp}", 1
    while target.exists():
        count += 1
        target = trash / f"{name}-{stamp}-{count}"
    trash.mkdir(parents=True, exist_ok=True)
    shutil.move(str(folder), str(target))
    return target


def _point_at(folder: Path, old: Path, new: Path) -> None:
    """Bản nháp ghi ở `old` sẽ nằm ở `new`: sửa mọi đường dẫn trỏ vào chỗ cũ (tấm đen, file chép vào media/, thông tin bản nháp)."""
    before, after = old.resolve().as_posix(), new.resolve().as_posix()
    for file in [folder / "draft_content.json", folder / "draft_meta_info.json", *folder.glob("Timelines/*/draft_content.json")]:
        text = file.read_text(encoding="utf-8")
        if before in text:
            file.write_text(text.replace(before, after), encoding="utf-8")


def _write_store(home: CapCutHome, data: dict) -> None:
    shutil.copy2(home.meta, home.meta.with_name(home.meta.name + ".dclip-bak"))
    temporary = home.meta.with_name(home.meta.name + ".dclip-moi")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, home.meta)


def _bring_in(built: Path, incoming: Path) -> None:
    """Đưa bản nháp vừa ghi vào thư mục bản nháp của CapCut, dưới một tên ẩn. Hỏng giữa chừng thì không để lại gì."""
    if incoming.exists():
        shutil.rmtree(incoming, ignore_errors=True)  # chỗ dở của một lần trước bị ngắt: tên ẩn này chỉ tool dùng
    try:
        os.rename(built, incoming)  # cùng ổ đĩa: đổi tên là xong
    except OSError:
        try:
            shutil.copytree(built, incoming)  # khác ổ: chép, chép hỏng thì xoá phần đã chép
        except BaseException:
            shutil.rmtree(incoming, ignore_errors=True)
            raise


def install(
    built: Path, home: CapCutHome, *, channel_id: str, slug: str, title: str, trash: Path, log: Callable[[str], None] = lambda line: None
) -> Path:
    """Chuyển bản nháp vừa ghi ở `built` vào CapCut, cất bản cũ của đúng video này, cập nhật danh sách dự án.

    Thứ tự để một bước hỏng giữa chừng không làm hỏng CapCut: bản mới vào dưới tên ẩn, bản cũ đổi sang tên ẩn,
    bản mới đổi sang tên thật, rồi mới ghi danh sách dự án. Bản cũ chuyển vào thùng rác của kênh sau cùng.
    """
    built = Path(built)
    data = json.loads(home.meta.read_text(encoding="utf-8"))
    entries = data.get("all_draft_store")
    if not isinstance(entries, list):
        raise UserError(NO_CAPCUT)
    old = draft_of(home, channel_id, slug)
    target = old if old is not None else _folder_name(home, channel_id, slug)
    incoming = home.draft_root / f".dclip-moi-{target.name}"
    _bring_in(built, incoming)
    try:
        _point_at(incoming, built, target)
        meta = json.loads((incoming / "draft_meta_info.json").read_text(encoding="utf-8"))
        meta.update(draft_fold_path=target.resolve().as_posix(), draft_root_path=str(home.draft_root.resolve()), draft_name=title)
        (incoming / "draft_meta_info.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        mark = {"channel": channel_id, "slug": slug, "exported_at": datetime.now().isoformat(timespec="seconds"), "writer": WRITER_VERSION}
        (incoming / MARK).write_text(json.dumps(mark, ensure_ascii=False, indent=2), encoding="utf-8")
        aside = None
        if old is not None:
            aside = home.draft_root / f".dclip-cu-{old.name}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
            try:
                os.rename(old, aside)
            except OSError as error:
                raise UserError(f"Bản nháp CapCut cũ của video này đang bị một chương trình giữ ({error}). Đóng CapCut rồi bấm lại.") from error
        try:
            os.rename(incoming, target)
        except OSError:
            if aside is not None:
                os.rename(aside, old)
            raise
    except BaseException:
        shutil.rmtree(incoming, ignore_errors=True)
        raise

    if old is not None:
        gone = old.resolve().as_posix().lower()
        entries = [e for e in entries if Path(str(e.get("draft_fold_path") or "")).as_posix().lower() != gone]
    now = int(time.time() * US)
    entry = copy.deepcopy(khung.STORE_ENTRY)
    fold = target.resolve().as_posix()
    entry.update(
        draft_fold_path=fold, draft_json_file=f"{fold}\\draft_content.json", draft_id=meta["draft_id"], draft_name=title,
        draft_root_path=str(home.draft_root.resolve()), tm_draft_create=now, tm_draft_modified=now, tm_duration=int(meta.get("tm_duration") or 0),
    )
    data["all_draft_store"] = [entry, *entries]
    data["draft_ids"] = int(data.get("draft_ids") or 0) + 1
    _write_store(home, data)
    if aside is not None:
        try:
            _set_aside(aside, trash, old.name)
        except (OSError, UserError) as error:
            log(f"Bản nháp CapCut cũ chưa chuyển được vào thùng rác của kênh ({error}). Nó vẫn nằm ở {aside}, CapCut không hiện nó.")
    return target


# ---------- xuất trọn gói ----------
