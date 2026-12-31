"""Dòng thời gian của video (đơn vị giây) và cách xếp bảng dựng lên nó.

Kiểu dữ liệu `Key`, `Media`, `Clip`, `Timeline` và `measure_text` chép từ DVideoPro `desk.py`; `build_timeline` là của DClip.
`offset_x`, `offset_y` là phần của khung tính từ tâm (dương: sang phải, xuống dưới); `scale` 1 = vừa khung.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PIL import ImageFont

from dclip import graphics, looks, media as ffmedia, music, props, sidenote
from dclip.captions import clip_cues, script_words, sentence_lines, text_cues
from dclip.channels import Channel
from dclip.edit import CHAPTER_SECONDS, NARRATION_PAD
from dclip.errors import UserError
from dclip.outline import all_facts
from dclip.store import read_json
from dclip.whisper import Word

FRAME = (1920, 1080)
TRACKS = ["chu", "the", "hinh", "giong"]  # trên xuống dưới; `the`: thẻ trong suốt đè lên hình
BLUR = {"kind": "blur", "amount": 0.75}
CAPTION_STYLE = {"fontSize": 0.046, "color": "#ffffff", "fontWeight": 700, "align": "center", "maxWidth": 0.8,
                 "lineHeight": 1.2, "background": "#000000a6", "backgroundRadius": 0.04, "fontFamily": "segoeuib"}
CAPTION_OFFSET_Y = 0.38
HANDLE_STYLE = {"fontSize": 0.03, "color": "#ffffff", "fontWeight": 600, "align": "left", "maxWidth": 0.5,
                "background": "#00000080", "backgroundRadius": 0.02, "fontFamily": "segoeuib"}
HANDLE_SIDE_STYLE = {"fontSize": 0.046, "color": "#ffffff", "fontWeight": 700, "align": "left", "maxWidth": 0.26,
                     "background": "#000000a6", "backgroundRadius": 0.02, "fontFamily": "segoeuib"}
HANDLE_SIDE = (0.06, 0.09)  # clip dọc: @tên chính chủ ở vùng nền mờ bên trái, phía trên (trái, trên)
LABEL_STYLE = {"fontSize": 0.032, "color": "#ffffff", "fontWeight": 700, "align": "left", "maxWidth": 0.5,
               "background": "#000000a6", "backgroundRadius": 0.02, "fontFamily": "segoeuib"}
KINETIC_LINES = 3  # câu mỗi trang
TARGET_LUFS = -16.0  # clip và giọng dẫn được đưa về cùng độ to này
GAIN_RANGE = (0.25, 10.0)  # 10 lần = 20 dB, mức cao nhất CapCut cho kéo
DISSOLVE = {"id": "concat.dissolve", "duration": 0.4}  # giữa clip và đồ hoạ; clip nối clip thì cắt thẳng
ZOOM_TO = 1.05  # zoom chậm suốt đoạn trên clip, b-roll, dừng hình


def gain(lufs: float | None) -> float:
    """Hệ số âm lượng để đưa tiếng từ `lufs` về TARGET_LUFS (không đo được thì giữ nguyên)."""
    if lufs is None:
        return 1.0
    return round(min(GAIN_RANGE[1], max(GAIN_RANGE[0], 10 ** ((TARGET_LUFS - float(lufs)) / 20))), 4)


def freeze_png(folder: Path, clip: dict, at: float, *, style: str, graphics_dir: Path) -> Path:
    """Khung dừng hình của clip (vẽ một lần, lưu trong thư mục đồ hoạ)."""
    png = graphics_dir / f"freeze-{clip['id']}-{str(clip.get('sha1', ''))[:8]}-{float(at):.2f}-{style}.png"
    if not png.is_file():
        ffmedia.freeze_frame(folder / clip["file"], float(at), png, style=style)
    return png


ARTICLE_STEPS = 4  # số mức tô vàng trên thẻ bài báo
ARTICLE_FIRST = 0.5  # giây thẻ hiện ra trước khi bắt đầu tô
ARTICLE_DONE = 0.7  # tô xong ở 70% độ dài đoạn
ENTER = 0.4  # thẻ trượt lên và hiện dần trong 0,4 giây
PULL_SHIFT = 0.2  # clip có thẻ trích lời dời sang phải
SIDE_FADE = 0.15  # giây một ý tóm tắt hiện dần
PULL_MOST = 14  # tối đa số ảnh thẻ trích lời một đoạn


def _enter(duration: float, *, slide: bool) -> dict[str, list]:
    at = min(1.0, ENTER / max(duration, 1e-3))
    keys = {"opacity": [Key(0.0, 0.0), Key(at, 1.0)]}
    if slide:
        keys["offsetY"] = [Key(0.0, 0.06), Key(at, 0.0)]
    return keys


def _layers(tl: Timeline, gid: str, start: float, end: float, images: list[tuple[float, str]], *, slide: bool,
            name: str = "") -> None:
    """Các ảnh thẻ trên track `the`, mỗi ảnh tới khi ảnh sau hiện, ảnh cuối giữ tới `end`; ảnh đầu hiện dần."""
    for i, (at, mid) in enumerate(images):
        until = images[i + 1][0] if i + 1 < len(images) else end
        if until - at <= 0.01:
            continue
        keys = _enter(until - at, slide=slide) if i == 0 else {}
        tl.clips.append(Clip(f"{gid}-the{i:02d}", "the", "media", at, until - at, media=mid, keys=keys, name=name or gid))


def _zoom() -> dict[str, list]:
    return {"scale": [Key(0.0, 1.0), Key(1.0, ZOOM_TO)]}


@dataclass
class Key:
    at: float  # 0..1 theo độ dài đoạn
    value: float
    ease: list[float] | None = None


@dataclass
class Media:
    id: str
    path: Path
    kind: str  # image | video | audio
    width: int = 0
    height: int = 0
    duration: float = 0.0
    has_sound: bool = False


@dataclass
class Clip:
    id: str
    track: str
    kind: str  # media | title | shape
    start: float
    duration: float
    media: str | None = None
    source_in: float = 0.0
    scale: float = 1.0
    offset_x: float = 0.0
    offset_y: float = 0.0
    rotation: float = 0.0
    keys: dict[str, list[Key]] = field(default_factory=dict)
    masks: list[dict] = field(default_factory=list)
    effects: list[dict] = field(default_factory=list)
    background: dict | None = None
    transition_in: dict | None = None
    volume: float = 1.0
    fade_in: float = 0.0
    fade_out: float = 0.0
    opacity: float = 1.0
    blend: str | None = None
    name: str = ""
    style: dict | None = None


@dataclass
class Timeline:
    width: int = FRAME[0]
    height: int = FRAME[1]
    fps: int = 30
    background: dict | None = None
    tracks: list[str] = field(default_factory=list)  # trên xuống dưới
    media: dict[str, Media] = field(default_factory=dict)
    clips: list[Clip] = field(default_factory=list)
    captions: list[dict] = field(default_factory=list)
    caption_style: dict = field(default_factory=dict)
    caption_offset_y: float = 0.0


def _font(style: dict, pixels: int):
    family = str(style.get("fontFamily") or "").strip()
    names = [f"{family}.ttf", family] if family else []
    names += ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    for name in names:
        try:
            return ImageFont.truetype(name, size=pixels)
        except OSError:
            continue
    return ImageFont.load_default(size=pixels)


def measure_text(style: dict, frame: tuple[int, int] = FRAME) -> tuple[float, float]:
    """Bề ngang (phần bề ngang khung) và bề cao (phần bề cao khung) của một khối chữ, có xuống dòng theo maxWidth."""
    width_px, height_px = frame
    size = max(1, round(float(style.get("fontSize") or 0.05) * height_px))
    font = _font(style, size)
    limit = float(style["maxWidth"]) * width_px if style.get("maxWidth") else None
    lines: list[str] = []
    for line in str(style.get("content") or "").split("\n"):
        if limit is None or font.getlength(line) <= limit:
            lines.append(line)
            continue
        current = ""
        for word in line.split(" "):
            trial = f"{current} {word}".strip()
            if current and font.getlength(trial) > limit:
                lines.append(current)
                current = word
            else:
                current = trial
        lines.append(current)
    widest = max((font.getlength(line) for line in lines), default=0.0)
    return widest / width_px, len(lines) * size * 1.25 / height_px


# ---------------- xếp bảng dựng ----------------


def _left_text(cid: str, start: float, duration: float, content: str, style: dict, *, left: float, top: float,
               name: str) -> Clip:
    """Chữ canh trái: `left`, `top` là phần khung của góc trên trái khối chữ; chữ dài thì lùi vào cho khỏi tràn mép."""
    look = {**style, "content": content}
    w, h = measure_text(look)
    left = max(0.01, min(left, 0.985 - w))
    return Clip(cid, "chu", "title", start, duration, offset_x=left + w / 2 - 0.5, offset_y=top + h / 2 - 0.5,
                style=look, name=name)


def _words(item: dict) -> list[Word]:
    return [Word.from_dict(w) for w in item.get("words", [])]


def build_timeline(edit: dict, clips: dict, voice_index: dict, *, folder: Path, channel: Channel, graphics_dir: Path,
                   outline: dict | None = None, look: str = looks.PHOTO) -> Timeline:
    """Xếp bảng dựng thành dòng thời gian 1920×1080: track `chu`, `hinh`, `giong` (trên xuống) + phụ đề.
    `look`: kiểu dựng của video (looks.py)."""
    modern = looks.of(look) == looks.NOTES
    by_clip = {c["id"]: c for c in clips.get("clips", [])}
    facts = {f["id"]: f for f in all_facts(outline or read_json(folder / "outline.json") or {})}
    voices = (voice_index or {}).get("items", {})
    accent = str(channel.brand.get("accent") or graphics.DEFAULT_ACCENT)
    tl = Timeline(tracks=list(TRACKS), caption_style=dict(CAPTION_STYLE), caption_offset_y=CAPTION_OFFSET_Y)
    missing = [s["id"] for s in edit.get("segments", []) if s["kind"] == "narration" and not voices.get(s["id"])]
    if missing:
        raise UserError("Chưa có giọng cho đoạn " + ", ".join(missing) + ". Chạy bước Giọng trước.")

    def clip_media(cid: str) -> str:
        c = by_clip.get(cid)
        if c is None:
            raise UserError(f"Bảng dựng dùng clip {cid} nhưng clip này không còn. Sửa bảng dựng rồi xuất lại.")
        if cid not in tl.media:
            tl.media[cid] = Media(cid, music.sound(folder, c)[0], "video", c["width"], c["height"], c["duration"], c["has_audio"])
        return cid

    def image(path: Path) -> str:
        mid = f"img-{path.stem}"
        tl.media.setdefault(mid, Media(mid, path, "image", 1920, 1080))
        return mid

    t = 0.0
    chapter = 1
    side = "right"  # clip có tóm tắt lần lượt đứng bên phải, bên trái
    for seg in edit.get("segments", []):
        gid = seg["id"]
        if seg["kind"] == "chapter":
            chapter = int(seg.get("number") or chapter)
            png = (graphics.chapter_light(chapter, seg["title"], accent=accent, out_dir=graphics_dir) if modern
                   else graphics.chapter_card(chapter, seg["title"], out_dir=graphics_dir))
            tl.clips.append(Clip(gid, "hinh", "media", t, CHAPTER_SECONDS, media=image(png), name=gid))
            t += CHAPTER_SECONDS
            continue
        if seg["kind"] == "clip":
            mid = clip_media(seg["clip"])
            c = by_clip[seg["clip"]]
            muted = music.sound(folder, c)[1]
            dur = round(seg["out"] - seg["in"], 3)
            portrait = c["height"] > c["width"]
            volume = 0.0 if muted else gain(c.get("lufs"))
            words = [Word.from_dict(w) for w in (read_json(folder / "clips" / ".work" / c["id"] / "words.json")
                                                 or {"words": []})["words"]]
            subtitled = not muted and seg.get("captions", not c.get("has_captions"))  # tắt tiếng thì không hiện lời; clip đã có chữ in sẵn thì không chồng thêm
            notes = sidenote.points(seg) if modern and portrait else []
            if notes:
                box = graphics.side_box(c["width"], c["height"], side)
                side = "left" if side == "right" else "right"
                _side_clip(tl, gid, t, dur, seg, notes, c, box=box, volume=volume, accent=accent, graphics_dir=graphics_dir,
                           image=image)
                if subtitled:  # phụ đề nằm gọn trong ô clip, không đè lên tóm tắt
                    where = {"x": round((box[0] + box[2]) / 2 / FRAME[0] - 0.5, 4), "width": round((box[2] - box[0]) / FRAME[0] * 0.92, 4)}
                    for cue in clip_cues(words, seg["in"], seg["out"], seg.get("fixes", [])):
                        tl.captions.append({"start": round(t + cue.start, 3), "end": round(t + cue.end, 3), "text": cue.text, **where})
                t += dur
                continue
            pq = seg.get("pull_quote") if portrait and not modern else None
            shift = PULL_SHIFT if pq else 0.0
            tl.clips.append(Clip(gid, "hinh", "media", t, dur, media=mid, source_in=seg["in"], background=dict(BLUR),
                                 keys=_zoom(), volume=volume, offset_x=shift, name=gid))
            shown_w = (c["width"] / c["height"]) * (FRAME[1] / FRAME[0]) if portrait else 1.0
            left = 0.5 + shift - shown_w / 2 + 0.008 if portrait else 0.03
            if c.get("handle") and portrait:
                tl.clips.append(_left_text(f"{gid}-ten", t, dur, c["handle"], HANDLE_SIDE_STYLE, left=HANDLE_SIDE[0],
                                           top=HANDLE_SIDE[1], name=gid))
            elif c.get("handle"):
                tl.clips.append(_left_text(f"{gid}-ten", t, dur, c["handle"], HANDLE_STYLE, left=left, top=0.05,
                                           name=gid))
            if seg.get("label"):
                top = 0.05 if portrait or not c.get("handle") else 0.11
                tl.clips.append(_left_text(f"{gid}-nhan", t, dur, seg["label"], LABEL_STYLE, left=left, top=top,
                                           name=gid))
            if pq:
                _pull_quote(tl, gid, t, seg, pq, words, c, accent=accent, graphics_dir=graphics_dir, image=image)
            shown = props.space_out(seg.get("props") or [], seg)[0] if portrait and not modern else []
            for i, p in enumerate(shown):
                png = graphics.prop_card(p["icon"], p["text"], p["note"], image=props.photo_path(folder, p),
                                         out_dir=graphics_dir)
                at = t + p["at"] - seg["in"]
                _layers(tl, f"{gid}-minh{i}", at, min(at + p["seconds"], t + dur), [(at, image(png))], slide=True, name=gid)
            if subtitled:
                for cue in clip_cues(words, seg["in"], seg["out"], seg.get("fixes", [])):
                    tl.captions.append({"start": round(t + cue.start, 3), "end": round(t + cue.end, 3),
                                        "text": cue.text})
            t += dur
            continue
        # narration
        item = voices[gid]
        dur = round(float(item["duration"]) + NARRATION_PAD, 3)
        vid = f"giong-{gid}"
        tl.media[vid] = Media(vid, folder / item["file"], "audio", duration=float(item["duration"]), has_sound=True)
        tl.clips.append(Clip(vid, "giong", "media", t, float(item["duration"]), media=vid, volume=gain(item.get("lufs")),
                             name=gid))
        cues = text_cues(script_words(str(seg.get("text") or ""), _words(item)))
        visual = seg.get("visual", "kinetic")
        if visual == "broll":
            b = seg["broll"]
            mid = clip_media(b["clip"])
            length = by_clip[b["clip"]]["duration"]
            if length >= dur:
                src = min(float(b["in"]), length - dur)
                tl.clips.append(Clip(gid, "hinh", "media", t, dur, media=mid, source_in=max(0.0, src), volume=0.0,
                                     background=dict(BLUR), keys=_zoom(), name=gid))
            else:
                visual = "kinetic"
        if visual == "freeze" and (seg.get("freeze") or {}).get("clip") in by_clip:
            fz = seg["freeze"]
            c = by_clip[fz["clip"]]
            png = freeze_png(folder, c, fz["at"], style="mono" if modern else str(channel.brand.get("freeze") or "dim"),
                             graphics_dir=graphics_dir)
            mid = f"img-{png.stem}"
            tl.media.setdefault(mid, Media(mid, png, "image", c["width"], c["height"]))
            tl.clips.append(Clip(gid, "hinh", "media", t, dur, media=mid, background=dict(BLUR), keys=_zoom(), name=gid))
        elif visual == "freeze":
            visual = "kinetic"
        if visual == "article" and seg.get("fact") in facts:
            bg, cards = graphics.article_layers(facts[seg["fact"]], accent=accent, out_dir=graphics_dir,
                                                steps=ARTICLE_STEPS)
            tl.clips.append(Clip(gid, "hinh", "media", t, dur, media=image(bg), name=gid))
            if dur > ARTICLE_FIRST + 0.1:
                done = max(ARTICLE_FIRST, ARTICLE_DONE * dur)
                times = [t] + [t + ARTICLE_FIRST + (done - ARTICLE_FIRST) * i / (ARTICLE_STEPS - 1)
                               for i in range(ARTICLE_STEPS)]
                _layers(tl, gid, t, t + dur, [(at, image(p)) for at, p in zip(times, cards)], slide=True)
            else:
                _layers(tl, gid, t, t + dur, [(t, image(cards[-1]))], slide=True)
        elif visual == "quote" and seg.get("fact") in facts:
            f = facts[seg["fact"]]
            png = graphics.quote_card(f["quote"], f["source_name"], accent=accent, out_dir=graphics_dir)
            tl.clips.append(Clip(gid, "hinh", "media", t, dur, media=image(png), name=gid))
        elif visual == "number" and seg.get("fact") in facts and seg.get("big"):
            png = graphics.number_card(seg["big"], seg.get("note", ""), facts[seg["fact"]]["source_name"], accent=accent,
                                       out_dir=graphics_dir)
            tl.clips.append(Clip(gid, "hinh", "media", t, dur, media=image(png), name=gid))
        elif visual not in ("broll", "freeze"):
            # Thẻ chữ vẽ sẵn thành ảnh (chữ CapCut lệch so với ảnh xem trước): mỗi câu hiện theo lúc giọng đọc tới.
            label = seg.get("label", "")
            lines = sentence_lines(cues)
            pages = [lines[i:i + KINETIC_LINES] for i in range(0, len(lines), KINETIC_LINES)] or [[]]
            steps: list[tuple[float, str]] = []
            for p, page in enumerate(pages):
                texts = [x[1] for x in page] or [str(seg.get("text") or "")]
                for n in range(max(1, len(page))):
                    at = 0.0 if (p == 0 and n == 0) else (page[n][0] if page else 0.0)
                    png = graphics.kinetic_card(label, texts, shown=n + 1, chapter=chapter, accent=accent,
                                                out_dir=graphics_dir, light=modern)
                    steps.append((t + at, image(png)))
            for i, (at, mid) in enumerate(steps):
                until = steps[i + 1][0] if i + 1 < len(steps) else t + dur
                if until - at > 0.01:
                    tl.clips.append(Clip(f"{gid}-chu{i:02d}", "hinh", "media", at, until - at, media=mid, name=gid))
            t += dur
            continue
        for cue in cues:
            tl.captions.append({"start": round(t + cue.start, 3), "end": round(t + cue.end, 3), "text": cue.text})
        t += dur
    _transitions(tl)
    return tl


def _pull_quote(tl: Timeline, gid: str, t: float, seg: dict, pq: dict, words: list[Word], c: dict, *, accent: str,
                graphics_dir: Path, image) -> None:
    """Thẻ trích lời cạnh clip: chữ đậm dần theo lúc người trong clip nói từng từ."""
    quote = str(pq["text"]).split()
    if not quote:
        return
    spoken = [w for w in words if pq["start"] - 0.05 <= w.s < pq["end"]]
    step = -(-len(quote) // PULL_MOST)
    darks = list(range(step, len(quote), step)) + [len(quote)]
    images = []
    for dark in darks:
        i = dark - 1
        if spoken:
            at = spoken[min(len(spoken) - 1, round(i * len(spoken) / len(quote)))].s
        else:
            at = pq["start"] + (pq["end"] - pq["start"]) * i / len(quote)
        at = t + max(0.0, at - seg["in"])
        png = graphics.pull_quote_card(quote, dark, c.get("handle") or "", accent=accent, out_dir=graphics_dir)
        if images and at <= images[-1][0]:
            images[-1] = (images[-1][0], image(png))
        else:
            images.append((at, image(png)))
    _layers(tl, gid, images[0][0], t + seg["out"] - seg["in"], images, slide=False)


def _side_clip(tl: Timeline, gid: str, t: float, dur: float, seg: dict, notes: list[dict], c: dict, *, box, volume: float,
               accent: str, graphics_dir: Path, image) -> None:
    """Clip dọc nằm một bên, tóm tắt bên kia: khung che toàn màn hình (track `the`) chừa ô cho clip nằm dưới."""
    x0, y0, x1, y1 = box
    fit = min(FRAME[0] / c["width"], FRAME[1] / c["height"])  # clip vừa khung ở scale 1
    scale = max(1.0, (x1 - x0) / (c["width"] * fit), (y1 - y0) / (c["height"] * fit))
    tl.clips.append(Clip(gid, "hinh", "media", t, dur, media=c["id"], source_in=seg["in"], scale=round(scale, 4),
                         keys={"scale": [Key(0.0, round(scale, 4)), Key(1.0, round(scale * ZOOM_TO, 4))]}, volume=volume,
                         offset_x=round((x0 + x1) / 2 / FRAME[0] - 0.5, 4), name=gid))

    def panel(shown: int, fresh: bool = False) -> str:
        return image(graphics.side_panel(notes, shown, box=box, kicker=str(seg.get("label") or ""), source=c.get("handle") or "",
                                         accent=accent, out_dir=graphics_dir, fresh=fresh))

    steps = [(t, panel(0))]
    for n, p in enumerate(notes, start=1):
        at = t + min(max(0.0, p["at"] - seg["in"]), max(0.0, dur - SIDE_FADE))
        for start, mid in ((at, panel(n, True)), (at + SIDE_FADE, panel(n))):
            if start <= steps[-1][0] + 0.02:
                steps[-1] = (steps[-1][0], mid)
            else:
                steps.append((start, mid))
    for i, (at, mid) in enumerate(steps):  # không hiện dần: khung phải che kín ngay từ hình đầu tiên
        until = steps[i + 1][0] if i + 1 < len(steps) else t + dur
        if until - at > 0.01:
            tl.clips.append(Clip(f"{gid}-the{i:02d}", "the", "media", at, until - at, media=mid, name=gid))


def side_preview(folder: Path, seg: dict, c: dict, *, accent: str, graphics_dir: Path) -> Path | None:
    """Ảnh xem trước một đoạn clip kiểu Ghi chú bên: khung tóm tắt đủ ý, đặt trên một khung hình của clip."""
    notes = sidenote.points(seg)
    if not notes or c["height"] <= c["width"]:
        return None
    box = graphics.side_box(c["width"], c["height"], "right")
    panel = graphics.side_panel(notes, len(notes), box=box, kicker=str(seg.get("label") or ""), source=c.get("handle") or "",
                                accent=accent, out_dir=graphics_dir)
    frame = freeze_png(folder, c, (float(seg["in"]) + float(seg["out"])) / 2, style="goc", graphics_dir=graphics_dir)
    return graphics.side_look(panel, frame, box, out_dir=graphics_dir)


def _transitions(tl: Timeline) -> None:
    """Mờ dần giữa hai đoạn hình liền nhau, trừ khi cả hai đều là clip hoặc một bên có khung tóm tắt (cắt thẳng như kênh mẫu)."""
    shots = sorted((c for c in tl.clips if c.track == "hinh"), key=lambda c: c.start)
    for before, after in zip(shots, shots[1:]):
        both_video = tl.media[before.media].kind == "video" and tl.media[after.media].kind == "video"
        side = any(c.background is None and c.offset_x for c in (before, after))  # khung tóm tắt không mờ dần theo được
        if not both_video and not side and abs(before.start + before.duration - after.start) < 0.01:
            after.transition_in = dict(DISSOLVE)
