"""Việc tiếp theo của chủ kênh trên trang video: một câu nói việc cần làm, một dòng giải thích, một nút chính.

Giao diện chỉ vẽ theo kết quả ở đây, để mỗi lúc chủ kênh biết đúng một việc phải làm và bấm nút nào.
`do` của nút: continue (▶ chạy tiếp), approve (duyệt bảng dựng rồi chạy tiếp),
lock (chốt clip theo gợi ý của AI rồi chạy tiếp), stop, report (gói báo lỗi), open-capcut, tab:<thẻ>.
"""

from __future__ import annotations

from dclip.store import read_json
from dclip.videos import STEP_NAMES, STEPS, Video, read_state, stops_after

NUMBER = {s: i + 1 for i, s in enumerate(STEPS)}


def _btn(label: str, do: str) -> dict:
    return {"label": label, "do": do}


def _act(tone: str, step: str | None, title: str, detail: str, primary: dict, *secondary: dict) -> dict:
    return {"tone": tone, "step": step, "title": title, "detail": detail, "primary": primary,
            "secondary": list(secondary)}


def _label(step: str) -> str:
    return f"Bước {NUMBER[step]} · {STEP_NAMES[step]}"


WHAT = {
    "outline": "AI chọn hướng kể, chia chương, kiểm số liệu và ghi các ô clip cần tìm.",
    "clips": "DClip nhận clip bạn tải về, AI xem từng clip rồi bạn chốt clip nào dùng.",
    "edit": "AI xếp thứ tự clip và viết lời bình.",
    "voice": "DClip đọc lời bình thành giọng và nghe lại xem có đọc sai không.",
    "capcut": "DClip ghi bản nháp để bạn mở, chỉnh và xuất trong CapCut.",
}
RERUN_NOTE = {
    "outline": "AI viết dàn ý mới thay dàn ý này. Clip đã tải vẫn giữ. Tốn lượt AI.",
    "clips": "DClip nhận clip mới và cho AI xem các clip chưa xem. Clip AI đã xem thì không xem lại.",
    "edit": "AI viết lại toàn bộ bảng dựng và lời bình. Những chỗ bạn đã sửa tay trong bảng dựng sẽ mất. Tốn lượt AI.",
    "voice": "Chỉ đọc lại đoạn có lời vừa đổi hoặc chưa có giọng. Đoạn cũ giữ nguyên, không tính tiền lại.",
    "capcut": "Ghi bản nháp mới thay bản cũ của DClip (bản cũ vào thùng rác của kênh). Những gì bạn đã chỉnh trong bản "
              "nháp cũ sẽ phải chỉnh lại. Đóng CapCut trước.",
}


def _when(at: str) -> str:
    return f"lúc {at[11:16]} ngày {at[8:10]}/{at[5:7]}" if len(at) >= 16 else ""


def step_info(v: Video, step: str, *, running: bool = False) -> dict:
    """Khung trạng thái của một bước: đang thế nào, vì sao, và các nút đổi trạng thái hoặc chạy lại.
    `do` của nút: rerun (chạy lại từ bước này), mark:xong, mark:can-chay-lai, report."""
    st = read_state(v)["steps"][step]
    status, why, when = st["status"], str(st.get("why") or ""), _when(str(st.get("at") or ""))
    before = STEP_NAMES[STEPS[STEPS.index(step) - 1]] if step != STEPS[0] else ""
    rerun = {**_btn("↻ Chạy lại từ bước này", "rerun"), "note": RERUN_NOTE[step]}
    keep = {**_btn("✓ Giữ kết quả này, đánh dấu Xong", "mark:xong"),
            "note": "DClip không làm lại bước này nữa mà dùng kết quả đang có để đi tiếp."}
    redo = {**_btn("Đánh dấu cần làm lại", "mark:can-chay-lai"),
            "note": "Chưa chạy gì ngay. Lần bấm chạy tiếp sau, DClip sẽ làm lại bước này và các bước sau nó."}
    if status == "xong":
        label, detail, acts = "Xong", f"Đã xong {when}. Kết quả đang dùng cho các bước sau.", [rerun, redo]
    elif status == "dang-chay" and running:
        label, detail, acts = "Đang chạy", f"Bắt đầu {when}. Bạn không cần bấm gì, xem tiến độ ở Nhật ký.", []
    elif status == "dang-chay":
        label, acts = "Chạy dở", [rerun]
        detail = f"Bước này đang chạy {when} thì DClip bị tắt nên chưa xong. Bấm Chạy lại để làm tiếp."
    elif status == "loi":
        label, acts = "Lỗi", [{**rerun, "label": "↻ Thử lại"}, keep, _btn("📦 Gói báo lỗi", "report")]
        detail = f"Lỗi {when}: {st.get('error') or 'không rõ lỗi.'}"
    elif status == "can-chay-lai":
        label, acts = "Cần chạy lại", [rerun, keep]
        reason = why or (f"Bước {before} hoặc bước trước nó đã đổi sau lần làm này." if before else "Dữ liệu đã đổi.")
        detail = f"{reason} Kết quả cũ vẫn còn: chạy lại để cập nhật, hoặc giữ nguyên nếu bạn thấy vẫn đúng."
    elif status == "da-dung":
        label, acts = "Đã dừng", [rerun, keep]
        detail = f"Bạn đã bấm Tạm dừng {when}. Phần làm được đến lúc đó vẫn còn. Chạy lại để làm nốt."
    elif status == "cho-ban":
        label, acts = "Chờ bạn", [rerun]
        detail = why or "Bước này cần bạn xem rồi bấm. Việc cần làm ghi ở khung đầu trang."
    else:
        label, acts = "Chưa chạy", []
        detail = f"Chưa tới lượt. DClip làm bước này sau khi xong bước {before}." if before else "Chưa làm. Bấm nút ở khung đầu trang để bắt đầu."
    return {"status": status, "label": label, "detail": detail, "what": WHAT[step], "actions": [] if running else acts}


def _own_script(v) -> bool:
    from dclip import own

    return bool(own.read_script(v))


def _draft_name(v: Video) -> str:
    draft = str((read_json(v.path("capcut.json")) or {}).get("draft") or "")
    return draft.replace("\\", "/").rstrip("/").split("/")[-1]


def next_action(v: Video, *, running: bool = False) -> dict:
    from dclip.clips import lock_info, read_index, waiting_files
    from dclip.steps import next_step

    steps = read_state(v)["steps"]
    if running:
        step = next((s for s in STEPS if steps[s]["status"] == "dang-chay"), None) or next_step(v)
        name = _label(step) if step else "các bước"
        return _act("busy", step, f"⏳ DClip đang làm {name}…",
                    "Bạn không cần bấm gì. Xem tiến độ ở Nhật ký bên dưới; xong DClip sẽ ghi việc tiếp theo ở đây.",
                    _btn("⏸ Tạm dừng", "stop"))

    if v.posted:
        return _act("done", None, "✅ Video đã đăng, không còn việc gì phải làm",
                    "Tiêu đề, mô tả đã dùng vẫn xem lại được ở thẻ Đăng. Đánh dấu nhầm thì bấm Bỏ dấu đã đăng ở đầu trang.",
                    _btn("Xem thẻ Đăng", "tab:publish"), _btn("Xem thử trong app", "tab:preview"))

    step = next_step(v)
    if step is None:
        from dclip.preview import read_preview

        pv = read_preview(v)
        if not pv.get("ready") or pv.get("stale"):
            old = ("Bản xem thử trong app là bản cũ, ghép từ bảng dựng trước. " if pv.get("ready")
                   else "Chưa có bản xem thử trong app. ")
            return _act("done", None, "✅ Xong cả 5 bước: bản nháp đã nằm trong CapCut",
                        old + "Bấm để ghép bản xem thử mới từ bảng dựng hiện tại (vài phút, máy tự ghép, không tốn AI), "
                        "hoặc mở thẳng CapCut.",
                        _btn("🎬 Ghép bản xem thử mới", "preview"),
                        _btn("Mở CapCut", "open-capcut"), _btn("Đăng: tiêu đề & mô tả", "tab:publish"))
        bad = (pv.get("checkup") or {}).get("bad") or 0
        if bad:
            return _act("wait", None, f"⚠ Video xong, nhưng máy soát thấy {bad} chỗ nên sửa",
                        "Mở thẻ Xem thử: từng chỗ ghi rõ ở giây nào, hỏng gì và bấm nút nào để sửa. "
                        "Thấy không sao thì cứ mở CapCut làm tiếp.",
                        _btn("Xem chỗ cần sửa", "tab:preview"), _btn("Mở CapCut", "open-capcut"),
                        _btn("Đăng: tiêu đề & mô tả", "tab:publish"))
        return _act("done", None, "✅ Xong cả 5 bước: bản nháp đã nằm trong CapCut",
                    f"Mở CapCut, chọn bản nháp “{_draft_name(v) or v.id + '-dclip'}”, xem lại, chỉnh nếu cần rồi xuất video. "
                    "Tiêu đề, mô tả, thẻ để đăng YouTube nằm ở thẻ Đăng.",
                    _btn("🎬 Mở CapCut", "open-capcut"),
                    _btn("Xem thử trong app", "tab:preview"), _btn("Đăng: tiêu đề & mô tả", "tab:publish"))

    st = steps[step]
    status = st["status"]
    if status == "loi":
        return _act("error", step, f"⚠ {_label(step)} bị lỗi",
                    (st.get("error") or "Không rõ lỗi.") + " Sửa theo hướng dẫn trong lỗi (nếu có) rồi bấm thử lại.",
                    _btn(f"↻ Thử lại bước {STEP_NAMES[step]}", "continue"), _btn("Xem thẻ này", f"tab:{step}"),
                    _btn("📦 Gói báo lỗi", "report"))
    stopped = "Lần trước bạn đã dừng ở bước này. " if status == "da-dung" else ""
    redo = "Dữ liệu bước trước vừa đổi nên bước này cần làm lại. " if status == "can-chay-lai" else ""
    lead = stopped + redo
    lost = ("Đã có bản nháp cũ: ghi bản mới thì những gì bạn đã chỉnh trong CapCut ở bản cũ phải chỉnh lại. "
            if _draft_name(v) else "")

    if step == "outline" and _own_script(v):
        return _act("run", step, f"{_label(step)}: AI đọc kịch bản của bạn và lập dàn ý",
                    lead + "AI soát kịch bản (sửa lỗi, ghi lý do bằng tiếng Việt), rồi chia chương theo kịch bản và ghi "
                    "từng ô clip cần tìm kèm từ khoá. Mất vài phút.",
                    _btn("▶ AI đọc kịch bản & lập dàn ý", "continue"))

    if step == "outline":
        return _act("run", step, f"{_label(step)}: AI lập dàn ý và danh sách clip cần tìm",
                    lead + "AI chọn hướng kể, chia chương, kiểm số liệu và ghi từng ô clip cần tìm kèm từ khoá. "
                    "Mất vài phút.",
                    _btn("▶ AI viết dàn ý", "continue"))

    if step == "clips":
        new = len(waiting_files(v))
        have = len(read_index(v)["clips"])
        if new:
            return _act("run", step, f"{_label(step)}: có {new} clip mới chưa nhận",
                        lead + "Bấm để DClip nhận clip, chép lời và cho AI xem từng clip (vài phút). "
                        "Còn muốn tải thêm thì tải xong hẵng bấm.",
                        _btn(f"▶ Nhận {new} clip & AI xem", "continue"), _btn("Tải thêm clip", "tab:clips"))
        if not have:
            return _act("wait", step, f"{_label(step)}: bạn tải clip cho video",
                        "Sang thẻ Clip, mục Tìm & tải: chọn từng ô, bấm AI tìm hoặc Mở TikTok, tải clip hợp. "
                        "Tải xong quay lại đây: nút sẽ hiện số clip mới để bấm nhận.",
                        _btn("Sang thẻ Clip để tải", "tab:clips"))
        lock = lock_info(v)
        if lock["ready"]:
            clips = {c["id"]: c for c in read_index(v)["clips"] if c["status"] == "da-xem" and not c.get("skip")}
            bad = [clips[k] for k in lock["bad"]]
            keep = len(clips) - len(bad)
            tail = " Chốt xong AI mới viết lời, đọc giọng."
            if not bad:
                return _act("wait", step, f"{_label(step)}: bạn chốt {keep} clip",
                            "AI đã xem hết và không thấy clip nào lạc. Muốn bỏ hay tải thêm clip thì làm ở thẻ Clip trước." + tail,
                            _btn(f"✓ Chốt {keep} clip & làm tiếp", "lock"), _btn("Xem từng clip", "tab:clips"))
            why = "; ".join(f"{c['id']} {c.get('handle') or ''}".strip() + f" ({(c.get('vi_why') or 'lạc đề').rstrip('.')})"
                            for c in bad)
            follow = [_btn(f"✓ Chốt theo AI: dùng {keep}, bỏ {len(bad)}", "lock")] if keep else []
            return _act("wait", step, f"{_label(step)}: bạn chốt clip, có {len(bad)} clip nên cân nhắc bỏ",
                        f"AI thấy không hợp: {why}." + tail, _btn("Xem & chốt clip", "tab:clips"), *follow)
        return _act("run", step, f"{_label(step)}: nhận lại clip",
                    lead + (st.get("why") or "DClip đọc lại thư mục clip và cho AI xem clip chưa xem."),
                    _btn("▶ Nhận clip & chạy tiếp", "continue"), _btn("Xem thẻ Clip", "tab:clips"))

    if step == "edit":
        if status == "cho-ban":
            return _act("wait", step, f"{_label(step)}: bạn duyệt bảng dựng",
                        "Xem bảng dựng ở thẻ Bảng dựng: thứ tự clip, đoạn cắt, lời bình. Sửa nếu cần và bấm 💾 Lưu. "
                        "Ổn rồi thì bấm Duyệt: DClip làm giọng và ghi bản nháp CapCut (đóng CapCut trước).",
                        _btn("✓ Duyệt & làm tiếp", "approve"), _btn("Xem bảng dựng", "tab:edit"))
        after = " Xong sẽ dừng để bạn duyệt." if stops_after(v, "edit") else ""
        return _act("run", step, f"{_label(step)}: AI xếp clip và lời bình",
                    lead + "AI viết bảng dựng từ các clip dùng được (vài phút)." + after,
                    _btn("▶ AI viết bảng dựng", "continue"))

    if step == "voice":
        if status == "cho-ban":
            return _act("wait", step, f"{_label(step)}: bạn tải file giọng",
                        st.get("why") or "Tải file giọng cho các đoạn còn thiếu ở thẻ Giọng.",
                        _btn("Sang thẻ Giọng", "tab:voice"), _btn("▶ Đã tải đủ, chạy tiếp", "continue"))
        return _act("run", step, f"{_label(step)}: làm giọng đọc và bản nháp CapCut",
                    lead + lost + "DClip đọc lời bình rồi ghi bản nháp CapCut. Đóng CapCut trước khi bấm.",
                    _btn("▶ Làm giọng & CapCut", "continue"))

    # capcut
    if status == "cho-ban":
        return _act("wait", step, "Đóng CapCut để DClip ghi bản nháp",
                    "DClip không ghi bản nháp khi CapCut đang mở (CapCut sẽ ghi đè mất). Đóng hẳn CapCut rồi bấm nút.",
                    _btn("▶ Đã đóng CapCut, ghi bản nháp", "continue"))
    return _act("run", step, f"{_label(step)}: ghi bản nháp CapCut",
                lead + lost + "DClip vẽ chữ, xếp dòng thời gian và ghi bản nháp. Đóng CapCut trước khi bấm.",
                _btn("▶ Ghi bản nháp CapCut", "continue"))
