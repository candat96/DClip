from __future__ import annotations

from pathlib import Path

from dclip.channels import create_channel, list_channels, load_channel, save_channel

DEFAULT_STYLE = __import__("pathlib").Path(__file__).parents[1] / "src" / "dclip" / "defaults" / "style.md"


def test_create_channel_writes_defaults(cfg):
    ch = create_channel(cfg, "Receipt Watch")
    assert ch.folder == cfg.data_dir() / "kenh" / "receipt-watch"
    assert (ch.folder / "channel.json").is_file()
    assert ch.rivals == ["@usanewofone", "@PublicSignal2212", "UCIAOTahWMr-E_m866PSbubA", "@RepossessedAmerica"]
    assert ch.stop_after == ["outline", "edit"]
    assert ch.target_minutes == [16, 20]
    assert ch.brand["accent"] == "#F5C518"
    assert ch.voice["provider"] == "ai33"
    assert len(ch.id) == 8
    assert (ch.folder / "style.md").read_text(encoding="utf-8") == DEFAULT_STYLE.read_text(encoding="utf-8")


def test_create_channel_same_name_gets_suffix(cfg):
    a = create_channel(cfg, "Receipt Watch")
    b = create_channel(cfg, "Receipt Watch")
    assert a.slug == "receipt-watch"
    assert b.slug == "receipt-watch-2"
    assert a.id != b.id


def test_list_channels_skips_broken_json(cfg):
    create_channel(cfg, "Kênh tốt")
    broken = cfg.data_dir() / "kenh" / "hong"
    broken.mkdir(parents=True)
    (broken / "channel.json").write_text("{không phải json", encoding="utf-8")
    names = [c.name for c in list_channels(cfg)]
    assert names == ["Kênh tốt"]


def test_save_channel_roundtrip(cfg):
    ch = create_channel(cfg, "Kênh mẫu")
    ch.voice["voice_id"] = "abc"
    ch.target_minutes = [15, 20]
    save_channel(ch)
    again = load_channel(cfg, ch.id)
    assert again.voice["voice_id"] == "abc"
    assert again.target_minutes == [15, 20]
    assert again.name == "Kênh mẫu"


def test_load_channel_unknown_raises_user_error(cfg):
    import pytest

    from dclip.errors import UserError

    with pytest.raises(UserError):
        load_channel(cfg, "khongco")


def test_channel_niche_is_saved_and_leads_the_style_the_ai_reads(cfg):
    ch = create_channel(cfg, "Work Shift", niche="  Chuyện đi làm ở Mỹ: sa thải, lương, ca kíp  ")
    again = load_channel(cfg, ch.id)
    assert again.niche == "Chuyện đi làm ở Mỹ: sa thải, lương, ca kíp"
    assert again.niche in again.ai_style() and again.ai_style().endswith(again.style())
    assert again.niche not in again.style()  # sổ phong cách trên đĩa giữ nguyên
    plain = create_channel(cfg, "Không chủ đề")
    assert plain.niche == "" and plain.ai_style() == plain.style()


def test_new_channel_reads_briskly(cfg):
    """Chủ kênh muốn lời bình đọc nhanh, trẻ trung: kênh mới tạo đọc nhanh hơn bình thường 15%."""
    assert create_channel(cfg, "Kênh nhanh").voice["speed"] == 1.15


def test_new_channel_starts_with_the_young_voice_and_the_brisk_style(cfg):
    """Kênh tạo trong app phải giống kênh mẫu của bộ cài: có sẵn giọng, lời dẫn nhanh, 16–20 phút."""
    ch = create_channel(cfg, "Kênh thử")
    assert ch.voice["voice_id"] == "edge_en-US-AndrewNeural"
    sample = Path(__file__).parents[1] / "kenh-mau" / "style.md"
    assert ch.style() == sample.read_text(encoding="utf-8") and "briskly" in ch.style()
