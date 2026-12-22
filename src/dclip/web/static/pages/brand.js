// Thẻ "Bộ nhận diện kênh" ở trang Kênh: ảnh đại diện, ảnh bìa, hình mờ để tải lên YouTube, và chữ để dán khi tạo kênh.
import { act, add, api, h, toast } from "../app.js";

const copy = async (text) => {
  try { await navigator.clipboard.writeText(text); toast("Đã chép.", "ok"); }
  catch { toast("Không chép được. Bôi đen và chép tay.", "err"); }
};

export async function brandCard(ch) {
  const base = `/api/channels/${ch.id}/brand`;
  let data = await act(() => api("GET", base));
  const card = h("div", { class: "card brand-kit" });
  if (!data) return card;

  const draw = () => {
    const t = data.text;
    const inputs = {
      handle: h("input", { type: "text", value: t.handle, placeholder: "@TenKenh" }),
      tagline: h("input", { type: "text", value: t.tagline, placeholder: "Câu ngắn tiếng Anh in dưới tên kênh trên ảnh bìa" }),
      description: h("textarea", { rows: 12, value: t.description }),
      keywords: h("textarea", { rows: 3, value: t.keywords }),
    };
    const textOf = () => Object.fromEntries(Object.entries(inputs).map(([k, el]) => [k, el.value]));
    const saveText = async (msg) => {
      const out = await act(() => api("PUT", base, textOf()), msg);
      if (out) data = out;
      return out;
    };
    const redraw = h("button", { onclick: async () => {
      redraw.disabled = true; redraw.textContent = "Đang vẽ…";
      if (await saveText()) {
        const out = await act(() => api("POST", `${base}/render`), "Đã vẽ lại ảnh kênh.");
        if (out) data = out;
      }
      draw();
    } }, Object.keys(data.files).length ? "🎨 Vẽ lại ảnh" : "🎨 Vẽ ảnh kênh");
    const row = (label, el, hint, value) => h("div", { class: "brand-field" },
      h("div", { class: "row between" }, h("b", {}, label),
        h("button", { class: "small ghost", onclick: () => copy(value ? value() : el.value) }, "📋 Chép")),
      el, hint ? h("small", { class: "muted" }, hint) : null);
    const img = (key, label, size, cls) => data.files[key]
      ? h("figure", { class: `brand-img ${cls}` },
          h("img", { src: data.files[key], alt: label }),
          h("figcaption", {}, h("b", {}, label), h("span", { class: "muted small" }, ` · ${size}`),
            h("a", { class: "small", href: data.files[key], download: "" }, " ⤓ Tải")))
      : null;
    card.replaceChildren();
    add(card,
      h("div", { class: "row between" }, h("h2", {}, "🪪 Bộ nhận diện kênh"),
        h("div", { class: "row" }, redraw,
          h("button", { class: "ghost", onclick: () => act(() => api("POST", `${base}/open-folder`)) }, "📂 Mở thư mục"))),
      h("p", { class: "muted small" }, "Ảnh và chữ để tải lên khi tạo kênh YouTube. Ảnh vẽ theo tên kênh và Màu chủ ở trên, nên đổi màu hay tên thì bấm Vẽ lại ảnh."),
      t.notes_vi ? h("details", { class: "brand-guide", open: !Object.keys(data.files).length || undefined },
        h("summary", {}, h("b", {}, "Cách tạo kênh với bộ này (tiếng Việt)")), h("div", { class: "small pre" }, t.notes_vi)) : null,
      Object.keys(data.files).length
        ? h("div", { class: "brand-imgs" },
            img("avatar", "Ảnh đại diện", "800×800", "round"),
            img("watermark", "Hình mờ trên video", "150×150", "mark"),
            img("banner", "Ảnh bìa", "2560×1440 — trên máy tính chỉ hiện dải giữa", "wide"))
        : h("p", { class: "muted" }, "Chưa có ảnh. Bấm 🎨 Vẽ ảnh kênh."),
      h("div", { class: "grid2" },
        row("Tên kênh", h("input", { type: "text", value: ch.name, readOnly: true }), "Đổi ở mục Chung.", () => ch.name),
        row("Handle (tên @)", inputs.handle, "YouTube báo đã có người dùng thì thêm chữ, ví dụ thêm US ở cuối.")),
      row("Câu ngắn trên ảnh bìa", inputs.tagline, "Sửa câu này rồi bấm Vẽ lại ảnh."),
      row("Mô tả kênh (dán vào mục Mô tả)", inputs.description),
      row("Từ khoá kênh", inputs.keywords, "Dán vào Cài đặt → Kênh → Từ khoá."),
      h("div", { class: "row" }, h("button", { onclick: () => saveText("Đã lưu chữ giới thiệu kênh.") }, "💾 Lưu chữ")));
  };
  draw();
  return card;
}
