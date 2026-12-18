// Trang danh sách video của kênh đang chọn.
import { act, add, api, ask, h, state, STATUS, STEP_NAMES } from "../app.js";

export async function render(root) {
  const ch = state.channel;
  const list = h("div", { class: "video-list" }, h("p", { class: "muted" }, "Đang tải…"));
  add(root, 
    h("div", { class: "row between" },
      h("div", {}, h("h1", {}, "Video"), h("p", { class: "muted" }, `Kênh ${ch.name}`)),
      h("button", { class: "primary", onclick: () => newVideo() }, "＋ Video mới")),
    list);
  const items = await act(() => api("GET", `/api/channels/${ch.id}/videos`));
  if (!items) return;
  if (!items.length) {
    list.replaceChildren(h("div", { class: "card empty" },
      h("p", {}, "Kênh này chưa có video nào."),
      h("button", { class: "primary", onclick: () => newVideo() }, "＋ Video mới")));
    return;
  }
  list.replaceChildren(...items.map((v) => {
    const label = v.step ? `${STEP_NAMES[v.step]}: ${STATUS[v.step_status] || v.step_status}` : "Xong cả 5 bước";
    return h("a", { class: "card video-card", href: `#/video/${encodeURIComponent(v.id)}` },
      h("h3", {}, v.topic),
      h("div", { class: "row between" },
        h("span", { class: "muted small" }, (v.created || "").slice(0, 10)),
        h("span", { class: `badge ${v.step ? v.step_status : "xong"}` }, label)));
  }));
}

async function newVideo() {
  const out = await ask("Video mới", [
    { name: "topic", label: "Chủ đề (tiếng Anh hoặc tiếng Việt)", placeholder: "Ví dụ: Walmart shelf price tags don't match the register" },
    { name: "links", label: "Link bài báo hay nguồn bạn đã có (mỗi dòng một link, có thể để trống)", type: "textarea", rows: 3 },
    { name: "notes", label: "Ghi chú cho AI (góc nhìn, điều muốn nhấn mạnh…)", type: "textarea", rows: 3 },
  ], "Tạo video");
  if (!out) return;
  const v = await act(() => api("POST", `/api/channels/${state.channel.id}/videos`, out), "Đã tạo video.");
  if (v) location.hash = `#/video/${encodeURIComponent(v.id)}`;
}
