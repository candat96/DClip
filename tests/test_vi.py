from __future__ import annotations

import json
from datetime import date

import pytest

from dclip import vi
from dclip.channels import create_channel
from dclip.store import write_json_atomic
from dclip.videos import create_video

OUTLINE = {"topic": "Pasta", "angle": "Diners test the deal.", "thesis": ["Fact one.", "Question two?"],
           "hook_slots": [{"id": "s1", "describe": "A server reacts."}],
           "chapters": [{"id": "c1", "title": "The Bowl", "slots": [{"id": "s2", "describe": "Pasta in a bag."}], "facts": []}]}


@pytest.fixture
def video(cfg):
    ch = create_channel(cfg, "Kênh thử")
    v = create_video(ch, "Olive Garden pasta deal", [], "Why now: Darden results.\nAngle notes.", today=date(2026, 12, 20))
    write_json_atomic(v.path("outline.json"), OUTLINE)
    return v


def _ask(prompt, **kw):
    src = json.loads(prompt.split("<english>")[1].split("</english>")[0])
    assert src["topic"] == "Olive Garden pasta deal" and src["why"] == "Why now: Darden results."
    assert kw["schema"] is vi.SCHEMA and not kw.get("tools")
    return {"topic": "Mì Olive Garden", "why": "Vì Darden vừa báo lãi.", "angle": "Khách thử giới hạn.",
            "thesis": ["Ý một.", "Câu hỏi hai?"], "chapters": [{"id": "c1", "title": "Cái tô"}],
            "slots": [{"id": "s1", "describe": "Phục vụ phản ứng."}, {"id": "s2", "describe": "Mì trong túi."}]}


def test_translate_saves_vietnamese_topic_angle_chapters_and_slots(cfg, video):
    out = vi.translate(video, cfg, log=lambda m: None, ask=_ask)
    assert out["topic"] == "Mì Olive Garden" and out["slots"] == {"s1": "Phục vụ phản ứng.", "s2": "Mì trong túi."}
    got = vi.read(video)
    assert got["chapters"] == {"c1": "Cái tô"} and got["stale"] is False


def test_translation_goes_stale_when_english_changes(cfg, video):
    vi.translate(video, cfg, log=lambda m: None, ask=_ask)
    changed = {**OUTLINE, "angle": "A new angle."}
    write_json_atomic(video.path("outline.json"), changed)
    assert vi.read(video)["stale"] is True


def test_read_is_none_before_any_translation(video):
    assert vi.read(video) is None
