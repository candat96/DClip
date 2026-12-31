"""Thông số clip (ffprobe) và bảng khung hình (ffmpeg + Pillow) cho AI xem."""

from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from dclip.errors import UserError

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi")


@dataclass
class Probe:
    duration: float
    width: int
    height: int
    has_audio: bool


def run_tool(args: list[str], *, timeout: float = 300) -> subprocess.CompletedProcess:
    """Chạy ffmpeg/ffprobe, báo lỗi tiếng Việt nếu không có trên máy."""
    try:
        return subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
                              creationflags=NO_WINDOW)
    except FileNotFoundError:
        raise UserError(f"Không tìm thấy {args[0]} trên máy. Cài ffmpeg (winget install Gyan.FFmpeg) rồi mở lại DClip.") from None
    except subprocess.TimeoutExpired:
        raise UserError(f"{args[0]} chạy quá {int(timeout)} giây.") from None


def _rotation(stream: dict) -> int:
    for side in stream.get("side_data_list") or []:
        if "rotation" in side:
            try:
                return int(float(side["rotation"]))
            except (TypeError, ValueError):
                pass
    try:
        return int(float((stream.get("tags") or {}).get("rotate", 0)))
    except (TypeError, ValueError):
        return 0


def probe(path: Path) -> Probe:
    """Độ dài, rộng/cao (đã tính góc xoay), có tiếng không."""
    p = run_tool(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                 timeout=60)
    try:
        data = json.loads(p.stdout or "{}")
    except ValueError:
        data = {}
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if p.returncode != 0 or video is None:
        raise UserError(f"Không đọc được clip “{Path(path).name}”: file hỏng hoặc không phải video.")
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    if abs(_rotation(video)) % 180 == 90:
        width, height = height, width
    duration = 0.0
    for raw in ((data.get("format") or {}).get("duration"), video.get("duration")):
        try:
            duration = float(raw)
            break
        except (TypeError, ValueError):
            continue
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    return Probe(duration=round(duration, 3), width=width, height=height, has_audio=has_audio)


def _font(size: int) -> ImageFont.ImageFont:
    for name in ("segoeuib.ttf", "arialbd.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def contact_sheet(path: Path, out: Path, *, every: float = 2.0, most: int = 24,
                  duration: float | None = None) -> list[float]:
    """Lấy một khung mỗi `every` giây (tối đa `most`), ghép lưới có nhãn MM:SS. Trả các mốc giây."""
    if duration is None:
        duration = probe(path).duration
    duration = max(duration, 0.1)
    n = max(1, math.ceil(duration / every - 1e-6))
    if n > most:
        every, n = duration / most, most
    with tempfile.TemporaryDirectory(prefix="dclip-sheet-") as td:
        pattern = str(Path(td) / "f_%03d.png")
        p = run_tool(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-vf",
                      f"fps=1/{every:.4f}:round=down,scale=w=480:h=480:force_original_aspect_ratio=decrease",
                      "-frames:v", str(n), pattern], timeout=300)
        files = sorted(Path(td).glob("f_*.png"))
        if not files:
            raise UserError(f"Không lấy được khung hình nào từ “{Path(path).name}”. {p.stderr.strip()[:200]}")
        frames = [Image.open(f).convert("RGB") for f in files]
    times = [round(i * every, 2) for i in range(len(frames))]
    tw = max(f.width for f in frames)
    th = max(f.height for f in frames)
    cols = min(6, len(frames))
    rows = math.ceil(len(frames) / cols)
    gap = 6
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * gap, rows * th + (rows + 1) * gap), (13, 16, 21))
    draw = ImageDraw.Draw(sheet)
    font = _font(28)
    for i, (t, img) in enumerate(zip(times, frames)):
        x = gap + (i % cols) * (tw + gap) + (tw - img.width) // 2
        y = gap + (i // cols) * (th + gap) + (th - img.height) // 2
        sheet.paste(img, (x, y))
        label = f"{int(t // 60):02d}:{int(t % 60):02d}"
        box = draw.textbbox((x + 6, y + 6), label, font=font)
        draw.rectangle((box[0] - 4, box[1] - 3, box[2] + 4, box[3] + 3), fill=(0, 0, 0))
        draw.text((x + 6, y + 6), label, fill=(255, 220, 0), font=font)
    sheet.thumbnail((2048, 2048))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "JPEG", quality=85)
    return times


SILENT_LUFS = -69.0  # ebur128 báo -70 khi gần như im lặng


def loudness(path: Path) -> float | None:
    """Độ to tích hợp (LUFS) của tiếng trong file; None nếu không có tiếng hoặc im lặng."""
    p = run_tool(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "ebur128=framelog=quiet",
                  "-f", "null", "-"], timeout=600)
    found = re.findall(r"I:\s+(-?[\d.]+|-inf)\s+LUFS", p.stderr or "")
    if p.returncode != 0 or not found or found[-1] == "-inf":
        return None
    value = float(found[-1])
    return None if value <= SILENT_LUFS else round(value, 1)


QUIET = "silencedetect=n=-45dB:d={d}"


def _spans(stderr: str, kind: str, end: float) -> list[tuple[float, float]]:
    """Các quãng (đầu, cuối) trong chữ blackdetect / silencedetect; quãng chưa đóng kéo tới `end`."""
    if kind == "black":
        return [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", stderr)]
    out: list[tuple[float, float]] = []
    start: float | None = None
    for word, value in re.findall(r"silence_(start|end): (-?[\d.]+)", stderr):
        if word == "start":
            start = max(0.0, float(value))
        elif start is not None:
            out.append((start, float(value)))
            start = None
    if start is not None:
        out.append((start, end))
    return out


def black_spans(path: Path, least: float) -> list[tuple[float, float]]:
    p = run_tool(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-an", "-vf",
                  f"scale=320:-2,blackdetect=d={least}:pix_th=0.06", "-f", "null", "-"], timeout=900)
    return _spans(p.stderr or "", "black", 0.0)


def silent_spans(path: Path, least: float) -> list[tuple[float, float]]:
    p = run_tool(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", QUIET.format(d=least), "-f", "null",
                  "-"], timeout=900)
    return _spans(p.stderr or "", "silence", probe(path).duration)


DEAD_SILENCE = 2.0  # giây im hẳn ở đầu hay cuối đoạn thì cắt
EDGE = 0.2


def dead_ends(path: Path, start: float, end: float) -> tuple[float, float]:
    """Số giây nên cắt ở (đầu, cuối) đoạn [start, end] của clip: màn đen, hoặc im hẳn từ DEAD_SILENCE giây.
    Clip không có tiếng, hay im cả đoạn, thì không coi im lặng là hỏng."""
    length = end - start
    info = probe(path)
    args = ["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(path),
            "-vf", "scale=320:-2,blackdetect=d=0.1:pix_th=0.06"]
    args += ["-af", QUIET.format(d=DEAD_SILENCE)] if info.has_audio else ["-an"]
    err = run_tool([*args, "-f", "null", "-"], timeout=300).stderr or ""
    head = tail = 0.0
    for a, b in _spans(err, "black", length):
        if a <= EDGE:
            head = max(head, b)
        if b >= length - EDGE:
            tail = max(tail, length - a)
    for a, b in _spans(err, "silence", length) if info.has_audio else []:
        if a <= EDGE and b >= length - EDGE:
            continue
        if a <= EDGE:
            head = max(head, b - 0.15)
        if b >= length - EDGE:
            tail = max(tail, length - a - 0.3)
    return round(max(0.0, head), 2), round(max(0.0, tail), 2)


FREEZE_STYLES = ("dim", "mono", "none")


def freeze_frame(path: Path, at: float, out: Path, *, style: str = "dim") -> Path:
    """Một khung hình của clip ở giây `at` thành PNG: `dim` tối đi 45%, `mono` đen trắng và tối 25%, `goc` giữ nguyên."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".raw.png")
    for seek in (["-ss", f"{max(0.0, at):.3f}"], ["-sseof", "-0.3"]):  # gần cuối clip có khi không còn khung
        run_tool(["ffmpeg", "-y", "-v", "error", *seek, "-i", str(path), "-frames:v", "1", str(tmp)], timeout=120)
        if tmp.is_file() and tmp.stat().st_size:
            break
    else:
        raise UserError(f"Không lấy được khung hình ở giây {at:.1f} của “{Path(path).name}”.")
    img = Image.open(tmp).convert("RGB")
    if style == "mono":
        img = ImageEnhance.Brightness(img.convert("L").convert("RGB")).enhance(0.75)
    elif style == "dim":
        img = ImageEnhance.Brightness(img).enhance(0.55)
    img.save(out, "PNG")
    tmp.unlink(missing_ok=True)
    return out
