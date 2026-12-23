// Thẻ Xem thử: ghép MP4 720p từ đúng dòng thời gian xuất CapCut rồi phát ngay trong app.
import { act, add, api, h } from "../app.js";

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
  add(el,
    h("video", { class: "preview-video", controls: true, preload: "metadata",
      src: `${ctx.base}/preview.mp4?t=${encodeURIComponent(info.made_at || "")}` }),
    h("p", { class: "small muted" }, `Ghép lúc ${(info.made_at || "").replace("T", " ")} · dài ${mins} phút ${secs} giây.`));
}
