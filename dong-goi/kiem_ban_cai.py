"""Chạy bằng Python của bản cài (build_setup.selftest gọi): mọi thứ phải lấy từ thư mục cài, không từ máy."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

SAY = "The price of groceries went up again this week"


def walk_through(cfg, work: Path) -> None:
    """Đi trọn quy trình trên bản cài, AI và CapCut giả: dàn ý → clip → chốt → bảng dựng → giọng → CapCut → xem thử →
    máy soát → thẻ Đăng → gói báo lỗi."""
    import time

    import dclip.fake as fake
    import dclip.web as web
    from fastapi.testclient import TestClient

    web.open_path = lambda path: None  # không mở cửa sổ Explorer khi tự kiểm
    parts = {**fake.fakes(cfg), "home": fake.fake_capcut(work / "capcut-gia")}
    with TestClient(web.create_app(cfg, fakes=parts), base_url="http://127.0.0.1") as c:
        cid = c.post("/api/channels", json={"name": "Đi thử"}).json()["id"]
        got = c.put(f"/api/channels/{cid}", json={"voice": {"provider": "ai33", "voice_id": "minimax_gia"}})
        assert got.status_code == 200, got.text
        base = f"/api/channels/{cid}/videos"
        base += "/" + c.post(base, json={"topic": "Walk through", "links": [], "notes": ""}).json()["id"]

        def wait() -> dict:
            for _ in range(600):
                data = c.get(base).json()
                if not data["job"] or data["job"]["status"] not in ("cho", "chay"):
                    assert not data["job"] or data["job"]["status"] == "xong", (data["job"], c.get(f"{base}/log").json())
                    return data
                time.sleep(0.2)
            raise AssertionError("chạy quá lâu")

        c.post(f"{base}/continue")
        clips = Path(wait()["folder"]) / "clips"
        for n in (1, 2):
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=360x640:rate=30:duration={9 + n}",
                            "-f", "lavfi", "-i", f"sine=frequency={300 * n}:duration={9 + n}", "-c:v", "libx264", "-pix_fmt",
                            "yuv420p", "-c:a", "aac", str(clips / f"@nguoi{n} clip.mp4")], check=True, timeout=120)
        c.post(f"{base}/continue")
        wait()
        for step in ("clips", "edit"):
            assert c.post(f"{base}/approve/{step}", json={}).status_code == 200, step
            wait()
        assert wait()["next"] is None, wait()["state"]
        c.post(f"{base}/preview")
        assert wait()["preview"]["checkup"] is not None
        assert c.post(f"{base}/publish").json()["titles"]
        assert Path(c.post("/api/report", json={"cid": cid, "vid": base.rsplit("/", 1)[1]}).json()["file"]).is_file()


def main(work: Path) -> int:
    app = Path(sys.prefix).resolve().parent
    from dclip.tools import tools_dir, use_bundled, whisper_model

    use_bundled()
    import av, ctranslate2, curl_cffi, numpy, onnxruntime, pypdf, sqlite3, ssl, yt_dlp  # noqa: E401, F401
    from curl_cffi import requests as _requests  # noqa: F401
    from fastapi.testclient import TestClient

    import dclip
    from dclip.config import load_config, save_config
    from dclip.web import create_app
    from dclip.whisper import transcribe

    outside = [p for p in sys.path if p and not Path(p).resolve().is_relative_to(app) and Path(p).resolve() != Path(__file__).parent]
    assert not outside, f"Python đọc thư mục ngoài bản cài: {outside}"
    assert Path(dclip.__file__).is_relative_to(app), dclip.__file__
    for name in ("ffmpeg", "ffprobe"):
        assert Path(shutil.which(name)).is_relative_to(tools_dir()), name
    assert whisper_model("small.en") != "small.en", "thiếu mô hình chép lời"
    assert (app / "python" / "msvcp140.dll").is_file()

    root = work / "goc"
    root.mkdir()
    cfg = save_config(load_config(root), {"data_dir": str(work / "Dữ liệu"), "whisper": {"device": "cpu"}})
    with TestClient(create_app(cfg), base_url="http://127.0.0.1") as client:
        assert "app.js" in client.get("/").text
        assert client.get("/static/app.js").status_code == 200
        channel = client.post("/api/channels", json={"name": "Kênh thử"}).json()
        assert channel["id"]
        machine = {r["id"]: r["ok"] for r in client.get("/api/machine").json()}
    assert machine["ffmpeg"] and machine["whisper"], machine

    walk_through(cfg, work)

    wav = work / "doc-thu.wav"
    script = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              f"$s.SetOutputToWaveFile('{wav}'); $s.Speak('{SAY}'); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, timeout=60)
    mp3 = work / "doc-thu.mp3"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wav), str(mp3)], check=True, timeout=60)
    heard = " ".join(w.w for w in transcribe(mp3, cfg))
    assert "groceries" in heard.lower(), heard

    # Bộ tách nhạc mang theo phải chạy thật: lời đọc trộn hợp âm, tách xong vẫn còn tiếng nói.
    from dclip import music

    assert music.models_dir(cfg).is_relative_to(tools_dir()) and music.models_ready(cfg), "thiếu bộ tách nhạc"
    mixed = work / "co-nhac.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=size=320x240:rate=30", "-i", str(wav),
                    "-f", "lavfi", "-i", "aevalsrc=0.04*(sin(2*PI*262*t)+sin(2*PI*330*t)+sin(2*PI*392*t)):s=44100",
                    "-filter_complex", "[1:a]aresample=44100[a];[a][2:a]amix=duration=first[m]", "-map", "0:v", "-map", "[m]",
                    "-shortest", "-c:v", "libx264", "-c:a", "aac", str(mixed)], check=True, timeout=120)
    assert music.find_music(mixed, cfg, log=print)["windows"] > 0
    left = music.remove_music(mixed, work / "da-tach.mp4", cfg, log=print)
    assert left["speech"] > 0, left
    (work / "ket-qua.json").write_text(json.dumps(
        {"phien_ban": dclip.__version__, "python": sys.version.split()[0], "may": machine, "chep_loi": heard, "tach_nhac": left},
        ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
