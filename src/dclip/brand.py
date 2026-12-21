"""Bộ nhận diện kênh YouTube: ảnh đại diện, ảnh bìa, hình mờ trên video — vẽ từ tên kênh và màu nhấn của kênh.

Kích thước theo YouTube: ảnh đại diện 800×800, ảnh bìa 2560×1440 (chữ nằm trong vùng an toàn 1546×423 ở giữa,
vùng hiện trên mọi thiết bị), hình mờ 150×150 nền trong suốt.
"""

from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from dclip.channels import Channel
from dclip.graphics import font
from dclip.store import read_json, write_json_atomic

FOLDER = "nhan-dien"
FILES = {"avatar": "anh-dai-dien.png", "banner": "anh-bia.png", "watermark": "hinh-mo.png"}
INK = (18, 21, 26)  # nền tối, giống nền chữ trong video
PAPER = (244, 245, 242)
MUTED = (150, 158, 168)
BLACK_FONT = "seguibl.ttf"
BOLD_FONT = "segoeuib.ttf"
SEMI_FONT = "seguisb.ttf"


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = (hex_color or "#3BE89D").lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def initials(name: str) -> str:
    words = [w for w in name.replace("-", " ").split() if w[:1].isalnum()]
    return "".join(w[0] for w in words[:3]).upper() or "TV"


def porch_mark(d: ImageDraw.ImageDraw, cx: float, top: float, w: float, accent, post_color, *, stroke: float,
               letters: str = "", letter_color=None) -> float:
    """Biểu tượng hiên nhà: mái nhọn màu nhấn, hai cột, sàn hiên; chữ viết tắt nằm giữa hai cột. Trả về đáy."""
    roof_h = w * 0.30
    left, right = cx - w / 2, cx + w / 2
    peak = (cx, top)
    d.line([(left, top + roof_h), peak, (right, top + roof_h)], fill=accent, width=round(stroke), joint="curve")
    for x in (left, right):
        d.ellipse([x - stroke / 2, top + roof_h - stroke / 2, x + stroke / 2, top + roof_h + stroke / 2], fill=accent)
    post_top = top + roof_h + stroke * 0.9
    floor = post_top + w * 0.46
    inset = w * 0.12
    for x in (left + inset, right - inset):
        d.rounded_rectangle([x - stroke * 0.32, post_top, x + stroke * 0.32, floor], radius=stroke * 0.3, fill=post_color)
    d.rounded_rectangle([left - stroke * 0.2, floor, right + stroke * 0.2, floor + stroke * 0.7], radius=stroke * 0.35,
                        fill=accent)
    if letters:
        room_w = (right - inset) - (left + inset) - stroke * 1.6
        size = int(w * 0.30)
        f = font(BLACK_FONT, size)
        while f.getlength(letters) > room_w and size > 8:
            size -= 2
            f = font(BLACK_FONT, size)
        box = d.textbbox((0, 0), letters, font=f)
        tw, th = box[2] - box[0], box[3] - box[1]
        d.text((cx - tw / 2 - box[0], (post_top + floor) / 2 - th / 2 - box[1]), letters, font=f,
               fill=letter_color or post_color)
    return floor + stroke * 0.7


def avatar(ch: Channel, size: int = 800) -> Image.Image:
    accent = _rgb(ch.brand.get("accent", ""))
    big = size * 2
    img = Image.new("RGB", (big, big), INK)
    d = ImageDraw.Draw(img)
    # vầng sáng rất nhẹ phía trên, cho ảnh tròn không phẳng
    glow = Image.new("L", (big, big), 0)
    ImageDraw.Draw(glow).ellipse([big * 0.1, -big * 0.35, big * 0.9, big * 0.55], fill=38)
    glow = glow.filter(ImageFilter.GaussianBlur(big * 0.12))
    img.paste(Image.new("RGB", (big, big), accent), (0, 0), glow)
    d = ImageDraw.Draw(img)
    w = big * 0.62
    mark_h = w * 0.30 + w * 0.46 + big * 0.05
    porch_mark(d, big / 2, (big - mark_h) / 2 - big * 0.02, w, accent, PAPER, stroke=big * 0.045,
               letters=initials(ch.name), letter_color=PAPER)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def _phone(d: ImageDraw.ImageDraw, x: float, y: float, h: float, angle_color) -> None:
    w = h * 9 / 16
    d.rounded_rectangle([x, y, x + w, y + h], radius=h * 0.07, outline=angle_color, width=4)
    d.rounded_rectangle([x + w * 0.36, y + h * 0.035, x + w * 0.64, y + h * 0.05], radius=4, fill=angle_color)


def banner(ch: Channel, tagline: str, width: int = 2560, height: int = 1440) -> Image.Image:
    accent = _rgb(ch.brand.get("accent", ""))
    img = Image.new("RGB", (width, height), INK)
    # nền: các khung video dọc mờ (gợi clip TikTok) rải ngoài vùng an toàn
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    rnd = random.Random(7)
    safe = (width / 2 - 773, height / 2 - 211, width / 2 + 773, height / 2 + 211)
    placed: list[tuple[float, float, float, float]] = []
    for _ in range(900):
        if len(placed) >= 46:
            break
        h = rnd.uniform(170, 320)
        w = h * 9 / 16
        x, y = rnd.uniform(-60, width - w + 60), rnd.uniform(-80, height - h + 80)
        box = (x - 26, y - 26, x + w + 26, y + h + 26)
        clear_of_text = box[2] < safe[0] - 60 or box[0] > safe[2] + 60 or box[3] < safe[1] - 80 or box[1] > safe[3] + 80
        if not clear_of_text or any(box[0] < o[2] and o[0] < box[2] and box[1] < o[3] and o[1] < box[3] for o in placed):
            continue
        placed.append(box)
        a = rnd.randint(16, 30)
        col = (*accent, a + 6) if rnd.random() < 0.3 else (255, 255, 255, a)
        _phone(ld, x, y, h, col)
    img.paste(layer, (0, 0), layer)
    # dải tối mềm phía sau chữ
    shade = Image.new("L", (width, height), 0)
    ImageDraw.Draw(shade).rounded_rectangle([safe[0] - 120, safe[1] - 90, safe[2] + 120, safe[3] + 90], radius=60, fill=235)
    shade = shade.filter(ImageFilter.GaussianBlur(70))
    img.paste(Image.new("RGB", (width, height), INK), (0, 0), shade)
    d = ImageDraw.Draw(img)

    words = ch.name.upper().split()
    last = words[-1] if len(words) > 1 else ""
    first = " ".join(words[:-1]) if last else words[0]
    size = 150
    f = font(BLACK_FONT, size)
    gap = 34
    mark_w = 250
    while f.getlength(first + " " + last) + mark_w + 80 > 1546 - 40 and size > 60:
        size -= 4
        f = font(BLACK_FONT, size)
    text_w = f.getlength(first + (" " + last if last else ""))
    total = mark_w + 80 + text_w
    x0 = width / 2 - total / 2
    cy = height / 2
    porch_mark(d, x0 + mark_w / 2, cy - mark_w * 0.52, mark_w, accent, PAPER, stroke=22)
    box = d.textbbox((0, 0), "FPR", font=f)
    ty = cy - 70 - (box[3] - box[1]) / 2 - box[1] - 10
    tx = x0 + mark_w + 80
    d.text((tx, ty), first, font=f, fill=PAPER)
    if last:
        d.text((tx + f.getlength(first + " "), ty), last, font=f, fill=accent)
    ft = font(SEMI_FONT, 50)
    tag_y = cy + 62
    d.rectangle([tx, tag_y - 26, tx + 90, tag_y - 20], fill=accent)
    d.text((tx, tag_y), tagline, font=ft, fill=MUTED)
    return img


def watermark(ch: Channel, size: int = 150) -> Image.Image:
    accent = _rgb(ch.brand.get("accent", ""))
    big = size * 4
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([0, 0, big - 1, big - 1], fill=(*INK, 215))
    w = big * 0.62
    porch_mark(d, big / 2, big * 0.17, w, accent, PAPER, stroke=big * 0.05, letters=initials(ch.name),
               letter_color=PAPER)
    return img.resize((size, size), Image.Resampling.LANCZOS)


TEXT_FILE = "gioi-thieu.json"
TEXT_FIELDS = ("tagline", "handle", "description", "keywords", "notes_vi")


def read_text(ch: Channel) -> dict:
    data = read_json(ch.folder / FOLDER / TEXT_FILE) or {}
    return {k: str(data.get(k) or "") for k in TEXT_FIELDS}


def save_text(ch: Channel, body: dict) -> dict:
    data = {**read_text(ch), **{k: str(body[k]) for k in TEXT_FIELDS if k in body}}
    (ch.folder / FOLDER).mkdir(parents=True, exist_ok=True)
    write_json_atomic(ch.folder / FOLDER / TEXT_FILE, data)
    return data


def render(ch: Channel, tagline: str) -> dict[str, Path]:
    """Vẽ cả bộ vào <kênh>/nhan-dien/ và trả về đường dẫn từng ảnh."""
    out = ch.folder / FOLDER
    out.mkdir(parents=True, exist_ok=True)
    paths = {k: out / v for k, v in FILES.items()}
    avatar(ch).save(paths["avatar"], optimize=True)
    banner(ch, tagline).save(paths["banner"], optimize=True)
    watermark(ch).save(paths["watermark"], optimize=True)
    return paths
