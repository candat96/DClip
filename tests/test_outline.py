from __future__ import annotations

from datetime import date

import httpx
import pytest

from dclip.channels import create_channel
from dclip.outline import run_outline
from dclip.store import read_json
from dclip.videos import create_video, read_state


def _slot(sid, stance="complain"):
    return {"id": sid, "describe": "a shopper shows a wrong price tag", "want_seconds": [15, 45],
            "queries": ["walmart price tag wrong", "overcharged at walmart"], "stance": stance}


def _fact(fid, url, quote):
    return {"id": fid, "claim": "1 in 4 stores overcharged", "source_name": "News", "url": url,
            "date": "2025-06-03", "quote": quote}


AI_OUTLINE = {
    "topic": "Walmart digital price tags",
    "angle": "Shoppers say the shelf price is not the register price",
    "thesis": ["In 2025 the state found errors.", "Who pays the difference?"],
    "hook_slots": [_slot("s1")],
    "chapters": [
        {"id": "c1", "title": "The shelf", "point": "p", "slots": [_slot("s1"), _slot("s2", "defend")],
         "facts": [_fact("f1", "https://ok.example/a", "one in four stores were overcharging")]},
        {"id": "c2", "title": "The register", "point": "p", "slots": [_slot("s2")],
         "facts": [_fact("f1", "https://gone.example/b", "something")]},
    ],
}


@pytest.fixture
def video(cfg):
    ch = create_channel(cfg, "Kênh thử")
    return create_video(ch, "Walmart digital price tags", ["https://ref.example"], "focus on Texas",
                        today=date(2026, 12, 18))


def test_run_outline_writes_file_and_checks_facts(cfg, video, net):
    net.get("https://ok.example/a").respond(200, html="<p>Officials said one in four stores were overcharging.</p>")
    net.get("https://gone.example/b").respond(404)
    prompts = []

    def ask(prompt, **kw):
        prompts.append((prompt, kw))
        return AI_OUTLINE

    logs: list[str] = []
    with httpx.Client() as http:
        out = run_outline(video, cfg, log=logs.append, ask=ask, http=http)
    saved = read_json(video.folder / "outline.json")
    assert saved == out
    facts = [f for c in saved["chapters"] for f in c["facts"]]
    assert [f["check"] for f in facts] == ["da-kiem", "khong-mo-duoc"]
    assert all(f["keep"] is None for f in facts)
    assert read_state(video)["steps"]["outline"]["status"] == "xong"
    prompt, kw = prompts[0]
    assert "Walmart digital price tags" in prompt
    assert "focus on Texas" in prompt
    assert "https://ref.example" in prompt
    assert "Narrator voice" in kw["system"]  # style.md của kênh đi kèm
    assert kw["engine"] == "claude"
    assert "WebSearch" in kw["tools"]


def test_run_outline_rejects_duplicate_slot_ids(cfg, video, net):
    net.get("https://ok.example/a").respond(404)
    net.get("https://gone.example/b").respond(404)
    with httpx.Client() as http:
        out = run_outline(video, cfg, log=lambda m: None, ask=lambda p, **k: AI_OUTLINE, http=http)
    ids = [s["id"] for s in out["hook_slots"]] + [s["id"] for c in out["chapters"] for s in c["slots"]]
    assert ids == ["s1", "s2", "s3", "s4"]
    fids = [f["id"] for c in out["chapters"] for f in c["facts"]]
    assert fids == ["f1", "f2"]
    assert [c["id"] for c in out["chapters"]] == ["c1", "c2"]
