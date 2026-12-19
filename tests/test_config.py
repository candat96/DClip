from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from dclip.config import load_config, save_config, set_secret
from dclip.errors import MissingKey, scrub
from dclip.log import RunLog


def test_load_config_defaults(root):
    cfg = load_config(root)
    assert cfg.data_dir() == Path("E:/DClip-data")
    assert cfg.engine_for("inspect") == "antigravity"
    assert cfg.engine_for("outline") == "claude"
    assert cfg.raw["whisper"]["model"] == "small.en"
    assert cfg.raw["port"] == 8790


def test_save_config_merges_deep(root):
    cfg = save_config(load_config(root), {"ai": {"inspect_batch": 6}})
    assert cfg.raw["ai"]["inspect_batch"] == 6
    assert cfg.raw["ai"]["engine_by_step"]["edit"] == "claude"
    on_disk = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
    assert on_disk["ai"]["inspect_batch"] == 6
    assert load_config(root).raw["ai"]["inspect_batch"] == 6


def test_secret_missing_raises_vietnamese(root):
    cfg = load_config(root)
    with pytest.raises(MissingKey) as err:
        cfg.secret("AI33_API_KEY")
    assert "ai33.pro" in str(err.value)
    assert "Cài đặt" in str(err.value)
    assert cfg.has_secret("AI33_API_KEY") is False


def test_set_secret_keeps_other_lines(root):
    (root / ".env").write_text("A_KEY=1111\n# ghi chú\nB_KEY=2222\n", encoding="utf-8")
    set_secret(root, "AI33_API_KEY", "abcd1234")
    text = (root / ".env").read_text(encoding="utf-8")
    assert "A_KEY=1111" in text and "B_KEY=2222" in text and "# ghi chú" in text
    assert "AI33_API_KEY=abcd1234" in text
    set_secret(root, "A_KEY", "9999")
    text = (root / ".env").read_text(encoding="utf-8")
    assert "A_KEY=9999" in text and "A_KEY=1111" not in text
    assert text.count("A_KEY=") == 1
    cfg = load_config(root)
    assert cfg.secret("AI33_API_KEY") == "abcd1234"


def test_set_secret_rejects_bad_name_or_newline(root):
    from dclip.errors import UserError

    with pytest.raises(UserError):
        set_secret(root, "bad name", "x")
    with pytest.raises(UserError):
        set_secret(root, "AI33_API_KEY", "a\nB=1")


def test_scrub_hides_secret(root):
    set_secret(root, "AI33_API_KEY", "abc123")
    cfg = load_config(root)
    out = scrub("lỗi key=abc123 rồi", cfg)
    assert "abc123" not in out
    assert "lỗi key=" in out


def test_runlog_writes_and_tails(tmp_path):
    log = RunLog(tmp_path / "log" / "bước một.log")
    for i in range(600):
        log(f"dòng {i}")
    lines = log.lines()
    assert len(lines) == 500
    assert lines[-1].endswith("dòng 599")
