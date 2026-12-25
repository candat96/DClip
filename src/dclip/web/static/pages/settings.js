// Trang Cài đặt: khoá dịch vụ (chỉ hiện đã có/chưa có), AI theo bước, Whisper, thư mục.
import { act, add, api, h, state } from "../app.js";

const KEY_NAMES = {
  AI33_API_KEY: "Khoá ai33.pro (giọng đọc)",
  MINIMAX_API_KEY: "Khoá MiniMax (giọng đọc)",
  MINIMAX_GROUP_ID: "Group ID MiniMax",
  NINEROUTER_API_KEY: "Khoá 9router",
  YOUTUBE_API_KEY: "Khoá YouTube Data API",
  PIXABAY_API_KEY: "Khoá Pixabay (ảnh minh hoạ, miễn phí)",
};
const STEP_LABELS = { outline: "Viết dàn ý", inspect: "Xem clip", edit: "Dựng bảng", rewrite: "Viết lại một đoạn",
  topic: "Chọn chủ đề (A–Z)", review: "Soát lời bình", publish: "Viết thẻ Đăng" };
const ENGINES = [["claude", "Claude (lệnh claude)"], ["antigravity", "Antigravity (lệnh agy)"]];

export async function render(root) {
  let s = await act(() => api("GET", "/api/settings"));
  if (!s) return;
  state.settings = s;
  const cfg = s.config;

  const keyRows = h("div");
  const drawKeys = () => keyRows.replaceChildren(...Object.entries(s.keys).map(([name, has]) => {
    const input = h("input", { type: "password", placeholder: has ? "Dán khoá mới để thay" : "Dán khoá vào đây", autocomplete: "off", "aria-label": KEY_NAMES[name] || name });
    return h("div", { class: "keyrow" },
      h("div", {}, h("div", {}, KEY_NAMES[name] || name), h("code", { class: "muted" }, name)),
      h("span", { class: `badge ${has ? "xong" : ""}` }, has ? "Đã có" : "Chưa có"),
      input,
      h("button", { onclick: async () => {
        if (!input.value.trim()) return;
        const out = await act(() => api("POST", "/api/settings/key", { name, value: input.value.trim() }), "Đã lưu khoá.");
        input.value = "";
        if (out) { s.keys[name] = out.has; drawKeys(); }
      } }, "Lưu"));
  }));
  drawKeys();

  const engines = Object.fromEntries(Object.keys(STEP_LABELS).map((k) => {
    const sel = h("select", {}, ENGINES.map(([v, t]) => h("option", { value: v }, t)));
    sel.value = cfg.ai.engine_by_step[k] || "claude";
    return [k, sel];
  }));
  const fallback = h("input", { type: "checkbox", checked: cfg.ai.fallback_on_quota });
  const batch = h("input", { type: "number", min: "1", max: "8", value: cfg.ai.inspect_batch, style: { width: "6rem" } });
  const timeout = h("input", { type: "number", min: "60", max: "3600", step: "60", value: cfg.ai.timeout_seconds, style: { width: "7rem" } });
  const model = h("select", {}, ["tiny.en", "base.en", "small.en", "medium.en", "large-v3"].map((m) => h("option", { value: m }, m)));
  model.value = cfg.whisper.model;
  const device = h("select", {}, [["auto", "Tự chọn (GPU nếu có)"], ["cuda", "GPU (CUDA)"], ["cpu", "CPU"]].map(([v, t]) => h("option", { value: v }, t)));
  device.value = cfg.whisper.device;
  const dataDir = h("input", { type: "text", value: cfg.data_dir, style: { width: "100%" } });
  const draftRoot = h("input", { type: "text", value: cfg.capcut.draft_root || "", placeholder: "Để trống: tự tìm CapCut", style: { width: "100%" } });

  async function save() {
    const out = await act(() => api("POST", "/api/settings", {
      data_dir: dataDir.value.trim(),
      ai: {
        engine_by_step: Object.fromEntries(Object.entries(engines).map(([k, el]) => [k, el.value])),
        fallback_on_quota: fallback.checked,
        inspect_batch: parseInt(batch.value, 10) || 4,
        timeout_seconds: parseInt(timeout.value, 10) || 900,
      },
      whisper: { model: model.value, device: device.value },
      capcut: { draft_root: draftRoot.value.trim() },
    }), "Đã lưu cài đặt.");
    if (out) s = out;
  }

  const machineRows = h("div");
  async function drawMachine() {
    const rows = await api("GET", "/api/machine").catch(() => null);
    if (!rows) return;
    const missing = rows.filter((r) => !r.ok);
    machineRows.replaceChildren(
      h("p", { class: "small muted" }, missing.length ? `Còn thiếu ${missing.length} thứ:` : "Máy này có đủ mọi thứ DClip cần."),
      ...rows.map((r) => h("div", { class: "machine-row" },
        h("span", { class: `badge ${r.ok ? "xong" : "can-chay-lai"}` }, r.ok ? "✓ Có" : "Thiếu"),
        h("div", {}, h("b", {}, r.name), h("span", { class: "muted small" }, ` · ${r.detail}`),
          r.fix ? h("div", { class: "small" }, ...r.fix.split("`").map((t, i) => (i % 2 ? h("code", {}, t) : t))) : null,
          r.id === "agy" && !r.ok ? h("button", { onclick: async () => {
            for (const el of Object.values(engines)) el.value = "claude";
            await save();
            drawMachine();
          } }, "Dùng Claude cho mọi việc") : null))),
      h("div", { class: "row" }, h("button", { class: "ghost", onclick: drawMachine }, "↻ Kiểm lại"),
        h("button", { class: "ghost", onclick: () => act(() => api("POST", "/api/report", {}), "Đã gói xong và mở thư mục. Gửi file DClip-bao-loi mới nhất cho người hỗ trợ.") }, "📦 Gói báo lỗi"),
        h("span", { class: "small muted" }, "Gồm nhật ký và thông tin máy. Không có khoá dịch vụ.")));
  }
  drawMachine();

  const field = (label, input, hint) => h("label", {}, h("span", {}, label), input, hint ? h("small", { class: "muted" }, hint) : null);
  add(root, 
    h("h1", {}, "Cài đặt"),
    h("p", { class: "muted small" }, `Cài đặt lưu ở ${s.root}\\config.yaml, khoá lưu ở ${s.root}\\.env.`),
    h("div", { class: "card" }, h("h2", {}, "Kiểm tra máy"), machineRows),
    h("div", { class: "card" }, h("h2", {}, "Khoá dịch vụ"),
      h("p", { class: "muted small" }, "Khoá chỉ được ghi vào máy này. DClip không bao giờ hiện lại khoá đã lưu."), keyRows),
    h("div", { class: "card" }, h("h2", {}, "AI"),
      h("div", { class: "grid2" }, Object.entries(engines).map(([k, el]) => field(STEP_LABELS[k], el))),
      h("div", { class: "row", style: { marginTop: ".8rem" } },
        h("label", { class: "inline" }, fallback, "Hết hạn mức thì tự chuyển sang bộ máy kia"),
        field("Số clip mỗi lần AI xem", batch),
        field("Chờ AI tối đa (giây)", timeout))),
    h("div", { class: "card" }, h("h2", {}, "Chép lời (Whisper)"),
      h("div", { class: "grid2" }, field("Mô hình", model, "small.en đủ tốt cho clip tiếng Anh."), field("Thiết bị", device))),
    h("div", { class: "card" }, h("h2", {}, "Thư mục"),
      h("div", { class: "stack" },
        field("Thư mục dữ liệu (kênh, video, clip)", dataDir, "Đổi thư mục không chuyển dữ liệu cũ sang."),
        field("Thư mục bản nháp CapCut", draftRoot, "Thư mục com.lveditor.draft. Chỉ điền khi DClip không tự tìm thấy."))),
    h("div", { class: "sticky-bar row" }, h("button", { class: "primary", onclick: save }, "💾 Lưu cài đặt")));
}
