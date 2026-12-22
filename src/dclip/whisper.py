"""Chép lời có mốc từng chữ bằng faster-whisper chạy trên máy. Một khoá dùng chung cho mọi kênh.

Chép từ MarketDesk `voice/words.py` (`_ensure_msvc_runtime`, `decode_audio`, cách gọi transcribe);
thêm thiết bị `auto`: thử GPU (cuda, float16), lỗi thì quay về CPU (int8).
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from dclip.config import Config
from dclip.errors import UserError
from dclip.log import get_logger

SAMPLE_RATE = 16000
WHISPER_LOCK = threading.RLock()  # cả bước Nhận clip lẫn Giọng giữ khoá này quanh lượt chép lời
_log = get_logger("whisper")
_dll_directories: list = []
_models: dict[tuple[str, str], object] = {}
_cuda_broken = False


class WhisperError(UserError):
    """Lỗi chép lời."""


@dataclass
class Word:
    w: str
    s: float
    e: float

    def to_dict(self) -> dict:
        return {"w": self.w, "s": self.s, "e": self.e}

    @classmethod
    def from_dict(cls, d: dict) -> Word:
        return cls(str(d["w"]), float(d["s"]), float(d["e"]))


def _ensure_msvc_runtime() -> None:
    """faster-whisper cần msvcp140.dll. Máy không cài Visual C++ runtime thì lấy bản trong gói msvc-runtime."""
    if sys.platform != "win32":
        return
    try:
        ctypes.WinDLL("msvcp140.dll")
        return
    except OSError:
        pass
    for folder in (Path(sys.prefix), Path(sys.prefix) / "Scripts"):
        if (folder / "msvcp140.dll").is_file():
            _dll_directories.append(os.add_dll_directory(str(folder)))
            return
    raise WhisperError("Thiếu thư viện Visual C++ của Microsoft (msvcp140.dll). Cài Visual C++ Redistributable rồi mở lại DClip.")


def decode_audio(path: Path):
    """Âm thanh mono 16 kHz, float32 trong [-1, 1], giải mã bằng PyAV."""
    import av
    import numpy as np

    resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    chunks: list = []
    try:
        with av.open(str(path), mode="r") as container:
            if not container.streams.audio:
                return np.zeros(0, dtype=np.float32)
            for frame in container.decode(audio=0):
                chunks += [f.to_ndarray().reshape(-1) for f in resampler.resample(frame)]
            chunks += [f.to_ndarray().reshape(-1) for f in resampler.resample(None)]
    except Exception as error:  # PyAV báo lỗi bằng nhiều kiểu khác nhau tuỳ file
        raise WhisperError(f"Không đọc được âm thanh từ {Path(path).name}: {error}") from error
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def _load(model: str, device: str):
    key = (model, device)
    if key not in _models:
        _ensure_msvc_runtime()
        from faster_whisper import WhisperModel

        from dclip.tools import whisper_model

        compute = "float16" if device == "cuda" else "int8"
        _models[key] = WhisperModel(whisper_model(model), device=device, compute_type=compute)
    return _models[key]


def _run(samples, model: str, device: str) -> list[Word]:
    whisper = _load(model, device)
    segments, _info = whisper.transcribe(samples, language="en", word_timestamps=True, vad_filter=True,
                                         condition_on_previous_text=False, beam_size=5)
    words: list[Word] = []
    for segment in segments:
        words += [Word(w.word.strip(), round(w.start, 3), round(w.end, 3)) for w in segment.words or []]
    return [w for w in words if w.w]


def transcribe(path: Path, cfg: Config) -> list[Word]:
    """Chép lời tiếng Anh của một file (clip hay giọng), giữ WHISPER_LOCK suốt lượt."""
    global _cuda_broken
    wcfg = cfg.raw.get("whisper") or {}
    model = str(wcfg.get("model") or "small.en")
    want = str(wcfg.get("device") or "auto")
    devices = ["cpu"] if want == "cpu" or (want == "auto" and _cuda_broken) else (
        ["cuda"] if want == "cuda" else ["cuda", "cpu"])
    with WHISPER_LOCK:
        samples = decode_audio(Path(path))
        if samples.size < SAMPLE_RATE // 10:
            return []
        last: Exception | None = None
        for device in devices:
            try:
                return _run(samples, model, device)
            except Exception as error:  # GPU thiếu thư viện CUDA thì lỗi ở đây
                last = error
                if device == "cuda" and len(devices) > 1:
                    _cuda_broken = True
                    _models.pop((model, "cuda"), None)
                    _log.warning("Whisper không chạy được trên GPU (%s), chuyển sang CPU.", error)
        raise WhisperError(f"Không chép lời được {Path(path).name}: {last}")
