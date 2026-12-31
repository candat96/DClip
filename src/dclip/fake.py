"""Chế độ giả cho `python -m dclip serve --fake`: AI, Whisper, giọng, mạng và CapCut đều giả, không tốn tiền, không gọi ra ngoài.

Câu trả lời của AI được dựng trong code (không đọc file mẫu) vì phải nhắc đúng mã clip có trong lời hỏi.
"""

from __future__ import annotations

import base64
import io
import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import httpx
import yaml
from PIL import Image

from dclip.capcut.install import CapCutHome
from dclip.clips import INSPECT_SCHEMA
from dclip.config import Config
from dclip.edit import EDIT_SCHEMA, REVIEW_SCHEMA, REWRITE_SCHEMA, SUMMARY_SCHEMA
from dclip.media import probe, run_tool
from dclip.outline import OUTLINE_SCHEMA, TOPIC_SCHEMA
from dclip.rival import SCHEMA as RIVAL_SCHEMA
from dclip.vi import SCHEMA as VI_SCHEMA
from dclip.publish import PUBLISH_SCHEMA
from dclip.whisper import Word

QUOTES = ["Prices on the shelf did not match the register in one of every four stores checked.",
          "Inspectors found overcharges averaging two dollars and thirty cents per item.",
          "The company says the errors are rare and fixed as soon as they are found."]
FAKE_PAGE = "<html><body><p>" + "</p><p>".join(QUOTES[:2]) + "</p></body></html>"
LINE = "so I went to the register and the price was totally different from the tag on the shelf".split()
_CLIP_HEAD = re.compile(r"^### (k\d+) \(([\d.]+) s", re.M)
_SCRIPT_LINE = re.compile(r"^L(\d+): ", re.M)


def own_data(cfg: Config) -> Config:
    """Chế độ giả: config.yaml không ghi thư mục dữ liệu thì dùng `du-lieu` cạnh nó, không rơi về dữ liệu thật."""
    path = cfg.root / "config.yaml"
    if not (path.is_file() and (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("data_dir")):
        cfg.raw["data_dir"] = str(cfg.root / "du-lieu")
    return cfg


def _outline(prompt: str) -> dict:
    def fact(n: int) -> dict:
        return {"id": f"f{n}", "claim": QUOTES[n - 1][:60], "source_name": f"Báo giả {n}",
                "url": f"https://bao-gia.example/bai-{n}", "date": f"2026-11-0{n}",
                "quote": QUOTES[n - 1]}

    def slot(n: int, stance: str, describe: str, query: str) -> dict:
        return {"id": f"s{n}", "describe": describe, "want_seconds": [10, 25], "queries": [query, query + " tiktok"],
                "stance": stance}

    return {"angle": "Shelf tags lie more often than shoppers think.",
            "thesis": ["Mismatched tags are common.", "Shoppers rarely notice.", "Stores fix it only when caught."],
            "hook_slots": [slot(1, "complain", "Người mua quay cảnh giá kệ khác giá quầy", "walmart price tag wrong")],
            "chapters": [
                {"id": "c1", "title": "The tag says one thing", "point": "Tags and registers disagree.",
                 "slots": [slot(2, "complain", "Người mua so giá kệ với hoá đơn", "price tag receipt different")],
                 "facts": [fact(1), fact(2)]},
                {"id": "c2", "title": "Who pays for the mistake", "point": "Shoppers pay unless they check.",
                 "slots": [slot(3, "defend", "Nhân viên giải thích lỗi giá", "cashier explains price error")],
                 "facts": [fact(3)]}]}


def _inspect(prompt: str) -> dict:
    out = []
    for n, (kid, dur) in enumerate(_CLIP_HEAD.findall(prompt)):
        d = float(dur)
        out.append({"id": kid, "summary": f"(giả) Người mua kể chuyện giá sai, clip {kid}.", "speaker": "shopper",
                    "place": "Walmart · Texas", "emotion": "angry",
                    "best_lines": [{"start": 0.0, "end": round(min(d, 3.0), 2), "text": " ".join(LINE[:8])}],
                    "handle": f"@nguoi_mua_{kid}" if n % 2 == 0 else "", "privacy": [], "fits_topic": True,
                    "slot_guess": f"s{n % 3 + 1}", "has_captions": n % 3 == 1})
    return {"clips": out}


def _edit(prompt: str) -> dict:
    clips = [(kid, float(d)) for kid, d in _CLIP_HEAD.findall(prompt)]
    segs: list[dict] = [{"id": "", "kind": "chapter", "number": 1, "title": "The tag says one thing"}]

    def clip(kid: str, d: float, label: str = "") -> dict:
        return {"id": "", "kind": "clip", "clip": kid, "in": 0.0, "out": round(min(d, 6.0), 2), "hook": False,
                "label": label, "fixes": []}

    def say(text: str, visual: str, **extra) -> dict:
        return {"id": "", "kind": "narration", "text": text, "visual": visual, **extra}

    if clips:
        segs.append(clip(*clips[0], label="Walmart · Texas"))
        segs.append(say("That receipt is the whole story.", "freeze",
                        freeze={"clip": clips[0][0], "at": round(min(clips[0][1], 6.0), 2)}))
    segs.append(say("She checked the tag. Then she checked the receipt. They did not match.", "kinetic",
                    label="ONE IN FOUR"))
    segs.append(say("State inspectors found the same thing in one of every four stores.", "article", fact="f1"))
    for n, (kid, d) in enumerate(clips[1:3]):
        seg = clip(kid, d)
        if n == 0:
            seg["pull_quote"] = {"text": " ".join(LINE[:6]), "start": 0.0, "end": round(min(d, 3.0), 2)}
        else:
            seg["props"] = [{"icon": "🧾", "photo": "store receipt", "text": LINE[0].upper(), "note": "store receipt",
                             "said": LINE[0], "at": 0.0}]
        segs.append(seg)
    segs.append({"id": "", "kind": "chapter", "number": 2, "title": "Who pays for the mistake"})
    segs.append(say("The company says errors are rare.", "quote", fact="f3"))
    if len(clips) > 1:
        segs.append(say("But shoppers keep finding them.", "broll", broll={"clip": clips[1][0], "in": 0.0}))
    segs.append(say("Check the receipt before you leave the store.", "kinetic"))
    script = len(_SCRIPT_LINE.findall(prompt))
    if script:  # kịch bản của chủ kênh: chia các câu lần lượt cho các đoạn lời bình, không gửi chữ
        narr = [s for s in segs if s["kind"] == "narration"][:script]
        segs = [s for s in segs if s["kind"] != "narration" or s in narr]
        start = 1
        for k, s in enumerate(narr):
            end = start + (script - start + 1) // (len(narr) - k) - 1
            s.pop("text")
            s["lines"] = {"from": start, "to": max(start, end)}
            start = max(start, end) + 1
    return {"segments": segs}


def _rewrite(prompt: str, note: str = "") -> dict:
    m = re.search(r"Rewrite only this segment:\n(\{.*\})\n", prompt)
    seg = json.loads(m.group(1)) if m else {"kind": "narration", "visual": "kinetic", "text": ""}
    if seg.get("kind") == "narration":
        seg["text"] = "(Viết lại) " + str(seg.get("text", ""))
    return {"segment": seg}


def _vi(prompt: str) -> dict:
    import json

    src = json.loads(prompt.split("<english>")[1].split("</english>")[0])
    tag = lambda t: f"[VI] {t}" if t else ""  # noqa: E731
    return {"topic": tag(src["topic"]), "why": tag(src["why"]), "angle": tag(src["angle"]),
            "thesis": [tag(t) for t in src["thesis"]],
            "chapters": [{"id": c["id"], "title": tag(c["title"])} for c in src["chapters"]],
            "slots": [{"id": s["id"], "describe": tag(s["describe"])} for s in src["slots"]]}


def fake_ask(prompt: str, *, schema=None, **_kw) -> dict:
    if schema is OUTLINE_SCHEMA:
        return _outline(prompt)
    if schema is INSPECT_SCHEMA:
        return _inspect(prompt)
    if schema is EDIT_SCHEMA:
        return _edit(prompt)
    if schema is REWRITE_SCHEMA:
        return _rewrite(prompt)
    if schema is VI_SCHEMA:
        return _vi(prompt)
    if schema is RIVAL_SCHEMA:
        return _rival(prompt)
    if schema is TOPIC_SCHEMA:
        return _topic(prompt)
    if schema is SUMMARY_SCHEMA:
        return {"items": [{"id": gid, "points": [{"text": "The *tag* and the receipt disagree", "at": float(at)}]}
                          for gid, at in re.findall(r"### (g\d+) .*\n.*\n\[([\d.]+)\]", prompt)]}
    if schema is REVIEW_SCHEMA:
        return _review(prompt)
    if schema is PUBLISH_SCHEMA:
        return _publish(prompt)
    raise ValueError("Chế độ giả không biết trả lời câu hỏi này.")


def _topic(prompt: str) -> dict:
    m = re.search(r"Owner's direction \(may be empty\): (.*)", prompt)
    hint = m.group(1).strip() if m and m.group(1).strip() not in ("", "(none)") else "rising home costs"
    return {"topic": f"Fake topic: Americans react to {hint}", "why_now": "Fake news report, 2026-12-01 (chế độ giả).",
            "links": [], "notes": "Chế độ giả: chủ đề mẫu để thử luồng A–Z."}


def fake_watch(url: str) -> dict:
    """Video YouTube mẫu giả: không gọi ra mạng."""
    return {"url": url, "title": "FLIGHTS CANCELLED! (giả)", "channel": "Kênh đối thủ giả", "views": 64340, "minutes": 25,
            "date": "2026-12-25", "description": "Chế độ giả.", "transcript": "We slept on the airport floor for two nights."}


def _rival(prompt: str) -> dict:
    return {**_topic(prompt), "topic": "Fake topic: stranded flyers ask what airlines owe them",
            "vi": {"title": "Huỷ chuyến bay! (giả)", "about": "Khách kẹt ở sân bay dịp lễ, ngủ dưới sàn và chờ hãng bay trả lời.",
                   "why_hot": "Đăng đúng ngày lễ, lúc nhiều người đang đi lại.",
                   "flow": ["Mở bằng cảnh khách ngủ ở sân bay", "Hành lý thất lạc và chi phí phát sinh",
                            "Khách nói về hai hãng bay lớn", "Quyền của khách khi bị huỷ chuyến"],
                   "strong": ["Người thật kể chuyện ngay ở sân bay", "Kết bằng việc người xem làm được"],
                   "weak": ["Trộn chuyện của các năm trước", "Vài con số không nói nguồn"],
                   "ours": "Đặt câu hỏi hãng bay phải trả cho khách những gì, có cả lời nhân viên sân bay."}}


def _review(prompt: str) -> dict:
    """Soát giả: đoạn lời bình đầu tiên có hơn một câu thì cắt còn câu đầu."""
    for line in prompt.splitlines():
        if not line.startswith("{"):
            continue
        seg = json.loads(line)
        parts = re.split(r"(?<=[.!?])\s+", str(seg.get("text") or "").strip())
        if seg.get("kind") == "narration" and len(parts) > 1:
            return {"changes": [{"id": seg["id"], "text": parts[0], "reason": "Câu dài, cắt gọn (chế độ giả)."}]}
    return {"changes": []}


def _publish(prompt: str) -> dict:
    m = re.search(r'video "(.*?)"', prompt)
    topic = m.group(1) if m else "This story"
    return {"titles": [f"{topic}: What Nobody Tells You", f"{topic} (Chế độ giả)", f"Why {topic} Matters"],
            "thumbnail": {"texts": ["THEY SAID NO", "IT'S BACK"], "image_prompt": "A homeowner on a porch reading a letter."},
            "titles_vi": ["Điều không ai nói với bạn (giả)", "Chế độ giả", "Vì sao chuyện này đáng nói (giả)"],
            "description": f"A look at {topic}, through the people living it.",
            "description_vi": "Nhìn chuyện này qua người trong cuộc (chế độ giả).", "tags": ["home costs", "insurance", "America"]}


def _segment_text(path: Path) -> list[str]:
    """Giọng một đoạn (voice/gNN.mp3): lời chép giả đọc đúng chữ của đoạn đó trong edit.json."""
    if path.parent.name != "voice" or not re.fullmatch(r"g\d+", path.stem):
        return []
    try:
        edit = json.loads((path.parent.parent / "edit.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    seg = next((s for s in edit.get("segments", []) if s.get("id") == path.stem), None)
    return str(seg.get("text") or "").split() if seg else []


def _own_script(path: Path) -> list[str]:
    """Giọng cả bài của chủ kênh (voice/goc/ca-bai.mp3): lời chép giả đọc đúng kịch bản bên cạnh, nếu có."""
    if path.name != "ca-bai.mp3":
        return []
    script = path.parent.parent.parent / "script.txt"
    return script.read_text(encoding="utf-8").split() if script.is_file() else []


def fake_transcribe(path, cfg) -> list[Word]:
    """Lời chép giả trải đều theo độ dài file, 2,6 từ mỗi giây."""
    try:
        length = probe(Path(path)).duration
    except Exception:  # noqa: BLE001 — file chỉ có tiếng (giọng), hay file hỏng: không có lời
        from dclip.voice import audio_duration

        try:
            length = audio_duration(Path(path))
        except Exception:  # noqa: BLE001
            return []
    said = _own_script(Path(path)) or _segment_text(Path(path))
    if said:
        step = max(0.05, (length - 0.3) / len(said))
        return [Word(w, round(0.2 + n * step, 2), round(0.2 + n * step + step * 0.8, 2)) for n, w in enumerate(said)]
    words, t, i = [], 0.2, 0
    while t + 0.3 < length:
        words.append(Word(LINE[i % len(LINE)], round(t, 2), round(t + 0.3, 2)))
        t, i = t + 1 / 2.6, i + 1
    return words


@dataclass(frozen=True)
class _Speech:
    audio: bytes


class FakeVoice:
    """Giọng giả: im lặng dài theo số từ (2,6 từ mỗi giây)."""

    def synthesize(self, text: str, *, voice_id: str = "", speed: float = 1.0) -> _Speech:
        seconds = max(1.0, len(text.split()) / 2.6)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "im-lang.mp3"
            run_tool(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t",
                      f"{seconds:.2f}", "-q:a", "9", str(out)], timeout=60)
            return _Speech(out.read_bytes())

    def close(self) -> None:
        pass


def _fake_photo(n: int, size: tuple[int, int]) -> bytes:
    out = io.BytesIO()
    Image.effect_mandelbrot(size, (-2 + n / 5, -1.2, 1, 1.2), 40 + n).convert("RGB").save(out, "JPEG")
    return out.getvalue()


def _fake_http() -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        if "oembed" in str(request.url):
            return httpx.Response(200, json={"author_unique_id": "nguoi_that", "author_name": "Người thật",
                                             "author_url": "https://www.youtube.com/@nguoi_that"})
        if request.url.host == "pixabay.com":
            return httpx.Response(200, json={"hits": [
                {"id": n, "tags": request.url.params.get("q", ""), "user": f"fake{n}", "pageURL": f"https://pixabay.com/photos/{n}/",
                 "previewURL": "data:image/jpeg;base64," + base64.b64encode(_fake_photo(n, (150, 100))).decode(),
                 "webformatURL": f"https://cdn.pixabay.com/{n}.jpg"} for n in range(1, 7)]})
        if request.url.host == "cdn.pixabay.com":
            return httpx.Response(200, content=_fake_photo(int(Path(request.url.path).stem), (640, 430)))
        return httpx.Response(200, text=FAKE_PAGE, headers={"content-type": "text/html"})

    return httpx.Client(transport=httpx.MockTransport(handle))


def fake_capcut(base: Path) -> CapCutHome:
    root = base / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft"
    root.mkdir(parents=True, exist_ok=True)
    meta = root / "root_meta_info.json"
    if not meta.is_file():
        meta.write_text(json.dumps({"root_path": str(root), "all_draft_store": [], "draft_ids": 0}), encoding="utf-8")
    return CapCutHome(base / "CapCut" / "Apps" / "CapCut.exe", root, meta)


def fake_hush(v, cfg, **kw) -> None:
    """Không tải mô hình: coi như clip nào cũng không có nhạc."""
    from dclip import music

    music.ensure(v, cfg, find=lambda *a, **k: {"windows": 1, "music": 0, "loud_music": 0, "speech": 1},
                 remove=lambda src, out, *a, **k: {"windows": 1, "music": 0, "loud_music": 0, "speech": 1}, **kw)


def fakes(cfg: Config) -> dict:
    """Mọi thứ giả để tiêm vào các bước. CapCut giả nằm trong thư mục tạm của Windows."""
    return {"ask": fake_ask, "transcribe": fake_transcribe, "client": FakeVoice(), "http": _fake_http(),
            "watch": fake_watch, "home": fake_capcut(Path(tempfile.gettempdir()) / "DClip-gia"), "running": lambda: False,
            "hush": fake_hush}
