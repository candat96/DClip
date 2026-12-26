"""AI nội bộ: Ollama trên máy này, hoặc máy chủ trong mạng nhận kiểu API của OpenAI (LM Studio, vLLM, 9router…).

`local` là dict {url, model, vision_model, key} lấy từ Config.local_ai(). Ollama được gọi bằng API riêng của nó vì
chỉ ở đó mới đặt được `num_ctx`: để mặc định thì Ollama lặng lẽ cắt bớt đề bài dài.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Sequence
from pathlib import Path

import httpx

from dclip.ai import AiError, AiTimeout, AiUnavailable, _parse_json_loose
from dclip.errors import QuotaHit

CHARS_PER_TOKEN = 3  # ước dư: tiếng Anh khoảng 4, tiếng Việt và JSON ít hơn
IMAGE_TOKENS = 1500
ANSWER_TOKENS = 12_000
STEP_TOKENS = 4096


def _root(url: str) -> str:
    return re.sub(r"/(v1|api)$", "", url.strip().rstrip("/"))


def _openai_base(url: str) -> str:
    url = url.strip().rstrip("/")
    return url if re.search(r"/v\d+\w*$", url) else url + "/v1"


def _headers(local: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {local['key']}"} if local.get("key") else {}


def _hide(text: str, local: dict) -> str:
    key = local.get("key") or ""
    return text.replace(key, "***") if key else text


def _send(method: str, url: str, local: dict, *, body: dict | None = None, timeout: float = 15) -> httpx.Response:
    try:
        return httpx.request(method, url, json=body, headers=_headers(local),
                             timeout=httpx.Timeout(timeout, connect=min(timeout, 10)))
    except httpx.ConnectTimeout:
        pass
    except httpx.TimeoutException:
        raise AiTimeout(f"AI nội bộ không trả lời trong {max(1, round(timeout / 60))} phút. Dùng mô hình nhỏ hơn, hoặc tăng "
                        "“Chờ AI tối đa” ở trang Cài đặt.") from None
    except (httpx.HTTPError, httpx.InvalidURL):
        pass
    raise AiUnavailable(f"Không nối được tới AI nội bộ ở {local['url']}. Mở Ollama (hoặc máy chủ AI) lên, kiểm lại địa chỉ ở "
                        "trang Cài đặt rồi bấm thử lại.")


def _check(resp: httpx.Response, local: dict, model: str) -> dict:
    if resp.status_code in (401, 403):
        raise AiUnavailable("AI nội bộ không nhận khoá. Dán lại khoá AI nội bộ ở trang Cài đặt, mục Khoá dịch vụ.")
    if resp.status_code == 404:
        raise AiUnavailable(f"AI nội bộ chưa có mô hình “{model}”. Dùng Ollama thì mở PowerShell, gõ `ollama pull {model}`, "
                            "hoặc chọn mô hình khác ở trang Cài đặt.")
    if resp.status_code == 429:
        raise QuotaHit("AI nội bộ đang bận hoặc hết lượt (429).")
    if resp.status_code >= 400:
        raise AiError(f"AI nội bộ báo lỗi {resp.status_code}. {_hide(resp.text.strip()[:300], local)}")
    try:
        data = resp.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise AiError("AI nội bộ trả lời không đúng dạng. Kiểm lại địa chỉ ở trang Cài đặt.")
    return data


def _need_url(local: dict) -> None:
    if not str(local.get("url") or "").strip().startswith(("http://", "https://")):
        raise AiUnavailable("Chưa có địa chỉ AI nội bộ (dạng http://…). Điền ở trang Cài đặt, mục AI nội bộ.")


def is_ollama(local: dict) -> bool:
    resp = _send("GET", f"{_root(local['url'])}/api/version", local)
    try:
        return resp.status_code == 200 and "version" in resp.json()
    except (ValueError, TypeError):
        return False


def models(local: dict) -> dict:
    """Loại máy chủ và tên các mô hình nó đang có."""
    _need_url(local)
    if is_ollama(local):
        data = _check(_send("GET", f"{_root(local['url'])}/api/tags", local), local, "")
        return {"kind": "ollama", "models": sorted(str(m.get("name")) for m in data.get("models") or [])}
    data = _check(_send("GET", f"{_openai_base(local['url'])}/models", local), local, "")
    return {"kind": "openai", "models": sorted(str(m.get("id")) for m in data.get("data") or [])}


def problem(local: dict) -> str | None:
    """None khi dùng được; ngược lại là câu nói thiếu gì (trang Kiểm tra máy)."""
    try:
        found = models(local)
    except (AiError, QuotaHit) as exc:
        return str(exc)
    names = found["models"]
    for name in filter(None, (local.get("model"), local.get("vision_model"))):
        if found["kind"] == "ollama" and name not in names and f"{name}:latest" not in names:
            return f"Ollama chưa có mô hình “{name}”. Mở PowerShell, gõ `ollama pull {name}`."
    return None


def _context(info: dict, model: str, chars: int, images: int) -> int:
    """num_ctx vừa đủ cho đề bài và câu trả lời, không quá sức mô hình; đề bài dài hơn sức mô hình thì báo lỗi."""
    limit = next((int(v) for k, v in (info.get("model_info") or {}).items() if k.endswith(".context_length")), 0)
    prompt = chars // CHARS_PER_TOKEN + images * IMAGE_TOKENS
    if limit and prompt >= limit:
        raise AiError(f"Đề bài quá dài với mô hình “{model}”: khoảng {prompt} token, mô hình chỉ đọc được {limit}. "
                      "Chọn mô hình có ngữ cảnh dài hơn ở trang Cài đặt.")
    need = -(-(prompt + ANSWER_TOKENS) // STEP_TOKENS) * STEP_TOKENS
    return min(need, limit) if limit else need


def ask(prompt: str, *, system: str, schema: dict, local: dict, model: str = "",
        images: Sequence[tuple[str, Path]] = (), timeout: float = 600) -> dict:
    _need_url(local)
    model = model or (local.get("vision_model") if images else "") or local.get("model") or ""
    if not model:
        raise AiUnavailable("Chưa chọn mô hình cho AI nội bộ. Chọn ở trang Cài đặt, mục AI nội bộ.")
    system = (f"{system.strip()}\n\nAnswer with one JSON object only, no other text. It must match this JSON schema:\n"
              f"{json.dumps(schema, ensure_ascii=False)}")
    pictures = [base64.b64encode(Path(p).read_bytes()).decode("ascii") for _, p in images]
    if images:
        prompt += "\n\nAttached images, in order: " + ", ".join(label for label, _ in images)
    if is_ollama(local):
        text, cut = _ollama(prompt, system, schema, local, model, pictures, timeout)
    else:
        text, cut = _openai(prompt, system, schema, local, model, pictures, timeout)
    if cut:
        raise AiError("Câu trả lời của AI nội bộ bị cắt giữa chừng vì quá dài. Chọn mô hình có ngữ cảnh dài hơn ở trang Cài đặt.")
    out = _parse_json_loose(text)
    if out is None or any(k not in out for k in schema.get("required") or ()):
        raise AiError(f"Mô hình “{model}” không trả lời theo khuôn đã hẹn. Mô hình nhỏ hay bị vậy: thử chạy lại hoặc chọn "
                      "mô hình lớn hơn ở trang Cài đặt.")
    return out


def _ollama(prompt: str, system: str, schema: dict, local: dict, model: str, pictures: list[str],
            timeout: float) -> tuple[str, bool]:
    user: dict = {"role": "user", "content": prompt}
    if pictures:
        user["images"] = pictures
    info = _check(_send("POST", f"{_root(local['url'])}/api/show", local, body={"model": model}), local, model)
    body = {"model": model, "messages": [{"role": "system", "content": system}, user], "stream": False, "format": schema,
            "options": {"num_ctx": _context(info, model, len(prompt) + len(system), len(pictures))}}
    if "thinking" in (info.get("capabilities") or []):
        body["think"] = False  # mô hình nhỏ "nghĩ" mấy phút, ăn hết chỗ của câu trả lời
    data = _check(_send("POST", f"{_root(local['url'])}/api/chat", local, body=body, timeout=timeout), local, model)
    return str((data.get("message") or {}).get("content") or ""), data.get("done_reason") == "length"


def _openai(prompt: str, system: str, schema: dict, local: dict, model: str, pictures: list[str],
            timeout: float) -> tuple[str, bool]:
    content: str | list = prompt
    if pictures:
        content = [{"type": "text", "text": prompt},
                   *({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{p}"}} for p in pictures)]
    body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}}
    url = f"{_openai_base(local['url'])}/chat/completions"
    resp = _send("POST", url, local, body=body, timeout=timeout)
    if resp.status_code in (400, 422):  # máy chủ không nhận khuôn: khuôn vẫn nằm trong lời nhắc
        body.pop("response_format")
        resp = _send("POST", url, local, body=body, timeout=timeout)
    data = _check(resp, local, model)
    choice = (data.get("choices") or [{}])[0]
    return str((choice.get("message") or {}).get("content") or ""), choice.get("finish_reason") == "length"
