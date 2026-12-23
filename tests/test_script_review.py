"""AI đọc và soát kịch bản của chủ kênh trước khi lập dàn ý."""

from __future__ import annotations

from datetime import date

import pytest

from dclip import own, script_review
from dclip.channels import create_channel
from dclip.videos import create_video, load_video

SCRIPT = """[INTRO MUSIC]
Homeowners across Florida are opening letters they never expected. Their insurance is gone.
No claim was filed. No warning was gived.
Scene 2:
One company dropped 40,000 policies in a single month."""

FIXED = """Homeowners across Florida are opening letters they never expected. Their insurance is gone.
No claim was filed. No warning was given.
One company dropped 40,000 policies in a single month."""


def _reply(script=FIXED):
    return {"script": script,
            "changes": [{"before": "No warning was gived.", "after": "No warning was given.",
                         "why_vi": "Sửa lỗi ngữ pháp: gived → given."},
                        {"before": "[INTRO MUSIC]", "after": "", "why_vi": "Bỏ ghi chú nhạc, không phải lời đọc."}],
            "summary_vi": "Chủ nhà ở Florida bị huỷ bảo hiểm dù không đòi bồi thường.",
            "title_vi": "Chủ nhà nổi giận vì một lá thư",
            "notes_vi": ["Con số 40,000 nên có nguồn."]}


@pytest.fixture
def video(cfg):
    ch = create_channel(cfg, "Kênh thử")
    v = create_video(ch, "", [], "", today=date(2026, 12, 21), title="Homeowners Are FURIOUS After One Letter")
    own.save_script(v, SCRIPT)
    return v


def test_title_is_kept_and_becomes_the_topic(video):
    again = load_video(video.channel, video.id)
    assert again.title == "Homeowners Are FURIOUS After One Letter" and again.topic == again.title


def test_review_fixes_script_keeps_original_and_explains_in_vietnamese(cfg, video):
    seen = {}

    def ask(prompt, **kw):
        seen.update(prompt=prompt, **kw)
        return _reply()

    out = script_review.review(video, cfg, log=lambda m: None, ask=ask)
    assert "Homeowners Are FURIOUS After One Letter" in seen["prompt"] and "gived" in seen["prompt"]
    assert seen["schema"] is script_review.SCHEMA and not seen.get("tools")
    assert own.read_script(video) == FIXED
    assert video.path(script_review.ORIGINAL).read_text(encoding="utf-8").strip() == SCRIPT
    got = script_review.read(video)
    assert got["changes"][0]["why_vi"].startswith("Sửa lỗi") and got["summary_vi"] and got["title_vi"]
    assert got["notes_vi"] == ["Con số 40,000 nên có nguồn."] and got["edited_after"] is False
    assert out["changes"] == got["changes"]


def test_review_runs_once_per_script(cfg, video):
    calls = []
    ask = lambda p, **k: calls.append(1) or _reply()  # noqa: E731
    script_review.review(video, cfg, log=lambda m: None, ask=ask)
    script_review.review(video, cfg, log=lambda m: None, ask=ask)
    assert len(calls) == 1


def test_review_keeps_script_when_ai_cuts_too_much(cfg, video):
    script_review.review(video, cfg, log=lambda m: None, ask=lambda p, **k: _reply(script="Homeowners are mad."))
    assert own.read_script(video) == SCRIPT.strip()
    got = script_review.read(video)
    assert got["changes"] == [] and any("giữ nguyên" in n for n in got["notes_vi"])


def test_review_skipped_when_owner_voice_is_recorded(cfg, video):
    own.save_voice_parts(video, [("ca-bai.mp3", b"x")])
    out = script_review.review(video, cfg, log=lambda m: None, ask=lambda p, **k: pytest.fail("không được hỏi AI"))
    assert out is None and own.read_script(video) == SCRIPT.strip()


def test_restore_puts_the_original_back(cfg, video):
    script_review.review(video, cfg, log=lambda m: None, ask=lambda p, **k: _reply())
    script_review.restore(video)
    assert own.read_script(video) == SCRIPT.strip()
    assert script_review.read(video)["edited_after"] is True


def test_review_failure_does_not_break_the_outline(cfg, video):
    from dclip.outline import run_outline
    from tests.test_outline import AI_OUTLINE

    def ask(prompt, **kw):
        if kw.get("schema") is script_review.SCHEMA:
            raise RuntimeError("AI bận")
        return AI_OUTLINE

    import httpx

    logs = []
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404))) as http:
        run_outline(video, cfg, log=logs.append, ask=ask, http=http)
    assert own.read_script(video) == SCRIPT.strip()
    assert any("soát" in m for m in logs)


def test_outline_is_built_from_the_reviewed_script(cfg, video):
    from dclip.outline import run_outline
    from tests.test_outline import AI_OUTLINE

    prompts = []

    def ask(prompt, **kw):
        if kw.get("schema") is script_review.SCHEMA:
            return _reply()
        prompts.append(prompt)
        return AI_OUTLINE

    import httpx

    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404))) as http:
        run_outline(video, cfg, log=lambda m: None, ask=ask, http=http)
    assert "No warning was given." in prompts[0] and "gived" not in prompts[0]


def test_removing_stage_directions_is_not_a_bad_cut(cfg, video):
    from dclip import own

    said = "Homeowners opened a letter. The policy was gone."
    own.save_script(video, "# Script\n\n" + "\n\n".join(
        f"[ON SCREEN: a long description of picture number {i}, shot by shot, for the editor]" for i in range(5)) + "\n\n" + said)
    out = script_review.review(video, cfg, log=lambda m: None, ask=lambda p, **k: _reply(script=said))
    assert own.read_script(video) == said
    assert not any("giữ nguyên bản của bạn" in n for n in out["notes_vi"])
