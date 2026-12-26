"""Hình minh hoạ cạnh clip: tấm ảnh kèm con số hoặc chữ ngắn, hiện đúng lúc người trong clip nói tới.

Mỗi hình trong `props` của đoạn clip: `icon` (hình vẽ dự phòng), `photo` (từ khoá tìm ảnh), `image` (file ảnh trong
`hinh-minh-hoa/`), `credit`, `text` (chữ to), `note` (dòng nhỏ), `said` (từ người đó nói), `at` (giây trong clip), `seconds`.
"""

from __future__ import annotations

import re
from pathlib import Path

from dclip.videos import Video
from dclip.whisper import Word

FOLDER = "hinh-minh-hoa"
MOST = 3  # hình mỗi đoạn clip
SECONDS, LEAST, LONGEST = 3.0, 1.0, 6.0
TEXT_MOST, NOTE_MOST = 18, 28
NEAR = 8.0  # giây: con số phải được nói quanh lúc hình hiện

_SMALL = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                     "fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: i * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2)}
_SCALE = {"hundred": 100, "thousand": 1000, "grand": 1000, "million": 10 ** 6, "billion": 10 ** 9}
_SUFFIX = {"k": 1000, "m": 10 ** 6, "b": 10 ** 9}
_DIGITS = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*([kmb])?(?![a-z])", re.I)


def _digit_values(text: str) -> list[float]:
    return [round(float(n.replace(",", "")) * _SUFFIX.get(s.lower(), 1), 4) for n, s in _DIGITS.findall(text)]


def spoken_numbers(words: list[Word]) -> list[tuple[float, float]]:
    """(giây, giá trị) của các con số trong lời nói: "30%", "$2 ,000", "$73 .19", "74 thousand", "seventy four thousand"."""
    tokens: list[tuple[float, str]] = []
    for w in words:
        if tokens and re.match(r"^(,\d{3}|\.\d)", w.w) and tokens[-1][1][-1:].isdigit():
            tokens[-1] = (tokens[-1][0], tokens[-1][1] + w.w)
        else:
            tokens += [(w.s, part) for part in w.w.split("-") if part]
    out: list[tuple[float, float]] = []
    start, total, cur = None, 0.0, 0.0
    article: float | None = None  # giây của chữ "a" ngay trước: "a thousand" là 1.000

    def close() -> None:
        nonlocal start, total, cur
        if start is not None:
            out.append((start, round(total + cur, 4)))
        start, total, cur = None, 0.0, 0.0

    for at, raw in tokens:
        word = re.sub(r"[^a-z0-9.,]", "", raw.lower()).strip(".,")
        if start is None and article is not None and word in _SCALE:
            start, cur = article, 1.0
        article = at if word == "a" else None
        found = _digit_values(raw)
        if found:
            close()
            start, cur = at, found[0]
            out.append((at, found[0]))
        elif word in _SMALL or word in _TENS:
            if start is None:
                start = at
            cur += _SMALL.get(word, _TENS.get(word, 0))
        elif word in _SCALE and start is not None:
            if word == "hundred":
                cur = (cur or 1) * 100
            else:
                total, cur = total + (cur or 1) * _SCALE[word], 0.0
        elif word == "and" and start is not None:
            continue
        else:
            close()
    close()
    return out


def _below_100(n: int) -> list[str]:
    """29 → ["twenty", "nine"]."""
    if n < 20:
        return [next(w for w, i in _SMALL.items() if i == n)]
    return [next(w for w, i in _TENS.items() if i == n // 10 * 10), *(_below_100(n % 10) if n % 10 else [])]


def _price_times(value: float, words: list[Word]) -> list[float]:
    """Giây mà một giá có số lẻ được nói bằng lời: "eighty eight dollars and sixty seven cents", "twenty nine ninety", "1750"."""
    dollars, cents = divmod(round(value * 100), 100)
    if not cents:
        return []
    forms = lambda n: [[str(n)]] + ([_below_100(n)] if n < 100 else [])  # noqa: E731
    phrases = [[f"{dollars}{cents:02d}"]]
    for d in forms(dollars):
        for c in forms(cents):
            phrases += [[*d, unit, *link, *c] for unit in ("dollars", "dollar", "bucks") for link in ([], ["and"], ["with"])]
            if cents >= 10:
                phrases.append([*d, *c])
    tokens = [(w.s, t) for w in words for part in w.w.split("-") if (t := re.sub(r"[^a-z0-9.]", "", part.lower()).strip("."))]
    have = [t for _, t in tokens]
    # sau giá không được còn số nữa: "two dollars and fifty five" không phải $2.50
    return [tokens[i][0] for p in phrases for i in range(len(have) - len(p) + 1)
            if have[i:i + len(p)] == p and have[i + len(p):i + len(p) + 1] not in [[w] for w in list(_SMALL)[1:10]]]


def number_time(text: str, words: list[Word], *, near: float) -> float | None:
    """Giây mà mọi con số trong `text` được nói, gần `near` nhất. Không có con số nào thì trả luôn `near`."""
    want = _digit_values(text)
    if not want:
        return near
    said = spoken_numbers(words)
    times = []
    for value in want:
        at = [t for t, v in said if abs(v - value) < 1e-6] or (_price_times(value, words) if "$" in text else [])
        if not at:
            return None
        times.append(min(at, key=lambda t: abs(t - near)))
    return min(times)


def _phrase_time(phrase: str, words: list[Word], near: float) -> float | None:
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
    want = [x for x in map(norm, phrase.split()) if x]
    have = [norm(w.w) for w in words]
    hits = [words[i].s for i in range(len(have) - len(want) + 1) if want and have[i:i + len(want)] == want]
    return min(hits, key=lambda t: abs(t - near)) if hits else None


def _icon(value) -> str:
    """Một biểu tượng duy nhất (bỏ màu da, ghép nhiều hình); chữ thường không phải biểu tượng."""
    first = str(value or "").strip()[:1]
    return first if first and ord(first) >= 0x2190 else ""


def _num(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def space_out(items: list[dict], seg: dict) -> tuple[list[dict], int]:
    """Xếp theo giờ, không chồng nhau, không chồng thẻ trích lời, không ra ngoài đoạn. Trả (hình giữ, số hình bỏ)."""
    end = float(seg["out"])
    if seg.get("pull_quote"):
        end = min(end, float(seg["pull_quote"]["start"]))
    kept: list[dict] = []
    for p in sorted(items, key=lambda x: x["at"]):
        if p["at"] < seg["in"] or end - p["at"] < min(LEAST, float(seg["out"]) - float(seg["in"])) - 0.3:
            continue
        if kept and p["at"] - kept[-1]["at"] < LEAST:
            continue
        if len(kept) == MOST:
            break
        kept.append(dict(p))
    for a, b in zip(kept, kept[1:]):
        a["seconds"] = round(min(a["seconds"], b["at"] - a["at"]), 2)
    return kept, len(items) - len(kept)


def shape(p: dict) -> dict:
    """Phần nhìn thấy của một hình: biểu tượng, chữ, dòng nhỏ, tên file ảnh (đã cắt vừa chỗ)."""
    out = {"icon": _icon(p.get("icon")), "text": " ".join(str(p.get("text") or "").split())[:TEXT_MOST],
           "note": " ".join(str(p.get("note") or "").split())[:NOTE_MOST]}
    if str(p.get("image") or "").strip():
        out["image"] = Path(str(p["image"]).replace("\\", "/")).name
    return out


def clean(raw, seg: dict, clip: dict, sid: str, warnings: list[str]) -> list[dict]:
    """Các hình dùng được của một đoạn clip; cái nào bỏ thì ghi vào `warnings`."""
    items = [p for p in raw if isinstance(p, dict)] if isinstance(raw, list) else []
    if not items:
        return []
    if clip["height"] <= clip["width"]:
        warnings.append(f"Đoạn {sid}: hình minh hoạ chỉ dùng cho clip dọc, đã bỏ.")
        return []
    good = []
    for p in items:
        new = {**shape(p), "at": round(_num(p.get("at"), -1.0), 2),
               "seconds": round(min(LONGEST, max(LEAST, _num(p.get("seconds"), SECONDS))), 2)}
        for key in ("photo", "said", "credit"):
            if str(p.get(key) or "").strip():
                new[key] = str(p[key]).strip()[:100 if key == "photo" else 200]
        if new["text"] or new["icon"] or new.get("image") or new.get("photo"):
            good.append(new)
    kept, dropped = space_out(good, seg)
    if dropped:
        warnings.append(f"Đoạn {sid}: đã bỏ {dropped} hình minh hoạ (nằm ngoài đoạn, quá sát nhau, trùng thẻ trích lời, "
                        f"hoặc quá {MOST} hình).")
    return kept


def settle(v: Video, segments: list[dict], *, strict: bool) -> list[str]:
    """Đối chiếu hình minh hoạ với lời nói thật trong clip.

    `strict` (hình do AI đặt): dời giờ về đúng từ được nói, bỏ hình có con số hay từ không ai nói.
    Không `strict` (chủ kênh sửa tay): giữ nguyên, chỉ báo con số không nghe thấy trong clip.
    """
    from dclip.captions import _apply_fixes
    from dclip.clips import read_words

    notes: list[str] = []
    for seg in segments:
        if seg.get("kind") != "clip" or not seg.get("props"):
            continue
        words = [w for w in read_words(v, seg["clip"]) if seg["in"] - 0.05 <= w.s < seg["out"]]
        fixed = _apply_fixes(words, seg.get("fixes") or [])
        kept = []
        for p in seg["props"]:
            name = f"“{p['text'] or p.get('photo') or p['icon']}”"
            close = [w for w in words if abs(w.s - p["at"]) <= NEAR]
            right = [w for w in fixed if abs(w.s - p["at"]) <= NEAR]  # sau khi sửa chữ nghe nhầm
            number = number_time(p["text"], right, near=p["at"])
            if number is None:
                number = number_time(p["text"], close, near=p["at"])
            if not strict:
                if number is None:
                    notes.append(f"Đoạn {seg['id']}: hình minh hoạ ghi {name} nhưng không nghe con số đó trong clip quanh "
                                 "lúc này. Nghe lại clip rồi sửa chữ hoặc giây.")
                kept.append(p)
                continue
            at = _phrase_time(p.get("said", ""), close, p["at"])
            if at is None:
                at = _phrase_time(p.get("said", ""), right, p["at"])
            if number is None or (at is None and not _digit_values(p["text"])):
                notes.append(f"Đoạn {seg['id']}: bỏ hình minh hoạ {name} vì người trong clip không nói vậy.")
                continue
            kept.append({**p, "at": round(at if at is not None else number, 2)})
        if strict:
            kept, _ = space_out(kept, seg)
        if kept:
            seg["props"] = kept
        else:
            del seg["props"]
    return notes


def photo_path(folder: Path, prop: dict) -> Path | None:
    """File ảnh của hình minh hoạ (None: chưa có hoặc đã mất, khi đó dùng hình vẽ)."""
    name = Path(str(prop.get("image") or "").replace("\\", "/")).name
    path = folder / FOLDER / name
    return path if name and path.is_file() else None
