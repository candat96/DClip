"""Thông số clip (ffprobe) và bảng khung hình (ffmpeg + Pillow) cho AI xem."""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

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
