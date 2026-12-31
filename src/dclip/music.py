"""Nhạc trong clip: nhận ra nhạc, tách bỏ nhạc giữ giọng nói, hoặc tắt tiếng. File clip gốc không bao giờ bị sửa.

Hai mô hình chạy bằng onnxruntime trên CPU: YAMNet (Google) nghe xem có nhạc không, MDX-Net của Ultimate Vocal Remover
tách giọng. Kết quả ghi ở mục `music` của clip trong clips/index.json; bản đã tách nằm ở clips/.work/<clip>/sach.mp4.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
import threading
import wave
from collections.abc import Callable
from pathlib import Path

from dclip import fetch, media
from dclip.config import Config
from dclip.errors import Stopped, UserError
from dclip.log import get_logger
from dclip.store import read_json, write_json_atomic
from dclip.tools import tools_dir
from dclip.videos import Video

Log = Callable[[str], None]
logger = get_logger("music")

_HF = "https://huggingface.co"
MODELS = {
    "yamnet.onnx": (f"{_HF}/audiojs/yamnet/resolve/32997c946aaca3ebca95148c657838b28fe0d794/yamnet.fp16.onnx",
                    "0a1f3b050ebfdfa651e78fb12714c3c1fe750ceebd58529818a1ddddec515688"),
    "tach-giong.onnx": (f"{_HF}/Acapellas/uvr5-models/resolve/be57392c6b82821fe8a8b6f411ff1c38717d1b47/UVR_MDXNET_3_9662.onnx",
                        "e02220e80d8253f4c2209f8924298b2b686bbdf2868b788ff5500fb9bd94aadc"),
}
CLEAN = "sach.mp4"
CHOICES = ("", "tach", "tat", "goc")  # "" = DClip tự quyết

HEAR_RATE, SPLIT_RATE = 16000, 44100
MUSIC = slice(132, 277)    # các lớp nhạc của YAMNet (Music … Scary music)
SINGING = slice(24, 32)    # các lớp hát, rap
SCORE = 0.2                # điểm từ mức này là nghe ra nhạc
MIN_WINDOWS = 4            # khoảng 2 giây nhạc; ít hơn thì coi là nghe nhầm
LEFT_MOST = 0.10           # tách xong mà còn quá chừng này phần có nhạc, hát → tắt tiếng
SPEECH_LEAST = 0.05        # tách xong mà ít hơn chừng này phần có tiếng nói → tắt tiếng
QUIET_DB = -45.0           # nhỏ hơn mức này thì tai không nghe ra, bỏ qua khi đo nhạc sót

_lock = threading.Lock()       # mỗi lúc chỉ một clip dùng mô hình
_index_lock = threading.Lock()
_sessions: dict[str, object] = {}


class Missing(UserError):
    """Chưa có mô hình và không tải được."""


# ---------------- mô hình ----------------


def models_dir(cfg: Config) -> Path:
    """Mô hình bộ cài mang theo; chạy từ mã nguồn thì để trong thư mục dữ liệu."""
    packed = tools_dir() / "nhac"
    return packed if all((packed / n).is_file() for n in MODELS) else cfg.data_dir() / "mo-hinh"


def models_ready(cfg: Config) -> bool:
    return all((models_dir(cfg) / n).is_file() for n in MODELS)


def get_models(cfg: Config, *, log: Log) -> Path:
    """Thư mục đủ mô hình; thiếu thì tải một lần, đúng dấu SHA-256 mới dùng."""
    import httpx

    folder = models_dir(cfg)
    for name, (url, digest) in MODELS.items():
        target = folder / name
        if target.is_file():
            continue
        log("Tải bộ nhận nhạc và tách giọng (khoảng 37 MB, chỉ một lần)…" if name == next(iter(MODELS)) else "Tải tiếp bộ tách giọng…")
        folder.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(f".{os.getpid()}.tam")
        seen = hashlib.sha256()
        try:
            with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r, open(tmp, "wb") as out:
                r.raise_for_status()
                for part in r.iter_bytes(1 << 20):
                    seen.update(part)
                    out.write(part)
            if seen.hexdigest() != digest:
                raise Missing("Bộ tách nhạc tải về bị hỏng. Chạy lại để tải lại.")
            os.replace(tmp, target)
        except (httpx.HTTPError, OSError) as exc:
            logger.warning("Không tải được %s: %s", name, exc)
            raise Missing("Chưa tải được bộ tách nhạc. Kiểm tra mạng rồi chạy lại.") from exc
        finally:
            tmp.unlink(missing_ok=True)
    return folder


def _session(path: Path):
    key = str(path)
    if key not in _sessions:
        from dclip.whisper import _ensure_msvc_runtime

        _ensure_msvc_runtime()
        import onnxruntime

        opts = onnxruntime.SessionOptions()
        opts.intra_op_num_threads = max(1, min(8, (os.cpu_count() or 2) // 2))  # chừa máy cho việc khác
        _sessions[key] = onnxruntime.InferenceSession(key, opts, providers=["CPUExecutionProvider"])
    return _sessions[key]


# ---------------- âm thanh ----------------


def _decode(path: Path, folder: Path, rate: int, channels: int):
    """Tiếng của file, mẫu float32 [kênh, mẫu], bắt đầu đúng giây 0 của hình."""
    import numpy as np

    raw = folder / f"tieng-{rate}.f32"
    r = media.run_tool(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-map", "0:a:0", "-af", "aresample=async=1:first_pts=0",
                        "-ar", str(rate), "-ac", str(channels), "-f", "f32le", str(raw)], timeout=600)
    if r.returncode or not raw.is_file():
        raise UserError(f"Không đọc được tiếng của {path.name}.")
    return np.fromfile(raw, dtype=np.float32).reshape(-1, channels).T


def _mel_weights():
    import numpy as np

    def mel(f):
        return 1127 * np.log(1 + f / 700)

    edges = np.linspace(mel(125), mel(7500), 66)
    bins = mel(np.linspace(0, HEAR_RATE / 2, 257)[1:])[:, None]
    up = (bins - edges[:-2]) / (edges[1:-1] - edges[:-2])
    down = (edges[2:] - bins) / (edges[2:] - edges[1:-1])
    return np.vstack([np.zeros((1, 64)), np.maximum(0, np.minimum(up, down))])


def _hann(n: int):
    import numpy as np

    return 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n) / n)


def hear(samples, session) -> dict:
    """Nghe tiếng mono 16 kHz: mỗi cửa sổ 0,96 giây, cách nhau 0,48 giây, có nhạc hay tiếng nói không."""
    import numpy as np

    if len(samples) < 15600:
        samples = np.pad(samples, (0, 15600 - len(samples)))
    frames = np.lib.stride_tricks.sliding_window_view(samples, 400)[::160]
    logs = np.log(np.abs(np.fft.rfft(frames * _hann(400), 512)) @ _mel_weights() + 0.001).astype(np.float32)
    patches = np.stack([logs[i:i + 96] for i in range(0, len(logs) - 95, 48)])
    scores = session.run(None, {"patches": patches})[0]
    loud = np.array([20 * np.log10(np.sqrt((samples[i * 7680:i * 7680 + 15600] ** 2).mean()) + 1e-9) > QUIET_DB
                     for i in range(len(scores))])
    music = np.maximum(scores[:, MUSIC].max(1), scores[:, SINGING].max(1)) > SCORE
    return {"windows": len(scores), "music": int(music.sum()), "loud_music": int((music & loud).sum()),
            "speech": int(((scores[:, 0] > 0.5) & loud).sum())}


N_FFT, HOP, FRAMES, GAIN = 6144, 1024, 256, 1.035  # thông số lúc luyện của UVR_MDXNET_3_9662


def split_voice(samples, session, *, stop=None):
    """Chỉ giữ giọng người trong tiếng stereo 44,1 kHz."""
    import numpy as np

    bins = session.get_inputs()[0].shape[2]
    trim, chunk = N_FFT // 2, HOP * (FRAMES - 1)
    step, total = chunk - 2 * trim, samples.shape[1]
    count = max(1, -(-total // step))
    padded = np.pad(samples, ((0, 0), (trim, trim + count * step - total)))
    window = _hann(N_FFT)
    weight = np.zeros(chunk + N_FFT)
    for t in range(FRAMES):
        weight[t * HOP:t * HOP + N_FFT] += window * window
    out = np.empty((2, count * step), dtype=np.float32)
    for i in range(count):
        if stop is not None:
            stop.raise_if_set()
        part = np.pad(padded[:, i * step:i * step + chunk], ((0, 0), (trim, trim)), mode="reflect")
        spec = np.fft.rfft(np.lib.stride_tricks.sliding_window_view(part, N_FFT, axis=1)[:, ::HOP] * window, axis=2)
        spec = spec[:, :, :bins].transpose(0, 2, 1)
        x = np.stack([spec[0].real, spec[0].imag, spec[1].real, spec[1].imag])[None].astype(np.float32)
        x[:, :, :3] = 0
        y = session.run(None, {"input": x})[0][0]
        full = np.zeros((2, FRAMES, N_FFT // 2 + 1), dtype=complex)
        full[0, :, :bins], full[1, :, :bins] = (y[0] + 1j * y[1]).T, (y[2] + 1j * y[3]).T
        waves = np.fft.irfft(full, N_FFT, axis=2) * window
        mixed = np.zeros((2, chunk + N_FFT))
        for t in range(FRAMES):
            mixed[:, t * HOP:t * HOP + N_FFT] += waves[:, t]
        out[:, i * step:(i + 1) * step] = (mixed / np.maximum(weight, 1e-8))[:, 2 * trim:2 * trim + step]
    return out[:, :total] * GAIN


def find_music(path: Path, cfg: Config, *, log: Log) -> dict:
    """Clip có nhạc không: {windows, music, loud_music, speech}."""
    folder = get_models(cfg, log=log)
    with _lock, tempfile.TemporaryDirectory(prefix="dclip-nhac-") as td:
        return hear(_decode(path, Path(td), HEAR_RATE, 1)[0], _session(folder / "yamnet.onnx"))


def remove_music(path: Path, out: Path, cfg: Config, *, log: Log, stop=None) -> dict:
    """Ghi `out`: hình y nguyên, tiếng chỉ còn giọng người. Trả kết quả nghe lại bản đã tách."""
    import numpy as np

    folder = get_models(cfg, log=log)
    out.parent.mkdir(parents=True, exist_ok=True)
    with _lock, tempfile.TemporaryDirectory(prefix="dclip-nhac-") as td:
        voice = split_voice(_decode(path, Path(td), SPLIT_RATE, 2), _session(folder / "tach-giong.onnx"), stop=stop)
        wav = Path(td) / "giong.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SPLIT_RATE)
            w.writeframes((np.clip(voice.T, -1, 1) * 32767).astype("<i2").tobytes())
        tmp = out.with_name(f"{out.stem}.tam{out.suffix}")
        try:
            r = media.run_tool(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0",
                                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)], timeout=600)
            if r.returncode or not tmp.is_file():
                raise UserError(f"Không ghép được tiếng đã tách vào {path.name}.")
            os.replace(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)
        return hear(_decode(wav, Path(td), HEAR_RATE, 1)[0], _session(folder / "yamnet.onnx"))


# ---------------- quyết định cho từng clip ----------------


def clean_file(folder: Path, c: dict) -> Path:
    return folder / "clips" / ".work" / c["id"] / CLEAN


def treatment(c: dict) -> str:
    """Cách dùng tiếng clip: goc | tach | tat. Chủ kênh chọn thì theo chủ kênh."""
    if c.get("sound") in CHOICES[1:]:
        return c["sound"]
    return {"tach": "tach", "tat": "tat"}.get((c.get("music") or {}).get("state", ""), "goc")


def sound(folder: Path, c: dict) -> tuple[Path, bool]:
    """(file để dựng, có tắt tiếng không). Cần bản đã tách mà file mất thì tắt tiếng, không lén dùng tiếng có nhạc."""
    how, clean = treatment(c), clean_file(folder, c)
    if how == "tach":
        return (clean, False) if clean.is_file() else (folder / c["file"], True)
    return folder / c["file"], how == "tat"


def heard_ids(edit: dict) -> set[str]:
    """Các clip mà bảng dựng cho nghe tiếng (clip nền, dừng hình chỉ có hình)."""
    return {str(s.get("clip")) for s in edit.get("segments") or [] if s.get("kind") == "clip"}


def song_text(c: dict) -> str:
    """ “Tên bài” nếu TikTok có ghi, để ghép vào câu báo."""
    song = (c.get("music") or {}).get("song")
    return f" “{song}”" if song else ""


def _treat(v: Video, c: dict, cfg: Config, *, log: Log, stop, find, remove) -> dict:
    """Nghe một clip, có nhạc thì tách, tách không sạch thì tắt tiếng. Trả mục `music` mới."""
    song = str(fetch.source_for(v, c["file"]).get("music") or "")
    src, clean = v.folder / c["file"], clean_file(v.folder, c)
    try:
        got = find(src, cfg, log=log)
        found = got["music"] >= MIN_WINDOWS
        if not (song or found or c.get("sound") == "tach"):
            return {"state": "khong", "song": "", "why": ""}
        log(f"{c['id']}: có nhạc{f' “{song}”' if song else ''}, đang tách bỏ nhạc…" if song or found
            else f"{c['id']}: đang tách giọng theo ý bạn…")
        left = remove(src, clean, cfg, log=log, stop=stop)
    except Stopped:
        raise
    except Exception as exc:  # noqa: BLE001 - một clip lạ không được chặn cả video; báo rõ, lần sau thử lại
        logger.warning("Không kiểm được nhạc của %s: %s", c["id"], exc)
        why = str(exc) if isinstance(exc, UserError) else "Máy không xử lý được tiếng của clip này."
        return {"state": "tat" if song else "khong", "song": song, "why": why, "retry": True}
    if not (song or found):
        return {"state": "khong", "song": "", "why": ""}
    n = max(1, left["windows"])
    if left["speech"] / n < SPEECH_LEAST:
        return {"state": "tat", "song": song, "why": "Bỏ nhạc ra thì gần như không còn tiếng người nói."}
    if left["loud_music"] / n > LEFT_MOST:
        return {"state": "tat", "song": song, "why": "Tách rồi vẫn còn nghe thấy nhạc hoặc tiếng hát."}
    return {"state": "tach", "song": song, "why": ""}


def _due(v: Video, c: dict) -> bool:
    """Clip chưa kiểm nhạc, lần trước không kiểm được, hoặc cần bản đã tách mà chưa có file."""
    if not c.get("has_audio") or c.get("skip") or c.get("status") in ("moi", "loi"):
        return False
    m = c.get("music")
    return not m or bool(m.get("retry")) or (treatment(c) == "tach" and not clean_file(v.folder, c).is_file())


def ensure(v: Video, cfg: Config, *, log: Log, ids: set[str] | None = None, stop=None, find=None, remove=None) -> None:
    """Kiểm nhạc mọi clip chưa kiểm (`ids`: chỉ các clip này), tách hoặc tắt tiếng, rồi báo vào nhật ký."""
    path = v.clips_dir / "index.json"
    todo = [c for c in (read_json(path) or {}).get("clips", []) if (ids is None or c["id"] in ids) and _due(v, c)]
    if not todo:
        return
    log(f"Nghe {len(todo)} clip xem có nhạc không…")
    cut, muted, unsure, why = [], [], [], ""
    for c in todo:
        if stop is not None:
            stop.raise_if_set()
        m = _treat(v, c, cfg, log=log, stop=stop, find=find or find_music, remove=remove or remove_music)
        with _index_lock:  # đọc lại ngay trước khi ghi: chủ kênh có thể vừa sửa @tên, Bỏ clip
            index = read_json(path) or {"clips": []}
            now = next((x for x in index["clips"] if x["id"] == c["id"] and x["file"] == c["file"]), None)
            if now is None:
                continue
            if m["state"] != (now.get("music") or {}).get("state", "khong") or treatment(now) == "tach":
                now.pop("lufs", None)  # tiếng dùng để dựng đã khác thì đo lại độ to
            now["music"] = m
            write_json_atomic(path, index)
        name = f"{c['id']} {c.get('handle') or ''}".strip() + song_text(now)
        if m.get("retry"):
            why = m["why"]
            (muted if m["state"] == "tat" else unsure).append(name)
        elif m["state"] in ("tach", "tat"):
            (cut if m["state"] == "tach" else muted).append(name)
    if cut:
        log(f"♪ Đã tách nhạc, giữ lời nói ở {len(cut)} clip: " + "; ".join(cut) + ".")
    if muted:
        log(f"🔇 Đã tắt tiếng {len(muted)} clip vì có nhạc mà không tách sạch được: " + "; ".join(muted) + ".")
    if unsure:
        log(f"⚠ Chưa kiểm được nhạc ở {len(unsure)} clip, tiếng đang để nguyên: " + "; ".join(unsure) + ".")
    if why:
        log(f"⚠ {why} DClip sẽ thử lại khi ghép xem thử hoặc xuất CapCut.")
    if not (cut or muted or unsure):
        log("Không clip nào có nhạc.")
