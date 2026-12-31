// Thẻ Clip: kéo thả, Nhận clip, bảng clip, ô clip còn thiếu.
import { act, add, api, fmtNum, h, toast } from "../app.js";
import { findSection } from "./find.js";

const CLIP_STATUS = { "moi": "Mới", "da-chep-loi": "Đã chép lời", "da-xem": "AI đã xem", "loi": "Lỗi" };
const VIDEO_EXT = [".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"];
const VERDICT = {
  dung: ["xong", "✓ Dùng được"],
  tam: ["can-chay-lai", "~ Tạm được"],
  bo: ["loi", "✗ Không nên dùng"],
};
const PRIVACY = { child_face: "mặt trẻ em", plate: "biển số xe", address: "địa chỉ nhà", phone: "số điện thoại",
  name_badge: "bảng tên", person_name: "tên người trên hình" };
const verdictOf = (c) => c.verdict || (c.status !== "da-xem" ? "" : c.fits_topic === false ? "bo" : "");
const SOUND = { "": "Tự động", tach: "Tách nhạc, giữ giọng", tat: "Tắt tiếng", goc: "Tiếng gốc" };
const HANDLE_FROM = { "tay": "bạn gõ", "link": "từ link gốc", "ten-file": "từ tên file", "ai": "AI đoán — kiểm lại" };

export async function render(el, ctx) {
  const data = await act(() => api("GET", `${ctx.base}/clips`));
  if (!data) return;
  const job = ctx.data.job;
  const busy = !!job && ["cho", "chay"].includes(job.status);
  const watching = busy && ctx.data.state.steps.clips.status === "dang-chay";

  const drop = h("div", { class: "drop compact", title: `Hoặc bỏ file thẳng vào thư mục: ${data.folder}` },
    h("p", {}, h("b", {}, "Kéo thả file clip vào đây"), " hoặc "),
    h("label", { class: "btn", style: { display: "inline-flex" } }, "Chọn file…",
      h("input", { type: "file", multiple: true, accept: VIDEO_EXT.join(","), hidden: true, onchange: (e) => upload(e.target.files) })),
    h("p", { class: "small muted" }, "Tên file có @tên (vd ", h("code", {}, "@maria nha chay.mp4"), ") thì DClip tự điền @tên."));
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); upload(e.dataTransfer.files); });

  async function upload(files) {
    const list = [...files].filter((f) => VIDEO_EXT.some((x) => f.name.toLowerCase().endsWith(x)));
    if (!list.length) { toast("Không có file video nào (mp4, mov, m4v, webm, mkv, avi).", "err"); return; }
    const form = new FormData();
    for (const f of list) form.append("files", f, f.name);
    toast(`Đang chép ${list.length} file…`);
    const out = await act(() => api("POST", `${ctx.base}/clips/upload`, form));
    if (out) { toast(`Đã thêm ${out.saved.length} file. Bấm Nhận clip.`, "ok"); ctx.refresh(); }
  }

  const receive = h("button", { class: "primary", disabled: busy,
    title: "Chỉ xem clip mới, clip vừa thay file hoặc clip còn dở. Clip AI đã xem thì không xem lại.", onclick: async () => {
    await act(() => api("POST", `${ctx.base}/run/clips`), "Đang nhận clip…");
    ctx.refresh();
  } }, watching ? [h("span", { class: "spin sm" }), "AI đang xem clip…"]
    : data.unseen ? `🤖 AI xem ${data.unseen} clip chưa xem` : "⤓ Nhận clip & AI xem");
  const seen = data.clips.filter((c) => c.status === "da-xem" && !c.skip).length;
  const review = h("button", { disabled: busy, title: "AI xem lại mọi clip chưa Bỏ và nhận xét bằng tiếng Việt: dùng được, tạm được hay không nên dùng, hợp ô nào. Tốn token AI cho từng clip.",
    onclick: async () => {
      const out = await act(() => api("POST", `${ctx.base}/clips/review`), "AI đang xem lại clip… xem tiến độ ở Nhật ký phía trên.");
      if (out) ctx.refresh();
    } }, `↻ AI xem lại cả ${seen} clip`);

  if (data.lock.ready) add(el, lockPanel(data, ctx));
  add(el,
    drop,
    h("div", { class: "row", style: { margin: ".8rem 0" } }, receive, seen ? review : null,
      data.new_files.length ? h("span", { class: "badge cho-ban", title: data.new_files.join("\n") }, `${data.new_files.length} file mới chưa nhận`) : null,
      h("span", { class: "grow" }),
      h("button", { class: "ghost", onclick: () => act(() => api("POST", `${ctx.base}/open-folder/clips`)) }, "📂 Mở thư mục clip")));
  add(el, findSection(data, ctx));

  const noName = data.clips.filter((c) => !c.skip && c.fits_topic !== false && c.status === "da-xem" && !c.handle);
  if (noName.length) add(el, h("div", { class: "why" }, h("b", {}, `${noName.length} clip chưa có @tên chính chủ: `),
    noName.map((c) => c.id).join(", "), ". Gõ vào ô @tên dưới mã clip; @tên hiện ở góc trên bên trái khi clip phát."));
  const judged = data.clips.filter((c) => !c.skip && verdictOf(c));
  if (judged.length) {
    const n = (k) => judged.filter((c) => verdictOf(c) === k).length;
    add(el, h("div", { class: "why verdict-sum" }, h("b", {}, `AI nhận xét ${judged.length} clip: `),
      h("span", { class: "badge xong" }, `✓ ${n("dung")} dùng được`), " ",
      h("span", { class: "badge can-chay-lai" }, `~ ${n("tam")} tạm được`), " ",
      h("span", { class: "badge loi" }, `✗ ${n("bo")} không nên dùng`),
      n("bo") && !data.lock.ready ? h("div", { class: "small" }, "Clip ✗: tích Bỏ rồi tải clip khác cho ô đó.") : null));
  }
  if (data.clips.some((c) => c.status === "da-xem" && !c.skip && !c.verdict))
    add(el, h("p", { class: "small muted" }, "Một số clip được xem trước khi có nhận xét tiếng Việt. Bấm ↻ AI xem lại để có nhận xét."));
  if (!data.clips.length) add(el, h("p", { class: "muted" }, "Chưa có clip nào."));
  else add(el, clipTable(data.clips, ctx, { busy, watching, posted: data.posted || {}, songs: data.songs || {}, sounds: data.sounds || {}, fresh: new Set(data.new_files) }));

}

// Chốt clip: clip nào AI khuyên bỏ, vì sao; chủ kênh quyết rồi AI mới viết lời, đọc giọng.
function lockPanel(data, ctx) {
  const clips = data.clips.filter((c) => c.status === "da-xem" && !c.skip);
  const doubt = clips.filter((c) => ["bo", "tam"].includes(verdictOf(c)))
    .sort((a, b) => verdictOf(a).localeCompare(verdictOf(b)));
  const drop = new Set(data.lock.bad);
  const go = h("button", { class: "primary big", onclick: async () => {
    go.disabled = true;
    const out = await act(() => api("POST", `${ctx.base}/approve/clips`, { drop: [...drop] }), "Đã chốt clip. AI đang viết lời…");
    if (out) ctx.refresh(); else go.disabled = false;
  } });
  const note = h("span", { class: "small muted" });
  const draw = () => {
    const kept = clips.filter((c) => !drop.has(c.id));
    const sec = kept.reduce((s, c) => s + (c.duration || 0), 0);
    go.textContent = drop.size ? `✓ Chốt: dùng ${kept.length} clip, bỏ ${drop.size}` : `✓ Chốt cả ${kept.length} clip`;
    go.disabled = !kept.length;
    note.textContent = `Phần giữ lại dài ${fmtNum(sec / 60)} phút. Chốt xong AI mới viết lời và đọc giọng.`;
  };
  const rows = doubt.map((c) => {
    const [cls, text] = VERDICT[verdictOf(c)];
    const box = h("input", { type: "checkbox", checked: drop.has(c.id), "aria-label": `Không ghép clip ${c.id}`,
      onchange: (e) => { if (e.target.checked) drop.add(c.id); else drop.delete(c.id); draw(); } });
    return h("div", { class: "lock-row" },
      h("img", { class: "sheet", src: `${ctx.base}/sheet/${c.id}`, alt: `Khung hình clip ${c.id}`, onclick: (e) => e.target.classList.toggle("big") }),
      h("div", {}, h("b", {}, `${c.id} ${c.handle || ""} `), h("span", { class: `badge ${cls}` }, text),
        h("div", { class: "vi-why" }, c.vi_why || "Clip không nói về chủ đề video."),
        c.vi_summary ? h("div", { class: "small muted" }, c.vi_summary) : null),
      h("label", { class: "inline" }, box, "Không ghép"));
  });
  draw();
  return h("div", { class: "card lock" }, h("h3", {}, "Chốt clip trước khi viết lời"),
    h("p", {}, doubt.length
      ? `AI đã xem ${clips.length} clip và thấy ${doubt.length} clip nên cân nhắc. Clip ✗ đã tích sẵn Không ghép; bạn vẫn muốn dùng thì bỏ tích.`
      : `AI đã xem ${clips.length} clip, clip nào cũng hợp. Muốn thêm clip thì tải thêm trước khi chốt.`),
    ...rows, h("div", { class: "row", style: { marginTop: ".8rem" } }, go, note));
}

// Clip lạc đề → chọn ô cần clip trong mục Tìm & tải và bấm tìm luôn.
function replaceClip(c, ctx) {
  const box = document.querySelector(".find");
  const slot = box && box.findFor ? box.findFor(c.slot_guess) : null;
  if (!slot) { toast("Chưa có dàn ý nên chưa có ô clip để tìm. Dán link TikTok ở mục Tìm & tải.", "err"); return; }
  toast(`Đang tìm clip thay cho ô ${slot}.`, "ok");
}

// Nhạc trong clip: đã tách, đã tắt tiếng hay còn nguyên; chủ kênh đổi được từng clip.
function soundBox(c, now, song, put, ctx) {
  if (!now) return null;
  const m = c.music || {};
  const name = song ? ` “${song}”` : "";
  const hasMusic = !!song || ["tach", "tat"].includes(m.state);
  let text = "";
  if (m.retry) text = `⚠ Chưa kiểm được nhạc${name}. ${m.why || ""} ${now.use === "tat" ? "Đang tắt tiếng clip cho chắc." : ""}`;
  else if (now.use === "tat") text = hasMusic ? `🔇 Đã tắt tiếng vì có nhạc${name}. ${m.why || ""}` : "🔇 Đã tắt tiếng theo ý bạn.";
  else if (now.use === "tach") text = !now.clean ? "♪ Sẽ tách nhạc khi ghép xem thử hoặc xuất CapCut."
    : `♪ Đã tách nhạc${name}, chỉ giữ giọng nói. Nên nghe thử.`;
  else if (hasMusic) text = m.state ? `⚠ Đang dùng tiếng gốc còn nhạc${name}. Dễ bị báo bản quyền.`
    : `♪ Có nhạc${name}. DClip sẽ tự tách khi Nhận clip, ghép xem thử hoặc xuất CapCut.`;
  const pick = h("select", { class: "small", "aria-label": `Tiếng của clip ${c.id}`,
    onchange: async (e) => { if (await put(c, { sound: e.target.value })) ctx.refresh(); } },
  Object.entries(SOUND).map(([k, t]) => h("option", { value: k, selected: k === (c.sound || "") }, t)));
  return h("div", { class: "small" }, text ? h("div", { style: { color: "var(--warn)" } }, text) : null,
    h("label", { class: "inline muted" }, "Tiếng clip: ", pick));
}

function clipTable(list, ctx, { busy, watching, fresh, posted, songs, sounds }) {
  const put = (c, body) => act(() => api("PUT", `${ctx.base}/clips/${c.id}`, body));
  const rows = list.map((c) => {
    const sheet = h("img", { class: "sheet", src: `${ctx.base}/sheet/${c.id}`, alt: `Khung hình clip ${c.id}`, loading: "lazy",
      onclick: (e) => e.target.classList.toggle("big"), onerror: (e) => e.target.replaceWith(h("span", { class: "muted small" }, "chưa có ảnh")) });
    const handle = h("input", { type: "text", class: `handle-in${c.handle ? "" : " missing"}`, value: c.handle || "",
      placeholder: "@tên chính chủ", "aria-label": `@tên clip ${c.id}`,
      onchange: async (e) => {
        const out = await put(c, { handle: e.target.value });
        if (out) { e.target.value = out.handle; e.target.classList.toggle("missing", !out.handle); toast(out.handle ? `Đã lưu ${out.handle} cho ${c.id}.` : `Đã xoá @tên của ${c.id}.`, "ok"); }
      } });
    const url = h("input", { type: "text", value: c.source_url || "", placeholder: "https://www.tiktok.com/@…/video/…", "aria-label": `Link gốc clip ${c.id}` });
    const getHandle = h("button", { class: "small", onclick: async () => {
      const out = await act(() => api("POST", `${ctx.base}/clips/${c.id}/source`, { url: url.value }));
      if (out) { handle.value = out.handle || ""; toast(out.handle ? `Đã lấy ${out.handle}.` : "Không lấy được @tên từ link này. Gõ tay.", out.handle ? "ok" : "err"); }
    } }, "Lấy @tên");
    url.addEventListener("change", () => put(c, { source_url: url.value }));
    const skip = h("input", { type: "checkbox", checked: !!c.skip, "aria-label": `Bỏ clip ${c.id}`,
      onchange: (e) => put(c, { skip: e.target.checked }).then(() => ctx.refresh()) });
    let player = null, playing = "";
    const watchBtn = (text, query) => h("button", { class: "small ghost", onclick: () => {
      const same = player && playing === query;
      if (player) { player.remove(); player = null; }
      if (same) return;
      playing = query;
      player = h("video", { src: `${ctx.base}/media/${c.id}${query}`, controls: true, style: { width: "220px", display: "block", marginTop: ".4rem" } });
      watch.append(player);
      player.play().catch(() => {});
    } }, text);
    const watch = h("div", {}, sounds[c.id]?.clean
      ? [watchBtn("▶ Tiếng gốc", ""), watchBtn("▶ Đã tách nhạc", "?clean=true")] : watchBtn("▶ Xem", ""));
    const again = h("button", { class: "small", disabled: busy, title: "AI chỉ xem lại đúng clip này. Dùng khi bạn vừa thay file hoặc không đồng ý với nhận xét.",
      onclick: async () => {
        const out = await act(() => api("POST", `${ctx.base}/clips/review`, { ids: [c.id] }), `AI đang xem lại ${c.id}…`);
        if (out) ctx.refresh();
      } }, "🤖 AI xem lại clip này");
    const pending = ["moi", "da-chep-loi"].includes(c.status);
    const swapped = fresh.has(c.file.replace(/^clips\//, ""));
    return h("tr", { style: c.skip ? { opacity: ".5" } : {} },
      h("td", {}, sheet, watch),
      h("td", {}, h("b", {}, c.id), h("div", { class: "small muted" }, c.file.replace(/^clips\//, "")),
        h("div", { class: "handle-box" }, handle,
          h("div", { class: "small muted" }, c.handle_from ? `@tên ${HANDLE_FROM[c.handle_from] || c.handle_from}` : "")),
        h("div", { class: "small" }, `${fmtNum(c.duration)} giây · ${c.width}×${c.height}${c.has_audio ? "" : " · không tiếng"}`),
        posted[c.id] ? h("div", { class: "small muted" }, `Đăng ngày ${posted[c.id].split("-").reverse().join("/")}`,
          Date.now() - new Date(posted[c.id]) > 365 * 864e5 ? h("b", { class: "check-bad" }, " · clip cũ hơn 1 năm") : null) : null,
        soundBox(c, sounds[c.id], songs[c.id], put, ctx),
        swapped ? h("span", { class: "badge cho-ban" }, "File vừa thay, AI chưa xem")
          : watching && pending ? h("span", { class: "badge dang-chay" }, "AI đang xem…")
            : h("span", { class: `badge ${c.status === "da-xem" ? "xong" : c.status === "loi" ? "loi" : ""}` }, CLIP_STATUS[c.status] || c.status),
        h("div", { style: { marginTop: ".4rem" } }, again)),
      h("td", { style: { minWidth: "19rem", maxWidth: "26rem" } }, c.error ? h("p", { class: "small", style: { color: "var(--err)" } }, c.error) : null,
        verdictOf(c) ? h("span", { class: `badge ${VERDICT[verdictOf(c)][0]}` }, VERDICT[verdictOf(c)][1]) : null,
        c.vi_why ? h("div", { class: "vi-why" }, c.vi_why) : null,
        c.vi_summary ? h("div", { class: "small" }, c.vi_summary) : null,
        c.summary ? (c.vi_summary ? h("details", { class: "small muted" }, h("summary", {}, "Tiếng Anh"), c.summary) : h("div", {}, c.summary))
          : (c.vi_summary ? null : h("span", { class: "muted" }, "—")),
        c.place ? h("div", { class: "small muted" }, c.place) : null,
        c.has_captions ? h("div", { class: "small muted" }, "Có chữ in sẵn: bảng dựng không thêm phụ đề") : null,
        c.fits_topic === false ? h("div", { class: "small check-bad" }, c.vi_why ? "" : "⚠ Lạc đề: clip này không nói về chủ đề video nên AI gần như không dùng. Tích Bỏ rồi tìm clip thay. ",
          h("button", { class: "small", onclick: () => replaceClip(c, ctx) }, "🔎 Tìm clip thay")) : null,
        c.slot_guess && c.fits_topic !== false ? h("div", { class: "small muted" }, `Hợp ô ${c.slot_guess}`) : null,
        (c.privacy || []).length ? h("div", { class: "small", style: { color: "var(--warn)" } }, "Cần che: ", c.privacy.map((p) => PRIVACY[p] || p).join(", ")) : null),
      h("td", {}, url, h("div", { style: { marginTop: ".3rem" } }, getHandle)),
      h("td", {}, h("label", { class: "inline" }, skip, "Bỏ")));
  });
  return h("table", {}, h("thead", {}, h("tr", {}, ["Khung hình", "Clip · @tên", "AI nhận xét", "Link gốc (lấy @tên tự động)", ""].map((t) => h("th", {}, t)))),
    h("tbody", {}, rows));
}
