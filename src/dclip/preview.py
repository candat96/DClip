"""🎬 Xem thử: ghép một MP4 720p nhẹ từ đúng dòng thời gian xuất sang CapCut, để duyệt nhanh ngay trong app.

Mỗi cảnh trên track `hinh` (kèm thẻ, chữ, phụ đề đè lên nó) ghép thành một đoạn MP4 không tiếng, đúng số khung hình,
lưu theo mã băm nên lần sau chỉ ghép lại cảnh đã đổi. Nối các đoạn, rồi trộn giọng dẫn và tiếng clip theo đúng giây.
Gần giống CapCut chứ không y hệt: chuyển cảnh mờ dần và hiện dần của thẻ được bỏ, chỉ cắt thẳng.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

from dclip import graphics, media
from dclip.config import Config
from dclip.errors import UserError
from dclip.store import read_json, sha1_text, write_json_atomic
from dclip.timeline import Clip, Timeline, _font, build_timeline

Log = Callable[[str], None]
PW, PH, FPS = 1280, 720, 30
FILE = "xem-thu.mp4"
META = "xem-thu.json"
WORK = "xem-thu-tam"
AUDIO_CHUNK = 40  # số file tiếng mỗi lượt trộn (dòng lệnh Windows có giới hạn độ dài)
X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-pix_fmt", "yuv420p"]


@dataclass
class Shot:
    first: int  # khung hình bắt đầu
    frames: int
    clip: Clip | None  # None: màn đen
    overlays: list[tuple[float, float, Path]] = field(default_factory=list)  # giây (tính từ đầu cảnh), ảnh PNG


def _f(seconds: float) -> int:
    return round(seconds * FPS)


def _rgba(color: str, default: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    c = str(color or "").lstrip("#")
    try:
        if len(c) == 6:
            return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), 255)
        if len(c) == 8:
            return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), int(c[6:8], 16))
    except ValueError:
        pass
    return default


def text_png(style: dict, content: str, offset_x: float, offset_y: float, out_dir: Path) -> Path:
    """Khối chữ (phụ đề, tên kênh, nhãn) trên nền trong suốt cỡ khung xem thử; tâm khối ở tâm khung + offset."""
    key = sha1_text(json.dumps([style, content, round(offset_x, 4), round(offset_y, 4), PW], sort_keys=True))[:14]
    path = out_dir / f"chu-{key}.png"
    if path.is_file():
        return path
    size = max(8, round(float(style.get("fontSize") or 0.05) * PH))
    font = _font(style, size)
    limit = float(style.get("maxWidth") or 0.8) * PW
    lines = [x for part in str(content).split("\n") for x in (graphics.wrap(part, font, limit) or [""])]
    step = round(size * float(style.get("lineHeight") or 1.25))
    pad_x, pad_y = round(size * 0.4), round(size * 0.22)
    width = max((font.getlength(x) for x in lines), default=0) + 2 * pad_x
    height = step * len(lines) + 2 * pad_y
    cx, cy = (0.5 + offset_x) * PW, (0.5 + offset_y) * PH
    x0, y0 = round(cx - width / 2), round(cy - height / 2)
    img = Image.new("RGBA", (PW, PH), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if style.get("background"):
        radius = round(float(style.get("backgroundRadius") or 0) * PH)
        d.rounded_rectangle((x0, y0, x0 + width, y0 + height), radius=radius,
                            fill=_rgba(style["background"], (0, 0, 0, 160)))
    color = _rgba(style.get("color"), (255, 255, 255, 255))
    for i, line in enumerate(lines):
        lx = x0 + pad_x if style.get("align") == "left" else round(cx - font.getlength(line) / 2)
        d.text((lx, y0 + pad_y + i * step), line, font=font, fill=color)
    out_dir.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def plan(tl: Timeline, text_dir: Path) -> list[Shot]:
    """Các cảnh nối liền nhau theo khung hình; khoảng trống thành màn đen; thẻ, chữ, phụ đề gắn vào cảnh chúng đè lên."""
    shots: list[Shot] = []
    at = 0
    for c in sorted((c for c in tl.clips if c.track == "hinh"), key=lambda c: c.start):
        first, last = _f(c.start), _f(c.start + c.duration)
        if first > at:
            shots.append(Shot(at, first - at, None))
        first = max(first, at)
        if last > first:
            shots.append(Shot(first, last - first, c))
            at = last
    layers: list[tuple[float, float, Path]] = []
    for c in tl.clips:
        if c.track == "the" and c.media in tl.media:
            layers.append((c.start, c.start + c.duration, tl.media[c.media].path))
        elif c.track == "chu" and c.kind == "title" and c.style:
            png = text_png(c.style, str(c.style.get("content") or ""), c.offset_x, c.offset_y, text_dir)
            layers.append((c.start, c.start + c.duration, png))
    for cap in tl.captions:
        style = {**tl.caption_style, "maxWidth": cap["width"]} if cap.get("width") else tl.caption_style
        png = text_png(style, cap["text"], float(cap.get("x") or 0.0), tl.caption_offset_y, text_dir)
        layers.append((float(cap["start"]), float(cap["end"]), png))
    for s in shots:
        a, b = s.first / FPS, (s.first + s.frames) / FPS
        for start, end, png in sorted(layers, key=lambda x: x[0]):
            lo, hi = max(start, a), min(end, b)
            if hi - lo > 0.01:
                s.overlays.append((lo - a, hi - a, png))
    return shots


def _stamp(path: Path) -> list:
    try:
        st = path.stat()
        return [str(path), st.st_size, int(st.st_mtime)]
    except OSError:
        return [str(path)]


def _zoom(c: Clip) -> tuple[float, float]:
    keys = c.keys.get("scale") or []
    return (float(keys[0].value), float(keys[-1].value)) if keys else (1.0, 1.0)


def _shot_args(s: Shot, tl: Timeline, out: Path) -> list[str]:
    seconds = s.frames / FPS
    args = ["ffmpeg", "-y", "-v", "error"]
    filters: list[str] = []
    if s.clip is None:
        args += ["-f", "lavfi", "-i", f"color=black:s={PW}x{PH}:r={FPS}"]
        filters.append("[0:v]null[b]")
    else:
        m = tl.media[s.clip.media]
        if m.kind == "image":
            args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{seconds + 0.5:.3f}", "-i", str(m.path)]
        else:
            args += ["-ss", f"{s.clip.source_in:.3f}", "-t", f"{seconds + 0.5:.3f}", "-i", str(m.path)]
        wide = not m.width or not m.height or abs(m.width / m.height - PW / PH) < 0.02
        if s.clip.background and not wide:
            shift = round(s.clip.offset_x * PW)
            filters.append(f"[0:v]split[s1][s2];[s1]scale={PW}:{PH}:force_original_aspect_ratio=increase,"
                           f"crop={PW}:{PH},gblur=sigma=28,eq=brightness=-0.06[bg];"
                           f"[s2]scale={PW}:{PH}:force_original_aspect_ratio=decrease[fg];"
                           f"[bg][fg]overlay=(W-w)/2+{shift}:(H-h)/2,setsar=1[c]")
        else:
            filters.append(f"[0:v]scale={PW}:{PH}:force_original_aspect_ratio=decrease,"
                           f"pad={PW}:{PH}:(ow-iw)/2:(oh-ih)/2,setsar=1[c]")
        # Clip nằm một bên (có khung tóm tắt che phần còn lại): phóng to quanh tâm clip rồi mới dời, như CapCut.
        aside = 0 if s.clip.background else round(s.clip.offset_x * PW)
        move = f",pad={3 * PW}:{PH}:{PW}:0,crop={PW}:{PH}:{PW - aside}:0" if aside else ""
        z0, z1 = _zoom(s.clip)
        if abs(z1 - z0) > 1e-3 or abs(z0 - 1) > 1e-3:
            grow = f"({z0}+({z1}-{z0})*n/{max(1, s.frames - 1)})"
            filters.append(f"[c]fps={FPS},scale=w='trunc({PW}*{grow}/2)*2':h='trunc({PH}*{grow}/2)*2':eval=frame,"
                           f"crop={PW}:{PH}{move},tpad=stop_mode=clone:stop_duration=2[b]")
        else:
            filters.append(f"[c]fps={FPS}{move},tpad=stop_mode=clone:stop_duration=2[b]")
    last = "b"
    for i, (a, b, png) in enumerate(s.overlays, start=1):
        args += ["-i", str(png)]  # một khung; overlay giữ khung cuối (eof_action=repeat), không giải mã lại mỗi khung
        filters.append(f"[{i}:v]scale={PW}:{PH},format=rgba[o{i}];"
                       f"[{last}][o{i}]overlay=0:0:enable='between(t,{a:.3f},{b:.3f})'[v{i}]")
        last = f"v{i}"
    filters.append(f"[{last}]format=yuv420p[out]")
    return args + ["-filter_complex", ";".join(filters), "-map", "[out]", "-frames:v", str(s.frames), "-r", str(FPS),
                   "-an", *X264, str(out)]


def _shot_key(s: Shot, tl: Timeline) -> str:
    c = s.clip
    data = {"frames": s.frames, "size": [PW, PH, FPS],
            "overlays": [[round(a, 3), round(b, 3), _stamp(p)] for a, b, p in s.overlays]}
    if c is not None:
        m = tl.media[c.media]
        data.update(media=_stamp(m.path), kind=m.kind, wh=[m.width, m.height], src=round(c.source_in, 3),
                    bg=c.background, x=round(c.offset_x, 4), zoom=_zoom(c))
    return sha1_text(json.dumps(data, sort_keys=True, default=str))[:16]


def _sounds(tl: Timeline) -> list[tuple[Path, float, float, float, float]]:
    """(file, giây vào, độ dài, giây trên dòng thời gian, âm lượng) của giọng dẫn và tiếng clip."""
    out = []
    for c in tl.clips:
        m = tl.media.get(c.media or "")
        if m is None or c.volume <= 0 or c.track not in ("hinh", "giong"):
            continue
        if (c.track == "giong" and m.kind == "audio") or (m.kind == "video" and m.has_sound):
            out.append((m.path, c.source_in, c.duration, c.start, c.volume))
    return sorted(out, key=lambda x: x[3])


def _mix_args(inputs: list[str], sounds: list, total: float, tail: list[str]) -> list[str]:
    args = ["ffmpeg", "-y", "-v", "error", *inputs]
    first = inputs.count("-i") - len(sounds)
    parts, names = [], []
    for i, (_, _, dur, start, vol) in enumerate(sounds):
        ms = max(0, round(start * 1000))
        # asetpts sau adelay: tiếng cắt từ giữa clip MP4 qua adelay bị mất mốc giờ, amix sẽ dồn nó lên đầu.
        parts.append(f"[{first + i}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{dur:.3f},"
                     f"volume={vol:.4f},adelay={ms}:all=1,asetpts=N/SR/TB[a{i}]")
        names.append(f"[a{i}]")
    if sounds:
        parts.append(f"{''.join(names)}amix=inputs={len(sounds)}:normalize=0:dropout_transition=0,"
                     f"apad,atrim=0:{total:.3f}[mix]")
    else:
        parts.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{total:.3f}[mix]")
    return args + ["-filter_complex", ";".join(parts), *tail]


def _audio(sounds: list, total: float, work: Path, run) -> Path:
    """Trộn mọi tiếng thành một file WAV dài đúng video; nhiều file thì trộn theo từng nhóm rồi trộn các nhóm."""
    groups = [sounds[i:i + AUDIO_CHUNK] for i in range(0, len(sounds), AUDIO_CHUNK)] or [[]]
    parts = []
    for n, group in enumerate(groups):
        out = work / f"tieng-{n}.wav"
        inputs = []
        for path, src, dur, _, _ in group:
            inputs += ["-ss", f"{src:.3f}", "-t", f"{dur + 0.05:.3f}", "-i", str(path)]
        _check(run(_mix_args(inputs, group, total, ["-map", "[mix]", "-c:a", "pcm_s16le", str(out)]), timeout=900))
        parts.append(out)
    if len(parts) == 1:
        return parts[0]
    out = work / "tieng.wav"
    inputs = [x for p in parts for x in ("-i", str(p))]
    _check(run(_mix_args(inputs, [(p, 0.0, total, 0.0, 1.0) for p in parts], total,
                         ["-map", "[mix]", "-c:a", "pcm_s16le", str(out)]), timeout=900))
    return out


def _check(result) -> None:
    if result.returncode != 0:
        lines = [x for x in (result.stderr or "").splitlines() if x.strip()]
        raise UserError("ffmpeg không ghép được bản xem thử: " + (lines[-1] if lines else "không rõ lỗi"))


def render(tl: Timeline, out: Path, *, work: Path, log: Log, stop=None, run=media.run_tool,
           workers: int | None = None) -> Path:
    """Ghép dòng thời gian thành MP4 `out` (1280×720, 30 khung/giây). `work`: thư mục cảnh đã ghép, giữ để dùng lại."""
    work.mkdir(parents=True, exist_ok=True)
    shots = plan(tl, work / "chu")
    if not shots:
        raise UserError("Dòng thời gian trống, chưa có gì để xem thử.")
    files = [work / f"canh-{_shot_key(s, tl)}.mp4" for s in shots]
    todo = list({f: (s, f) for s, f in zip(shots, files) if not f.is_file()}.values())  # cảnh trùng chỉ ghép một lần
    if todo:
        log(f"Ghép {len(todo)}/{len(shots)} cảnh (cảnh không đổi được dùng lại)…")
    done = [0]

    def one(item: tuple[Shot, Path]) -> None:
        if stop is not None:
            stop.raise_if_set()
        s, f = item
        tmp = f.with_name(f.stem + ".tam.mp4")
        _check(run(_shot_args(s, tl, tmp), timeout=600))
        os.replace(tmp, f)
        done[0] += 1
        if done[0] % 25 == 0:
            log(f"Đã ghép {done[0]}/{len(todo)} cảnh…")

    with ThreadPoolExecutor(max_workers=workers or max(1, min(4, (os.cpu_count() or 2) // 2))) as pool:
        list(pool.map(one, todo))
    if stop is not None:
        stop.raise_if_set()
    total = (shots[-1].first + shots[-1].frames) / FPS
    log("Trộn giọng dẫn và tiếng clip…")
    listing = work / "danh-sach.txt"
    try:
        wav = _audio(_sounds(tl), total, work, run)
        listing.write_text("".join(f"file '{f.as_posix()}'\n" for f in files), encoding="utf-8")
        tmp = out.with_name(out.stem + ".tam.mp4")
        _check(run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-i", str(wav),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}",
                    "-movflags", "+faststart", str(tmp)], timeout=900))
        os.replace(tmp, out)
    finally:  # tiếng trộn tạm rất nặng (hàng trăm MB): không giữ lại
        for junk in [*work.glob("tieng*.wav"), *work.glob("*.tam.mp4"), listing]:
            junk.unlink(missing_ok=True)
    keep = {f.name for f in files}
    for old in work.glob("canh-*.mp4"):
        if old.name not in keep:
            old.unlink(missing_ok=True)
    return out


# ---------------- gắn với video ----------------


def _fingerprint(v) -> str:
    from dclip.export import fingerprint

    return fingerprint(v)


def read_preview(v) -> dict:
    meta = read_json(v.path(META)) or {}
    ready = v.path(FILE).is_file() and bool(meta)
    from dclip.checkup import read_checkup

    return {"checkup": read_checkup(v) if ready else None, "ready": ready, "made_at": meta.get("made_at"), "seconds": meta.get("seconds"),
            "stale": bool(ready and meta.get("fingerprint") != _fingerprint(v))}


def run_preview(v, cfg: Config, *, log: Log, stop=None) -> dict:
    """Ghép bản xem thử của video `v` (cần bảng dựng và giọng)."""
    from dclip import music
    from dclip.clips import read_index
    from dclip.edit import read_edit
    from dclip.export import measure_loudness
    from dclip.voice import read_voice_index

    if not v.path("edit.json").is_file():
        raise UserError("Chưa có bảng dựng. Chạy tới bước Bảng dựng và Giọng trước.")
    music.ensure(v, cfg, log=log, ids=music.heard_ids(read_edit(v)), stop=stop)  # clip nhận từ trước khi có khâu tách nhạc
    measure_loudness(v, log=log)
    log("Vẽ đồ hoạ và xếp dòng thời gian…")
    tl = build_timeline(read_edit(v), read_index(v), read_voice_index(v), folder=v.folder, channel=v.channel,
                        graphics_dir=v.folder / "graphics", outline=read_json(v.path("outline.json")), look=v.look)
    print_before = _fingerprint(v)
    render(tl, v.path(FILE), work=v.folder / WORK, log=log, stop=stop)
    seconds = round(max(c.start + c.duration for c in tl.clips), 1)
    meta = {"made_at": datetime.now().isoformat(timespec="seconds"), "fingerprint": print_before, "seconds": seconds}
    write_json_atomic(v.path(META), meta)
    from dclip.checkup import after_preview

    after_preview(v, v.path(FILE), log=log)
    log(f"Xong bản xem thử ({int(seconds // 60)} phút {int(seconds % 60)} giây). Bấm ▶ để xem ở thẻ Xem thử.")
    return meta
