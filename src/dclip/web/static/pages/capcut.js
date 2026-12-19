// Thẻ CapCut: xuất bản nháp, trạng thái, các việc cần thêm tay, mở CapCut.
import { act, add, api, confirmBox, h } from "../app.js";

export async function render(el, ctx) {
  const info = await act(() => api("GET", `${ctx.base}/capcut`));
  if (!info) return;
  const r = info.result;
  const run = async () => {
    if (r && !(await confirmBox("Xuất lại", "Video này đã xuất sang CapCut. Xuất lại sẽ thay bản nháp cũ của DClip (bản cũ được cất vào thùng rác của kênh). Bản nháp bạn tự tạo trong CapCut không bị đụng tới.", "Xuất lại"))) return;
    await act(() => api("POST", `${ctx.base}/run/capcut`), "Đang xuất sang CapCut…");
    ctx.refresh();
  };
  add(el, 
    info.has_capcut ? null : h("div", { class: "why loi" }, "Không thấy CapCut PC trên máy. Cài CapCut PC rồi mở nó một lần, hoặc chỉ thư mục bản nháp ở trang Cài đặt."),
    h("p", { class: "muted" }, "Đóng CapCut trước khi xuất. DClip chỉ ghi bản nháp khi CapCut đang đóng."),
    h("div", { class: "row" },
      h("button", { class: "primary", onclick: run }, r ? "⟳ Xuất lại sang CapCut" : "⇪ Xuất sang CapCut"),
      h("button", { onclick: () => act(() => api("POST", "/api/open-capcut")) }, "Mở CapCut")));
  if (!r) { add(el, h("p", { class: "muted" }, "Chưa xuất lần nào.")); return; }
  add(el, h("div", { class: "card", style: { marginTop: "1rem" } },
    h("p", {}, h("b", {}, "Đã xuất lúc: "), r.exported_at.replace("T", " ")),
    h("p", {}, h("b", {}, "Bản nháp: "), h("code", {}, r.draft)),
    info.draft ? null : h("p", { style: { color: "var(--warn)" } }, "Không còn thấy bản nháp này trong CapCut. Xuất lại nếu cần."),
    h("h3", {}, "Cần thêm tay trong CapCut"),
    (r.notes || []).length ? h("ul", {}, r.notes.map((n) => h("li", {}, n))) : h("p", { class: "muted" }, "Không có gì."),
    h("h3", {}, "Tiếp theo"),
    h("ol", { class: "small" }, h("li", {}, "Mở CapCut, chọn bản nháp có tên chủ đề video."),
      h("li", {}, "Xem lại từ đầu tới cuối, chỉnh chỗ cần chỉnh."),
      h("li", {}, "Export trong CapCut."))));
}
