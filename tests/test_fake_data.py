"""Chế độ giả không bao giờ được chạm vào dữ liệu thật của chủ kênh."""

from dclip.config import load_config
from dclip.fake import own_data


def test_fake_mode_without_config_uses_its_own_folder(tmp_path):
    assert own_data(load_config(tmp_path)).data_dir() == tmp_path / "du-lieu"


def test_fake_mode_keeps_the_folder_written_in_config(tmp_path):
    (tmp_path / "config.yaml").write_text(f"data_dir: '{(tmp_path / 'x').as_posix()}'\n", encoding="utf-8")
    assert own_data(load_config(tmp_path)).data_dir() == tmp_path / "x"
