"""Khung trạng thái từng bước: nói rõ đang ở đâu, vì sao, và nút đổi trạng thái / chạy lại."""

from __future__ import annotations

import pytest

from dclip.errors import UserError
from dclip.guide import step_info
from dclip.steps import mark_step
from dclip.store import read_json, write_json_atomic
from dclip.videos import STATUSES, STEPS, read_state, set_step
from tests.capcut_helpers import make_video
from tests.test_voice import mp3_bytes  # noqa: F401


@pytest.fixture
def board(cfg, sample_clips, mp3_bytes, tmp_path):  # noqa: F811
    p = tmp_path / "v.mp3"
    p.write_bytes(mp3_bytes)
    v = make_video(cfg, sample_clips, p)
    index = read_json(v.clips_dir / "index.json")
    for c in index["clips"]:
        c["size"] = (v.folder / c["file"]).stat().st_size
    write_json_atomic(v.clips_dir / "index.json", index)
    return v


def _status(v, step):
    return read_state(v)["steps"][step]["status"]


def _do(info):
    return {a["do"] for a in info["actions"]}


def test_every_status_of_every_step_is_described(board):
    for step in STEPS:
        for status in STATUSES:
            set_step(board, step, status, error="Hỏng gì đó." if status == "loi" else "")
            info = step_info(board, step)
            assert info["label"] and len(info["detail"]) > 20 and info["what"], (step, status)
            if status == "loi":
                assert "Hỏng gì đó." in info["detail"] and "report" in _do(info)


def test_done_step_offers_rerun_and_mark_stale(board):
    set_step(board, "voice", "xong")
    info = step_info(board, "voice")
    assert {"rerun", "mark:can-chay-lai"} <= _do(info) and "lúc" in info["detail"]


def test_stale_step_explains_why_and_offers_both_ways(board):
    set_step(board, "voice", "can-chay-lai")
    info = step_info(board, "voice")
    assert {"rerun", "mark:xong"} <= _do(info) and "Bảng dựng" in info["detail"]


def test_untouched_step_has_nothing_to_mark(board):
    info = step_info(board, "capcut")
    assert not any(a.startswith("mark:") for a in _do(info))


def test_step_left_running_by_a_closed_app_is_not_called_running(board):
    set_step(board, "voice", "dang-chay")
    info = step_info(board, "voice")
    assert "dở" in info["label"].lower() and "rerun" in _do(info)
    assert step_info(board, "voice", running=True)["actions"] == []


def test_mark_stale_also_marks_later_steps(board):
    for s in STEPS:
        set_step(board, s, "xong")
    mark_step(board, "edit", "can-chay-lai")
    assert [_status(board, s) for s in STEPS] == ["xong", "xong", "can-chay-lai", "can-chay-lai", "can-chay-lai"]


def test_mark_done_needs_the_result_to_exist(board):
    for s in STEPS:
        set_step(board, s, "can-chay-lai")
    for s in ("outline", "clips", "edit", "voice"):
        mark_step(board, s, "xong")
        assert _status(board, s) == "xong"
    with pytest.raises(UserError, match="CapCut"):  # chưa xuất lần nào
        mark_step(board, "capcut", "xong")
    write_json_atomic(board.path("capcut.json"), {"draft": "x"})
    mark_step(board, "capcut", "xong")
    assert _status(board, "capcut") == "xong"


def test_mark_voice_done_refuses_when_words_changed(board):
    from dclip.voice import _upload_hash

    index = read_json(board.folder / "voice" / "index.json")
    index["items"]["g04"]["hash"] = _upload_hash("Old words.")
    index["items"]["g05"]["hash"] = _upload_hash("Over the b-roll.")
    del index["items"]["g03"]
    write_json_atomic(board.folder / "voice" / "index.json", index)
    set_step(board, "voice", "can-chay-lai")
    with pytest.raises(UserError, match="g03, g04"):
        mark_step(board, "voice", "xong")


def test_mark_rejects_other_statuses(board):
    for bad in ("dang-chay", "loi", "x"):
        with pytest.raises(UserError):
            mark_step(board, "edit", bad)
    with pytest.raises(UserError):
        mark_step(board, "capcut", "can-chay-lai")  # chưa làm bao giờ


def test_web_status_and_publish_state(cfg, board):
    from fastapi.testclient import TestClient

    from dclip.web import create_app

    base = f"/api/channels/{board.channel.id}/videos/{board.id}"
    set_step(board, "voice", "can-chay-lai")
    with TestClient(create_app(cfg), base_url="http://127.0.0.1") as client:
        assert client.get(base).json()["publish"] == {"ready": False, "stale": False}
        out = client.post(f"{base}/status/edit", json={"status": "xong"})
        assert out.status_code == 200 and client.get(base).json()["steps_info"]["edit"]["status"] == "xong"
        assert client.post(f"{base}/status/capcut", json={"status": "xong"}).status_code == 400


def test_publish_knows_when_the_script_changed(cfg, board):
    from dclip.publish import publish_state, run_publish

    run_publish(board, cfg, log=lambda m: None, ask=lambda *a, **k: {"titles": ["A"], "thumbnail": {}, "description": "d"})
    assert publish_state(board) == {"ready": True, "stale": False}
    edit = read_json(board.path("edit.json"))
    edit["segments"][2]["text"] = "New words entirely."
    write_json_atomic(board.path("edit.json"), edit)
    assert publish_state(board) == {"ready": True, "stale": True}


def test_board_warnings_use_the_final_segment_numbers(board):
    from dclip.clips import read_index
    from dclip.edit import validate

    raw = {"segments": [
        {"kind": "narration", "text": "Dropped to second.", "visual": "article", "fact": "zz"},
        {"id": "x9", "kind": "clip", "clip": "k01", "in": 0, "out": 99, "hook": True}]}
    out, warnings = validate(raw, read_index(board), {}, renumber=True)
    assert [s["kind"] for s in out["segments"]] == ["clip", "narration"]
    assert any(w.startswith("Đoạn g02: ") and "chữ động" in w for w in warnings)
    assert any(w.startswith("Đoạn g01: giây ra") for w in warnings) and not any("?" in w for w in warnings)


def _voices_match(v):
    from dclip.edit import read_edit
    from dclip.voice import _upload_hash

    index = read_json(v.folder / "voice" / "index.json")
    for s in read_edit(v)["segments"]:
        if s["kind"] == "narration":
            index["items"][s["id"]]["hash"] = _upload_hash(s["text"])
    write_json_atomic(v.folder / "voice" / "index.json", index)


def _all_done(v):
    for s in STEPS:
        set_step(v, s, "xong")


def test_saving_the_board_without_new_words_does_not_ask_to_read_again(board):
    from dclip.steps import next_step
    from dclip.videos import mark_later_stale

    _voices_match(board)
    _all_done(board)
    mark_later_stale(board, "edit")
    assert next_step(board) == "capcut"
    assert _status(board, "voice") == "xong"


def test_voice_stays_stale_when_words_changed_or_the_owner_asked(board):
    from dclip.steps import next_step
    from dclip.videos import mark_later_stale

    _voices_match(board)
    _all_done(board)
    mark_step(board, "voice", "can-chay-lai")
    assert next_step(board) == "voice"
    _all_done(board)
    index = read_json(board.folder / "voice" / "index.json")
    index["items"]["g04"]["hash"] = "upload|x"
    write_json_atomic(board.folder / "voice" / "index.json", index)
    mark_later_stale(board, "edit")
    assert next_step(board) == "voice"


def test_voice_with_an_unknown_mark_is_not_called_up_to_date(board):
    from dclip.steps import next_step
    from dclip.videos import mark_later_stale

    _voices_match(board)
    index = read_json(board.folder / "voice" / "index.json")
    index["items"]["g04"]["hash"] = "ca-bai"
    write_json_atomic(board.folder / "voice" / "index.json", index)
    _all_done(board)
    mark_later_stale(board, "edit")
    assert next_step(board) == "voice"


def test_publish_can_be_kept_as_is(cfg, board):
    from fastapi.testclient import TestClient

    from dclip.publish import PUBLISH_FILE
    from dclip.web import create_app

    base = f"/api/channels/{board.channel.id}/videos/{board.id}"
    with TestClient(create_app(cfg), base_url="http://127.0.0.1") as client:
        assert client.post(f"{base}/publish/keep").status_code == 400
        write_json_atomic(board.path(PUBLISH_FILE), {"titles": ["T"], "script": "cu"})
        assert client.get(base).json()["publish"]["stale"] is True
        assert client.post(f"{base}/publish/keep").status_code == 200
        assert client.get(base).json()["publish"] == {"ready": True, "stale": False}
