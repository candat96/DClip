// Thẻ Giọng: mỗi đoạn lời bình có trình phát, độ dài, nút tải giọng lên (khi kênh dùng giọng tự thu).
import { act, add, api, fmtNum, h, state } from "../app.js";

export async function render(el, ctx) {
  const [edit, index, own] = await Promise.all([act(() => api("GET", `${ctx.base}/edit`)), act(() => api("GET", `${ctx.base}/voice`)),
    api("GET", `${ctx.base}/own`).catch(() => null)]);
  if (edit === undefined || index === undefined) return;
  const ownVoice = !!own?.voice_files?.length;
  const provider = ownVoice ? "own" : (state.channel.voice?.provider || "ai33");
  const items = index?.items || {};
  const narr = (edit?.segments || []).filter((s) => s.kind === "narration");
  add(el, h("div", { class: "row" },
    ownVoice
      ? h("span", {}, `Giọng của bạn (${own.voice_files.length} file): mỗi đoạn được cắt theo câu kịch bản của đoạn đó.`)
      : h("span", {}, `Giọng: ${provider === "upload" ? "tự thu, tải file lên" : provider} · mã giọng ${state.channel.voice?.voice_id || "chưa chọn"} · tốc độ ${fmtNum(state.channel.voice?.speed || 1, 2)}`),
    ownVoice ? null : h("a", { href: "#/kenh" }, "Đổi ở trang Kênh"),
    h("span", { class: "grow" }),
    h("button", { class: "primary", onclick: async () => { await act(() => api("POST", `${ctx.base}/run/voice`), "Đang tạo giọng…"); ctx.refresh(); } }, ownVoice ? "✂ Cắt giọng" : "🎙 Tạo giọng")));
  if (!narr.length) { add(el, h("p", { class: "muted" }, "Chưa có đoạn lời bình nào. Làm bảng dựng trước.")); return; }
  const total = narr.reduce((a, s) => a + (items[s.id]?.duration || 0), 0);
  add(el, h("p", { class: "muted small" }, `${narr.length} đoạn lời bình · đã có giọng ${narr.filter((s) => items[s.id]).length} đoạn · tổng ${fmtNum(total)} giây`));
  add(el, h("table", {}, h("thead", {}, h("tr", {}, ["Đoạn", "Lời bình", "Giọng", ""].map((t) => h("th", {}, t)))),
    h("tbody", {}, narr.map((s) => {
      const it = items[s.id];
      const up = provider === "upload" ? h("label", { class: "btn small" }, "Tải file lên…",
        h("input", { type: "file", accept: "audio/*", hidden: true, onchange: async (e) => {
          const f = e.target.files[0];
          if (!f) return;
          const form = new FormData();
          form.append("file", f, f.name);
          const out = await act(() => api("POST", `${ctx.base}/voice/${s.id}/upload`, form), `Đã nhận giọng đoạn ${s.id}.`);
          if (out) ctx.refresh();
        } })) : null;
      return h("tr", {},
        h("td", {}, h("b", {}, s.id)),
        h("td", { style: { maxWidth: "34rem" } }, s.text),
        h("td", {}, it ? [h("audio", { controls: true, preload: "none", src: `${ctx.base}/voice/${s.id}/audio?h=${it.hash}` }),
          h("div", { class: "small muted" }, `${fmtNum(it.duration)} giây`)] : h("span", { class: "muted" }, "chưa có")),
        h("td", {}, up));
    }))));
}
