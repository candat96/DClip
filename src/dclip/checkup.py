"""🩺 Soát video: sau khi ghép bản xem thử, máy tự dò chỗ hỏng và ghi việc chủ kênh cần làm, bằng tiếng Việt.

Không tốn AI. Mỗi mục: `level` (loi = nên sửa, xem = nên xem lại, capcut = làm tay trong CapCut), `text`, `fix`,
`seg` (đoạn), `at` (giây trong video), `tab` (thẻ để sửa), `do` = "trim" khi app tự cắt được.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

from dclip import media, music, sources
from dclip.errors import UserError
from dclip.store import read_json, write_json_atomic
from dclip.videos import Video

Log = Callable[[str], None]
FILE = "soat.json"
LEVELS = ["loi", "xem", "capcut"]
BLACK_MIN = 0.3  # giây màn hình đen thì báo
MIDDLE = 0.4  # giây: khúc đen cách cả hai đầu đoạn hơn mức này là nằm giữa clip
OPENING_TALK_MAX = 12.0  # giây lời bình và thẻ chữ tối đa giữa các clip mở đầu và clip đầu tiên phát đủ
SILENCE_MIN = 2.5  # giây im hẳn thì báo (thẻ chương cố ý im, không tính)
OLD_DAYS = 365  # clip đăng lâu hơn mức này phải nói rõ năm
PRIVACY = {"child_face": "mặt trẻ em", "plate": "biển số xe", "address": "địa chỉ nhà", "phone": "số điện thoại",
           "name_badge": "bảng tên", "person_name": "tên người trên hình"}


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}:{s % 60:02d}"


def _who(c: dict) -> str:
    return f"{c['id']} {c.get('handle') or ''}".strip()


def _clip_of(seg: dict) -> str:
    """Clip đang hiện trên màn hình ở đoạn này (clip, dừng hình hoặc clip nền)."""
    if seg["kind"] == "clip":
        return seg["clip"]
    if seg["kind"] == "narration" and seg.get("visual") in ("freeze", "broll"):
        return str((seg.get(seg["visual"]) or {}).get("clip") or "")
    return ""


def run_checkup(v: Video, *, log: Log, movie: Path | None = None, today: date | None = None) -> dict:
    """Soát bảng dựng, giọng, clip và (nếu có `movie`) chính file video đã ghép. Ghi soat.json."""
    from dclip.clips import read_index
    from dclip.edit import read_edit, starts
    from dclip.fetch import source_for
    from dclip.voice import read_voice_index

    today = today or date.today()
    segs = read_edit(v)["segments"]
    voice = read_voice_index(v)
    clips = {c["id"]: c for c in read_index(v)["clips"]}
    at = starts({"segments": segs}, voice)
    ends = {s["id"]: at[n["id"]] if n else at["end"] for s, n in zip(segs, [*segs[1:], None])}
    items: list[dict] = []

    def add(level: str, text: str, fix: str, *, seg: str = "", when: float | None = None, tab: str = "", do: str = "") -> None:
        items.append({"level": level, "text": text, "fix": fix, "seg": seg,
                      "at": round(when, 2) if when is not None else None, "tab": tab, "do": do})

    def seg_at(t: float) -> dict | None:
        return next((s for s in segs if at[s["id"]] <= t < ends[s["id"]]), None)

    if movie is not None:
        for a, b in media.black_spans(movie, BLACK_MIN):
            s = seg_at((a + b) / 2)
            cut = bool(s and s["kind"] == "clip")
            where = f", đoạn {s['id']}" + (f" (clip {_who(clips[s['clip']])})" if cut and s["clip"] in clips else "") if s else ""
            if cut and a > at[s["id"]] + MIDDLE and b < ends[s["id"]] - MIDDLE:  # nút ✂ chỉ cắt được đầu và cuối
                add("xem", f"Màn hình đen {b - a:.1f} giây ở {clock(a)}, giữa đoạn {s['id']} (clip {_who(clips.get(s['clip'], {'id': s['clip']}))}).",
                    "Thường là chủ clip cố ý tắt màn hình, để nguyên được. Không thích thì cắt bỏ khúc đen trong CapCut.",
                    seg=s["id"], when=a, tab="edit")
                continue
            add("loi", f"Màn hình đen {b - a:.1f} giây ở {clock(a)}{where}.",
                "Bấm ✂ Tự cắt chỗ đen, chỗ im rồi ghép lại bản xem thử." if cut
                else "Sang thẻ Bảng dựng, đổi kiểu hình của đoạn này.",
                seg=s["id"] if s else "", when=a, tab="edit", do="trim" if cut else "")
        for a, b in media.silent_spans(movie, SILENCE_MIN):
            if any(s["kind"] == "chapter" and at[s["id"]] < b and ends[s["id"]] > a for s in segs):
                continue  # thẻ chương cố ý không có tiếng
            s = seg_at((a + b) / 2)
            c = clips.get(s["clip"]) if s and s["kind"] == "clip" else None
            if c is not None and (not c.get("has_audio") or music.sound(v.folder, c)[1]):
                continue  # clip tắt tiếng vì nhạc đã có mục báo riêng
            add("xem", f"Im lặng {b - a:.1f} giây ở {clock(a)}" + (f", đoạn {s['id']}" if s else "")
                + (f" (clip {_who(c)})" if c else "") + ".",
                "Nghe thử chỗ này. Thấy hụt thì " + ("bấm ✂ Tự cắt chỗ đen, chỗ im, hoặc " if c else "")
                + "thêm nhạc nền trong CapCut.",
                seg=s["id"] if s else "", when=a, tab="edit", do="trim" if c else "")

    full = next((i for i, s in enumerate(segs) if s["kind"] == "clip" and not s.get("hook")), 0)
    first = full
    while first and segs[first - 1]["kind"] != "clip":
        first -= 1
    if first < full:
        a, b = at[segs[first]["id"]], at[segs[full]["id"]]
        if b - a > OPENING_TALK_MAX:
            add("loi", f"Mở đầu chậm: từ {clock(a)} đến {clock(b)} chỉ có lời bình và thẻ chữ, chưa vào clip nào.",
                "Người xem hay thoát ở đây. Sang thẻ Bảng dựng, chỉ giữ một câu ngắn trước clip đầu tiên; số liệu và thẻ "
                "chương thì bỏ hoặc chuyển ra sau clip đó.", seg=segs[first]["id"], when=a, tab="edit")

    for s in segs:
        if s["kind"] != "narration":
            continue
        bad = str((voice["items"].get(s["id"]) or {}).get("check") or "")
        if bad:
            add("xem" if bad.startswith("Có đoạn im lặng") else "loi", f"Giọng đọc đoạn {s['id']} ({clock(at[s['id']])}) chưa ổn: {bad}",
                "Sang thẻ Giọng, nghe thử đoạn này rồi bấm 🔁 Đọc lại hoặc ✏ Sửa lời.", seg=s["id"], when=at[s["id"]], tab="voice")

    shown: dict[str, list[dict]] = {}
    for s in segs:
        if _clip_of(s) in clips:
            shown.setdefault(_clip_of(s), []).append(s)
    for cid, used in shown.items():
        c, first = clips[cid], used[0]
        posted = sources.posted_on(c)
        if posted and (today - posted).days > OLD_DAYS:
            near: list[str] = []
            for i, s in enumerate(segs):
                if _clip_of(s) == cid:
                    near += [str(x.get(k) or "") for x in segs[max(0, i - 1):i + 2] for k in ("text", "label")]
            years = {posted.year, (posted - timedelta(days=45)).year}  # quay cuối năm, đăng đầu năm sau
            if not years & {int(y) for y in re.findall(r"\b20\d\d\b", " ".join(near))}:
                add("xem", f"Clip {_who(c)} đăng từ {posted.month}/{posted.year} nhưng video không nói năm "
                    f"(đoạn {first['id']}, {clock(at[first['id']])}).",
                    f"Người xem dễ tưởng là chuyện bây giờ. Sang thẻ Bảng dựng, thêm {posted.year} vào nhãn của đoạn.",
                    seg=first["id"], when=at[first["id"]], tab="edit")
        if not c.get("handle"):
            add("xem", f"Clip {cid} chưa có @tên chính chủ (đoạn {first['id']}, {clock(at[first['id']])}).",
                "Sang thẻ Clip, gõ @tên vào ô dưới mã clip.", seg=first["id"], when=at[first["id"]], tab="clips")
        song = str(source_for(v, str(c.get("file") or "")).get("music") or "")
        heard = [s for s in used if s["kind"] == "clip"]  # chỗ khác clip chỉ có hình, không có tiếng
        m, how = c.get("music") or {}, music.treatment(c)
        named = f" “{song}”" if song else ""
        spots = ", ".join(f"{clock(at[s['id']])} đến {clock(ends[s['id']])}" for s in heard)
        if heard and c.get("has_audio") and music.sound(v.folder, c)[1]:
            add("xem", f"Đã tắt tiếng clip {_who(c)}" + (f" vì có nhạc{named}" if c.get("sound") != "tat" else " theo ý bạn")
                + f": {spots}. Đoạn này không nghe thấy gì.",
                (f"{m['why']} " if m.get("why") else "") + "Nên đổi sang clip khác hoặc dùng clip này làm hình nền dưới lời bình "
                "ở thẻ Bảng dựng. Muốn nghe bản đã tách nhạc thì sang thẻ Clip.", seg=heard[0]["id"], when=at[heard[0]["id"]], tab="clips")
        elif heard and how == "tach":
            add("xem", f"Đã tách nhạc{named} khỏi clip {_who(c)}, chỉ giữ giọng nói: {spots}.",
                "Nghe thử đoạn này. Còn nghe thấy nhạc hoặc giọng bị méo thì sang thẻ Clip, chọn Tắt tiếng.",
                seg=heard[0]["id"], when=at[heard[0]["id"]], tab="clips")
        elif heard and m.get("retry"):
            add("xem", f"Chưa kiểm được nhạc trong clip {_who(c)}: {spots}.",
                f"{m.get('why') or ''} Nghe thử đoạn này; có nhạc thì sang thẻ Clip, chọn Tắt tiếng.".strip(),
                seg=heard[0]["id"], when=at[heard[0]["id"]], tab="clips")
        elif heard and (song or m.get("state") in ("tach", "tat")):  # chủ kênh chọn giữ tiếng gốc
            add("capcut", f"Clip {_who(c)} có nhạc nền{named}: {spots}" + ". YouTube dễ báo bản quyền.",
                "Trong CapCut: bấm vào đoạn đó, mở mục Âm thanh, bật tách giọng nói (Isolate voice) để giữ lời và bỏ nhạc. "
                "Đăng rồi mới bị báo thì vào YouTube Studio, mục Bản quyền, chọn Tắt tiếng bài hát.",
                seg=heard[0]["id"], when=at[heard[0]["id"]])
        hide = [PRIVACY.get(p, p) for p in c.get("privacy") or []]
        if hide:
            spans: list[list[float]] = []
            for s in used:
                if spans and at[s["id"]] - spans[-1][1] < 0.5:
                    spans[-1][1] = ends[s["id"]]
                else:
                    spans.append([at[s["id"]], ends[s["id"]]])
            add("capcut", f"Che {', '.join(hide)} trong clip {_who(c)}: "
                + ", ".join(f"{clock(a)} đến {clock(b)}" for a, b in spans) + ".",
                "Trong CapCut: thêm hiệu ứng làm mờ hoặc nhãn dán đè lên chỗ đó.", seg=first["id"], when=spans[0][0])

    items.sort(key=lambda i: (LEVELS.index(i["level"]), i["at"] or 0))
    out = {"made_at": datetime.now().isoformat(timespec="seconds"), "items": items}
    write_json_atomic(v.path(FILE), out)
    n = {k: sum(i["level"] == k for i in items) for k in LEVELS}
    log(f"Soát video: {n['loi']} chỗ nên sửa, {n['xem']} chỗ nên xem lại, {n['capcut']} việc làm tay trong CapCut."
        if items else "Soát video: không thấy chỗ nào hỏng.")
    return out


def read_checkup(v: Video) -> dict | None:
    """Kết quả soát gần nhất; `bad` = số chỗ nên sửa trước khi đăng."""
    data = read_json(v.path(FILE))
    return {**data, "bad": sum(i.get("level") == "loi" for i in data["items"])} if data else None


def after_preview(v: Video, movie: Path, *, log: Log) -> None:
    """Soát sau khi ghép xong. Soát hỏng thì chỉ ghi nhật ký, bản xem thử vẫn dùng được."""
    try:
        log("Máy đang soát lại video: màn hình đen, chỗ im, giọng, clip cũ…")
        run_checkup(v, log=log, movie=movie)
    except UserError as exc:
        v.path(FILE).unlink(missing_ok=True)
        log(f"Chưa soát được video: {exc}")
