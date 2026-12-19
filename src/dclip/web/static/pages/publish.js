// Thẻ Đăng: tiêu đề, chữ thumbnail, gợi ý ảnh thumbnail, mô tả YouTube — mỗi mục có nút chép.
import { act, add, api, h, toast } from "../app.js";

function copyBtn(text) {
  return h("button", { class: "small ghost", onclick: async () => {
    try { await navigator.clipboard.writeText(text); toast("Đã chép.", "ok"); }
    catch { toast("Không chép được. Bôi đen rồi Ctrl+C.", "err"); }
  } }, "Chép");
}

export async function render(el, ctx) {
  const pub = await act(() => api("GET", `${ctx.base}/publish`));
  if (pub === undefined) return;
  const write = async () => {
    btn.disabled = true;
    btn.textContent = "AI đang viết…";
    const out = await act(() => api("POST", `${ctx.base}/publish`), "Đã viết xong thẻ Đăng.");
    btn.disabled = false;
    if (out) ctx.refresh();
    else btn.textContent = pub ? "⟳ Viết lại" : "✍ AI viết tiêu đề, thumbnail, mô tả";
  };
  const btn = h("button", { class: pub ? "" : "primary", onclick: write }, pub ? "⟳ Viết lại" : "✍ AI viết tiêu đề, thumbnail, mô tả");
  add(el, h("div", { class: "row" },
    h("p", { class: "muted grow" }, "Dùng khi đăng lên YouTube. Video AI làm từ A–Z có sẵn mục này sau bước CapCut."), btn));
  if (!pub) { add(el, h("p", { class: "muted" }, "Chưa có. Cần bảng dựng xong trước.")); return; }
  add(el,
    h("h3", {}, "Tiêu đề (chọn một)"),
    h("ol", { class: "publish" }, pub.titles.map((t) => h("li", {}, h("span", { class: "grow" }, t), copyBtn(t)))),
    h("h3", {}, "Chữ trên thumbnail"),
    h("ul", { class: "publish" }, (pub.thumbnail.texts || []).map((t) => h("li", {}, h("b", { class: "grow" }, t), copyBtn(t)))),
    h("h3", {}, "Gợi ý ảnh thumbnail (dán vào công cụ tạo ảnh)"),
    h("div", { class: "row" }, h("p", { class: "grow" }, pub.thumbnail.image_prompt || "—"), copyBtn(pub.thumbnail.image_prompt || "")),
    h("h3", {}, "Mô tả YouTube"),
    h("div", { class: "row" }, h("span", { class: "grow small muted" }, "Đã kèm nguồn của số liệu dùng trong video và câu miễn trừ của kênh."), copyBtn(pub.description)),
    h("textarea", { rows: 12, readonly: true, class: "mono" }, pub.description));
}
