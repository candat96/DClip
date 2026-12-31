// Thẻ Bảng dựng: thanh tổng, danh sách đoạn (kéo đổi thứ tự, sửa, thêm, xoá), AI viết lại, Lưu, Duyệt & chạy tiếp.
import { act, add, api, fmtNum, fmtTime, h, toast } from "../app.js";
import { LOOKS, lookOf } from "../looks.js";

const KIND_NAMES = { clip: "Clip", narration: "Lời bình", chapter: "Chương" };
const VISUAL_NAMES = { freeze: "Dừng hình clip", kinetic: "Chữ động", article: "Thẻ bài báo", number: "Một con số lớn", quote: "Khung trích dẫn", broll: "Clip khác chạy không tiếng" };
const STEP = 0.5;
const PROPS_MOST = 3;
const NOTES_MOST = 3;
const ICONS = ["💵", "💳", "🧾", "🏠", "🚗", "🏥", "💡", "🛒", "🎂", "🍔", "⛽", "📱", "🎓", "⚖", "📄", "📬", "🔑", "📈", "📉", "⏰"];

export async function render(el, ctx) {
  const [edit, clipData, outline, stats, own] = await Promise.all([
    act(() => api("GET", `${ctx.base}/edit`)),
    act(() => api("GET", `${ctx.base}/clips`)),
    act(() => api("GET", `${ctx.base}/outline`)),
    api("GET", `${ctx.base}/edit/stats`).catch(() => null),
    api("GET", `${ctx.base}/own`).catch(() => null),
  ]);
  const locked = !!own?.locked;
  const look = lookOf(ctx.data.video);
  const modern = look === "ghi-chu-ben";
  if (edit === undefined) return;
  if (!edit) {
    add(el, h("p", { class: "muted" }, "Chưa có bảng dựng. Nhận clip xong thì bấm ▶ Chạy tiếp để AI dựng."));
    return;
  }
  const clips = Object.fromEntries((clipData?.clips || []).filter((c) => c.status === "da-xem" && !c.skip).map((c) => [c.id, c]));
  const facts = [];
  for (const c of outline?.chapters || []) for (const f of c.facts || []) facts.push(f);

  let segs = structuredClone(edit.segments);
  let warnings = edit.warnings || [];
  let reviewed = Object.fromEntries((edit.review || []).map((r) => [r.id, r]));
  let dirty = false;
  let version = Date.now();
  const waiting = ctx.data.state.steps.edit.status === "cho-ban";

  const statBar = h("div", { class: "stats card" });
  const warnBox = h("div");
  const list = h("div");
  const dirtyMark = h("span", { class: "dirty" });

  const markDirty = () => { dirty = true; ctx.setDirty(true); dirtyMark.textContent = "● Chưa lưu"; };
  const clean = () => { dirty = false; ctx.setDirty(false); dirtyMark.textContent = ""; };

  function drawStats(s) {
    if (!s) { statBar.replaceChildren(h("span", { class: "muted" }, "Chưa tính được tổng.")); return; }
    const share = Math.round((s.clip_share || 0) * 100);
    statBar.replaceChildren(
      stat(fmtTime(s.total_s), "Tổng thời lượng (ước tính)"),
      stat(`${share}% / ${100 - share}%`, "Clip / lời bình + chương"),
      stat(String(s.segments), "Số đoạn"),
      stat(String(s.missing_handles || 0), "Clip chưa có @tên", s.missing_handles ? "var(--warn)" : ""),
      stat(String(s.unchecked_facts || 0), "Số liệu chưa kiểm", s.unchecked_facts ? "var(--warn)" : ""));
  }

  function drawWarnings() {
    warnBox.replaceChildren(warnings.length ? h("ul", { class: "warn-list" }, warnings.map((w) => h("li", {}, w))) : "");
  }

  function drawList() {
    list.replaceChildren(...segs.map((s, i) => segCard(s, i)),
      h("div", { class: "row", style: { marginTop: ".6rem" } }, h("span", { class: "muted" }, "Thêm đoạn ở cuối:"),
        addButtons(segs.length)));
  }

  function addButtons(at) {
    const first = Object.keys(clips)[0] || "";
    const add = (seg) => { segs.splice(at, 0, seg); markDirty(); drawList(); };
    return [
      h("button", { class: "small", disabled: !first, onclick: () => add({ id: "", kind: "clip", clip: first, in: 0, out: Math.min(5, clips[first]?.duration || 5), hook: false, captions: !clips[first]?.has_captions, label: "", fixes: [] }) }, "＋ Clip"),
      locked ? null : h("button", { class: "small", onclick: () => add({ id: "", kind: "narration", text: "", visual: "kinetic", label: "" }) }, "＋ Lời bình"),
      h("button", { class: "small", onclick: () => add({ id: "", kind: "chapter", number: segs.filter((x) => x.kind === "chapter").length + 1, title: "" }) }, "＋ Chương"),
    ];
  }

  // ----- kéo đổi thứ tự (sự kiện con trỏ: chạy với chuột, bút, cảm ứng) -----
  function startDrag(e, from, card) {
    if (e.button !== 0) return;
    e.preventDefault();
    const handle = e.currentTarget;
    handle.setPointerCapture(e.pointerId);
    card.classList.add("dragging");
    let target = null;
    const cards = () => [...list.querySelectorAll(".seg")];
    const onMove = (ev) => {
      const over = document.elementsFromPoint(ev.clientX, ev.clientY).find((x) => x.classList && x.classList.contains("seg"));
      for (const c of cards()) c.classList.remove("drop-before");
      target = over ? cards().indexOf(over) : null;
      if (over && target !== from) over.classList.add("drop-before");
    };
    const onUp = () => {
      handle.removeEventListener("pointermove", onMove);
      handle.removeEventListener("pointerup", onUp);
      handle.removeEventListener("pointercancel", onUp);
      card.classList.remove("dragging");
      for (const c of cards()) c.classList.remove("drop-before");
      if (target === null || target < 0 || target === from) return;
      const [moved] = segs.splice(from, 1);
      segs.splice(from < target ? target - 1 : target, 0, moved);
      markDirty();
      drawList();
    };
    handle.addEventListener("pointermove", onMove);
    handle.addEventListener("pointerup", onUp);
    handle.addEventListener("pointercancel", onUp);
  }

  function move(i, d) {
    const j = i + d;
    if (j < 0 || j >= segs.length) return;
    [segs[i], segs[j]] = [segs[j], segs[i]];
    markDirty();
    drawList();
  }

  function segCard(s, i) {
    const handle = h("div", { class: "handle", title: "Kéo để đổi thứ tự (thả lên đoạn nào thì chèn trước đoạn đó)" }, "⠿");
    const body = h("div", { class: "body" });
    const card = h("div", { class: `seg ${s.kind}` }, handle, body);
    handle.addEventListener("pointerdown", (e) => startDrag(e, i, card));
    const set = (k, v) => { s[k] = v; markDirty(); };

    body.append(h("div", { class: "head" },
      h("span", { class: "kind" }, `${i + 1}. ${KIND_NAMES[s.kind] || s.kind}`),
      h("span", { class: "muted small" }, s.id || "mới"),
      s.kind === "clip" ? h("span", { class: "muted small" }, `${fmtNum((s.out || 0) - (s.in || 0))} giây`) : null,
      h("span", { class: "grow" }),
      h("button", { class: "small ghost", title: "Lên", onclick: () => move(i, -1), disabled: i === 0 }, "↑"),
      h("button", { class: "small ghost", title: "Xuống", onclick: () => move(i, 1), disabled: i === segs.length - 1 }, "↓"),
      h("button", { class: "small danger", onclick: () => { segs.splice(i, 1); markDirty(); drawList(); } }, "Xoá")));

    if (s.kind === "clip") body.append(clipEditor(s, set));
    else if (s.kind === "narration") body.append(narrationEditor(s, set));
    else body.append(chapterEditor(s, set));
    const r = s.kind === "narration" && reviewed[s.id];
    if (r) body.append(h("div", { class: "review-note", title: `Trước khi soát: ${r.before}` }, `🔍 AI soát đã sửa: ${r.reason}`));
    if (s.kind !== "clip") body.append(rewriteBox(s, i));
    return card;
  }

  function clipEditor(s, set) {
    const c = clips[s.clip];
    const player = h("video", { src: c ? `${ctx.base}/media/${s.clip}` : "", controls: true, preload: "metadata" });
    const toIn = () => { if (player.readyState) player.currentTime = s.in || 0; };
    player.addEventListener("loadedmetadata", toIn);
    player.addEventListener("play", () => { if (player.currentTime < (s.in || 0) || player.currentTime >= s.out) player.currentTime = s.in || 0; });
    player.addEventListener("timeupdate", () => { if (player.currentTime >= s.out) player.pause(); });
    const timeBox = (key) => {
      const input = h("input", { type: "number", step: "0.1", min: "0", value: s[key], "aria-label": key === "in" ? "Giây vào" : "Giây ra" });
      const apply = (v) => {
        const max = c ? c.duration : 9999;
        v = Math.round(Math.min(max, Math.max(0, v)) * 10) / 10;
        input.value = v; set(key, v); if (key === "in") toIn();
        dur.textContent = `${fmtNum(s.out - s.in)} giây`;
      };
      input.addEventListener("change", () => apply(parseFloat(input.value) || 0));
      return h("div", { class: "timebox" }, h("span", { class: "small muted" }, key === "in" ? "Vào" : "Ra"),
        h("button", { class: "small", onclick: () => apply((s[key] || 0) - STEP) }, "−0,5"), input,
        h("button", { class: "small", onclick: () => apply((s[key] || 0) + STEP) }, "+0,5"));
    };
    const dur = h("span", { class: "small muted" }, `${fmtNum(s.out - s.in)} giây`);
    const pick = h("select", { "aria-label": "Clip", onchange: (e) => { set("clip", e.target.value); player.src = `${ctx.base}/media/${e.target.value}`; } },
      Object.values(clips).map((x) => h("option", { value: x.id }, `${x.id} · ${fmtNum(x.duration)}s · ${(x.summary || "").slice(0, 50)}`)));
    pick.value = s.clip;
    return h("div", { class: "seg-cols" }, player,
      h("div", { class: "stack" },
        c ? null : h("p", { style: { color: "var(--err)" } }, `Clip ${s.clip} không dùng được nữa. Chọn clip khác.`),
        pick,
        h("div", { class: "row" }, timeBox("in"), timeBox("out"), dur),
        h("label", {}, h("span", {}, "Nhãn bối cảnh (tuỳ chọn)"),
          h("input", { type: "text", value: s.label || "", placeholder: "Walmart · Texas", oninput: (e) => set("label", e.target.value) })),
        h("label", { class: "inline" }, h("input", { type: "checkbox", checked: !!s.hook, onchange: (e) => set("hook", e.target.checked) }), "Đoạn mở đầu"),
        h("label", { class: "inline" }, h("input", { type: "checkbox", checked: s.captions !== false, onchange: (e) => set("captions", e.target.checked) }),
          "Thêm phụ đề", c?.has_captions ? h("span", { class: "small muted" }, " (clip đã có chữ in sẵn)") : null),
        ...(modern ? [notesEditor(s, c)] : [pullQuote(s, c), propsEditor(s, c)]),
        c ? h("p", { class: "small muted" }, `@tên: ${c.handle || "chưa có"}`) : null,
        (s.fixes || []).length ? h("p", { class: "small muted" }, "Sửa phụ đề: ", s.fixes.map((f) => `${f.from} → ${f.to}`).join("; ")) : null));
  }

  // Kiểu Ghi chú bên: 1–3 ý tóm tắt đứng cạnh clip.
  function notesEditor(s, c) {
    if (c && c.height <= c.width) return h("p", { class: "small muted" }, "Clip ngang chạy tràn màn hình, không có tóm tắt bên cạnh.");
    const box = h("div", { class: "stack" });
    const draw = () => {
      const items = s.summary || [];
      box.replaceChildren(
        h("div", { class: "row" }, h("b", {}, `Tóm tắt cạnh clip (${items.length}/${NOTES_MOST})`),
          h("button", { class: "small", disabled: items.length >= NOTES_MOST, onclick: () => {
            const last = items.length ? items[items.length - 1].at + 4 : (s.in || 0) + 0.5;
            s.summary = [...items, { text: "", at: Math.round(Math.min(last, Math.max(s.in || 0, s.out - 1.5)) * 10) / 10 }];
            markDirty(); draw();
          } }, "+ Thêm ý")),
        h("p", { class: "small muted" }, "Vài từ tiếng Anh, tóm ý người đó nói. Đặt từ khoá giữa hai dấu * để gạch chân: Same cart, *$40 more*."),
        ...items.map((p, i) => h("div", { class: "row note-row" },
          h("input", { type: "text", class: "grow", maxlength: 100, value: p.text, placeholder: "She paid *$117* for four plates", "aria-label": `Ý ${i + 1}`,
            oninput: (e) => { p.text = e.target.value; markDirty(); } }),
          h("label", { class: "inline small muted" }, "giây ", h("input", { type: "number", step: "0.1", min: "0", value: p.at, style: { width: "5.5rem" },
            "aria-label": `Ý ${i + 1} hiện ở giây`, onchange: (e) => { p.at = parseFloat(e.target.value) || 0; markDirty(); } })),
          h("button", { class: "small", "aria-label": `Xoá ý ${i + 1}`, onclick: () => {
            s.summary.splice(i, 1);
            if (!s.summary.length) delete s.summary;
            markDirty(); draw();
          } }, "🗑"))),
        s.id && (items.length || s.pull_quote) ? preview(s) : "",
        !items.length && s.pull_quote ? h("p", { class: "small muted" }, "Chưa có tóm tắt nên đang hiện câu trích lời cũ.") : "");
    };
    draw();
    return box;
  }

  function pullQuote(s, c) {
    if (c && c.height <= c.width) return null;
    const box = h("div", { class: "stack" });
    const draw = () => {
      box.replaceChildren();
      const on = h("input", { type: "checkbox", checked: !!s.pull_quote, onchange: (e) => {
        s.pull_quote = e.target.checked ? { text: "", start: s.in, end: s.out } : undefined;
        if (!e.target.checked) delete s.pull_quote;
        markDirty(); draw();
      } });
      box.append(h("label", { class: "inline" }, on, "Thẻ trích lời cạnh clip (clip dời sang phải)"));
      if (!s.pull_quote) return;
      const num = (key) => h("input", { type: "number", step: "0.1", min: "0", value: s.pull_quote[key], style: { width: "6rem" },
        onchange: (e) => { s.pull_quote[key] = parseFloat(e.target.value) || 0; markDirty(); } });
      box.append(h("input", { type: "text", value: s.pull_quote.text, placeholder: "Câu người trong clip nói, chép đúng lời", style: { width: "100%" },
        "aria-label": "Câu trích", oninput: (e) => { s.pull_quote.text = e.target.value; markDirty(); } }),
        h("div", { class: "row" }, h("label", {}, h("span", {}, "Từ giây"), num("start")), h("label", {}, h("span", {}, "Đến giây"), num("end"))));
    };
    draw();
    return box;
  }

  // Hình minh hoạ chữ nổi: ảnh thật + con số, hiện đúng lúc người trong clip nói tới.
  function propsEditor(s, c) {
    if (c && c.height <= c.width) return null;
    const box = h("div", { class: "stack" });
    const draw = () => {
      const items = s.props || [];
      box.replaceChildren(h("div", { class: "row" },
        h("b", {}, `Hình minh hoạ (${items.length}/${PROPS_MOST})`),
        h("button", { class: "small", disabled: items.length >= PROPS_MOST, onclick: () => {
          s.props = [...items, { icon: "💵", photo: "", text: "", note: "", at: Math.round((s.in + 1) * 10) / 10, seconds: 3 }];
          markDirty(); draw();
        } }, "+ Thêm hình")),
      h("p", { class: "small muted" }, "Ảnh và con số hiện bên trái clip đúng lúc người ta nói tới."),
      ...items.map((p, i) => propCard(s, p, () => {
        s.props.splice(i, 1);
        if (!s.props.length) delete s.props;
        markDirty(); draw();
      })));
    };
    draw();
    return box;
  }

  function propCard(s, p, remove) {
    const img = h("img", { alt: "Xem trước hình minh hoạ" });
    let timer;
    const show = () => {
      const q = new URLSearchParams({ icon: p.icon || "", text: p.text || "", note: p.note || "", image: p.image || "" });
      img.src = `${ctx.base}/prop.png?${q}`;
    };
    const changed = () => { markDirty(); clearTimeout(timer); timer = setTimeout(show, 400); };
    const text = (key, label, max, hint) => h("label", {}, h("span", {}, label),
      h("input", { type: "text", maxlength: max, value: p[key] || "", placeholder: hint, oninput: (e) => { p[key] = e.target.value; changed(); } }));
    const num = (key, label, min) => h("label", {}, h("span", {}, label),
      h("input", { type: "number", step: "0.1", min, value: p[key], style: { width: "5.5rem" },
        onchange: (e) => { p[key] = parseFloat(e.target.value) || 0; markDirty(); } }));
    const credit = h("p", { class: "small muted" });
    const noPhoto = h("button", { class: "small", onclick: () => { delete p.image; delete p.credit; drawCredit(); changed(); } }, "Bỏ ảnh");
    const drawCredit = () => { noPhoto.hidden = !p.image; credit.textContent = p.image ? (p.credit ? `Ảnh Pixabay: ${p.credit}` : "Ảnh từ máy bạn") : "Đang dùng hình vẽ, chưa có ảnh thật."; };
    const use = (out) => { p.image = out.image; p.credit = out.credit; drawCredit(); found.replaceChildren(); changed(); };
    const found = h("div", { class: "photo-grid" });
    const query = h("input", { type: "text", value: p.photo || "", maxlength: 100, placeholder: "Từ khoá tiếng Anh: birthday cake", "aria-label": "Từ khoá tìm ảnh",
      oninput: (e) => { p.photo = e.target.value; markDirty(); }, onkeydown: (e) => { if (e.key === "Enter") find(); } });
    const btn = h("button", { class: "small", onclick: () => find() }, "🔍 Tìm ảnh");
    const find = async () => {
      btn.disabled = true; btn.textContent = "Đang tìm…";
      const q = query.value;
      const hits = await act(() => api("GET", `${ctx.base}/photos?${new URLSearchParams({ q })}`));
      btn.disabled = false; btn.textContent = "🔍 Tìm ảnh";
      if (!hits) return;
      found.replaceChildren(...(hits.length ? [h("p", { class: "small muted" }, "Ảnh từ Pixabay, bấm ảnh để dùng:"),
        ...hits.map((x) => h("button", { class: "photo", title: `Pixabay · ${x.user}`, onclick: async () => {
          const out = await act(() => api("POST", `${ctx.base}/photos`, { q, id: x.id }));
          if (out) use(out);
        } }, h("img", { src: x.thumb, alt: `Ảnh Pixabay của ${x.user}` })))] : [h("p", { class: "small muted" }, "Không có ảnh nào. Thử từ khoá khác, bằng tiếng Anh.")]));
    };
    const file = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp", hidden: true, onchange: async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      const form = new FormData();
      form.append("file", f, f.name);
      e.target.value = "";
      const out = await act(() => api("POST", `${ctx.base}/photos/upload`, form));
      if (out) use(out);
    } });
    const icon = h("select", { "aria-label": "Hình vẽ dự phòng", onchange: (e) => { p.icon = e.target.value; changed(); } },
      [...new Set([p.icon || "", "", ...ICONS])].map((x) => h("option", { value: x }, x || "không")));
    icon.value = p.icon || "";
    show(); drawCredit();
    return h("div", { class: "prop-card" }, h("div", { class: "prop-look" }, img),
      h("div", { class: "stack" },
        h("div", { class: "row" }, text("text", "Chữ to", 18, "+30%"), text("note", "Dòng nhỏ", 28, "birthday cake")),
        h("div", { class: "row" }, num("at", "Hiện ở giây (của clip)", s.in), num("seconds", "Trong mấy giây", 1), h("label", {}, h("span", {}, "Hình vẽ dự phòng"), icon)),
        h("div", { class: "row" }, query, btn, h("label", { class: "btn small" }, "📁 Ảnh từ máy", file),
          noPhoto,
          h("button", { class: "small", onclick: remove }, "🗑 Xoá hình này")),
        credit, found));
  }

  async function fillPhotos() {
    if (dirty && !(await save())) return;
    fillBtn.disabled = true; fillBtn.textContent = "Đang tìm ảnh…";
    const out = await act(() => api("POST", `${ctx.base}/photos/fill`));
    fillBtn.disabled = false; fillBtn.textContent = "🖼 Tìm ảnh thật";
    if (!out) return;
    load(out.edit);
    toast(out.notes.length ? "Còn hình chưa có ảnh thật, lý do ghi ở phần cảnh báo." : "Mọi hình minh hoạ đã có ảnh thật.", out.notes.length ? "info" : "ok");
  }

  function preview(s) {
    if (!s.id) return h("p", { class: "small muted" }, "Lưu để xem hình.");
    return h("img", { class: "preview", src: `${ctx.base}/edit/${s.id}/preview.png?v=${version}`, alt: "Xem trước hình",
      onerror: (e) => e.target.replaceWith(h("p", { class: "small muted" }, "Không vẽ được hình xem trước.")) });
  }

  function narrationEditor(s, set) {
    const extra = h("div", { class: "stack" });
    const drawExtra = () => {
      extra.replaceChildren();
      if (["article", "quote", "number"].includes(s.visual)) {
        const pick = h("select", { "aria-label": "Số liệu", onchange: (e) => set("fact", e.target.value) },
          h("option", { value: "" }, "— chọn số liệu —"),
          facts.map((f) => h("option", { value: f.id }, `${f.id} · ${f.check === "da-kiem" || f.keep ? "" : "(chưa dùng được) "}${f.claim.slice(0, 70)}`)));
        pick.value = s.fact || "";
        extra.append(h("label", {}, h("span", {}, "Số liệu hiện trên thẻ"), pick));
      }
      if (s.visual === "number") {
        extra.append(h("div", { class: "row" },
          h("label", {}, h("span", {}, "Con số lớn (phải có trong số liệu)"),
            h("input", { type: "text", maxlength: 20, value: s.big || "", placeholder: "$1,808 → $28", oninput: (e) => set("big", e.target.value) })),
          h("label", { class: "grow" }, h("span", {}, "Dòng giải thích"),
            h("input", { type: "text", maxlength: 80, value: s.note || "", placeholder: "one card, September to November", oninput: (e) => set("note", e.target.value) }))));
      }
      if (s.visual === "broll") {
        s.broll = s.broll || { clip: Object.keys(clips)[0] || "", in: 0 };
        const pick = h("select", { "aria-label": "Clip nền", onchange: (e) => { s.broll.clip = e.target.value; markDirty(); } },
          Object.values(clips).map((x) => h("option", { value: x.id }, `${x.id} · ${(x.summary || "").slice(0, 50)}`)));
        pick.value = s.broll.clip;
        extra.append(h("div", { class: "row" }, h("label", {}, h("span", {}, "Clip chạy không tiếng"), pick),
          h("label", {}, h("span", {}, "Từ giây"), h("input", { type: "number", step: "0.5", min: "0", value: s.broll.in,
            onchange: (e) => { s.broll.in = parseFloat(e.target.value) || 0; markDirty(); } }))));
      }
      if (s.visual === "freeze") {
        const prev = segs.slice(0, segs.indexOf(s)).reverse().find((x) => x.kind === "clip");
        s.freeze = s.freeze || (prev ? { clip: prev.clip, at: Math.max(0, (prev.out || 0) - 0.1) } : { clip: Object.keys(clips)[0] || "", at: 0 });
        const pick = h("select", { "aria-label": "Clip dừng hình", onchange: (e) => { s.freeze.clip = e.target.value; markDirty(); } },
          Object.values(clips).map((x) => h("option", { value: x.id }, `${x.id} · ${(x.summary || "").slice(0, 50)}`)));
        pick.value = s.freeze.clip;
        extra.append(h("div", { class: "row" }, h("label", {}, h("span", {}, "Dừng ở clip"), pick),
          h("label", {}, h("span", {}, "Ở giây"), h("input", { type: "number", step: "0.1", min: "0", value: s.freeze.at,
            onchange: (e) => { s.freeze.at = parseFloat(e.target.value) || 0; markDirty(); } }))),
          h("p", { class: "small muted" }, modern ? "Khung dừng chuyển đen trắng." : "Kiểu làm tối hay đen trắng chọn ở trang Kênh."));
      }
      if (s.visual === "kinetic" || !s.visual) {
        extra.append(h("label", {}, h("span", {}, "Chữ nhỏ trên nền (tuỳ chọn)"),
          h("input", { type: "text", value: s.label || "", placeholder: "ONE IN FOUR", oninput: (e) => set("label", e.target.value) })));
      }
    };
    const words = h("span", { class: "small muted" });
    const count = () => { const n = (s.text || "").trim().split(/\s+/).filter(Boolean).length; words.textContent = `${n} từ · khoảng ${fmtNum(n / 2.6)} giây`; };
    const text = h("textarea", { rows: 3, value: s.text || "", "aria-label": "Lời bình", readonly: locked,
      oninput: (e) => { set("text", e.target.value); count(); } });
    count();
    const lines = s.lines ? `Câu ${s.lines.from === s.lines.to ? `L${s.lines.from}` : `L${s.lines.from}–L${s.lines.to}`} của kịch bản` : "";
    const note = locked
      ? h("span", { class: "small muted" }, `${lines} · chữ khoá theo giọng của bạn, chỉ đổi được kiểu hình`)
      : (lines ? h("span", { class: "small muted" }, lines) : null);
    const visual = h("select", { "aria-label": "Kiểu hình", onchange: (e) => { set("visual", e.target.value); drawExtra(); } },
      Object.entries(VISUAL_NAMES).map(([k, v]) => h("option", { value: k }, v)));
    visual.value = s.visual || "kinetic";
    drawExtra();
    return h("div", { class: "seg-cols" }, preview(s),
      h("div", { class: "stack" }, text, note, words, h("label", {}, h("span", {}, "Kiểu hình"), visual), extra));
  }

  function chapterEditor(s, set) {
    return h("div", { class: "seg-cols" }, preview(s),
      h("div", { class: "row" },
        h("label", {}, h("span", {}, "Số chương"), h("input", { type: "number", min: "1", value: s.number, style: { width: "5rem" },
          onchange: (e) => set("number", parseInt(e.target.value, 10) || 1) })),
        h("label", { class: "grow" }, h("span", {}, "Tên chương"), h("input", { type: "text", value: s.title || "", oninput: (e) => set("title", e.target.value) }))));
  }

  function rewriteBox(s, i) {
    const note = h("input", { type: "text", class: "grow", placeholder: "Ghi chú cho AI, ví dụ: ngắn hơn, nhắc số liệu f2", "aria-label": "Ghi chú viết lại" });
    const btn = h("button", { class: "small", onclick: async () => {
      if (!s.id || dirty) { if (!(await save())) return; }
      const seg = segs[i]; // sau khi lưu, danh sách được nạp lại nhưng giữ thứ tự
      btn.disabled = true; btn.textContent = "AI đang viết…";
      const out = await act(() => api("POST", `${ctx.base}/edit/${seg.id}/rewrite`, { note: note.value }), "AI đã viết lại đoạn này.");
      btn.disabled = false; btn.textContent = "✎ AI viết lại đoạn này";
      if (out) load(out);
    } }, "✎ AI viết lại đoạn này");
    return h("div", { class: "row", style: { marginTop: ".5rem" } }, note, btn);
  }

  function load(e) {
    segs = structuredClone(e.segments);
    warnings = e.warnings || [];
    reviewed = Object.fromEntries((e.review || []).map((r) => [r.id, r]));
    version = Date.now();
    clean();
    drawWarnings();
    drawList();
    api("GET", `${ctx.base}/edit/stats`).then(drawStats, () => drawStats(null));
  }

  async function save() {
    const out = await act(() => api("PUT", `${ctx.base}/edit`, { ...edit, segments: segs }), "Đã lưu bảng dựng.");
    if (!out) return false;
    load(out);
    return true;
  }

  async function review() {
    if (dirty && !(await save())) return;
    reviewBtn.disabled = true; reviewBtn.textContent = "AI đang soát…";
    const out = await act(() => api("POST", `${ctx.base}/edit/review`));
    reviewBtn.disabled = false; reviewBtn.textContent = "🔍 AI soát lại";
    if (!out) return;
    load(out);
    const n = (out.review || []).length;
    toast(n ? `AI đã sửa ${n} đoạn lời bình. Lý do ghi dưới từng đoạn.` : (locked ? "Kịch bản của bạn được giữ nguyên; gợi ý (nếu có) nằm trong phần cảnh báo." : "Lời bình ổn, AI không sửa gì."), "ok");
  }

  async function summarise() {
    if (dirty && !(await save())) return;
    sumBtn.disabled = true; sumBtn.textContent = "AI đang viết…";
    const out = await act(() => api("POST", `${ctx.base}/edit/summaries`));
    sumBtn.disabled = false; sumBtn.textContent = "📝 AI viết tóm tắt";
    if (!out) return;
    load(out);
    const n = out.segments.filter((s) => s.summary).length;
    toast(`${n} đoạn clip đã có tóm tắt. Đọc lại một lượt rồi xuất lại CapCut.`, "ok");
  }

  async function changeLook(e) {
    if (dirty && !(await save())) { e.target.value = look; return; }
    const v = await act(() => api("PUT", ctx.base, { look: e.target.value }), "Đã đổi kiểu dựng. Lời bình và giọng giữ nguyên.");
    if (!v) { e.target.value = look; return; }
    ctx.data.video = { ...ctx.data.video, ...v };
    el.replaceChildren();
    render(el, ctx);
  }

  async function approve() {
    if (dirty && !(await save())) return;
    const out = await act(() => api("POST", `${ctx.base}/approve/edit`), "Đã duyệt. Đang chạy tiếp…");
    if (out) ctx.refresh();
  }

  const fillBtn = h("button", { onclick: fillPhotos, title: "Tìm và tải ảnh Pixabay cho các hình minh hoạ còn đang dùng hình vẽ" }, "🖼 Tìm ảnh thật");
  const reviewBtn = h("button", { onclick: review, title: "AI đọc lại toàn bộ lời bình theo sổ phong cách: câu dài, lặp ý, giật gân, số liệu chưa kiểm, lời dẫn lệch clip" }, "🔍 AI soát lại");
  const sumBtn = h("button", { onclick: summarise, title: "AI đọc lời trong từng clip và viết tóm tắt cho các đoạn chưa có. Lời bình và giọng giữ nguyên." }, "📝 AI viết tóm tắt");
  const lookSel = h("select", { "aria-label": "Kiểu dựng", onchange: changeLook }, Object.entries(LOOKS).map(([k, x]) => h("option", { value: k }, x.name)));
  lookSel.value = look;
  const lookBar = h("div", { class: "card row" }, h("label", { class: "inline" }, h("b", {}, "Kiểu dựng: "), lookSel),
    h("span", { class: "small muted grow" }, LOOKS[look].help));
  drawStats(stats);
  drawWarnings();
  drawList();
  add(el, lookBar, statBar, warnBox, list,
    h("div", { class: "sticky-bar row" },
      h("button", { class: "primary", onclick: save }, "💾 Lưu"),
      waiting ? h("button", { class: "primary", onclick: approve }, "✓ Duyệt & làm tiếp") : null,
      reviewBtn,
      modern ? sumBtn : fillBtn,
      dirtyMark,
      h("span", { class: "grow" }),
      h("span", { class: "small muted" }, waiting ? "Bảng dựng đang chờ bạn duyệt." : "")));
}

function stat(value, label, color = "") {
  return h("div", {}, h("b", { style: color ? { color } : {} }, value), h("span", {}, label));
}
