// Trang danh sách video của kênh đang chọn.
import { act, add, api, h, state, STATUS, STEP_NAMES, toast } from "../app.js";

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

const VOICE_TYPES = ".mp3,.wav,.m4a,.ogg,.flac,.aac";

function radios(name, options, picked, onchange) {
  return h("div", { class: "row", role: "radiogroup" }, options.map(([value, label]) =>
    h("label", { class: "inline" }, h("input", { type: "radio", name, value, checked: value === picked,
      onchange: () => onchange(value) }), " ", label)));
}

function newVideo() {
  const dlg = document.getElementById("dialog");
  let scriptMode = "ai";
  let voiceMode = "tts";
  const topic = h("input", { type: "text", required: true, placeholder: "Ví dụ: Walmart shelf price tags don't match the register" });
  const links = h("textarea", { rows: 2 });
  const notes = h("textarea", { rows: 2 });
  const script = h("textarea", { rows: 8, placeholder: "Dán kịch bản tiếng Anh vào đây. Lời bình sẽ giữ đúng từng chữ." });
  const scriptFile = h("input", { type: "file", accept: ".txt,text/plain", onchange: async (e) => {
    const f = e.target.files[0];
    if (f) { script.value = await f.text(); count(); }
  } });
  const scriptCount = h("span", { class: "small muted" });
  const count = () => {
    const n = script.value.trim().split(/\s+/).filter(Boolean).length;
    scriptCount.textContent = n ? `${n} từ · khoảng ${(n / 2.6 / 60).toFixed(1)} phút đọc` : "";
  };
  script.addEventListener("input", count);
  const voiceFiles = h("input", { type: "file", multiple: true, accept: VOICE_TYPES, onchange: () => drawFiles() });
  const fileList = h("p", { class: "small muted" });
  const drawFiles = () => {
    const names = [...voiceFiles.files].map((f) => f.name).sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
    fileList.textContent = names.length > 1 ? `Ghép theo thứ tự: ${names.join(" → ")}` : (names[0] || "");
  };
  const scriptBox = h("div", { class: "stack" });
  const voiceBox = h("div", { class: "stack" });
  const draw = () => {
    scriptBox.replaceChildren(...(scriptMode === "own"
      ? [h("label", {}, h("span", {}, "Hoặc mở file .txt"), scriptFile), script, scriptCount]
      : [h("p", { class: "small muted" }, voiceMode === "own"
        ? "Không dán kịch bản: DClip chép lời từ file giọng và dùng làm kịch bản."
        : "AI nghiên cứu chủ đề và viết lời bình.")]));
    voiceBox.replaceChildren(...(voiceMode === "own"
      ? [voiceFiles, fileList, h("p", { class: "small muted" },
        "Một file cả bài, hoặc nhiều file ghép theo tên. DClip khớp giọng với kịch bản rồi cắt theo từng đoạn lời bình; chữ lời bình bị khoá theo giọng.")]
      : [h("p", { class: "small muted" }, "Đọc bằng giọng đã chọn ở trang Kênh.")]));
  };
  draw();
  const form = h("form", { method: "dialog", class: "dlg wide" },
    h("h2", {}, "Video mới"),
    h("label", {}, h("span", {}, "Chủ đề (tiếng Anh hoặc tiếng Việt)"), topic),
    h("label", {}, h("span", {}, "Link bài báo hay nguồn bạn đã có (mỗi dòng một link, có thể để trống)"), links),
    h("label", {}, h("span", {}, "Ghi chú cho AI (góc nhìn, điều muốn nhấn mạnh…)"), notes),
    h("fieldset", {}, h("legend", {}, "Kịch bản"),
      radios("script-mode", [["ai", "AI viết"], ["own", "Kịch bản của tôi"]], scriptMode, (v) => { scriptMode = v; draw(); }),
      scriptBox),
    h("fieldset", {}, h("legend", {}, "Giọng"),
      radios("voice-mode", [["tts", "Giọng của kênh"], ["own", "File giọng của tôi"]], voiceMode, (v) => { voiceMode = v; draw(); }),
      voiceBox),
    h("div", { class: "row end" },
      h("button", { type: "button", class: "ghost", onclick: () => dlg.close() }, "Huỷ"),
      h("button", { type: "submit", class: "primary" }, "Tạo video")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (scriptMode === "own" && !script.value.trim()) { toast("Dán kịch bản hoặc chọn file .txt.", "err"); return; }
    if (voiceMode === "own" && !voiceFiles.files.length) { toast("Chọn file giọng.", "err"); return; }
    dlg.close();
    const v = await act(() => api("POST", `/api/channels/${state.channel.id}/videos`,
      { topic: topic.value, links: links.value, notes: notes.value }));
    if (!v) return;
    const base = `/api/channels/${state.channel.id}/videos/${encodeURIComponent(v.id)}`;
    let ok = true;
    if (scriptMode === "own") ok = !!(await act(() => api("PUT", `${base}/script`, { text: script.value })));
    if (ok && voiceMode === "own") {
      const fd = new FormData();
      for (const f of voiceFiles.files) fd.append("files", f, f.name);
      ok = !!(await act(() => api("POST", `${base}/own-voice`, fd)));
    }
    if (ok) toast("Đã tạo video.", "ok");
    location.hash = `#/video/${encodeURIComponent(v.id)}`;
  });
  dlg.replaceChildren(form);
  dlg.onclose = null;
  dlg.showModal();
  topic.focus();
}
