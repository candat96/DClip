// Trang Cài đặt: khoá dịch vụ (chỉ hiện đã có/chưa có), AI theo bước, Whisper, thư mục.
import { act, add, api, h, state, toast } from "../app.js";

const KEY_NAMES = {
  AI33_API_KEY: "Khoá ai33.pro (giọng đọc)",
  MINIMAX_API_KEY: "Khoá MiniMax (giọng đọc)",
  MINIMAX_GROUP_ID: "Group ID MiniMax",
  LOCAL_AI_KEY: "Khoá AI nội bộ (chỉ khi máy chủ đòi khoá, Ollama không cần)",
  NINEROUTER_API_KEY: "Khoá 9router",
  YOUTUBE_API_KEY: "Khoá YouTube Data API",
  PIXABAY_API_KEY: "Khoá Pixabay (ảnh minh hoạ, miễn phí)",
};
const STEP_LABELS = { outline: "Viết dàn ý", inspect: "Xem clip", edit: "Dựng bảng", rewrite: "Viết lại một đoạn",
  topic: "Chọn chủ đề (A–Z)", review: "Soát lời bình", publish: "Viết thẻ Đăng" };
const ENGINES = [["claude", "Claude (lệnh claude)"], ["antigravity", "Antigravity (lệnh agy)"], ["local", "AI nội bộ (Ollama, máy chủ riêng)"]];
const ENGINE_OF_ROW = { claude: "claude", agy: "antigravity", local: "local" };
const ENGINE_NAME = { claude: "Claude", antigravity: "Antigravity", local: "AI nội bộ" };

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
  const local = cfg.ai.local || {};
  const localUrl = h("input", { type: "text", value: local.url || "", placeholder: "http://127.0.0.1:11434", style: { width: "100%" } });
  const localList = h("datalist", { id: "local-models" });
  const localModel = h("input", { type: "text", value: local.model || "", list: "local-models", placeholder: "Bấm Tìm mô hình rồi chọn", style: { width: "100%" } });
  const localVision = h("input", { type: "text", value: local.vision_model || "", list: "local-models", placeholder: "Để trống: dùng mô hình trên", style: { width: "100%" } });
  const localNote = h("p", { class: "small muted", role: "status" }, "Dùng Ollama trên máy này thì giữ nguyên địa chỉ. Máy chủ khác thì dán địa chỉ API kiểu OpenAI, ví dụ http://192.168.1.10:8000/v1.");
  const localBody = () => ({ url: localUrl.value.trim(), model: localModel.value.trim(), vision_model: localVision.value.trim() });
  async function findModels() {
    localNote.textContent = "Đang tìm mô hình…";
    const out = await act(() => api("POST", "/api/ai/local/models", localBody()));
    if (!out) { localNote.textContent = "Chưa nối được tới AI nội bộ."; return; }
    localList.replaceChildren(...out.models.map((m) => h("option", { value: m })));
    if (!localModel.value && out.models.length === 1) localModel.value = out.models[0];
    localNote.textContent = out.models.length ? `Nối được. Có ${out.models.length} mô hình: ${out.models.join(", ")}.`
      : "Nối được Ollama nhưng chưa có mô hình nào. Mở PowerShell, gõ ollama pull rồi tên mô hình, xong bấm lại.";
  }
  async function testLocal() {
    localNote.textContent = "Đang hỏi thử (lần đầu nạp mô hình có thể vài phút)…";
    const out = await act(() => api("POST", "/api/ai/local/test", localBody()));
    localNote.textContent = out ? `✓ Trả lời được sau ${out.seconds} giây. Nhớ bấm Lưu cài đặt.` : "Hỏi thử chưa được, xem dòng báo lỗi.";
  }
  async function useEverywhere(engine) {
    for (const el of Object.values(engines)) el.value = engine;
    await save();
    drawMachine();
  }

  const fallback = h("input", { type: "checkbox", checked: cfg.ai.fallback_on_quota });
  const batch = h("input", { type: "number", min: "1", max: "8", value: cfg.ai.inspect_batch, style: { width: "6rem" } });
  const timeout = h("input", { type: "number", min: "60", max: "3600", step: "60", value: cfg.ai.timeout_seconds, style: { width: "7rem" } });
  const model = h("select", {}, ["tiny.en", "base.en", "small.en", "medium.en", "large-v3"].map((m) => h("option", { value: m }, m)));
  model.value = cfg.whisper.model;
  const device = h("select", {}, [["auto", "Tự chọn (GPU nếu có)"], ["cuda", "GPU (CUDA)"], ["cpu", "CPU"]].map(([v, t]) => h("option", { value: v }, t)));
  device.value = cfg.whisper.device;
  const tiktok = h("select", {}, [["edge", "Edge của bạn"], ["chrome", "Chrome của bạn"], ["dclip", "Cửa sổ riêng của DClip (có nút ⤓ trên video)"]]
    .map(([v, t]) => h("option", { value: v }, t)));
  tiktok.value = (cfg.tiktok || {}).browser || "edge";
  const search = h("select", {}, [["edge", "Edge"], ["chrome", "Chrome"]].map(([v, t]) => h("option", { value: v }, t)));
  search.value = (cfg.tiktok || {}).search || "edge";
  const login = h("button", { onclick: async () => {
    if (!await save()) return;  // mở đúng trình duyệt vừa chọn
    const out = await act(() => api("POST", "/api/tiktok-login"));
    if (out) toast(out.message);
  } }, "🔑 Đăng nhập TikTok");
  const dataDir = h("input", { type: "text", value: cfg.data_dir, style: { width: "100%" } });
  const draftRoot = h("input", { type: "text", value: cfg.capcut.draft_root || "", placeholder: "Để trống: tự tìm CapCut", style: { width: "100%" } });

  async function save() {
    const out = await act(() => api("POST", "/api/settings", {
      data_dir: dataDir.value.trim(),
      ai: {
        engine_by_step: Object.fromEntries(Object.entries(engines).map(([k, el]) => [k, el.value])),
        local: localBody(),
        fallback_on_quota: fallback.checked,
        inspect_batch: parseInt(batch.value, 10) || 4,
        timeout_seconds: parseInt(timeout.value, 10) || 900,
      },
      whisper: { model: model.value, device: device.value },
      capcut: { draft_root: draftRoot.value.trim() },
      tiktok: { browser: tiktok.value, search: search.value },
    }), "Đã lưu cài đặt.");
    if (out) s = out;
    return out;
  }

  const machineRows = h("div");
  async function drawMachine() {
    const rows = await api("GET", "/api/machine").catch(() => null);
    if (!rows) return;
    const ready = rows.filter((r) => r.ok && ENGINE_OF_ROW[r.id]).map((r) => ENGINE_OF_ROW[r.id])[0];
    const missing = rows.filter((r) => !r.ok);
    machineRows.replaceChildren(
      h("p", { class: "small muted" }, missing.length ? `Còn thiếu ${missing.length} thứ:` : "Máy này có đủ mọi thứ DClip cần."),
      ...rows.map((r) => h("div", { class: "machine-row" },
        h("span", { class: `badge ${r.ok ? "xong" : "can-chay-lai"}` }, r.ok ? "✓ Có" : "Thiếu"),
        h("div", {}, h("b", {}, r.name), h("span", { class: "muted small" }, ` · ${r.detail}`),
          r.fix ? h("div", { class: "small" }, ...r.fix.split("`").map((t, i) => (i % 2 ? h("code", {}, t) : t))) : null,
          ENGINE_OF_ROW[r.id] && !r.ok && ready ? h("button", { onclick: () => useEverywhere(ready) }, `Dùng ${ENGINE_NAME[ready]} cho mọi việc`) : null))),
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
      h("p", { class: "muted small" }, "Chỉ cần một trong ba bộ máy. Bộ máy đã chọn mà máy này không có thì DClip tự dùng bộ máy có sẵn."),
      h("div", { class: "row", style: { marginBottom: ".8rem" } }, ENGINES.map(([v]) => h("button", { class: "ghost", onclick: () => useEverywhere(v) }, `Dùng ${ENGINE_NAME[v]} cho mọi việc`))),
      h("div", { class: "grid2" }, Object.entries(engines).map(([k, el]) => field(STEP_LABELS[k], el))),
      h("div", { class: "row", style: { marginTop: ".8rem" } },
        h("label", { class: "inline" }, fallback, "Hết hạn mức hoặc chưa cài thì tự chuyển sang bộ máy khác"),
        field("Số clip mỗi lần AI xem", batch),
        field("Chờ AI tối đa (giây)", timeout))),
    h("div", { class: "card" }, h("h2", {}, "AI nội bộ"), localNote, localList,
      h("div", { class: "stack" }, field("Địa chỉ", localUrl),
        h("div", { class: "grid2" }, field("Mô hình viết", localModel, "Cần mô hình đọc được đề bài dài (từ 32K token)."),
          field("Mô hình xem clip", localVision, "Phải là mô hình xem được ảnh."))),
      h("div", { class: "row", style: { marginTop: ".8rem" } }, h("button", { class: "ghost", onclick: findModels }, "🔍 Tìm mô hình"),
        h("button", { class: "ghost", onclick: testLocal }, "Hỏi thử"))),
    h("div", { class: "card" }, h("h2", {}, "Chép lời (Whisper)"),
      h("div", { class: "grid2" }, field("Mô hình", model, "small.en đủ tốt cho clip tiếng Anh."), field("Thiết bị", device))),
    h("div", { class: "card" }, h("h2", {}, "TikTok"), h("div", { class: "stack" },
      field("Nút Mở TikTok mở bằng", tiktok, "Chọn trình duyệt bạn đã đăng nhập TikTok: chép link video rồi bấm Dán & tải trong DClip. Cửa sổ riêng thì bấm nút ⤓ trên video."),
      field("AI tìm trong cửa sổ riêng bằng", search, "Edge và Chrome không cho app điều khiển hồ sơ hằng ngày của bạn, nên AI tìm trong một cửa sổ riêng và cửa sổ này phải đăng nhập riêng."),
      h("div", { class: "row" }, login),
      h("p", { class: "small muted" }, "Đăng nhập một lần trong cửa sổ riêng, xong thì đóng cửa sổ đó lại. Nên dùng tài khoản TikTok phụ. ",
        "Đăng nhập rồi TikTok vẫn có thể bắt kéo thanh trượt; khi đó kéo trong cửa sổ riêng."))),
    h("div", { class: "card" }, h("h2", {}, "Thư mục"),
      h("div", { class: "stack" },
        field("Thư mục dữ liệu (kênh, video, clip)", dataDir, "Đổi thư mục không chuyển dữ liệu cũ sang."),
        field("Thư mục bản nháp CapCut", draftRoot, "Thư mục com.lveditor.draft. Chỉ điền khi DClip không tự tìm thấy."))),
    h("div", { class: "sticky-bar row" }, h("button", { class: "primary", onclick: save }, "💾 Lưu cài đặt")));
}
