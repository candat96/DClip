"""Client ai33.pro: đọc giọng (chuyển từ DVideoPro `tts/ai33.py`, chỉ giữ phần đọc giọng).

Máy chủ `https://api.ai33.pro`, khoá gửi qua header `xi-api-key`. Đọc giọng là việc chạy ngầm:
`POST /v3/text-to-speech` (form) trả `task_id`, rồi hỏi `GET /v1/task/{task_id}` tới khi `status` là
`done` (file mp3 ở `metadata.audio_url`) hoặc `error`.

Mã giọng luôn có tiền tố nhà cung cấp: `minimax_…`, `elevenlabs_…`, `clone_…`, `edge_…`, `vbee_…`,
`fishaudio_…`, `kokoro_…`. Khoá không bao giờ xuất hiện trong lời báo lỗi, repr() hay nhật ký; file mp3
được tải về từ CDN bằng một kết nối riêng không gửi kèm khoá.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import httpx

from dclip.errors import VoiceError, without_queries

BASE_URL = "https://api.ai33.pro"
PROVIDERS = ("minimax", "elevenlabs", "clone", "edge", "vbee", "fishaudio", "kokoro")
_RETRIES = 3
_NET_WAITS = (2, 4, 8)
_MONEY_WORDS = ("credit", "insufficient", "balance", "not enough")
_RESUME = "Rồi bấm chạy lại bước Giọng."


class Ai33Error(VoiceError):
    """Lỗi gọi ai33.pro, đã dịch sang tiếng Việt và phân loại theo nguyên nhân."""

    def __init__(self, message: str, *, kind: str = "other", code: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.code = code


@dataclass(frozen=True)
class Speech:
    audio: bytes
    characters: int
    credits: int = 0
    length_ms: int = 0


def provider_of(voice_id: str) -> str:
    """Nhà cung cấp của một mã giọng ai33 (`minimax_…` → `minimax`), rỗng khi không có tiền tố hợp lệ."""
    head = str(voice_id or "").split("_", 1)[0]
    return head if head in PROVIDERS and "_" in str(voice_id) else ""


def apply_pronunciations(text: str, pairs: Sequence[tuple[str, str]]) -> str:
    """Thay cách đọc ngay trong chữ gửi đi (chỉ ảnh hưởng âm thanh): khớp nguyên từ, đúng hoa thường."""
    result = text
    for word, say_as in pairs:
        if not word or not say_as:
            continue
        result = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", say_as, result)
    return result


def _scrub(text: str, secret: str) -> str:
    cleaned = without_queries(str(text or ""))
    return cleaned.replace(secret, "[ẩn]") if secret else cleaned


class Ai33Client:
    service = "ai33"

    def __init__(
        self,
        key: str,
        *,
        transport: httpx.BaseTransport | None = None,
        download_transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = 120.0,
        poll_every: float = 2.0,
        max_wait: float = 900.0,
    ):
        if not key:
            raise Ai33Error("Chưa có khoá ai33.pro. Dán khoá ở trang Cài đặt.", kind="key")
        self._key = key
        self._sleep = sleep
        self._poll_every = poll_every
        self._max_wait = max_wait
        self._client = httpx.Client(base_url=BASE_URL, headers={"xi-api-key": key}, transport=transport,
                                    timeout=timeout)
        self._download = httpx.Client(transport=download_transport or transport, timeout=timeout,
                                      follow_redirects=True)

    def __repr__(self) -> str:
        return "Ai33Client()"

    def close(self) -> None:
        self._client.close()
        self._download.close()

    def __enter__(self) -> Ai33Client:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _request(self, method: str, path: str, **kwargs: object) -> dict:
        tries = 0
        while True:
            try:
                response = self._client.request(method, path, **kwargs)
            except httpx.HTTPError as error:
                if tries < len(_NET_WAITS):
                    self._sleep(_NET_WAITS[tries])
                    tries += 1
                    continue
                raise Ai33Error(f"Không kết nối được tới ai33.pro: {_scrub(str(error), self._key)}",
                                kind="network") from None

            if response.status_code in (401, 403):
                raise Ai33Error(
                    f"ai33.pro báo khoá không đúng hoặc đã bị khoá (mã HTTP {response.status_code}). "
                    "Kiểm tra khoá ai33 ở trang Cài đặt.",
                    kind="key",
                    code=response.status_code,
                )
            if response.status_code == 429 or response.status_code >= 500:
                if tries < _RETRIES:
                    wait = _NET_WAITS[min(tries, len(_NET_WAITS) - 1)]
                    try:
                        wait = max(wait, float(response.headers.get("Retry-After") or 0))
                    except ValueError:
                        pass
                    self._sleep(min(wait, 60.0))
                    tries += 1
                    continue
                busy = "gọi quá nhanh" if response.status_code == 429 else f"đang quá tải (mã HTTP {response.status_code})"
                raise Ai33Error(f"ai33.pro {busy}. Chờ vài phút rồi chạy lại. {_RESUME}", kind="busy",
                                code=response.status_code)

            try:
                data = response.json()
            except ValueError:
                raise Ai33Error(f"ai33.pro trả dữ liệu không đọc được (mã HTTP {response.status_code}).") from None
            if not isinstance(data, dict):
                raise Ai33Error("ai33.pro trả dữ liệu không đọc được.")
            if response.status_code >= 400 or data.get("success") is False:
                raw = data.get("message") or data.get("error") or data.get("error_message") or data.get("detail") or ""
                if isinstance(raw, dict):
                    raw = raw.get("message") or str(raw)
                detail = _scrub(str(raw), self._key).strip()
                if response.status_code == 402 or any(word in detail.lower() for word in _MONEY_WORDS):
                    raise Ai33Error(
                        "Tài khoản ai33.pro không đủ credit. Nạp thêm rồi chạy lại."
                        + (f" ({detail})" if detail else ""),
                        kind="money",
                        code=response.status_code,
                    )
                raise Ai33Error(
                    f"ai33.pro báo lỗi (mã HTTP {response.status_code})" + (f": {detail}" if detail else "."),
                    kind="params" if response.status_code == 400 else "other",
                    code=response.status_code,
                )
            return data

    def task(self, task_id: str) -> dict:
        return self._request("GET", f"/v1/task/{task_id}")

    def _fetch(self, url: str, what: str) -> bytes:
        """Tải file kết quả từ CDN (không gửi khoá). File đã làm xong và đã trừ credit, nên mạng rớt,
        CDN báo bận hay trả rỗng thì chờ rồi thử lại vài lần."""
        tries = 0
        while True:
            try:
                response = self._download.get(url)
            except httpx.HTTPError as error:
                if tries < len(_NET_WAITS):
                    self._sleep(_NET_WAITS[tries])
                    tries += 1
                    continue
                raise Ai33Error(f"Không tải được {what} từ ai33.pro: {_scrub(str(error), self._key)}",
                                kind="network") from None
            if response.status_code == 200 and response.content:
                return response.content
            if (response.status_code in (200, 429) or response.status_code >= 500) and tries < len(_NET_WAITS):
                self._sleep(_NET_WAITS[tries])
                tries += 1
                continue
            raise Ai33Error(f"Không tải được {what} từ ai33.pro (mã HTTP {response.status_code}).", kind="audio")

    def synthesize(
        self,
        text: str,
        *,
        voice_id: str,
        speed: float = 1.0,
        pronunciations: Sequence[tuple[str, str]] = (),
    ) -> Speech:
        """Đọc một đoạn và trả mp3."""
        if not provider_of(voice_id):
            raise Ai33Error(
                f"Mã giọng ai33 “{voice_id}” thiếu tiền tố nhà cung cấp (ví dụ minimax_…, clone_…). "
                "Sửa mã giọng ở trang Kênh.",
                kind="voice",
            )
        spoken = apply_pronunciations(text, pronunciations)
        rate = max(0.5, min(1.5, float(speed or 1.0)))
        fields = {"text": spoken, "voice_id": voice_id, "speed": f"{rate:g}", "with_transcript": "false"}
        created = self._request(
            "POST",
            "/v3/text-to-speech",
            files={name: (None, value) for name, value in fields.items()},  # FormData như tài liệu ai33
        )
        task_id = str(created.get("task_id") or "").strip()
        if not task_id:
            raise Ai33Error("ai33.pro không trả mã việc đọc giọng.")

        waited = 0.0
        while True:
            info = self.task(task_id)
            status = str(info.get("status") or "")
            if status == "done":
                break
            if status == "error":
                detail = _scrub(str(info.get("error_message") or ""), self._key).strip()
                lower = detail.lower()
                kind = "money" if any(w in lower for w in _MONEY_WORDS) else "voice" if "voice" in lower else "other"
                raise Ai33Error("ai33.pro đọc giọng không thành công" + (f": {detail}" if detail else "."), kind=kind)
            if waited >= self._max_wait:
                raise Ai33Error(f"ai33.pro chưa đọc xong sau {int(self._max_wait // 60)} phút. {_RESUME}",
                                kind="busy")
            self._sleep(self._poll_every)
            waited += self._poll_every

        metadata = info.get("metadata") if isinstance(info.get("metadata"), dict) else {}
        url = str(metadata.get("audio_url") or info.get("output_uri") or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            raise Ai33Error("ai33.pro đọc xong nhưng không trả đường dẫn file âm thanh.", kind="audio")
        audio = self._fetch(url, "file giọng")
        try:
            cost = int(float(info.get("credit_cost") or 0))
        except (TypeError, ValueError):
            cost = 0
        return Speech(audio=audio, characters=len(spoken), credits=cost)
