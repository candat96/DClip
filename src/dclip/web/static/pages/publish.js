// Thẻ Đăng: tiêu đề, chữ thumbnail, gợi ý ảnh thumbnail, mô tả YouTube — mỗi mục có nút chép.
import { act, add, api, h, postedBadge, toast } from "../app.js";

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
    else btn.textContent = pub ? "⟳ Viết lại" : "✍ AI viết tiêu đề, mô tả, thẻ";
  };
  const btn = h("button", { class: pub ? "" : "primary", onclick: write }, pub ? "⟳ Viết lại" : "✍ AI viết tiêu đề, mô tả, thẻ");
  add(el, h("div", { class: "row" },
    h("p", { class: "muted grow" }, "Dùng khi đăng lên YouTube. Video AI làm từ A–Z có sẵn mục này sau bước CapCut."), btn));
  const at = ctx.data.video.posted;
  add(el, h("div", { class: "row" }, at ? h("div", { class: "posted-note grow" }, postedBadge(at), " Đừng đăng lại video này.")
    : h("p", { class: "grow" }, "Đăng lên YouTube xong thì bấm nút này để khỏi đăng nhầm lần nữa."),
    h("button", { class: at ? "ghost" : "primary", onclick: () => ctx.markPosted() }, at ? "Bỏ dấu đã đăng" : "📤 Đánh dấu đã đăng")));
  if (pub && !at && ctx.data.publish && ctx.data.publish.stale) add(el, h("div", { class: "why row" },
    h("span", { class: "grow" }, "Lời bình đã đổi sau khi viết mục này. Xem lại tiêu đề và mô tả: còn đúng thì bấm giữ nguyên, không thì bấm ⟳ Viết lại (tốn lượt AI). Mốc chương thì app tự cập nhật."),
    h("button", { onclick: async () => { if (await act(() => api("POST", `${ctx.base}/publish/keep`), "Đã giữ tiêu đề và mô tả này.")) ctx.refresh(); } }, "✓ Vẫn đúng, giữ nguyên")));
  if (!pub) { add(el, h("p", { class: "muted" }, "Chưa có. Cần bảng dựng xong trước.")); return; }
  add(el,
    h("h3", {}, "Tiêu đề (chọn một)"),
    h("ol", { class: "publish" }, pub.titles.map((t, i) => h("li", {}, h("span", { class: "grow" }, t,
      (pub.titles_vi || [])[i] ? h("div", { class: "small muted" }, pub.titles_vi[i]) : null), copyBtn(t)))),
    h("h3", {}, "Chữ trên thumbnail"),
    h("ul", { class: "publish" }, (pub.thumbnail.texts || []).map((t) => h("li", {}, h("b", { class: "grow" }, t), copyBtn(t)))),
    h("h3", {}, "Gợi ý ảnh thumbnail (dán vào công cụ tạo ảnh)"),
    h("div", { class: "row" }, h("p", { class: "grow" }, pub.thumbnail.image_prompt || "—"), copyBtn(pub.thumbnail.image_prompt || "")),
    h("h3", {}, "Mô tả YouTube"),
    h("div", { class: "row" }, h("span", { class: "grow small muted" }, "Đã kèm mốc chương, nguồn số liệu, tên người quay clip và câu miễn trừ. Cắt thêm hay bớt trong CapCut thì sửa lại mốc chương cho khớp."), copyBtn(pub.description)),
    h("textarea", { rows: 16, readonly: true, class: "mono", "aria-label": "Mô tả YouTube" }, pub.description),
    pub.description_vi ? h("details", {}, h("summary", {}, "Nghĩa tiếng Việt của mô tả"), h("p", { style: { whiteSpace: "pre-wrap" } }, pub.description_vi)) : null,
    (pub.tags || []).length ? h("h3", {}, "Thẻ (dán vào ô Thẻ / Tags)") : null,
    (pub.tags || []).length ? h("div", { class: "row" }, h("p", { class: "grow" }, pub.tags.join(", ")), copyBtn(pub.tags.join(", "))) : null);
}
