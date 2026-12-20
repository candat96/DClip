// Thẻ Clip — Tìm & tải: DClip tìm trên TikTok (cửa sổ TikTok của DClip), AI chọn video đúng ô, xem trong app, chọn là tải.
import { act, add, api, fmtNum, h, toast } from "../app.js";


export function findSection(data, ctx) {
  const box = h("section", { class: "find" });
  const grids = {};       // ô → khung kết quả
  const shown = {};       // ô → chuỗi JSON đã vẽ (vẽ lại khi đổi)
  const downloads = h("div", { class: "dl-list" });
  let timer = null;
  let lastDone = null;

  const download = async (url, slot) => {
    const out = await act(() => api("POST", `${ctx.base}/download`, { url, slot }));
    if (out) { toast(out.status === "loi" ? out.error : "Đang tải… xem dòng trạng thái bên dưới.", out.status === "loi" ? "err" : "ok"); poll(); }
  };

  // Dán link tay
  const slotPick = h("select", { "aria-label": "Tải vào ô" }, h("option", { value: "" }, "(không ghi ô)"),
    data.slots.map((s) => h("option", { value: s.id }, `${s.id}${s.has_clip ? " ✓" : ""}`)));
  const paste = h("input", { type: "text", placeholder: "Dán link video TikTok rồi bấm Tải", "aria-label": "Link video để tải", class: "grow" });
  const pasteGo = h("button", { class: "primary", onclick: () => {
    const urls = paste.value.split(/\s+/).filter((u) => /^https?:\/\//.test(u));
    if (!urls.length) { toast("Dán link video (https://…).", "err"); return; }
    urls.forEach((u) => download(u, slotPick.value));
    paste.value = "";
  } }, "⤓ Tải");

  const firstMissing = (data.slots.find((s) => !s.has_clip) || {}).id;
  const slotCard = (s) => {
    const q = h("input", { type: "text", value: s.queries[0] || "", "aria-label": `Từ khoá tìm cho ô ${s.id}`, class: "grow" });
    const grid = h("div", { class: "find-grid" });
    grids[s.id] = grid;
    const go = () => act(async () => {
      if (!q.value.trim()) throw new Error("Gõ từ khoá để tìm.");
      const out = await api("POST", `${ctx.base}/find`, { slot: s.id, query: q.value });
      drawGrid(s.id, out);
      poll();
      return out;
    });
    const win = h("button", { class: "ghost", title: "Mở cửa sổ TikTok thật, mỗi video có nút ⤓ Tải vào DClip",
      onclick: () => act(() => api("POST", `${ctx.base}/tiktok-window`, { slot: s.id, query: q.value }),
        "Đang mở cửa sổ TikTok… bấm ⤓ Tải vào DClip trên video bạn chọn.") }, "🪟 Mở TikTok có nút Tải");
    return h("details", { class: "slot find-slot", open: s.id === firstMissing, "data-slot": s.id },
      h("summary", {}, h("b", {}, s.id), " ", s.has_clip ? h("span", { class: "badge xong" }, "đã có clip") : h("span", { class: "badge cho-ban" }, "thiếu clip"),
        " ", h("span", { class: "muted" }, s.describe)),
      s.queries.length > 1 ? h("div", { class: "links" }, h("span", { class: "small muted" }, "Từ khoá khác:"),
        s.queries.map((t) => h("a", { href: "#", onclick: (e) => { e.preventDefault(); q.value = t; } }, t))) : null,
      h("div", { class: "row" }, q,
        h("button", { class: "primary find-go", onclick: go, title: "DClip tìm mọi từ khoá của ô trên TikTok, AI đọc chú thích và chỉ giữ video đúng chủ đề, đúng ô (1–2 phút)" }, "🔎 AI tìm trên TikTok"),
        win),
      grid);
  };

  function drawGrid(slot, s) {
    const grid = grids[slot];
    if (!grid || !s) return;
    const key = JSON.stringify([s.status, s.results?.length, s.error, s.query, s.platform]);
    if (shown[slot] === key) return;
    shown[slot] = key;
    grid.replaceChildren();
    if (s.status === "dang-tim") { grid.append(h("p", { class: "muted" }, `Đang tìm “${s.query}” và các từ khoá khác của ô trên TikTok, AI đang chọn video đúng ô (1–2 phút)…`)); return; }
    if (s.status === "loi") { grid.append(h("p", { class: "small", style: { color: "var(--err)" } }, s.error)); return; }
    if (!s.results.length) { grid.append(h("p", { class: "muted" }, s.note ? `${s.note} ` : "", "Thử từ khoá khác, hoặc bấm 🪟 Mở TikTok có nút Tải để tự tìm.")); return; }
    grid.append(h("p", { class: "small muted", style: { gridColumn: "1 / -1" } },
      `${s.results.length} video TikTok cho “${s.query}”. Bấm ảnh để xem ngay ở đây; ưng thì bấm ✓ Chọn & tải. ${s.note || ""}`));
    for (const r of s.results) grid.append(card(r, slot));
  }

  function card(r, slot) {
    const tall = true;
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
        h("div", { class: "find-title" }, r.title || "(không tên)"),
        h("div", { class: "small" }, h("b", {}, r.handle || r.author || ""), r.duration ? ` · ${fmtNum(r.duration)} giây` : "",
          r.duration > 180 ? h("span", { style: { color: "var(--warn)" } }, " · dài") : ""),
        r.why ? h("div", { class: "small muted" }, r.why) : null,
        h("div", { class: "row", style: { marginTop: ".35rem" } },
          h("button", { class: "primary small", onclick: () => download(r.url, slot) }, "✓ Chọn & tải"),
          h("a", { class: "small", href: r.url, target: "_blank", rel: "noopener" }, "mở gốc ↗"))));
  }

  function drawDownloads(list) {
    downloads.replaceChildren();
    if (!list.length) return;
    const done = list.filter((d) => d.status === "xong").length;
    downloads.append(h("div", { class: "small muted" }, `Đã tải ${done}/${list.length} clip.`,
      done ? " Bấm ⤓ Nhận clip để DClip đọc clip mới." : ""));
    for (const d of list.slice(0, 12)) {
      const label = d.status === "dang-tai" ? "⏳ đang tải" : d.status === "xong" ? (d.already ? "✓ đã có sẵn" : "✓ xong") : "✗ lỗi";
      downloads.append(h("div", { class: `dl-item ${d.status}` }, h("b", {}, label), " ",
        d.slot ? `[${d.slot}] ` : "", d.file ? d.file.replace(/^clips\//, "") : d.url,
        d.error ? h("div", { class: "small", style: { color: "var(--err)" } }, d.error) : null));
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
    const busy = Object.values(st.searches).some((s) => s.status === "dang-tim") || st.downloads.some((d) => d.status === "dang-tai");
    timer = setTimeout(poll, busy ? 2000 : 6000);
  }

  add(box,
    h("h3", {}, "🔎 Tìm & tải clip"),
    h("p", { class: "small muted" }, "Mỗi ô: bấm 🔎 AI tìm trên TikTok (DClip tìm trên TikTok, AI chỉ giữ video đúng chủ đề và đúng ô) hoặc 🪟 Mở TikTok có nút Tải để tự lướt. ",
      "Xem ngay trong app, ưng thì ✓ Chọn & tải: DClip tải về thư mục clip, tự điền @tên và link gốc. Bạn chọn clip nào thì bạn chịu trách nhiệm về clip đó."),
    h("p", { class: "small muted" }, "Cả hai cách đều dùng cửa sổ TikTok riêng của DClip (Chrome, hồ sơ riêng). Lần đầu: đăng nhập TikTok trong cửa sổ đó, vì TikTok không cho tìm khi chưa đăng nhập. Cửa sổ nhớ đăng nhập cho lần sau; để nó mở trong lúc tìm."),
    h("div", { class: "row" }, paste, slotPick, pasteGo),
    downloads,
    data.slots.length ? data.slots.map(slotCard) : h("p", { class: "muted" }, "Chưa có dàn ý nên chưa có ô clip. Vẫn dán link tải được."));
  timer = setTimeout(poll, 50);
  return box;
}
