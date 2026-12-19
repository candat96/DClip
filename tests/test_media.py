from __future__ import annotations

import pytest
from PIL import Image

from dclip.errors import UserError
from dclip.media import contact_sheet, probe


def test_probe_vertical_with_audio(sample_clips):
    p = probe(sample_clips["doc"])
    assert (p.width, p.height) == (720, 1280)
    assert p.has_audio is True
    assert 2.9 <= p.duration <= 3.2


def test_probe_reads_rotation(sample_clips):
    p = probe(sample_clips["xoay"])
    assert (p.width, p.height) == (720, 1280)


def test_probe_no_audio(sample_clips):
    assert probe(sample_clips["ngang"]).has_audio is False


def test_probe_webm(sample_clips):
    p = probe(sample_clips["ngan"])
    assert p.duration > 0.5 and p.has_audio


def test_probe_junk_raises_user_error(tmp_path):
    bad = tmp_path / "hỏng.mp4"
    bad.write_bytes(b"not a video at all" * 100)
    with pytest.raises(UserError):
        probe(bad)


def test_contact_sheet_labels_and_count(sample_clips, tmp_path):
    out = tmp_path / "bảng khung" / "sheet.jpg"
    times = contact_sheet(sample_clips["doc"], out, every=1.0)
    assert times == [0.0, 1.0, 2.0]
    img = Image.open(out)
    assert max(img.size) <= 2048


def test_contact_sheet_caps_frames(sample_clips, tmp_path):
    times = contact_sheet(sample_clips["doc"], tmp_path / "s.jpg", every=0.1, most=5)
    assert len(times) == 5
    assert times[0] == 0.0


@pytest.mark.slow
def test_transcribe_real_short_clip(tmp_path, cfg):
    """Giọng thật tạo bằng System.Speech của Windows, chép lời bằng faster-whisper thật."""
    import subprocess

    from dclip.whisper import transcribe

    wav = tmp_path / "giọng nói.wav"
    script = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              f"$s.SetOutputToWaveFile('{wav}'); $s.Speak('The price on the shelf was not the price at the register.'); "
              "$s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, timeout=60)
    words = transcribe(wav, cfg)
    assert len(words) >= 3
    assert any("price" in w.w.lower() for w in words)
