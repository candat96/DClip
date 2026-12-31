"""Gọi AI: CLI đã đăng nhập sẵn trên máy (`claude`, `agy` của Antigravity) hoặc AI nội bộ (xem localai.py).

Chép từ MarketDesk `ai.py` (bỏ run_agent; ask_with_fallback thành ask_step): giữ `clean_env`, `_parse_json_loose`, cách gọi agy
(`AGY_CLI_DISABLE_AUTO_UPDATE=true`, `--output-format json`, `--json-schema`, prompt dài ghi ra file),
và `CREATE_NO_WINDOW`.

Hết hạn mức chỉ được nhận ra khi lệnh LỖI (mã thoát ≠ 0, `is_error`, `status: ERROR`), bằng cách so
stderr / thông điệp lỗi với QUOTA_PATTERNS. Không bao giờ so nội dung trả lời (tin tài chính hay có
chữ "quota", số "429").
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from dclip.errors import QuotaHit, UserError
from dclip.config import Config
from dclip.log import get_logger

ENGINES = ("claude", "antigravity", "local")
NAMES = {"claude": "Claude", "antigravity": "Antigravity", "local": "AI nội bộ"}
ENGINE_BIN = {"claude": "claude", "antigravity": "agy"}
LOGIN_COMMAND = {"claude": "claude auth login", "antigravity": "agy"}
QUOTA_PATTERNS = (
    "usage limit",
    "rate limit reached",
    "rate_limit_error",
    "quota exceeded",
    "resource_exhausted",
    "limit reached",
    "too many requests",
)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_LONG_PROMPT_CHARS = 12_000
_MEDIA_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
                ".gif": "image/gif"}
_log = get_logger("ai")

Runner = Callable[..., subprocess.CompletedProcess]


class AiError(UserError):
    """AI CLI lỗi (không phải hết hạn mức)."""


class AiTimeout(AiError):
    """AI không trả lời trong thời gian chờ."""


class AiUnavailable(AiError):
    """AI chưa cài hoặc chưa đăng nhập trên máy này: thử lại không ích gì."""


LOGIN_PATTERNS = ("not logged in", "run /login", "invalid api key", "authentication_error", "oauth token",
                  "unauthenticated", "not authenticated", "please log in", "please sign in", "login required",
                  "failed to authenticate", "auth login")
NETWORK_PATTERNS = ("unable to connect", "econnrefused", "enotfound", "econnreset", "etimedout", "fetch failed",
                    "network error", "getaddrinfo", "no such host")


def clean_env(environ: dict[str, str] | None = None) -> dict[str, str]:
    """Bỏ biến phiên Claude lồng nhau để tiến trình con chạy độc lập sạch sẽ."""
    base = dict(os.environ) if environ is None else dict(environ)
    return {k: v for k, v in base.items() if not k.upper().startswith("CLAUDE") or k.upper() == "CLAUDE_CONFIG_DIR"}


def is_quota(text: str) -> bool:
    low = str(text or "").lower()
    return any(p in low for p in QUOTA_PATTERNS)


def _parse_json_loose(text: str) -> dict | None:
    """Rút một JSON object từ câu trả lời (kể cả khi nằm trong ```json … ``` hoặc có chữ kèm)."""
    raw = str(text or "").strip()
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except ValueError:
        pass
    for line in reversed(raw.splitlines()):  # NDJSON / stream-json
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
        except ValueError:
            continue
        if isinstance(obj, dict):
            if isinstance(obj.get("structured_output"), dict):
                return obj["structured_output"]
            if isinstance(obj.get("response"), str):
                inner = _parse_json_loose(obj["response"])
                if inner is not None:
                    return inner
            if "result" not in obj and "conversation_id" not in obj:
                return obj
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        try:
            obj = json.loads(raw[start : end + 1])
            if isinstance(obj, dict):
                return obj
        except ValueError:
            pass
    return None


def _exec(run: Runner | None, args: list[str], *, input: str | None, env: dict[str, str], timeout: float,
          cwd: Path | str, engine: str) -> tuple[int, str, str]:
    run = run or subprocess.run
    try:
        p = run(args, input=input, capture_output=True, encoding="utf-8", errors="replace", env=env,
                cwd=str(cwd), timeout=timeout, creationflags=NO_WINDOW)
    except FileNotFoundError:
        raise AiUnavailable(f"Máy này chưa cài {engine} (lệnh `{ENGINE_BIN[engine]}`). Mở trang Cài đặt, mục Kiểm tra máy "
                            "để xem cách cài, hoặc dùng bộ máy AI khác.") from None
    except subprocess.TimeoutExpired:
        raise AiTimeout(f"{engine} không trả lời trong {max(1, round(timeout / 60))} phút.") from None
    return p.returncode, p.stdout or "", p.stderr or ""


def _reason(stdout: str) -> str:
    """Lý do lỗi Claude ghi trong ô `result`; in cả khối JSON thì người dùng không đọc được và dễ sót chữ hết hạn mức."""
    for line in reversed(stdout.splitlines()):
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("is_error") and isinstance(data.get("result"), str):
            return data["result"]
    return ""


def _fail(engine: str, detail: str, *, code: int | None = None) -> UserError:
    detail = str(detail or "").strip()[:300]
    if is_quota(detail):
        return QuotaHit(f"{engine} hết hạn mức: {detail}")
    low = detail.lower()
    if any(p in low for p in LOGIN_PATTERNS):
        return AiUnavailable(f"{engine} chưa đăng nhập trên máy này, hoặc đăng nhập đã hết hạn. Mở PowerShell, gõ "
                             f"`{LOGIN_COMMAND[engine]}` rồi Enter, đăng nhập theo hướng dẫn hiện ra, xong quay lại đây bấm thử lại.")
    if any(p in low for p in NETWORK_PATTERNS):
        return AiError(f"Không nối được mạng tới {engine}. Kiểm tra Internet rồi bấm thử lại.")
    where = f" (mã {code})" if code is not None else ""
    return AiError(f"Lệnh {engine} lỗi{where}. {detail}")


# ---------------- ask_json ----------------


def _ask_claude(prompt: str, *, system: str, schema: dict, model: str, tools: Sequence[str],
                images: Sequence[tuple[str, Path]], timeout: float, run: Runner | None, env: dict) -> dict:
    listed = ",".join(tools)
    if images:
        content: list[dict] = [{"type": "text", "text": prompt}]
        for label, img_path in images:
            p = Path(img_path)
            media = _MEDIA_TYPES.get(p.suffix.lower(), "image/jpeg")
            content.append({"type": "text", "text": f"{label}:"})
            content.append({"type": "image", "source": {"type": "base64", "media_type": media,
                                                        "data": base64.b64encode(p.read_bytes()).decode("ascii")}})
        stdin_text = json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"
        args = ["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
    else:
        stdin_text = prompt
        args = ["claude", "-p", "--output-format", "json"]
    if model:
        args += ["--model", model]
    args += ["--tools", listed]
    if tools:
        args += ["--allowedTools", listed]
    args += ["--no-session-persistence", "--setting-sources", "project", "--system-prompt", system,
             "--json-schema", json.dumps(schema)]
    code, stdout, stderr = _exec(run, args, input=stdin_text, env=env, timeout=timeout,
                                 cwd=tempfile.gettempdir(), engine="claude")
    if code != 0:
        raise _fail("claude", _reason(stdout) or stderr or stdout, code=code)
    events = []
    for line in stdout.splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict) and (ev.get("type") == "result" or "structured_output" in ev or "is_error" in ev):
            events.append(ev)
    data = events[-1] if events else _parse_json_loose(stdout)
    if isinstance(data, dict):
        if data.get("is_error"):
            raise _fail("claude", str(data.get("result", "")))
        if isinstance(data.get("structured_output"), dict):
            return data["structured_output"]
        if isinstance(data.get("result"), str):
            inner = _parse_json_loose(data["result"])
            if inner is not None:
                return inner
        if "result" not in data and "type" not in data:
            return data
    raise AiError("Claude không trả lời theo khuôn JSON đã hẹn. Thử chạy lại hoặc đổi mô hình "
                  "ở trang Cài đặt.")


def _ask_antigravity(prompt: str, *, system: str, schema: dict, model: str, tools: Sequence[str],
                     images: Sequence[tuple[str, Path]], timeout: float, run: Runner | None, env: dict) -> dict:
    # Bộ tự cập nhật của agy mở cửa sổ riêng, đè ứng dụng; agy chỉ nhận đúng chữ "true".
    env = {**env, "AGY_CLI_DISABLE_AUTO_UPDATE": "true"}
    with tempfile.TemporaryDirectory(prefix="dclip-agy-", ignore_cleanup_errors=True) as td:
        tmp = Path(td)
        schema_file = tmp / "schema.json"
        schema_file.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")
        staged: list[str] = []
        for idx, (label, img_path) in enumerate(images, start=1):
            src = Path(img_path)
            suffix = src.suffix.lower() if src.suffix.lower() in _MEDIA_TYPES else ".jpg"
            dst = tmp / f"img_{idx:02d}{suffix}"
            shutil.copy2(src, dst)
            staged.append(f"- {label}: {dst}")
        full = f"System instructions:\n{system.strip()}\n\nTask:\n{prompt.strip()}\n"
        if staged:
            full += ("\nAttached images (you MUST call read_file on every image path below to inspect them "
                     "visually before answering):\n" + "\n".join(staged) + "\n")
        if tools:
            full += f"\nYou may use web search/read tools as needed to verify facts ({', '.join(tools)}).\n"
        use_file = bool(staged) or len(full) > _LONG_PROMPT_CHARS
        if use_file:
            pf = tmp / "prompt.md"
            pf.write_text(full, encoding="utf-8")
            cli_prompt = (f"Read the file {pf} completely using read_file, follow every instruction inside it"
                          + (" (including inspecting every listed image path with read_file)" if staged else "")
                          + ", and return ONLY the JSON matching the required schema.")
        else:
            cli_prompt = full
        args = ["agy", "--output-format", "json", "--disable-slash-commands", "--json-schema", str(schema_file),
                "--add-dir", str(tmp)]
        if use_file or tools:
            args.append("--dangerously-skip-permissions")
        if model:
            args += ["--model", model]
        args += ["-p", cli_prompt]
        code, stdout, stderr = _exec(run, args, input=None, env=env, timeout=timeout, cwd=tmp, engine="antigravity")
    if code != 0:
        raise _fail("antigravity", stderr or stdout, code=code)
    try:
        data: Any = json.loads(stdout)
    except ValueError:
        parsed = _parse_json_loose(stdout)
        if parsed is not None:
            return parsed
        raise AiError(f"Antigravity (agy) trả lời không đúng dạng: {stdout.strip()[:300]}") from None
    if isinstance(data, dict):
        if str(data.get("status") or "").upper() == "ERROR" or data.get("is_error"):
            raise _fail("antigravity", str(data.get("error") or data.get("response") or ""))
        if isinstance(data.get("structured_output"), dict):
            return data["structured_output"]
        if isinstance(data.get("response"), str):
            inner = _parse_json_loose(data["response"])
            if inner is not None:
                return inner
    raise AiError("Antigravity (agy) không trả lời theo khuôn JSON đã hẹn. Thử chạy lại hoặc đổi mô hình.")


def ask_json(prompt: str, *, system: str, schema: dict, engine: str, model: str = "", tools: Sequence[str] = (),
             images: Sequence[tuple[str, Path]] = (), timeout: float = 600, run: Runner | None = None,
             local: dict | None = None) -> dict:
    """Hỏi một engine và nhận dict theo `schema`. Hết hạn mức → QuotaHit; lỗi khác → AiError."""
    if engine not in ENGINES:
        raise AiError(f"Không có engine “{engine}”. Chọn một trong: {', '.join(ENGINES)}.")
    if engine == "local":
        from dclip import localai

        return localai.ask(prompt, system=system, schema=schema, local=local or {}, model=model, images=images,
                           timeout=timeout)
    fn = _ask_antigravity if engine == "antigravity" else _ask_claude
    return fn(prompt, system=system, schema=schema, model=model, tools=tuple(tools), images=images,
              timeout=timeout, run=run, env=clean_env())


# ---------------- ask_step ----------------

AskFn = Callable[..., dict]


def _installed(engine: str) -> bool:
    return shutil.which(ENGINE_BIN[engine]) is not None


def ready(cfg: Config, engine: str) -> bool:
    """Bộ máy có trên máy này: lệnh đã cài, hoặc AI nội bộ đã khai địa chỉ và mô hình."""
    if engine == "local":
        local = cfg.local_ai()
        return bool(local["url"] and local["model"])
    return _installed(engine)


def ask_step(cfg: Config, step: str, *, log: Callable[[str], None], ask: AskFn | None = None,
             material: Callable[[Callable[[str, dict], dict]], str] | None = None, local_schema: dict | None = None,
             images_optional: bool = False, **kwargs: Any) -> dict:
    """Hỏi engine của bước `step`. Trả lời hỏng thì hỏi lại một lần. Hết hạn mức, chưa cài hay chưa đăng nhập mà
    `ai.fallback_on_quota` bật thì chuyển sang engine khác có trên máy.
    `material`: tài liệu đọc sẵn, chỉ gắn vào đề bài khi bộ máy không tự vào web (AI nội bộ);
    nó nhận một hàm hỏi nhanh `(đề bài, khuôn)` để nhờ chính AI đó chọn từ khoá tìm báo.
    `local_schema`: khuôn chặt hơn cho AI nội bộ, vì mô hình nhỏ hay bỏ sót mục nào khuôn không bắt buộc.
    `images_optional`: ảnh chỉ để giúp thêm; AI nội bộ chưa có mô hình xem ảnh thì bỏ ảnh, vẫn trả lời được."""
    ai_cfg = cfg.raw.get("ai") or {}
    ask = ask or ask_json
    first = cfg.engine_for(step)
    timeout = float(ai_cfg.get("timeout_seconds") or 900)
    switch = bool(ai_cfg.get("fallback_on_quota", True))

    def call(eng: str) -> dict:
        extra: dict[str, Any] = {"model": cfg.model_for(eng), "timeout": timeout}
        extra.update(kwargs)
        prompt = extra.pop("prompt")
        if eng == "local":
            extra["local"] = cfg.local_ai()
            if images_optional and not extra["local"]["vision_model"]:
                extra.pop("images", None)
            if local_schema is not None:
                extra["schema"] = local_schema
            if material is not None:
                prompt += material(lambda text, shape: ask(text, engine=eng, system="You help a news researcher.", schema=shape,
                                                           model=extra["model"], timeout=timeout, local=extra["local"]))
        return ask(prompt, engine=eng, **extra)

    def steady(eng: str) -> dict:
        try:
            return call(eng)
        except (AiUnavailable, AiTimeout):
            raise
        except AiError as exc:
            log(f"{exc} DClip tự thử lại một lần…")
            return call(eng)

    order = [first] + [e for e in ENGINES if e != first]
    here = [e for e in order if ready(cfg, e)]
    if switch and here and first not in here:  # khỏi gọi thử lệnh chắc chắn không có
        log(f"Máy này chưa có {NAMES[first]}, dùng {NAMES[here[0]]} cho bước này.")
        order = here
    failed: UserError | None = None
    for eng in order:
        if failed is not None:
            if eng not in here and (eng == "local" or isinstance(failed, AiUnavailable)):
                continue
            log(f"{failed} Chuyển sang {NAMES[eng]} cho bước này.")
            _log.warning("%s không dùng được ở bước %s, chuyển sang %s", first, step, eng)
        try:
            return steady(eng)
        except (AiUnavailable, QuotaHit) as exc:
            if not switch:
                raise
            if failed is None or (isinstance(exc, QuotaHit) and not isinstance(failed, QuotaHit)):
                failed = exc  # hết hạn mức đáng nói hơn chưa cài: chờ là chạy lại được
    raise failed
