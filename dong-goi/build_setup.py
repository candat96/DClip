"""Tạo bộ cài một file: dist/DClip-Setup-<phiên bản>.exe (Inno Setup).

    .venv\\Scripts\\python dong-goi\\build_setup.py            gom + tự kiểm + tạo bộ cài
    .venv\\Scripts\\python dong-goi\\build_setup.py --stage    chỉ gom và tự kiểm

Bộ cài mang theo: Python riêng, thư viện, code DClip, ffmpeg, mô hình chép lời small.en, bộ nhận nhạc và tách giọng, bộ skill yt-*, hướng dẫn cài.
Không mang: .env, config.yaml, dữ liệu kênh. Phiên bản lấy ở dclip.__version__ (nâng số trước mỗi bản mới).
Dùng thứ đã có trên máy này; chỉ bộ tách nhạc là tải về nếu máy chưa có. Inno Setup: biến môi trường ISCC hoặc các chỗ trong ISCC_AT.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
STAGE = ROOT / "build" / "bo-cai" / "DClip"
OUT = ROOT / "dist"
SKILLS = Path.home() / ".claude" / "skills"
WHISPER = "small.en"
ISCC_AT = [
    Path("C:/Program Files (x86)/Inno Setup 6/ISCC.exe"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    Path("D:/Tools/build/inno-setup/ISCC.exe"),
]
# Thư viện chỉ dùng khi viết code, và bản cài kiểu "editable" trỏ về thư mục code.
SKIP_PACKAGES = ("pip", "pytest", "_pytest", "pluggy", "iniconfig", "respx", "pyflakes", "pygments", "py.py",
                 "dclip", "__editable__", "__pycache__")
SKIP_STDLIB = ("site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "__pycache__")
SKIP_DLLS = ("_test*", "_ctypes_test*", "_tkinter*", "tcl*.dll", "libtommath.dll", "*.ico")


def version() -> str:
    sys.path.insert(0, str(ROOT / "src"))
    from dclip import __version__

    return __version__


def _skip_package(name: str) -> bool:
    low = name.lower()
    return any(low == s or low.startswith((s + "-", s + ".")) for s in SKIP_PACKAGES)


def audit(folder: Path) -> None:
    """Dừng nếu có file riêng của chủ kênh lọt vào."""
    for path in folder.rglob("*"):
        parts = [p.lower() for p in path.relative_to(folder).parts]
        if parts[0] in ("kenh", "log", "clips") or parts[-1] in (".env", "config.yaml", "channel.json", "video.json"):
            raise RuntimeError(f"File riêng lọt vào bộ cài: {path}")
        if path.suffix.lower() in (".mp4", ".mov", ".mp3", ".log"):
            raise RuntimeError(f"File clip, giọng hoặc nhật ký lọt vào bộ cài: {path}")


def _model_folder() -> Path:
    cache = Path(os.environ.get("HF_HUB_CACHE") or Path.home() / ".cache" / "huggingface" / "hub")
    found = sorted(cache.glob(f"models--Systran--faster-whisper-{WHISPER}/snapshots/*/model.bin"))
    if not found:
        raise RuntimeError(f"Máy này chưa có mô hình chép lời {WHISPER}. Chép lời một clip trong DClip rồi chạy lại.")
    return found[-1].parent


def pack_skills(source: Path, out: Path) -> list[str]:
    """Chép các skill YouTube (yt-*) của Claude trên máy này; bộ cài đặt chúng vào chỗ Claude và Antigravity tìm."""
    names = []
    for folder in sorted(source.glob("yt-*")):
        if (folder / "SKILL.md").is_file():
            shutil.copytree(folder, out / folder.name, ignore=shutil.ignore_patterns("__pycache__", ".git", ".env"))
            names.append(folder.name)
    if not names:
        raise RuntimeError(f"Không thấy skill yt-* nào trong {source}.")
    return names


def stage() -> Path:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    python = STAGE / "python"
    python.mkdir(parents=True)
    base = Path(sys.base_prefix)
    venv = Path(sys.prefix)
    for name in ("python.exe", "pythonw.exe", "LICENSE.txt"):
        shutil.copy2(base / name, python)
    for dll in base.glob("*.dll"):
        shutil.copy2(dll, python)
    shutil.copytree(base / "DLLs", python / "DLLs", ignore=shutil.ignore_patterns(*SKIP_DLLS))
    lib = base / "Lib"
    shutil.copytree(lib, python / "Lib",
                    ignore=lambda d, names: [n for n in names if n == "__pycache__" or (Path(d) == lib and n in SKIP_STDLIB)])
    # msvcp140… cho máy chưa cài Visual C++ (whisper._ensure_msvc_runtime tìm ở sys.prefix)
    for dll in venv.glob("*.dll"):
        if not (python / dll.name).exists():
            shutil.copy2(dll, python)
    source = venv / "Lib" / "site-packages"
    packages = python / "Lib" / "site-packages"
    packages.mkdir()
    for item in source.iterdir():
        if _skip_package(item.name):
            continue
        if item.is_dir():
            shutil.copytree(item, packages / item.name, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(item, packages)
    shutil.copytree(ROOT / "src" / "dclip", packages / "dclip", ignore=shutil.ignore_patterns("__pycache__"))
    # File ._pth: Python này chỉ đọc thư mục của chính nó, không lẫn với Python khác trên máy người dùng.
    tag = f"python{sys.version_info.major}{sys.version_info.minor}"
    (python / f"{tag}._pth").write_text("Lib\nDLLs\nLib\\site-packages\nimport site\n", encoding="ascii")

    ffmpeg = STAGE / "tools" / "ffmpeg"
    ffmpeg.mkdir(parents=True)
    for name in ("ffmpeg", "ffprobe"):
        found = shutil.which(name)
        if not found:
            raise RuntimeError(f"Máy này chưa có {name}.")
        real = Path(found).resolve()
        shutil.copy2(real, ffmpeg / f"{name}.exe")
        for note in ("LICENSE", "README.txt"):
            if (real.parent.parent / note).is_file():
                shutil.copy2(real.parent.parent / note, ffmpeg)
    model = STAGE / "tools" / "whisper" / WHISPER
    model.mkdir(parents=True)
    for item in _model_folder().iterdir():
        shutil.copy2(item.resolve(), model / item.name)

    from dclip.config import load_config
    from dclip.music import MODELS, get_models

    sounds = STAGE / "tools" / "nhac"
    sounds.mkdir(parents=True)
    have = get_models(load_config(ROOT), log=print)
    for name in MODELS:
        shutil.copy2(have / name, sounds / name)
    shutil.copy2(ROOT / "NOTICE.md", sounds)

    print("Kèm skill: " + ", ".join(pack_skills(SKILLS, STAGE / "skill")), flush=True)

    from dclip.desktop import write_icon

    write_icon(STAGE / "dclip.ico")
    shutil.copy2(HERE / "Huong-dan-cai-dat.html", STAGE)
    audit(STAGE)
    # Biên dịch sẵn để lần mở đầu nhanh; unchecked-hash: không phụ thuộc giờ của file sau khi cài.
    subprocess.run([str(python / "python.exe"), "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash",
                    str(python / "Lib")], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return STAGE


def clean_machine_env(home: Path) -> dict[str, str]:
    """Môi trường như máy mới: PATH chỉ có Windows, thư mục người dùng trống."""
    windows = os.environ.get("SystemRoot", r"C:\Windows")
    for sub in ("Local", "Roaming", "Temp"):
        (home / "AppData" / sub).mkdir(parents=True, exist_ok=True)
    return {"SystemRoot": windows, "SystemDrive": "C:", "windir": windows, "ComSpec": rf"{windows}\System32\cmd.exe",
            "PATH": rf"{windows}\System32;{windows};{windows}\System32\WindowsPowerShell\v1.0",
            "PATHEXT": ".COM;.EXE;.BAT;.CMD", "USERPROFILE": str(home), "LOCALAPPDATA": str(home / "AppData" / "Local"),
            "APPDATA": str(home / "AppData" / "Roaming"), "TEMP": str(home / "AppData" / "Temp"),
            "TMP": str(home / "AppData" / "Temp"), "ProgramFiles": os.environ.get("ProgramFiles", r"C:\Program Files"),
            "ProgramFiles(x86)": os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            "NUMBER_OF_PROCESSORS": os.environ.get("NUMBER_OF_PROCESSORS", "4"), "HF_HUB_OFFLINE": "1"}


def selftest(app: Path, work: Path) -> dict:
    """Chạy Python của bản đã gom như trên máy mới: nạp thư viện, dựng app web, chép lời một câu đọc thử."""
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    done = subprocess.run([str(app / "python" / "python.exe"), str(HERE / "kiem_ban_cai.py"), str(work)],
                          env=clean_machine_env(work / "nguoi-dung"), cwd=work, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300)
    if done.returncode != 0:
        raise RuntimeError("Tự kiểm hỏng:\n" + (done.stderr or done.stdout)[-3000:])
    return json.loads((work / "ket-qua.json").read_text(encoding="utf-8"))


def pack_channels(data: Path, out: Path) -> list[str]:
    """Chép các kênh (phong cách, giọng, màu, video đang làm) ra cạnh file Setup; bỏ thùng rác và nhật ký."""
    target = out / "kenh"
    if target.exists():
        shutil.rmtree(target)
    names = []
    for folder in sorted((data / "kenh").iterdir()):
        if (folder / "channel.json").is_file():
            shutil.copytree(folder, target / folder.name, ignore=shutil.ignore_patterns(".da-xoa", "log", ".env"))
            names.append(folder.name)
    return names


def pack_new_channel(cfg, model: str, out: Path, name: str = "Kênh mới") -> Path:
    """Một kênh trống cạnh file Setup, lấy thiết lập và cách dựng của kênh mẫu; bỏ video, tên và chủ đề riêng của kênh đó."""
    from datetime import datetime

    from dclip.channels import list_channels, save_channel
    from dclip.store import slugify

    source = next((c for c in list_channels(cfg) if c.slug == model), None)
    if source is None:
        raise RuntimeError(f"Không có kênh mẫu {model}.")
    style = re.sub(r"^## Niche\n.*?(?=^## |\Z)", "", source.style(), flags=re.M | re.S)
    style = re.sub(r"\A# .*", "# Channel style book", style)
    if (out / "kenh").exists():
        shutil.rmtree(out / "kenh")
    source.slug = slugify(name)
    source.folder = out / "kenh" / source.slug
    source.id, source.name, source.niche = secrets.token_hex(4), name, ""
    source.created = datetime.now().isoformat(timespec="seconds")
    (source.folder / "video").mkdir(parents=True)
    source.style_path.write_text(style, encoding="utf-8", newline="\n")
    save_channel(source)
    return source.folder


def find_iscc() -> Path:
    for path in [Path(os.environ["ISCC"])] if os.environ.get("ISCC") else ISCC_AT:
        if path.is_file():
            return path
    raise RuntimeError("Không thấy Inno Setup (ISCC.exe). Đặt biến môi trường ISCC trỏ tới nó.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", action="store_true", help="Chỉ gom và tự kiểm, không tạo file cài.")
    parser.add_argument("--kenh", action="store_true",
                        help="Kèm các kênh trên máy này: ra thư mục dist/DClip-<phiên bản> chép nguyên sang máy kia.")
    parser.add_argument("--kenh-moi", metavar="KÊNH_MẪU",
                        help="Kèm đúng một kênh trống, thiết lập như kênh mẫu (tên thư mục kênh), không có video.")
    args = parser.parse_args()
    started = time.monotonic()
    ver = version()
    print(f"[1/3] Gom DClip {ver}…", flush=True)
    app = stage()
    print(f"[2/3] Tự kiểm như trên máy mới… ({time.monotonic() - started:.0f}s)", flush=True)
    print(json.dumps(selftest(app, ROOT / "build" / "tu-kiem"), ensure_ascii=False, indent=1), flush=True)
    if args.stage:
        return 0
    print(f"[3/3] Nén thành bộ cài… ({time.monotonic() - started:.0f}s)", flush=True)
    out = OUT / f"DClip-{ver}" if args.kenh or args.kenh_moi else OUT
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(find_iscc()), "/Q", f"/DAppVersion={ver}", f"/DSourceDir={app}", f"/DOutputDir={out}",
                    str(HERE / "DClip.iss")], check=True)
    setup = out / f"DClip-Setup-{ver}.exe"
    shutil.copy2(HERE / "Huong-dan-cai-dat.html", out)
    from dclip.config import load_config

    if args.kenh_moi:
        print(f"Kèm kênh trống: {pack_new_channel(load_config(ROOT), args.kenh_moi, out)}")
    elif args.kenh:
        print("Kèm kênh: " + ", ".join(pack_channels(load_config(ROOT).data_dir(), out)))
    print(f"Xong: {setup} ({setup.stat().st_size / 1024 / 1024:.0f} MB, {time.monotonic() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
