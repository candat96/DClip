"""Đồ hoạ PNG 1920×1080 bằng Pillow: thẻ bài báo, khung trích dẫn, thẻ chương, nền chữ động.

Tên file là 12 ký tự đầu SHA-1 của tham số, nên vẽ lại cùng tham số không tốn gì.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from dclip.store import sha1_text

W, H = 1920, 1080
VERSION = 2
DEFAULT_ACCENT = "#F5C518"
HIGHLIGHT = (255, 228, 92)
NUMBER_WORDS = {1: "ONE", 2: "TWO", 3: "THREE", 4: "FOUR", 5: "FIVE", 6: "SIX", 7: "SEVEN", 8: "EIGHT",
                9: "NINE", 10: "TEN", 11: "ELEVEN", 12: "TWELVE"}
_FONT_FALLBACKS = ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")
_BOLD = {"segoeui.ttf": "segoeuib.ttf", "arial.ttf": "arialbd.ttf"}


def hex_rgb(value: str) -> tuple[int, int, int]:
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(value or "").strip())
    if not m:
        return hex_rgb(DEFAULT_ACCENT)
    n = int(m.group(1), 16)
    return (n >> 16) & 255, (n >> 8) & 255, n & 255


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    for candidate in (name, *_FONT_FALLBACKS):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def bold(name: str) -> str:
    return _BOLD.get(name, name)


def chapter_kicker(number: int) -> str:
    return f"CHAPTER {NUMBER_WORDS.get(int(number), str(int(number)))}"


def wrap(text: str, f: ImageFont.FreeTypeFont, max_w: float) -> list[str]:
    lines: list[str] = []
    cur = ""
    for word in str(text).split():
        trial = f"{cur} {word}".strip()
        if f.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def fit_text(text: str, font_name: str, max_w: float, max_h: float, *, start: int, smallest: int,
             spacing: float = 1.35) -> tuple[int, list[str]]:
    """Cỡ chữ lớn nhất (từ `start` xuống `smallest`) để chữ gói dòng vừa hộp; nhỏ nhất vẫn tràn thì cắt dòng."""
    size = start
    while True:
        f = font(font_name, size)
        lines = wrap(text, f, max_w)
        if len(lines) * size * spacing <= max_h or size <= smallest:
            break
        size -= 2
    keep = max(1, int(max_h // (size * spacing)))
    if len(lines) > keep:
        lines = lines[:keep]
        while lines[-1] and f.getlength(lines[-1] + " …") > max_w:
            lines[-1] = lines[-1].rsplit(" ", 1)[0] if " " in lines[-1] else lines[-1][:-1]
        lines[-1] += " …"
    return size, lines


def _out(out_dir: Path, kind: str, params: dict) -> Path:
    key = sha1_text(json.dumps({"kind": kind, "v": VERSION, **params}, ensure_ascii=False, sort_keys=True))[:12]
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir / f"{key}.png"


def _gradient(top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    col = Image.new("RGB", (1, H))
    for y in range(H):
        t = y / (H - 1)
        col.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    return col.resize((W, H))


def _mix(c: tuple[int, int, int], other: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(round(a + (b - a) * t) for a, b in zip(c, other))  # type: ignore[return-value]


def _write(img: Image.Image, path: Path) -> Path:
    """Ghi qua file tạm riêng của lượt này. Tên ảnh là mã băm nội dung, nên nếu lượt khác vừa ghi xong
    cùng file (Windows chặn đổi tên đè) thì ảnh đó giống hệt: dùng luôn."""
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp.png")
    img.save(tmp, "PNG", optimize=True)
    try:
        os.replace(tmp, path)
    except PermissionError:
        tmp.unlink(missing_ok=True)
        if not path.is_file():
            raise
    return path


def _save_rgba(img: Image.Image, path: Path) -> Path:
    return _write(img.convert("RGBA"), path)


def _save(img: Image.Image, path: Path) -> Path:
    return _write(img.convert("RGB"), path)


_FOR_WRITER = re.compile(r"\b(the narrator|narration|before saying|check (for|again|before)|re-?check|"
                         r"(do not|don't|never) (say|present|claim|use|call|treat|name|imply|state)|must (say|be said)|should (say|be said))\b", re.I)


def _public_claim(claim: str) -> str:
    """Bỏ câu nhắc người viết ("check for a newer update…", "KEY NUMBER:") khỏi chữ in trên thẻ nguồn tin."""
    text = claim.strip()
    bare = re.sub(r"^[A-Z][A-Z ]{3,}:\s*", "", text)
    if bare != text:
        text = bare[:1].upper() + bare[1:]
    parts = re.split(r"(?<=[.!?;])\s+(?=\S)", text)
    kept = [p for p in parts if not _FOR_WRITER.search(p)]
    if kept == parts:
        out = text
    else:
        out = " ".join(kept).rstrip("; ")
        out += "" if not out or out.endswith((".", "!", "?")) else "."
    return out


def _article_params(fact: dict, accent: str) -> dict:
    out = {k: str(fact.get(k, "")) for k in ("source_name", "url", "date", "quote", "claim")}
    return out | {"claim": _public_claim(out["claim"]), "accent": accent}


def _article_bg(accent: str) -> Image.Image:
    acc = hex_rgb(accent)
    return _gradient(_mix(acc, (255, 255, 255), 0.78), _mix(acc, (220, 240, 255), 0.85))


def _article_layer(params: dict, progress: float) -> Image.Image:
    """Thẻ bài báo nghiêng có bóng, trên nền trong suốt 1920×1080; vệt vàng phủ `progress` (0..1) số chữ câu trích."""
    cw, ch = 1180, 760
    layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    pad = 64
    y = pad
    domain = urlparse(params["url"]).netloc.removeprefix("www.") or params["source_name"]
    top = " · ".join(x for x in (domain, params["date"]) if x)
    d.text((pad, y), top, font=font("segoeui.ttf", 30), fill=(120, 120, 128))
    y += 60
    size, lines = fit_text(params["source_name"], bold("segoeui.ttf"), cw - 2 * pad, 150, start=58, smallest=34)
    f = font(bold("segoeui.ttf"), size)
    for line in lines:
        d.text((pad, y), line, font=f, fill=(20, 20, 24))
        y += round(size * 1.25)
    y += 10
    if params["claim"]:
        size_c, lines_c = fit_text(params["claim"], "segoeui.ttf", cw - 2 * pad, 90, start=34, smallest=24)
        fc = font("segoeui.ttf", size_c)
        for line in lines_c:
            d.text((pad, y), line, font=fc, fill=(90, 90, 98))
            y += round(size_c * 1.3)
    y += 10
    d.text((pad, y), "•  •  •", font=font("segoeui.ttf", 30), fill=(160, 160, 168))
    y += 60
    size_q, lines_q = fit_text(params["quote"], "segoeui.ttf", cw - 2 * pad - 20, ch - y - pad, start=44, smallest=22)
    fq = font("segoeui.ttf", size_q)
    step = round(size_q * 1.35)
    left = round(sum(len(line) for line in lines_q) * max(0.0, min(1.0, progress)))
    for line in lines_q:
        n = min(len(line), left)
        left -= n
        if n:
            d.rectangle((pad - 6, y + 2, pad + fq.getlength(line[:n]) + 6, y + step - 4), fill=HIGHLIGHT + (255,))
        d.text((pad, y), line, font=fq, fill=(20, 20, 24))
        y += step
    ch = max(440, y + pad)
    card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    ImageDraw.Draw(card).rounded_rectangle((0, 0, cw - 1, ch - 1), radius=28, fill=(255, 255, 255, 255))
    card.alpha_composite(layer.crop((0, 0, cw, ch)))
    shadow = Image.new("RGBA", (cw + 120, ch + 120), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((60, 75, cw + 60, ch + 75), radius=28, fill=(0, 0, 0, 90))
    shadow = shadow.filter(ImageFilter.GaussianBlur(24))
    shadow.alpha_composite(card, (60, 60))
    tilted = shadow.rotate(-2.0, resample=Image.BICUBIC, expand=True)
    frame = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    frame.alpha_composite(tilted, ((W - tilted.width) // 2, (H - tilted.height) // 2))
    return frame


def article_card(fact: dict, *, accent: str, out_dir: Path) -> Path:
    """Thẻ bài báo đầy đủ (nền + thẻ đã tô vàng hết), dùng cho xem trước."""
    params = _article_params(fact, accent)
    path = _out(out_dir, "article", params)
    if path.exists():
        return path
    img = _article_bg(accent).convert("RGBA")
    img.alpha_composite(_article_layer(params, 1.0))
    return _save(img, path)


def article_layers(fact: dict, *, accent: str, out_dir: Path, steps: int = 4) -> tuple[Path, list[Path]]:
    """Nền (RGB) và `steps`+1 ảnh thẻ trong suốt; ảnh thứ i tô vàng i/steps câu trích."""
    params = _article_params(fact, accent)
    bg = _out(out_dir, "article-bg", {"accent": accent})
    if not bg.exists():
        _save(_article_bg(accent), bg)
    cards = []
    for i in range(steps + 1):
        path = _out(out_dir, "article-layer", params | {"step": i, "steps": steps})
        if not path.exists():
            _save_rgba(_article_layer(params, i / steps), path)
        cards.append(path)
    return bg, cards


PULL_PINK = (255, 150, 190)


def pull_quote_card(words: list[str], dark: int, source: str, *, accent: str, out_dir: Path) -> Path:
    """Thẻ trích lời trắng ở nửa trái, nền trong suốt: `dark` từ đầu tô đậm, còn lại xám nhạt, từ có chữ số nền hồng."""
    path = _out(out_dir, "pull", {"words": list(words), "dark": int(dark), "source": source, "accent": accent})
    if path.exists():
        return path
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    text = " ".join(words)
    size, lines = fit_text(text, bold("segoeui.ttf"), 560, 470, start=72, smallest=40, spacing=1.25)
    f = font(bold("segoeui.ttf"), size)
    step = round(size * 1.25)
    box_w, box_h = 700, 110 + len(lines) * step + 110
    x0, y0 = 110, (H - box_h) // 2
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((x0 + 6, y0 + 14, x0 + box_w + 6, y0 + box_h + 14), radius=26,
                                             fill=(0, 0, 0, 80))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((x0, y0, x0 + box_w, y0 + box_h), radius=26, fill=(250, 250, 248, 255))
    d.polygon([(x0 + box_w, H // 2 - 18), (x0 + box_w + 22, H // 2), (x0 + box_w, H // 2 + 18)], fill=(250, 250, 248, 255))
    d.text((x0 + 60, y0 + 6), "“", font=font(bold("segoeui.ttf"), 120), fill=(28, 28, 34))
    y = y0 + 110
    n = 0
    for line in lines:
        x = x0 + 70
        for word in line.split(" "):
            n += 1
            wlen = f.getlength(word)
            if any(ch.isdigit() for ch in word):
                d.rounded_rectangle((x - 8, y + 4, x + wlen + 8, y + step - 2), radius=8, fill=PULL_PINK + (255,))
            d.text((x, y), word, font=f, fill=(24, 24, 28) if n <= dark else (196, 196, 202))
            x += wlen + f.getlength(" ")
        y += step
    d.text((x0 + 70, y + 30), f"— {source}" if source else "", font=font("segoeui.ttf", 30), fill=(120, 120, 128))
    return _save_rgba(img, path)


PROP_CENTER, PROP_WIDTH = 328, 590  # vùng nền mờ bên trái clip dọc
PROP_PHOTO = (540, 370)
PROP_YELLOW = (255, 214, 10)
_EMOJI_FONT = "seguiemj.ttf"  # có sẵn trong Windows


def _emoji(icon: str, size: int) -> Image.Image | None:
    try:
        f = ImageFont.truetype(_EMOJI_FONT, size)
    except OSError:
        return None
    img = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((size // 2, size // 3), icon, font=f, embedded_color=True)
    box = img.getchannel("A").getbbox()
    return img.crop(box) if box else None


def _photo(path: Path) -> Image.Image:
    """Ảnh cắt vừa khung ngang, bo góc, viền trắng."""
    w, h = PROP_PHOTO
    with Image.open(path) as src:
        pic = ImageOps.fit(ImageOps.exif_transpose(src).convert("RGB"), (w - 16, h - 16))
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(out).rounded_rectangle((0, 0, w - 1, h - 1), radius=26, fill=(255, 255, 255, 255))
    mask = Image.new("L", pic.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, pic.width - 1, pic.height - 1), radius=20, fill=255)
    out.paste(pic, (8, 8), mask)
    return out


def _prop_text(d: ImageDraw.ImageDraw, text: str, y: int, *, start: int, stroke: float, fill) -> None:
    size = start
    while size > 20 and font(bold("segoeui.ttf"), size).getlength(text) + 2 * size * stroke > PROP_WIDTH:
        size -= 2
    d.text((PROP_CENTER, y), text, font=font(bold("segoeui.ttf"), size), fill=fill, anchor="mm",
           stroke_width=max(2, round(size * stroke)), stroke_fill=(0, 0, 0))


def prop_card(icon: str, text: str, note: str, *, out_dir: Path, image: Path | None = None) -> Path:
    """Hình minh hoạ bên trái clip dọc, nền trong suốt: ảnh thật (hoặc hình vẽ), con số vàng viền đen, dòng nhỏ trắng."""
    mark = hashlib.sha1(image.read_bytes()).hexdigest() if image else ""
    path = _out(out_dir, "prop", {"icon": icon, "text": text, "note": note, "image": mark})
    if path.exists():
        return path
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pic = _photo(image) if image else (_emoji(icon, 300) if icon else None)
    if pic is not None:
        x, y = PROP_CENTER - pic.width // 2, 395 - pic.height // 2
        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dark = Image.new("RGBA", pic.size, (0, 0, 0, 0))
        dark.putalpha(pic.getchannel("A").point(lambda a: a // 2))
        shadow.paste(dark, (x, y + 10))
        img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(10)))
        img.alpha_composite(pic, (x, y))
    d = ImageDraw.Draw(img)
    if text:
        _prop_text(d, text, 690, start=170, stroke=0.06, fill=PROP_YELLOW)
    if note:
        _prop_text(d, note, 820, start=52, stroke=0.11, fill=(255, 255, 255))
    return _save_rgba(img, path)


def quote_card(text: str, source: str, *, accent: str, out_dir: Path) -> Path:
    text = text.strip().rstrip(",;:–— ")  # câu trích giữa bài báo hay dính dấu phẩy cuối
    path = _out(out_dir, "quote", {"text": text, "source": source, "accent": accent})
    if path.exists():
        return path
    acc = hex_rgb(accent)
    img = _gradient((250, 248, 242), _mix(acc, (250, 248, 242), 0.85)).convert("RGBA")
    d = ImageDraw.Draw(img)
    size, lines = fit_text(text, bold("segoeui.ttf"), 1400, 520, start=76, smallest=40)
    f = font(bold("segoeui.ttf"), size)
    step = round(size * 1.3)
    y = (H - len(lines) * step) // 2 - 20
    d.text((236, y - 250), "“", font=font(bold("segoeui.ttf"), 300), fill=acc)
    for line in lines:
        d.text((260, y), line, font=f, fill=(28, 28, 34))
        y += step
    y += 30
    d.rectangle((260, y, 340, y + 6), fill=acc)
    d.text((370, y - 20), source, font=font("segoeui.ttf", 38), fill=(90, 90, 98))
    return _save(img, path)


def chapter_card(number: int, title: str, *, out_dir: Path) -> Path:
    path = _out(out_dir, "chapter", {"number": int(number), "title": title})
    if path.exists():
        return path
    img = _gradient((52, 46, 66), (34, 30, 44)).convert("RGBA")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 90), fill=(0, 0, 0))
    d.rectangle((0, H - 90, W, H), fill=(0, 0, 0))
    kicker = "  ".join(chapter_kicker(number))  # cách chữ
    fk = font(bold("segoeui.ttf"), 34)
    kw = fk.getlength(kicker)
    ky = 380
    d.text(((W - kw) / 2, ky), kicker, font=fk, fill=(235, 235, 240))
    red = (224, 56, 62)
    d.rectangle(((W - kw) / 2 - 140, ky + 22, (W - kw) / 2 - 30, ky + 26), fill=red)
    d.rectangle(((W + kw) / 2 + 30, ky + 22, (W + kw) / 2 + 140, ky + 26), fill=red)
    size, lines = fit_text(title.upper(), bold("segoeui.ttf"), 1500, 300, start=110, smallest=56, spacing=1.15)
    f = font(bold("segoeui.ttf"), size)
    y = ky + 90
    for line in lines:
        d.text(((W - f.getlength(line)) / 2, y), line, font=f, fill=(255, 255, 255))
        y += round(size * 1.15)
    return _save(img, path)


# ---------------- thẻ chữ động (nền tối, chữ vẽ sẵn: CapCut hiện y như ảnh xem trước) ----------------

KIN_LEFT = 240  # lề trái khối chữ
KIN_BAR_X = 196  # vạch màu kênh, cách chữ một khoảng
KIN_MAX_W = 1440
KIN_NEW = (246, 243, 236)  # câu đang đọc: trắng ấm
KIN_OLD = (128, 131, 138)  # câu đã đọc: mờ đi


def _kinetic_bg(chapter: int, accent: str) -> Image.Image:
    acc = hex_rgb(accent)
    base = _gradient((13, 15, 19), (24, 27, 33)).convert("RGBA")
    glow = Image.new("L", (W, H), 0)
    # vệt màu kênh rất nhẹ, đổi chỗ theo chương để các chương không giống hệt nhau
    x = W - 520 if int(chapter) % 2 else 520
    ImageDraw.Draw(glow).ellipse((x - 700, H - 420, x + 700, H + 520), fill=46)
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    base.paste(Image.new("RGBA", (W, H), (*acc, 255)), (0, 0), glow)
    vignette = Image.new("L", (W, H), 0)
    ImageDraw.Draw(vignette).rectangle((0, 0, W, H), outline=255, width=140)
    vignette = vignette.filter(ImageFilter.GaussianBlur(140))
    base.paste(Image.new("RGBA", (W, H), (0, 0, 0, 255)), (0, 0), vignette.point(lambda p: p * 0.55))
    return base


def _kinetic_rows(lines: list[str]) -> tuple[int, list[list[str]]]:
    """Cỡ chữ và các dòng đã gói của từng câu, vừa khung 1080 cao."""
    for size in range(78, 46, -4):
        f = font(bold("segoeui.ttf"), size)
        rows = [wrap(line, f, KIN_MAX_W) for line in lines]
        if sum(len(r) for r in rows) * size * 1.22 + (len(lines) - 1) * size * 0.35 <= H - 380:
            return size, rows
    f = font(bold("segoeui.ttf"), 48)
    return 48, [wrap(line, f, KIN_MAX_W) for line in lines]


def kinetic_card(label: str, lines: list[str], *, shown: int, chapter: int, accent: str, out_dir: Path) -> Path:
    """Một bước của thẻ chữ động: `shown` câu đầu trong `lines` đã hiện, câu mới nhất sáng, câu trước mờ.
    Vị trí mọi câu tính theo cả trang nên chữ không nhảy khi câu sau hiện."""
    lines = [str(x).strip() for x in lines if str(x).strip()] or [""]
    shown = max(1, min(int(shown), len(lines)))
    path = _out(out_dir, "kinetic2", {"label": label, "lines": lines, "shown": shown, "chapter": int(chapter),
                                       "accent": accent})
    if path.exists():
        return path
    acc = hex_rgb(accent)
    img = _kinetic_bg(chapter, accent)
    d = ImageDraw.Draw(img)
    size, rows = _kinetic_rows(lines)
    f = font(bold("segoeui.ttf"), size)
    step, gap = round(size * 1.22), round(size * 0.35)
    label_h = 0
    small = font(bold("segoeui.ttf"), 30)
    if label:
        label_h = 30 + 34
    text_h = sum(len(r) for r in rows) * step + (len(rows) - 1) * gap
    top = max(160, round((H - text_h - label_h) / 2))
    if label:
        x = KIN_LEFT
        for ch in label.upper():
            d.text((x, top), ch, font=small, fill=acc)
            x += small.getlength(ch) + 4
        top += label_h
    d.rectangle((KIN_BAR_X, top + round(size * 0.12), KIN_BAR_X + 8, top + text_h - round(size * 0.1)), fill=acc)
    y = top
    for i, row in enumerate(rows):
        if i < shown:
            color = KIN_NEW if i == shown - 1 else KIN_OLD
            for r in row:
                d.text((KIN_LEFT, y), r, font=f, fill=color)
                y += step
        else:
            y += step * len(row)
        y += gap
    return _save(img, path)
