// Trang Kênh: tên, giọng, màu, phông, đối thủ, độ dài, disclaimer, dừng chờ duyệt, sổ phong cách.
import { act, add, api, confirmBox, guardLeave, h, loadChannels, setChannel, state, STEP_NAMES } from "../app.js";
import { brandCard } from "./brand.js";

export async function render(root) {
  const ch = await act(() => api("GET", `/api/channels/${state.channel.id}`));
  if (!ch) return;
  const styleData = await act(() => api("GET", `/api/channels/${ch.id}/style`));
  const brandBox = await brandCard(ch);
  let dirty = false;
  guardLeave(() => dirty);
  const mark = () => { dirty = true; status.textContent = "● Chưa lưu"; };
  const status = h("span", { class: "dirty" });

  const f = {
    name: h("input", { type: "text", value: ch.name }),
    niche: h("textarea", { rows: 3, value: ch.niche || "", placeholder: "Ví dụ: chuyện đi làm ở Mỹ: sa thải, lương, ca kíp, sếp và nhân viên" }),
    provider: h("select", {}, [["ai33", "ai33.pro"], ["minimax", "MiniMax"], ["upload", "Tự thu, tải file lên"]].map(([v, t]) => h("option", { value: v }, t))),
    voice_id: h("input", { type: "text", value: ch.voice.voice_id || "", placeholder: "Mã giọng, ví dụ minimax_…" }),
    speed: h("input", { type: "number", step: "0.05", min: "0.5", max: "1.5", value: ch.voice.speed ?? 1 }),
    accent: h("input", { type: "color", value: ch.brand.accent || "#F5C518" }),
    font: h("input", { type: "text", value: ch.brand.font || "Segoe UI" }),
    freeze: h("select", {}, [["dim", "Làm tối (nền mờ, clip giữa)"], ["mono", "Đen trắng"]].map(([v, t]) => h("option", { value: v }, t))),
    rivals: h("textarea", { rows: 4, value: (ch.rivals || []).join("\n") }),
    min: h("input", { type: "number", min: "1", max: "120", value: ch.target_minutes[0], style: { width: "6rem" } }),
    max: h("input", { type: "number", min: "1", max: "120", value: ch.target_minutes[1], style: { width: "6rem" } }),
    disclaimer: h("textarea", { rows: 3, value: ch.disclaimer || "" }),
    style: h("textarea", { rows: 18, value: styleData?.text || "", style: { fontFamily: "Consolas, monospace", fontSize: ".85rem" } }),
  };
  f.provider.value = ch.voice.provider || "ai33";
  f.freeze.value = ch.brand.freeze || "dim";
  const stops = Object.fromEntries(["outline", "edit"].map((s) => [s, h("input", { type: "checkbox", checked: (ch.stop_after || []).includes(s) })]));
  for (const el of [...Object.values(f), ...Object.values(stops)]) el.addEventListener("input", mark);

  async function save() {
    const body = {
      name: f.name.value,
      niche: f.niche.value,
      voice: { provider: f.provider.value, voice_id: f.voice_id.value, speed: parseFloat(f.speed.value) || 1 },
      brand: { accent: f.accent.value.toUpperCase(), font: f.font.value, freeze: f.freeze.value },
      rivals: f.rivals.value.split("\n").map((x) => x.trim()).filter(Boolean),
      target_minutes: [parseInt(f.min.value, 10), parseInt(f.max.value, 10)],
      disclaimer: f.disclaimer.value,
      stop_after: Object.entries(stops).filter(([, el]) => el.checked).map(([k]) => k),
    };
    const out = await act(() => api("PUT", `/api/channels/${ch.id}`, body));
    if (!out) return;
    const st = await act(() => api("PUT", `/api/channels/${ch.id}/style`, { text: f.style.value }), "Đã lưu kênh.");
    if (!st) return;
    dirty = false;
    status.textContent = "";
    await loadChannels();
    setChannel(ch.id);
  }

  async function removeChannel() {
    const list = await act(() => api("GET", `/api/channels/${ch.id}/videos`));
    if (!list) return;
    const ok = await confirmBox(`Xoá kênh “${ch.name}”`,
      `Đưa cả kênh (${list.length} video, clip đã tải, giọng, bảng dựng, sổ phong cách) vào Thùng rác của Windows. `
      + "Lỡ tay thì mở Thùng rác, chọn thư mục kênh rồi bấm Khôi phục. Bản nháp trong CapCut vẫn giữ nguyên.", "🗑 Xoá kênh");
    if (!ok || !(await act(() => api("DELETE", `/api/channels/${ch.id}`), "Đã đưa kênh vào Thùng rác."))) return;
    dirty = false;
    await loadChannels();
    location.hash = "#/videos";
  }

  const field = (label, input, hint) => h("label", {}, h("span", {}, label), input, hint ? h("small", { class: "muted" }, hint) : null);
  add(root, 
    h("h1", {}, "Kênh"),
    h("p", { class: "muted" }, `Thư mục: kenh/${ch.slug}`),
    h("div", { class: "card" }, h("h2", {}, "Chung"),
      field("Chủ đề của kênh", f.niche, "Viết tiếng Việt được. AI chỉ chọn chủ đề và dựng video trong phạm vi này. Để trống thì AI theo sổ phong cách ở cuối trang."),
      h("div", { class: "grid2" },
        field("Tên kênh", f.name),
        field("Độ dài mục tiêu (phút)", h("div", { class: "row" }, f.min, "đến", f.max)),
        field("Màu chủ", f.accent, "Màu tô trên thẻ bài báo và chữ động."),
        field("Phông chữ", f.font, "Tên phông đã cài trong Windows."),
        field("Lời bình đè lên clip", f.freeze, "Khi lời bình chạy trên khung clip đã dừng, khung đó tối đi hay chuyển đen trắng."))),
    brandBox,
    h("div", { class: "card" }, h("h2", {}, "Giọng đọc"),
      h("div", { class: "grid2" },
        field("Nhà cung cấp", f.provider),
        field("Mã giọng", f.voice_id, "Lấy ở trang giọng của ai33.pro hoặc MiniMax. Đổi giọng chỉ áp dụng cho video sau, video đã đọc giữ giọng cũ."),
        field("Tốc độ (0,5–1,5)", f.speed))),
    h("div", { class: "card" }, h("h2", {}, "Dừng chờ bạn duyệt"),
      h("p", { class: "muted small" }, "Khi bật, ▶ Chạy tiếp sẽ dừng sau bước đó để bạn xem."),
      h("div", { class: "row" }, Object.entries(stops).map(([k, el]) => h("label", { class: "inline" }, el, `Sau ${STEP_NAMES[k]}`)))),
    h("div", { class: "card" }, h("h2", {}, "Kênh đối thủ và disclaimer"),
      h("div", { class: "grid2" },
        field("Kênh đối thủ (mỗi dòng một kênh)", f.rivals),
        field("Disclaimer cuối mô tả video", f.disclaimer))),
    h("div", { class: "card" }, h("h2", {}, "Sổ phong cách (style.md)"),
      h("p", { class: "muted small" }, "AI đọc sổ này mỗi lần viết dàn ý, xem clip và dựng. Viết bằng tiếng Anh."), f.style),
    h("div", { class: "card" }, h("h2", {}, "Xoá kênh"),
      h("p", { class: "muted small" }, "Kênh và mọi video của kênh vào Thùng rác của Windows, còn khôi phục được."),
      h("button", { class: "ghost danger", onclick: removeChannel }, "🗑 Xoá kênh này")),
    h("div", { class: "sticky-bar row" }, h("button", { class: "primary", onclick: save }, "💾 Lưu kênh"), status));
}
