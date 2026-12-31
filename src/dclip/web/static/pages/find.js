// Thẻ Clip — Tìm & tải: DClip tìm trên TikTok (cửa sổ TikTok của DClip), AI chọn video đúng ô, xem trong app, chọn là tải.
import { act, add, api, confirmBox, fmtNum, h, toast } from "../app.js";


const WHERE = { edge: "Edge của bạn", chrome: "Chrome của bạn", dclip: "Cửa sổ riêng của DClip" };

export function findSection(data, ctx) {
  const box = h("section", { class: "find" });
  const grids = {};       // ô → khung kết quả
  const shown = {};       // ô → chuỗi JSON đã vẽ (vẽ lại khi đổi)
  const queries = {};     // ô → ô nhập từ khoá
  const chips = {};       // ô → chip chọn ô
  const pickBtns = [];    // nút ✓ Chọn & tải trên thẻ kết quả, đổi theo tiến độ tải
  const downloads = h("div", { class: "dl-list" });
  let dlState = [];
  let timer = null;
  let lastDone = null;

  const download = async (url, slot) => {
    const out = await act(() => api("POST", `${ctx.base}/download`, { url, slot }));
    if (out) { if (out.status === "loi") toast(out.error, "err"); poll(); }
  };

  // Nút Mở TikTok mở bằng trình duyệt nào: chọn ở trang Cài đặt. Trình duyệt hằng ngày thì chép link rồi Dán & tải.
  const where = WHERE[data.tiktok_browser] ? data.tiktok_browser : "edge";
  const own = where === "dclip";
  const whereNote = h("p", { class: "small muted" }, h("b", {}, `Mở TikTok bằng: ${WHERE[where]}. `),
    own ? "Bấm ⤓ DClip trên video ưng ý. " : "Trên video ưng ý bấm Share → Copy link (Chia sẻ → Sao chép liên kết), rồi về đây bấm 📋 Dán & tải. ",
    h("a", { href: "#/cai-dat" }, "Đổi trình duyệt ở Cài đặt"));
  const pasteInto = (slot) => act(async () => {
    let text = "";
    try { text = await navigator.clipboard.readText(); }
    catch { throw new Error("DClip chưa được phép đọc link đã chép. Bấm Cho phép khi trình duyệt hỏi, hoặc dán link vào ô bên dưới."); }
    const urls = [...new Set(text.match(/https?:\/\/[^\s"'<>]*tiktok\.com\/[^\s"'<>]+/g) || [])];
    if (!urls.length) throw new Error("Chưa có link TikTok nào được chép. Trên video bấm Share → Copy link (Chia sẻ → Sao chép liên kết) rồi quay lại bấm.");
    for (const u of urls) await download(u, slot);
    return urls;
  });

  // Dán link tay
  const slotPick = h("select", { "aria-label": "Tải vào ô" }, h("option", { value: "" }, "(không ghi ô)"),
    data.slots.map((s) => h("option", { value: s.id }, `${s.id}${s.has_clip ? " ✓" : ""}`)));
  const paste = h("input", { type: "text", placeholder: "…hoặc dán link video TikTok", "aria-label": "Link video để tải", class: "grow" });
  const pasteGo = h("button", { onclick: () => {
    const urls = paste.value.split(/\s+/).filter((u) => /^https?:\/\//.test(u));
    if (!urls.length) { toast("Dán link video (https://…).", "err"); return; }
    urls.forEach((u) => download(u, slotPick.value));
    paste.value = "";
  } }, "⤓ Tải link");

  // Một ô đang chọn: chỉ vẽ ô đó, đổi ô bằng hàng chip.
  const panel = h("div", { class: "find-panel" });
  const panels = {};
  let current = null;
  const select = (id) => {
    if (!panels[id]) return;
    current = id;
    for (const [k, c] of Object.entries(chips)) c.classList.toggle("on", k === id);
    panel.replaceChildren(panels[id]);
    slotPick.value = id;
    };

  const slotPanel = (s) => {
    const q = h("input", { type: "text", value: s.queries[0] || "", "aria-label": `Từ khoá tìm cho ô ${s.id}`, class: "grow" });
    queries[s.id] = q;
    const grid = h("div", { class: "find-grid" });
    grids[s.id] = grid;
    const go = () => act(async () => {
      if (!q.value.trim()) throw new Error("Gõ từ khoá để tìm.");
      drawGrid(s.id, { status: "dang-tim", query: q.value, step: "Đang gửi lệnh tìm…" });
      const out = await api("POST", `${ctx.base}/find`, { slot: s.id, query: q.value });
      drawGrid(s.id, out);
      poll();
      return out;
    });
    const win = h("button", { class: "ghost", title: "Mở trang tìm TikTok với từ khoá này",
      onclick: () => act(() => api("POST", `${ctx.base}/tiktok-window`, { slot: s.id, query: q.value }),
        own ? "Đang mở cửa sổ TikTok… bấm ⤓ DClip trên video bạn chọn."
          : `Đang mở ${WHERE[where]}… chép link video rồi về đây bấm 📋 Dán & tải.`) }, "🪟 Mở TikTok");
    const pasteBtn = own ? null : h("button", { title: `Tải link TikTok bạn vừa chép vào ô ${s.id}`,
      onclick: () => pasteInto(s.id) }, "📋 Dán & tải");
    return h("div", { class: "find-one", "data-slot": s.id },
      s.describe_vi ? h("div", { class: "vi-line" }, h("b", {}, s.id), " — ", s.describe_vi) : null,
      h("div", { class: s.describe_vi ? "small muted" : "small" }, s.describe_vi ? "" : h("b", {}, s.id), s.describe_vi ? "" : " — ", s.describe),
      h("div", { class: "row" }, q,
        h("button", { class: "primary find-go", onclick: go, title: "DClip tìm tối đa 3 từ khoá của ô trên TikTok, AI giữ tối đa 3 video đúng chủ đề, hợp ô nhất (1–2 phút)" }, "🔎 AI tìm"),
        win, pasteBtn),
      s.queries.length > 1 ? h("div", { class: "links" }, h("span", { class: "small muted" }, "Từ khoá:"),
        s.queries.map((t) => h("a", { href: "#", onclick: (e) => { e.preventDefault(); q.value = t; } }, t))) : null,
      grid);
  };
  for (const s of data.slots) {
    panels[s.id] = slotPanel(s);
    chips[s.id] = h("button", { class: `slot-chip${s.has_clip ? " has" : ""}`, title: s.describe_vi || s.describe, onclick: () => select(s.id) },
      s.id, h("span", { class: "tick" }, s.has_clip ? " ✓" : ""));
  }
  // Clip lạc đề → chọn ô rồi tìm luôn (gọi từ bảng clip).
  box.findFor = (id) => {
    const target = panels[id] ? id : (data.slots.find((s) => !s.has_clip) || data.slots[0] || {}).id;
    if (!target) return null;
    select(target);
    box.scrollIntoView({ behavior: "smooth", block: "start" });
    panels[target].querySelector(".find-go").click();
    return target;
  };

  function drawGrid(slot, s) {
    const grid = grids[slot];
    if (!grid || !s) return;
    const key = JSON.stringify([s.status, s.results?.length, s.error, s.query, s.platform, s.step]);
    if (shown[slot] === key) return;
    shown[slot] = key;
    grid.replaceChildren();
    const chip = chips[slot];
    if (chip) chip.classList.toggle("searching", s.status === "dang-tim");
    if (s.status === "dang-tim") {
      grid.append(h("div", { class: "find-loading" }, h("span", { class: "spin" }),
        h("div", {}, h("b", {}, s.step || "Đang mở cửa sổ TikTok…"),
          h("div", { class: "small muted" }, `Tìm tối đa 3 từ khoá của ô, AI giữ tối đa 3 video hợp ô nhất. Thường mất 1–2 phút; cứ làm việc khác, xong DClip tự hiện.`))));
      return;
    }
    if (s.status === "loi") { grid.append(h("p", { class: "small", style: { color: "var(--err)" } }, s.error)); return; }
    if (!s.results.length) { grid.append(h("p", { class: "muted" }, s.note ? `${s.note} ` : "", "Thử từ khoá khác, hoặc bấm 🪟 Mở TikTok để tự tìm.")); return; }
    grid.append(h("p", { class: "small muted find-note" },
      `${s.results.length} video hợp ô. Bấm ảnh để xem; ưng thì ✓ Chọn & tải. ${s.note || ""}`));
    const strip = h("div", { class: "find-strip" });
    for (const r of s.results) strip.append(card(r, slot));
    grid.append(strip);
  }

  function card(r, slot) {
    const tall = true;
    const m = /tiktok\.com\/(@[\w.\-]+)\//.exec(r.url || "");
    r = { ...r, handle: r.handle || (m ? m[1] : ""), thumb: /^data:/.test(r.thumb || "") ? "" : r.thumb };
    const media = h("div", { class: `find-media${tall ? " tall" : ""}`, title: "Bấm để xem" },
      r.thumb ? h("img", { src: r.thumb, alt: r.title || r.id, loading: "lazy", referrerpolicy: "no-referrer" }) : h("span", { class: "muted" }, "▶"),
      h("span", { class: "find-play" }, "▶"));
    // TikTok không cho trình phát nhúng chạy trong app (địa chỉ 127.0.0.1) → DClip lấy bản nhẹ rồi phát bằng <video>.
    media.addEventListener("click", () => {
      const note = h("span", { class: "find-wait" }, "Đang lấy video để xem…");
      const player = h("video", { src: `${ctx.base}/peek?url=${encodeURIComponent(r.url)}`, controls: true, autoplay: true,
        playsinline: true, title: r.title || r.id });
      player.addEventListener("loadeddata", () => note.remove(), { once: true });
      player.addEventListener("error", async () => {
        const res = await fetch(player.src).catch(() => null);
        const msg = res ? (await res.json().catch(() => ({}))).error : "";
        note.textContent = msg || "Không xem được video này. Bấm “mở gốc ↗”.";
      }, { once: true });
      media.replaceChildren(player, note);
      media.classList.add("playing");
    }, { once: true });
    return h("div", { class: "find-card" }, media,
      h("div", { class: "find-meta" },
        h("div", { class: "find-title" }, r.title || r.handle || r.author || "(không tên)"),
        h("div", { class: "small" }, h("b", {}, r.handle || r.author || ""), r.duration ? ` · ${fmtNum(r.duration)} giây` : "",
          r.posted ? ` · đăng ${r.posted.split("-").reverse().join("/")}` : "",
          r.duration > 180 ? h("span", { style: { color: "var(--warn)" } }, " · dài") : ""),
        r.why ? h("div", { class: "small muted" }, r.why) : null,
        h("div", { class: "row", style: { marginTop: ".35rem" } },
          pickButton(r.url, slot),
          h("a", { class: "small", href: r.url, target: "_blank", rel: "noopener" }, "mở gốc ↗"))));
  }

  function pickButton(url, slot) {
    const b = h("button", { class: "primary small pick", onclick: () => { if (!b.disabled) download(url, slot); } }, "✓ Chọn & tải");
    b.dataset.url = url;
    pickBtns.push(b);
    paintPick(b);
    return b;
  }

  function paintPick(b) {
    const d = dlState.find((x) => x.url === b.dataset.url);
    if (!d) return;
    b.disabled = d.status !== "loi";
    b.classList.toggle("done", d.status === "xong");
    b.style.setProperty("--pct", `${d.status === "xong" ? 100 : d.percent || 0}%`);
    b.textContent = d.status === "xong" ? (d.already ? "✓ Đã có sẵn" : "✓ Đã tải") : d.status === "loi" ? "✗ Lỗi · tải lại" : `⏳ ${d.percent || 0}%`;
  }

  function drawDownloads(list) {
    dlState = list;
    pickBtns.forEach(paintPick);
    for (const [id, c] of Object.entries(chips)) {  // ô đã tải xong clip → ✓ ngay, không chờ Nhận clip
      const got = c.classList.contains("has") || list.some((d) => d.slot === id && d.status === "xong");
      const busy = list.some((d) => d.slot === id && d.status === "dang-tai");
      c.classList.toggle("got", got && !c.classList.contains("has"));
      c.querySelector(".tick").textContent = got ? " ✓" : busy ? " ⏳" : "";
    }
    downloads.replaceChildren();
    if (!list.length) return;
    const done = list.filter((d) => d.status === "xong").length;
    const running = list.filter((d) => d.status === "dang-tai").length;
    downloads.append(h("div", { class: "small" }, h("b", {}, running ? `Đang tải ${running} · ` : "", `Xong ${done}/${list.length}`),
      done ? h("span", { class: "muted" }, " — bấm ⤓ Nhận clip ở trên để DClip đọc clip mới.") : ""));
    for (const d of list.slice(0, 8)) {
      const pct = d.status === "xong" ? 100 : d.percent || 0;
      const label = d.status === "dang-tai" ? `⏳ ${pct}%` : d.status === "xong" ? (d.already ? "✓ có sẵn" : "✓ xong") : "✗ lỗi";
      downloads.append(h("div", { class: `dl-item ${d.status}`, title: d.error || d.url },
        h("b", { class: "dl-state" }, label),
        h("span", { class: "dl-name" }, d.slot ? `[${d.slot}] ` : "", d.file ? d.file.replace(/^clips\//, "") : d.url),
        h("span", { class: "dl-bar" }, h("i", { style: { width: `${pct}%` } })),
        d.error ? h("div", { class: "small dl-err" }, d.error) : null));
    }
  }

  async function poll() {
    clearTimeout(timer);
    if (!box.isConnected) return;  // đã sang thẻ khác thì thôi hỏi
    const st = await api("GET", `${ctx.base}/fetch`).catch(() => null);
    if (!st) return;
    for (const [slot, s] of Object.entries(st.searches)) drawGrid(slot, s);
    drawDownloads(st.downloads);
    const done = st.downloads.filter((d) => d.status === "xong").length;
    if (lastDone !== null && done > lastDone) toast(`Đã tải xong ${done - lastDone} clip. Bấm ⤓ Nhận clip.`, "ok");
    lastDone = done;
    const searching = Object.values(st.searches).filter((s) => s.status === "dang-tim").length;
    stopAll.hidden = !searching;
    getAll.hidden = !st.left;
    getAll.textContent = `⤓ Tải hết ${st.left} clip đã tìm`;
    stopAll.textContent = `⏹ Dừng tìm (${searching} ô)`;
    const busy = searching > 0 || st.downloads.some((d) => d.status === "dang-tai");
    timer = setTimeout(poll, busy ? 2000 : 6000);
  }

  const help = h("details", { class: "find-help" }, h("summary", {}, "Cách dùng"),
    h("p", { class: "small muted" }, "Chọn ô (chip), bấm 🔎 AI tìm: DClip tìm mọi từ khoá của ô trên TikTok, AI chỉ giữ video đúng chủ đề, hợp ô nhất; video ghi “Gần đúng ô” thì bạn xem thử trước. ",
      "Hoặc 🪟 Mở TikTok để tự lướt. Mở bằng Edge hay Chrome của bạn: chép link video ưng ý rồi bấm 📋 Dán & tải. Mở bằng cửa sổ riêng: bấm ⤓ DClip trên video. Xem ngay trong app, ✓ Chọn & tải: DClip tải về thư mục clip, tự điền @tên và link gốc. ",
      "Bạn chọn clip nào thì bạn chịu trách nhiệm về clip đó."),
    h("p", { class: "small muted" }, "🔎 AI tìm luôn chạy trong cửa sổ TikTok riêng của DClip, vì trình duyệt không cho app điều khiển hồ sơ hằng ngày của bạn. ",
      h("a", { href: "#/cai-dat" }, "Đăng nhập cửa sổ này một lần ở Cài đặt, mục TikTok"), ". TikTok bắt kéo thanh trượt thì kéo trong cửa sổ đó."));
  // TikTok web không lọc được theo ngày: DClip đọc ngày đăng trong mã video rồi bỏ video cũ.
  const days = h("select", { "aria-label": "Chỉ tìm video đăng trong", title: "AI tìm chỉ lấy video TikTok đăng trong khoảng này. Càng hẹp càng ít clip.",
    onchange: () => act(() => api("PUT", ctx.base, { clip_days: Number(days.value) }), "Đã lưu. Lần tìm sau dùng khoảng này.") },
    [[0, "mọi lúc"], [7, "1 tuần qua"], [30, "1 tháng qua"], [90, "3 tháng qua"]].map(([n, t]) => h("option", { value: n }, t)));
  days.value = String(data.clip_days || 0);
  const missingCount = data.slots.filter((s) => !s.has_clip).length;
  const findAll = h("button", { class: "primary", title: "DClip tìm lần lượt mọi ô còn thiếu clip (mỗi ô 1–2 phút). Bạn cứ làm việc khác; ô nào xong thì kết quả hiện ở ô đó. Tải clip nào vẫn do bạn chọn.",
    onclick: () => act(async () => {
      const out = await api("POST", `${ctx.base}/find-all`, {});
      toast(out.message, out.queued.length ? "ok" : "");
      poll();
      return out;
    }) }, `🔎 Tìm tất cả ô còn thiếu (${missingCount})`);
  const stopAll = h("button", { class: "danger", hidden: true, title: "Dừng mọi ô đang tìm hoặc đang chờ (không tốn thêm token)",
    onclick: () => act(async () => {
      const out = await api("POST", `${ctx.base}/find-stop`, {});
      toast(out.message, "ok");
      for (const k of Object.keys(shown)) delete shown[k];
      for (const g of Object.values(grids)) g.replaceChildren();
      for (const c of Object.values(chips)) c.classList.remove("searching");
      poll();
      return out;
    }) }, "⏹ Dừng tìm");
  box.stopAll = stopAll;
  const getAll = h("button", { hidden: true, title: "Tải mọi clip AI đã tìm mà chưa tải, mỗi clip vào đúng ô của nó",
    onclick: () => act(async () => {
      if (!await confirmBox("Tải hết clip đã tìm?", "DClip tải mọi clip AI đã tìm thấy, kể cả clip chỉ gần đúng ô và clip của đài truyền hình. "
        + "Tải xong bấm Nhận clip: AI xem từng clip và báo clip nào nên bỏ. Clip nào giữ lại vẫn do bạn chốt và chịu trách nhiệm.", "⤓ Tải hết")) return null;
      const out = await api("POST", `${ctx.base}/download-all`);
      toast(out.message, out.queued ? "ok" : "");
      poll();
      return out;
    }) }, "⤓ Tải hết");
  add(box,
    h("div", { class: "find-head" }, h("h3", {}, "🔎 Tìm & tải clip TikTok"), help, h("span", { class: "grow" }),
      h("label", { class: "small find-days" }, "Video đăng trong: ", days), stopAll, getAll, data.slots.length ? findAll : null),
    data.slots.length ? h("div", { class: "slot-chips" }, h("span", { class: "small muted" }, "Ô:"), Object.values(chips)) : h("p", { class: "muted" }, "Chưa có dàn ý nên chưa có ô clip. Vẫn dán link tải được."),
    whereNote,
    panel,
    h("div", { class: "row find-paste" }, paste, slotPick, pasteGo),
    downloads);
  const first = (data.slots.find((s) => !s.has_clip) || data.slots[0] || {}).id;
  if (first) select(first);
  timer = setTimeout(poll, 50);
  return box;
}
