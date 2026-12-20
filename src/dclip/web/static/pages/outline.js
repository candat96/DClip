// Thẻ Dàn ý & tìm clip: chương, ô clip cần tìm (link 5 nền tảng), số liệu (Giữ/Bỏ).
import { act, add, api, h, toast } from "../app.js";

const CHECK = {
  "da-kiem": "Đã kiểm: câu trích có trong bài",
  "chua-khop": "Chưa khớp: không thấy câu trích trong bài",
  "khong-mo-duoc": "Không mở được bài",
  "chua-kiem": "Chưa kiểm",
};

export async function render(el, ctx) {
  const data = await act(() => api("GET", `${ctx.base}/outline`));
  if (data === undefined) return;
  if (!data) {
    add(el, h("p", { class: "muted" }, "Chưa có dàn ý. Bấm ▶ Chạy tiếp để AI viết dàn ý và danh sách clip cần tìm."));
    return;
  }
  let outline = data;
  const vi = (await api("GET", `${ctx.base}/vi`).catch(() => null)) || {};
  const viSlots = vi.slots || {};
  const viChapters = vi.chapters || {};
  const viLine = (text) => (text ? h("div", { class: "vi-line" }, text) : null);

  const save = async () => {
    const out = await act(() => api("PUT", `${ctx.base}/outline`, outline), "Đã lưu dàn ý.");
    if (out) outline = out;
  };

  const slotBox = (s) => {
    const describe = h("textarea", { rows: 2, value: s.describe, onchange: (e) => { s.describe = e.target.value; save(); } });
    const queries = h("textarea", { rows: 2, class: "query", value: (s.queries || []).join("\n"),
      onchange: (e) => { s.queries = e.target.value.split("\n").map((q) => q.trim()).filter(Boolean); save().then(() => ctx.refresh()); } });
    return h("div", { class: "slot" },
      h("div", { class: "row between" },
        h("b", {}, `Ô ${s.id}`),
        h("span", { class: "muted small" }, `${s.want_seconds?.[0] ?? "?"}–${s.want_seconds?.[1] ?? "?"} giây · ${stanceName(s.stance)}`)),
      h("label", {}, h("span", {}, "Cảnh cần tìm"), describe),
      viLine(viSlots[s.id]),
      (s.search || []).map((q) => h("div", {},
        h("span", { class: "query" }, q.query),
        h("div", { class: "links" }, q.links.map((l) => h("a", { href: l.url, target: "_blank", rel: "noopener" }, l.platform))))),
      h("details", {}, h("summary", { class: "small muted" }, "Sửa từ khoá tìm (mỗi dòng một từ khoá)"), queries));
  };

  const factBox = (f) => {
    const keep = (val) => { f.keep = val; save().then(() => ctx.refresh()); };
    const dropped = f.keep === false || (f.keep == null && f.check !== "da-kiem");
    return h("div", { class: `fact ${f.check}${dropped ? " dropped" : ""}` },
      h("div", { class: "row between" },
        h("b", {}, f.claim),
        h("span", { class: "row" },
          h("button", { class: `small${f.keep === true ? " primary" : ""}`, onclick: () => keep(f.keep === true ? null : true) }, "Giữ"),
          h("button", { class: `small${f.keep === false ? " primary" : ""}`, onclick: () => keep(f.keep === false ? null : false) }, "Bỏ"))),
      h("p", { class: "small" }, "“", f.quote, "”"),
      h("div", { class: "row small muted" },
        h("span", {}, CHECK[f.check] || f.check),
        h("span", {}, "·"),
        h("a", { href: f.url, target: "_blank", rel: "noopener" }, f.source_name || f.url),
        f.date ? h("span", {}, f.date) : null),
      h("p", { class: "small muted" }, f.keep === true ? "Bạn đã giữ: AI được dùng số liệu này."
        : f.keep === false ? "Bạn đã bỏ: AI không dùng." : f.check === "da-kiem" ? "AI được dùng." : "AI không dùng trừ khi bạn bấm Giữ."));
  };

  const allQueries = () => {
    const lines = [];
    const add = (s) => {
      lines.push(`${s.id}: ${s.describe}`);
      for (const q of s.search || []) for (const l of q.links) lines.push(`  ${l.platform}: ${l.url}`);
    };
    (outline.hook_slots || []).forEach(add);
    for (const c of outline.chapters || []) (c.slots || []).forEach(add);
    return lines.join("\n");
  };

  add(el, 
    h("div", { class: "row" },
      h("button", { class: "primary", onclick: () => act(() => api("POST", `${ctx.base}/open-folder/clips`)) }, "📂 Mở thư mục clip"),
      h("button", { onclick: async () => {
        await navigator.clipboard.writeText(allQueries()).then(() => toast("Đã chép danh sách tìm.", "ok"),
          () => toast("Không chép được. Bôi đen và chép tay.", "err"));
      } }, "📋 Chép danh sách tìm"),
      h("button", { class: "ghost", onclick: () => ctx.go("clips") }, "Sang thẻ Clip →")),
    h("details", { class: "card" }, h("summary", {}, h("b", {}, "Cách tải clip")),
      h("ol", { class: "small" },
        h("li", {}, "Bấm link nền tảng ở từng ô, mở clip hợp với mô tả."),
        h("li", {}, "Tải clip bằng trang hoặc tiện ích tải bạn quen dùng. Chọn loại giữ nguyên tên file có số mã clip (ví dụ TikTok 7301234567890123456) để DClip tự nhận nguồn."),
        h("li", {}, "Bỏ file vào thư mục clip (nút Mở thư mục clip) hoặc kéo thả vào thẻ Clip."),
        h("li", {}, "Chép link gốc của clip vào ô Link gốc ở thẻ Clip nếu DClip chưa nhận ra @tên."),
        h("li", {}, "Bạn tự chịu trách nhiệm về quyền dùng clip. Luôn ghi nguồn @tên trên video."))),
    h("div", { class: "card" },
      h("h3", {}, "Góc nhìn"),
      vi.angle ? h("p", { class: "vi-line" }, vi.angle) : null,
      h("p", { class: vi.angle ? "small muted" : "" }, outline.angle),
      vi.thesis && vi.thesis.length ? h("ul", { class: "vi-line" }, vi.thesis.map((t) => h("li", {}, t))) : null,
      h("ul", { class: vi.thesis && vi.thesis.length ? "small muted" : "" }, (outline.thesis || []).map((t) => h("li", {}, t)))),
    (outline.hook_slots || []).length ? h("div", { class: "card" }, h("h3", {}, "Mở đầu"), outline.hook_slots.map(slotBox)) : null,
    (outline.chapters || []).map((c, i) => h("div", { class: "card" },
      h("h3", {}, `Chương ${i + 1}: ${viChapters[c.id] || c.title}`),
      viChapters[c.id] ? h("div", { class: "small muted" }, c.title) : null,
      h("p", { class: "muted" }, c.point),
      (c.slots || []).map(slotBox),
      (c.facts || []).length ? h("h3", { style: { marginTop: ".8rem" } }, "Số liệu") : null,
      (c.facts || []).map(factBox))));
}

function stanceName(s) {
  return { complain: "người than phiền", defend: "người bênh vực", explain: "người giải thích", neutral: "trung lập" }[s] || s || "";
}
