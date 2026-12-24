// Thẻ Xem thử: ghép MP4 720p từ đúng dòng thời gian xuất CapCut rồi phát ngay trong app.
import { act, add, api, confirmBox, h } from "../app.js";

export async function render(el, ctx) {
  const info = await act(() => api("GET", `${ctx.base}/preview`));
  if (!info) return;
  const job = ctx.data.job;
  const busy = job && ["cho", "chay"].includes(job.status);
  const making = busy && job.title === "Xem thử";
  const make = async () => {
    if (await act(() => api("POST", `${ctx.base}/preview`), "Đang ghép bản xem thử… Xem tiến độ ở Nhật ký.")) ctx.refresh();
  };
  const label = making ? "Đang ghép…" : info.ready ? "⟳ Ghép lại" : "🎬 Ghép bản xem thử";
  add(el, h("div", { class: "row" },
    h("p", { class: "muted grow" },
      "Bản MP4 720p ghép từ đúng thứ sẽ xuất sang CapCut: clip, thẻ chữ, bài báo, giọng, phụ đề. ",
      "Chuyển cảnh chỉ cắt thẳng; muốn y hệt thì xem trong CapCut. Lần đầu mất vài phút, lần sau chỉ ghép lại cảnh đã đổi."),
    h("button", { class: info.ready && !info.stale ? "" : "primary", disabled: busy, onclick: make }, making ? h("span", { class: "spin sm" }) : null, label)));
  if (!ctx.data.state.steps.voice || ctx.data.state.steps.voice.status !== "xong") {
    add(el, h("p", { class: "muted" }, "Cần xong bước Bảng dựng và Giọng trước."));
  }
  if (!info.ready) {
    if (!making) add(el, h("p", { class: "muted" }, "Chưa có bản xem thử."));
    return;
  }
  if (info.stale) {
    add(el, h("div", { class: "why" }, "Bảng dựng, giọng hoặc clip đã đổi sau lần ghép này. Bấm ⟳ Ghép lại để xem bản mới."));
  }
  const mins = Math.floor((info.seconds || 0) / 60), secs = Math.round((info.seconds || 0) % 60);
  const video =
    h("video", { class: "preview-video", controls: true, preload: "metadata",
      src: `${ctx.base}/preview.mp4?t=${encodeURIComponent(info.made_at || "")}` });
  const seek = (at) => { video.currentTime = Math.max(0, at - 1); video.play().catch(() => {}); video.scrollIntoView({ behavior: "smooth", block: "center" }); };
  const check = info.checkup ? checkBox(info.checkup, ctx, { busy, seek, stale: info.stale }) : null;
  if (check && info.checkup.bad) add(el, check);
  add(el, video,
    h("p", { class: "small muted" }, `Ghép lúc ${(info.made_at || "").replace("T", " ")} · dài ${mins} phút ${secs} giây.`));
  if (check && !info.checkup.bad) add(el, check);
}

// Kết quả máy soát video: mỗi dòng nói rõ giây nào, hỏng gì, sửa ở đâu.
const LEVEL = { loi: ["loi", "Nên sửa"], xem: ["can-chay-lai", "Nên xem lại"], capcut: ["cho-ban", "Làm trong CapCut"] };
function checkBox(data, ctx, { busy, seek, stale }) {
  const canTrim = data.items.some((i) => i.do === "trim");
  const trim = async (e) => {
    if (!await confirmBox("Tự cắt chỗ đen, chỗ im", "DClip cắt phần đen màn hình hoặc im hẳn ở đầu và cuối các đoạn clip, rồi chạy tiếp để ghi lại bản nháp CapCut. Đóng CapCut trước. Những gì bạn đã chỉnh trong bản nháp CapCut cũ sẽ phải chỉnh lại.", "Cắt")) return;
    e.target.disabled = true;
    const out = await act(() => api("POST", `${ctx.base}/edit/trim`));
    if (out && out.notes.length) await act(() => api("POST", `${ctx.base}/continue`), `Đã cắt ${out.notes.length} đoạn. Đang ghi lại bản nháp; xong thì bấm Ghép lại bản xem thử.`);
    else if (out) await confirmBox("Không có chỗ nào cắt được", "Chỗ đen hoặc im nằm giữa clip. Sang thẻ Bảng dựng, sửa giây vào, giây ra của đoạn đó.", "Đã hiểu");
    ctx.refresh();
  };
  return h("div", { class: "card checkup" }, h("h3", {}, "🩺 Máy soát video"),
    stale ? h("p", { class: "small muted" }, "Kết quả này của bản ghép cũ. Ghép lại để soát bản mới.") : null,
    !data.items.length ? h("p", {}, "✓ Không thấy chỗ nào hỏng: không có màn hình đen, không có chỗ im bất thường, giọng đọc khớp kịch bản.") : null,
    ...data.items.map((i) => h("div", { class: "machine-row" }, h("span", { class: `badge ${LEVEL[i.level][0]}` }, LEVEL[i.level][1]),
      h("div", {}, h("b", {}, i.text), h("div", { class: "small muted" }, i.fix),
        h("div", { class: "row" }, i.at !== null ? h("button", { class: "small ghost", onclick: () => seek(i.at) }, "▶ Xem chỗ này") : null,
          i.tab ? h("button", { class: "small ghost", onclick: () => ctx.go(i.tab) }, { edit: "Sang Bảng dựng", voice: "Sang Giọng", clips: "Sang Clip" }[i.tab]) : null)))),
    canTrim ? h("button", { class: "primary", disabled: busy, onclick: trim }, "✂ Tự cắt chỗ đen, chỗ im") : null);
}
