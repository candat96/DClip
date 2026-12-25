// Thẻ Giọng: mỗi đoạn lời bình có trình phát, độ dài, kết quả AI soát giọng, và nút Đọc lại / Sửa lời / Tải file lên.
import { act, add, api, ask, confirmBox, fmtNum, h, state, toast } from "../app.js";

const MODE_TEXT = { "": "theo kênh", tts: "giọng AI", segments: "tải từng đoạn" };

export async function render(el, ctx) {
  const [edit, index, own] = await Promise.all([act(() => api("GET", `${ctx.base}/edit`)), act(() => api("GET", `${ctx.base}/voice`)),
    api("GET", `${ctx.base}/own`).catch(() => null)]);
  if (edit === undefined || index === undefined) return;
  const ownVoice = !!own?.voice_files?.length;
  const mode = ctx.data.video.voice_mode || "";
  const channelVoice = state.channel.voice || {};
  const voice = index?.voice || channelVoice;  // video đã đọc giữ giọng cũ khi kênh đổi giọng
  const channelProvider = voice.provider || "ai33";
  const oldVoice = ["provider", "voice_id", "speed"].some((k) => String(voice[k] ?? "") !== String(channelVoice[k] ?? ""));
  const provider = ownVoice ? "own" : (mode === "segments" ? "upload" : channelProvider);
  const tts = provider === "ai33" || provider === "minimax";
  const running = ctx.data.job && ["cho", "chay"].includes(ctx.data.job.status);
  const items = index?.items || {};
  const narr = (edit?.segments || []).filter((s) => s.kind === "narration");
  add(el, h("div", { class: "row" },
    ownVoice
      ? h("span", {}, `Giọng của bạn (${own.voice_files.length} file): mỗi đoạn được cắt theo câu kịch bản của đoạn đó.`)
      : h("span", {}, provider === "upload"
        ? `Giọng: bạn tải file lên cho từng đoạn (video này: ${MODE_TEXT[mode]}).`
        : `Giọng AI ${provider} · mã giọng ${voice.voice_id || "chưa chọn"} · tốc độ ${fmtNum(voice.speed || 1, 2)} (video này: ${MODE_TEXT[mode]})`),
    ownVoice ? null : h("a", { href: "#/kenh" }, "Đổi giọng ở trang Kênh"),
    h("span", { class: "grow" }),
    h("button", { class: "primary", disabled: running, onclick: async () => { await act(() => api("POST", `${ctx.base}/run/voice`), "Đang tạo giọng…"); ctx.refresh(); } },
      ownVoice ? "✂ Cắt giọng" : (provider === "upload" ? "✓ Kiểm giọng đã tải" : "🎙 Tạo giọng"))));
  if (tts && oldVoice) {
    add(el, h("div", { class: "why" }, `Kênh đã đổi sang giọng ${channelVoice.voice_id || "khác"}. Video này đọc từ trước nên giữ giọng cũ. `,
      h("button", { class: "small", disabled: running, onclick: async () => {
        if (!await confirmBox("Đổi video này sang giọng mới?", "Cả video phải đọc lại từ đầu (tính tiền đọc), và phải làm lại bản nháp CapCut.", "Đổi giọng")) return;
        const out = await act(() => api("POST", `${ctx.base}/voice/use-channel`), "Đã đổi. Bấm 🎙 Tạo giọng để đọc lại.");
        if (out) ctx.refresh();
      } }, "Dùng giọng mới của kênh")));
  }
  if (mode === "tts" && channelProvider === "upload") {
    add(el, h("div", { class: "why loi" }, "Video này đọc bằng giọng AI nhưng kênh chưa chọn giọng AI. Chọn ai33 hoặc MiniMax ở trang Kênh."));
  }
  if (!narr.length) { add(el, h("p", { class: "muted" }, "Chưa có đoạn lời bình nào. Làm bảng dựng trước.")); return; }
  const total = narr.reduce((a, s) => a + (items[s.id]?.duration || 0), 0);
  const bad = narr.filter((s) => items[s.id]?.check);
  add(el, h("p", { class: "muted small" }, `${narr.length} đoạn lời bình · đã có giọng ${narr.filter((s) => items[s.id]).length} đoạn · tổng ${fmtNum(total)} giây`
    + (tts ? " · AI tự nghe lại từng đoạn, đoạn lỗi được đọc lại tối đa 2 lần" : "")));
  if (bad.length) {
    add(el, h("div", { class: "why loi" }, h("b", {}, `${bad.length} đoạn AI soát thấy chưa ổn: `),
      bad.map((s) => s.id).join(", "), ". Nghe thử, rồi bấm Đọc lại, Sửa lời hoặc Tải file lên."));
  }

  async function redo(s, text) {
    const out = await act(() => api("POST", `${ctx.base}/voice/${s.id}/redo`, text === undefined ? {} : { text }));
    if (!out) return;
    const it = out.items?.[s.id];
    if (!it) toast(`Đã sửa lời đoạn ${s.id}. Tải file giọng mới cho đoạn này.`, "ok");
    else toast(it.check ? `Đoạn ${s.id}: ${it.check}` : `Đã đọc lại đoạn ${s.id}.`, it.check ? "err" : "ok");
    ctx.refresh();
  }

  async function editText(s) {
    const out = await ask(`Sửa lời đoạn ${s.id}`, [
      { name: "text", label: tts ? "Lời bình mới. Lưu xong DClip đọc lại riêng đoạn này." : "Lời bình mới. Lưu xong tải file giọng mới cho đoạn này.", type: "textarea", rows: 5, value: s.text },
    ], tts ? "Lưu & đọc lại" : "Lưu");
    if (!out || !out.text.trim() || out.text.trim() === s.text) return;
    await redo(s, out.text);
  }

  const busyRow = (btn, fn) => async () => { btn.disabled = true; const old = btn.textContent; btn.textContent = "Đang làm…"; await fn(); btn.disabled = false; btn.textContent = old; };

  add(el, h("table", {}, h("thead", {}, h("tr", {}, ["Đoạn", "Lời bình", "Giọng", ""].map((t) => h("th", {}, t)))),
    h("tbody", {}, narr.map((s) => {
      const it = items[s.id];
      const up = ownVoice ? null : h("label", { class: "btn small" }, "Tải file lên…",
        h("input", { type: "file", accept: "audio/*", hidden: true, onchange: async (e) => {
          const f = e.target.files[0];
          if (!f) return;
          const form = new FormData();
          form.append("file", f, f.name);
          const out = await act(() => api("POST", `${ctx.base}/voice/${s.id}/upload`, form), `Đã nhận giọng đoạn ${s.id}. Bấm ▶ Chạy tiếp để đo và xuất lại.`);
          if (out) ctx.refresh();
        } }));
      const again = tts ? h("button", { class: "small", disabled: running, title: "Đọc lại đoạn này, cùng chữ (tính tiền một lần đọc)" }, "🔁 Đọc lại") : null;
      if (again) again.onclick = busyRow(again, () => redo(s));
      const fix = ownVoice ? null : h("button", { class: "small", disabled: running, title: "Sửa chữ của riêng đoạn này" }, "✏ Sửa lời");
      if (fix) fix.onclick = () => editText(s);
      return h("tr", { class: it?.check ? "bad" : "" },
        h("td", {}, h("b", {}, s.id)),
        h("td", { style: { maxWidth: "34rem" } }, s.text,
          it?.check ? h("div", { class: "small check-bad" }, `⚠ ${it.check}`) : null),
        h("td", {}, it ? [h("audio", { controls: true, preload: "none", src: `${ctx.base}/voice/${s.id}/audio?h=${it.hash}&t=${Date.now()}` }),
          h("div", { class: "small muted" }, `${fmtNum(it.duration)} giây${it.hash?.startsWith("upload") ? " · file bạn tải" : ""}`)] : h("span", { class: "muted" }, "chưa có")),
        h("td", {}, h("div", { class: "seg-tools" }, again, fix, up)));
    }))));
}
