"""Client MiniMax TTS (`/v1/t2a_v2`), chuyển từ DVideoPro `tts/minimax.py` (chỉ giữ phần đọc giọng).

Khoá MINIMAX_API_KEY chỉ gửi qua header Authorization và không bao giờ xuất hiện trong
thông báo lỗi, repr() hay nhật ký.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence

import httpx

from dclip.errors import VoiceError, without_queries
from dclip.voice.ai33 import Speech

TTS_HOSTS = {"global": "api.minimax.io", "china": "api.minimaxi.com"}
_KEY_CODES = {1004, 2049}
_MONEY_CODES = {1008, 2053, 2056}
_BUSY_CODES = {1002, 1045, 2045, 2062}
_SENSITIVE_CODES = {1026, 1027}
_BUSY_WAITS = (2, 4, 8)
_NET_WAITS = (2, 4)
_RESUME = "Rồi bấm chạy lại bước Giọng."


class MiniMaxError(VoiceError):
    """Lỗi gọi MiniMax, đã dịch sang tiếng Việt và phân loại theo nguyên nhân."""

    def __init__(self, message: str, *, code: int | None = None, kind: str = "other"):
        super().__init__(message)
        self.code = code
        self.kind = kind


def _scrub(text: str, secret: str) -> str:
    cleaned = without_queries(str(text or ""))
    return cleaned.replace(secret, "[ẩn]") if secret else cleaned


def _int_or_zero(value: object) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def _error_for(code: int, status_msg: str, *, voice_id: str = "", secret: str = "") -> MiniMaxError:
    if code in _KEY_CODES:
        return MiniMaxError(f"MiniMax báo khoá không đúng hoặc đã bị khoá (mã {code}). "
                            "Kiểm tra khoá MiniMax ở trang Cài đặt.", code=code, kind="key")
    if code in _MONEY_CODES:
        return MiniMaxError(f"Tài khoản MiniMax đã hết tiền hoặc hết lượt dùng (mã {code}). Nạp thêm rồi chạy lại.",
                            code=code, kind="money")
    if code in _BUSY_CODES:
        return MiniMaxError(f"MiniMax báo gọi quá nhanh (mã {code}) và vẫn bận sau 3 lần thử lại. "
                            f"Chờ vài phút rồi chạy lại. {_RESUME}", code=code, kind="busy")
    if code in _SENSITIVE_CODES:
        return MiniMaxError(f"MiniMax từ chối vì cho là nội dung nhạy cảm (mã {code}).", code=code, kind="sensitive")
    if code == 2013:
        return MiniMaxError(f"MiniMax báo tham số không hợp lệ (mã 2013): {_scrub(status_msg, secret)}",
                            code=code, kind="params")
    if code == 2054:
        what = f"giọng “{voice_id}”" if voice_id else "giọng này"
        return MiniMaxError(f"MiniMax không có {what} (mã 2054). Sửa mã giọng ở trang Kênh.",
                            code=code, kind="voice")
    if code == 1042:
        return MiniMaxError("Đoạn văn có quá nhiều ký tự ẩn (mã 1042).", code=code, kind="invisible")
    detail = _scrub(status_msg, secret)
    msg = f"MiniMax báo lỗi mã {code}: {detail}" if detail else f"MiniMax báo lỗi mã {code}."
    return MiniMaxError(msg, code=code, kind="other")


class MiniMaxClient:
    def __init__(
        self,
        key: str,
        host: str = "global",
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = 120.0,
    ):
        if not key:
            raise MiniMaxError("Chưa có khoá MiniMax. Dán khoá ở trang Cài đặt.", kind="key")
        if host not in TTS_HOSTS:
            raise MiniMaxError(f"Không có máy chủ MiniMax “{host}”.", kind="params")
        self._host_name = host
        self._host = TTS_HOSTS[host]
        self._key = key
        self._sleep = sleep
        self._client = httpx.Client(base_url=f"https://{self._host}", headers={"Authorization": f"Bearer {key}"},
                                    transport=transport, timeout=timeout)

    def __repr__(self) -> str:
        return f"MiniMaxClient(host={self._host_name!r})"

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> MiniMaxClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _post(self, path: str, payload: dict, *, voice_id: str = "") -> dict:
        net_tries = 0
        busy_tries = 0
        while True:
            try:
                response = self._client.post(path, json=payload)
            except httpx.TransportError as error:
                if net_tries < len(_NET_WAITS):
                    self._sleep(_NET_WAITS[net_tries])
                    net_tries += 1
                    continue
                raise MiniMaxError(f"Không kết nối được tới MiniMax ({self._host}): {_scrub(str(error), self._key)}",
                                   kind="network") from None
            except httpx.HTTPError as error:
                raise MiniMaxError(f"Không kết nối được tới MiniMax ({self._host}): {_scrub(str(error), self._key)}",
                                   kind="network") from None
            if response.status_code in (401, 403):
                raise MiniMaxError(f"MiniMax báo khoá không đúng hoặc đã bị khoá (mã HTTP {response.status_code}). "
                                   "Kiểm tra khoá MiniMax ở trang Cài đặt.", code=response.status_code, kind="key")
            if response.status_code == 429 or response.status_code >= 500:
                if net_tries < len(_NET_WAITS):
                    self._sleep(_NET_WAITS[net_tries])
                    net_tries += 1
                    continue
                raise MiniMaxError(f"Không kết nối được tới MiniMax ({self._host}): máy chủ trả mã HTTP "
                                   f"{response.status_code}.", code=response.status_code, kind="network")
            try:
                data = response.json()
            except ValueError:
                raise MiniMaxError(f"MiniMax ({self._host}) trả dữ liệu không đọc được (mã HTTP "
                                   f"{response.status_code}).", code=response.status_code) from None
            if not isinstance(data, dict):
                raise MiniMaxError(f"MiniMax ({self._host}) trả dữ liệu không đọc được.")
            base = data.get("base_resp")
            if isinstance(base, dict):
                raw_code = base.get("status_code", 0)
                try:
                    code = int(raw_code) if raw_code is not None else 0
                except (TypeError, ValueError):
                    code = -1
                if code != 0:
                    if code in _BUSY_CODES and busy_tries < len(_BUSY_WAITS):
                        self._sleep(_BUSY_WAITS[busy_tries])
                        busy_tries += 1
                        continue
                    raise _error_for(code, str(base.get("status_msg") or ""), voice_id=voice_id, secret=self._key)
            if response.status_code != 200:
                raise MiniMaxError(f"MiniMax trả mã HTTP {response.status_code}.", code=response.status_code)
            return data

    def synthesize(
        self,
        text: str,
        *,
        voice_id: str,
        model: str = "speech-2.8-hd",
        speed: float = 1.0,
        language_boost: str = "English",
        pronunciations: Sequence[tuple[str, str]] = (),
    ) -> Speech:
        payload: dict = {
            "model": model,
            "text": text,
            "stream": False,
            "voice_setting": {"voice_id": voice_id, "speed": speed, "vol": 1.0, "pitch": 0},
            "audio_setting": {"format": "mp3", "sample_rate": 44100, "bitrate": 128000, "channel": 1},
            "language_boost": language_boost,
            "output_format": "hex",
        }
        tones = [f"{word}/{say_as}" for word, say_as in pronunciations if word and say_as]
        if tones:
            payload["pronunciation_dict"] = {"tone": tones}
        reply = self._post("/v1/t2a_v2", payload, voice_id=voice_id)
        data = reply.get("data")
        raw_hex = data.get("audio") if isinstance(data, dict) else None
        broken = MiniMaxError("MiniMax trả âm thanh hỏng (không đọc được dữ liệu).", kind="audio")
        if not isinstance(raw_hex, str) or not raw_hex.strip():
            raise broken
        try:
            audio = bytes.fromhex(raw_hex.strip())
        except ValueError:
            raise broken from None
        if not audio:
            raise broken
        extra = reply.get("extra_info") if isinstance(reply.get("extra_info"), dict) else {}
        return Speech(audio=audio, characters=_int_or_zero(extra.get("usage_characters")),
                      length_ms=_int_or_zero(extra.get("audio_length")))
