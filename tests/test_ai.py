from __future__ import annotations

import json
import subprocess

import pytest

from dclip.ai import _parse_json_loose, ask_json, ask_step
from dclip.config import save_config
from dclip.errors import QuotaHit


def test_ask_step_falls_back_on_quota(cfg):
    calls = []

    def fake(prompt, *, engine, **kw):
        calls.append(engine)
        if engine == "claude":
            raise QuotaHit("claude hết hạn mức: usage limit")
        return {"ok": 1}

    logs: list[str] = []
    out = ask_step(cfg, "outline", log=logs.append, ask=fake, prompt="p", system="s", schema={})
    assert out == {"ok": 1}
    assert calls == ["claude", "antigravity"]
    assert any("hết hạn mức" in line for line in logs)


def test_ask_step_no_fallback_when_disabled(cfg):
    cfg = save_config(cfg, {"ai": {"fallback_on_quota": False}})

    def fake(prompt, *, engine, **kw):
        raise QuotaHit("usage limit")

    with pytest.raises(QuotaHit):
        ask_step(cfg, "outline", log=lambda m: None, ask=fake, prompt="p", system="s", schema={})


def test_ask_step_passes_model_and_timeout(cfg):
    cfg = save_config(cfg, {"ai": {"model_by_engine": {"antigravity": "gemini-x"}, "timeout_seconds": 42}})
    seen = {}

    def fake(prompt, **kw):
        seen.update(kw)
        return {}

    ask_step(cfg, "inspect", log=lambda m: None, ask=fake, prompt="p", system="s", schema={})
    assert seen["engine"] == "antigravity"
    assert seen["model"] == "gemini-x"
    assert seen["timeout"] == 42


def test_parse_json_loose_fenced():
    assert _parse_json_loose('Here:\n```json\n{"a": [1, 2]}\n```\nDone') == {"a": [1, 2]}


def test_ask_json_claude_reads_structured_output():
    def run(args, **kw):
        assert args[0] == "claude"
        assert "--json-schema" in args
        out = json.dumps({"type": "result", "is_error": False, "structured_output": {"x": "ý"}})
        return subprocess.CompletedProcess(args, 0, out, "")

    assert ask_json("p", system="s", schema={"type": "object"}, engine="claude", run=run) == {"x": "ý"}


def test_ask_json_quota_detected_on_error_only():
    def run(args, **kw):
        return subprocess.CompletedProcess(args, 1, "", "Claude AI usage limit reached")

    with pytest.raises(QuotaHit):
        ask_json("p", system="s", schema={}, engine="claude", run=run)


def test_optional_pictures_are_left_out_when_local_ai_has_no_vision_model(cfg, tmp_path):
    from dclip.config import save_config

    got = []

    def ask(prompt, **kw):
        got.append(kw.get("images"))
        return {}

    pic = [("cover sheet", tmp_path / "a.jpg")]
    local = {"url": "http://127.0.0.1:11434", "model": "m", "vision_model": ""}
    for vision, want in (("", None), ("mat", pic)):
        c = save_config(cfg, {"ai": {"engine_by_step": {"outline": "local"}, "local": {**local, "vision_model": vision}}})
        ask_step(c, "outline", log=lambda m: None, ask=ask, prompt="p", system="s", schema={}, images=pic, images_optional=True)
        assert got[-1] == want


def _claude_fails_with(result):
    """Claude thoát mã 1, lý do thật nằm trong ô `result` ở cuối JSON dài, stderr trống."""
    out = json.dumps({"duration_api_ms": 0, "session_id": "x" * 40, "usage": {"pad": "y" * 400}, "is_error": True,
                      "type": "result", "result": result})
    return lambda args, **kw: subprocess.CompletedProcess(args, 1, out, "")


def test_expired_claude_login_tells_the_owner_how_to_sign_in():
    from dclip.ai import AiUnavailable

    run = _claude_fails_with("Failed to authenticate: this login reached its time limit and cannot be renewed. "
                             "Run `claude auth login` to sign in again")
    with pytest.raises(AiUnavailable) as e:
        ask_json("p", system="s", schema={}, engine="claude", run=run)
    assert "claude auth login" in str(e.value) and "hết hạn" in str(e.value) and "session_id" not in str(e.value)


def test_quota_message_deep_in_the_json_is_still_seen():
    with pytest.raises(QuotaHit):
        ask_json("p", system="s", schema={}, engine="claude", run=_claude_fails_with("Claude usage limit reached"))
