// Trang danh sách video của kênh đang chọn.
import { LOOKS, NEW_LOOK } from "../looks.js";
import { act, add, api, h, postedBadge, state, STATUS, STEP_NAMES, toast, togglePosted } from "../app.js";

export async function render(root) {
  const ch = state.channel;
  const list = h("div", { class: "video-list" }, h("p", { class: "muted" }, "Đang tải…"));
  add(root, 
    h("div", { class: "row between" },
      h("div", {}, h("h1", {}, "Video"), h("p", { class: "muted" }, `Kênh ${ch.name}`)),
      h("div", { class: "row" },
        h("button", { class: "primary", onclick: () => autoVideo() }, "✨ AI làm từ A–Z"),
        h("button", { onclick: () => linkVideo() }, "🔗 Từ link YouTube"),
        h("button", { onclick: () => newVideo() }, "＋ Video mới"))),
    list);
  const items = await act(() => api("GET", `/api/channels/${ch.id}/videos`));
  if (!items) return;
  if (!items.length) {
    list.replaceChildren(h("div", { class: "card empty" },
      h("p", {}, "Kênh này chưa có video nào."),
      h("div", { class: "row" },
        h("button", { class: "primary", onclick: () => autoVideo() }, "✨ AI làm từ A–Z"),
        h("button", { onclick: () => linkVideo() }, "🔗 Từ link YouTube"),
        h("button", { onclick: () => newVideo() }, "＋ Video mới"))));
    return;
  }
  list.replaceChildren(...items.map((v) => {
    const label = v.step ? `${STEP_NAMES[v.step]}: ${STATUS[v.step_status] || v.step_status}` : "Xong cả 5 bước";
    const mark = !v.step || v.posted ? h("button", { class: "small ghost", onclick: async (e) => {
      e.preventDefault();  // thẻ là một đường link: bấm nút thì không mở video
      if (await togglePosted(`/api/channels/${ch.id}/videos/${encodeURIComponent(v.id)}`, v)) { root.replaceChildren(); render(root); }
    } }, v.posted ? "Bỏ dấu đã đăng" : "Đánh dấu đã đăng") : null;
    return h("a", { class: `card video-card${v.posted ? " posted" : ""}`, href: `#/video/${encodeURIComponent(v.id)}` },
      h("h3", {}, v.auto ? "✨ " : "", v.rival ? "🔗 " : "", v.topic || (v.rival ? "Chưa có chủ đề: phân tích video mẫu trước" : "AI đang chọn chủ đề…")),
      h("div", { class: "row between" },
        h("span", { class: "muted small" }, (v.created || "").slice(0, 10)),
        h("span", { class: "row" }, mark, postedBadge(v.posted) || h("span", { class: `badge ${v.step ? v.step_status : "xong"}` }, label))));
  }));
}

const VOICE_TYPES = ".mp3,.wav,.m4a,.ogg,.flac,.aac";

function radios(name, options, picked, onchange) {
  return h("div", { class: "row", role: "radiogroup" }, options.map(([value, label]) =>
    h("label", { class: "inline" }, h("input", { type: "radio", name, value, checked: value === picked,
      onchange: () => onchange(value) }), " ", label)));
}

// Ô chọn kiểu dựng, dùng chung cho mọi cách tạo video. `box.look()` là kiểu đang chọn.
function lookBox(name) {
  let look = NEW_LOOK;
  const help = h("p", { class: "small muted" });
  const drawHelp = () => { help.textContent = LOOKS[look].help; };
  drawHelp();
  const box = h("fieldset", {}, h("legend", {}, "Kiểu dựng"),
    radios(name, Object.entries(LOOKS).map(([k, v]) => [k, v.name]), look, (v) => { look = v; drawHelp(); }), help);
  return { box, look: () => look };
}

const VOICE_CHOICES = [["tts", "Giọng AI (khoá API)"], ["segments", "Tải từng đoạn"]];
const VOICE_HELP = {
  tts: "Đọc bằng giọng AI đã chọn ở trang Kênh (cần khoá ai33 hoặc MiniMax). AI tự nghe lại, đoạn đọc lỗi được đọc lại tối đa 2 lần.",
  segments: "Bạn tự thu hoặc tạo giọng ở nơi khác, rồi tải file lên cho từng đoạn ở thẻ Giọng.",
};
const defaultVoice = () => (state.channel.voice?.provider === "upload" ? "segments" : "tts");

function autoVideo() {
  const dlg = document.getElementById("dialog");
  let voiceMode = defaultVoice();
  const look = lookBox("az-look");
  const hint = h("input", { type: "text", placeholder: "Để trống thì AI tự tìm. Ví dụ: home insurance, renters, grocery prices" });
  const help = h("p", { class: "small muted" });
  const drawHelp = () => { help.textContent = VOICE_HELP[voiceMode]; };
  drawHelp();
  const form = h("form", { method: "dialog", class: "dlg wide" },
    h("h2", {}, "✨ AI làm từ A–Z"),
    h("ol", { class: "small" },
      h("li", {}, "AI đọc sổ phong cách của kênh, tìm tin mới và chọn chủ đề (tránh trùng video cũ, ghi rõ lý do và nguồn)."),
      h("li", {}, "AI nghiên cứu, viết dàn ý và đưa từ khoá tìm clip."),
      h("li", {}, h("b", {}, "Bạn tải clip"), " vào thư mục clips rồi bấm ▶ Chạy tiếp một lần."),
      h("li", {}, "AI xem clip, dựng bảng, tự soát lời bình, đọc giọng và tự nghe lại, xuất CapCut, viết tiêu đề và mô tả.")),
    h("label", {}, h("span", {}, "Hướng chủ đề (không bắt buộc)"), hint),
    h("fieldset", {}, h("legend", {}, "Giọng"),
      radios("az-voice", VOICE_CHOICES, voiceMode, (v) => { voiceMode = v; drawHelp(); }), help),
    look.box,
    h("p", { class: "small muted" }, "Không dừng chờ duyệt ở Dàn ý và Bảng dựng. Bạn vẫn sửa được mọi thứ sau đó."),
    h("div", { class: "row end" },
      h("button", { type: "button", class: "ghost", onclick: () => dlg.close() }, "Huỷ"),
      h("button", { type: "submit", class: "primary" }, "Bắt đầu")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    dlg.close();
    const out = await act(() => api("POST", `/api/channels/${state.channel.id}/videos/auto`, { voice_mode: voiceMode, hint: hint.value, look: look.look() }),
      "AI đang chọn chủ đề…");
    if (out) location.hash = `#/video/${encodeURIComponent(out.video.id)}`;
  });
  dlg.replaceChildren(form);
  dlg.onclose = null;
  dlg.showModal();
  hint.focus();
}

const YOUTUBE = /(?:youtube\.com\/(?:watch\?|shorts\/|live\/|embed\/)|youtu\.be\/)/i;

async function startFromLink(body) {
  const out = await act(() => api("POST", `/api/channels/${state.channel.id}/videos/from-link`, body), "AI đang đọc và phân tích video mẫu…");
  if (out) location.hash = `#/video/${encodeURIComponent(out.video.id)}/outline`;
  return out;
}

function linkVideo(link = "", note = "") {
  const dlg = document.getElementById("dialog");
  const url = h("input", { type: "text", required: true, placeholder: "https://www.youtube.com/watch?v=…" });
  const hint = h("input", { type: "text", placeholder: "Ví dụ: tập trung vào chuyện hoàn tiền" });
  const auto = h("input", { type: "checkbox" });
  const same = h("input", { type: "checkbox", checked: true });
  const look = lookBox("link-look");
  url.value = link;
  hint.value = note;
  const form = h("form", { method: "dialog", class: "dlg wide" },
    h("h2", {}, "🔗 Chủ đề từ link YouTube"),
    h("label", {}, h("span", {}, "Link video của kênh khác"), url),
    h("label", {}, h("span", {}, "Dặn thêm cho AI (không bắt buộc)"), hint),
    h("label", { class: "inline" }, same, " ", h("b", {}, "Làm đúng chủ đề này, theo đúng mạch kịch bản của họ")),
    h("p", { class: "small muted" }, "Tích: AI giữ nguyên chủ đề và thứ tự kể, không tự nghĩ chủ đề khác, kể cả khi kênh đã làm gần giống. Bỏ tích: AI chọn một góc riêng cùng đề tài."),
    h("ol", { class: "small" },
      h("li", {}, "DClip đọc tiêu đề, lượt xem và lời nói trong video đó."),
      h("li", {}, "AI phân tích bằng tiếng Việt: video nói gì, vì sao hút, mạch kể, điểm mạnh và điểm yếu."),
      h("li", {}, "AI tìm nguồn tin thật cho các con số rồi lập dàn ý.")),
    h("p", { class: "small muted" }, "Câu chữ và tiêu đề luôn viết mới, clip do bạn tìm: chép nguyên lời của họ dễ bị báo bản quyền và bị YouTube coi là nội dung lặp lại. Mất khoảng 5–15 phút."),
    look.box,
    h("label", { class: "inline" }, auto, " Làm luôn từ A–Z, không dừng chờ tôi duyệt bảng dựng"),
    h("div", { class: "row end" },
      h("button", { type: "button", class: "ghost", onclick: () => dlg.close() }, "Huỷ"),
      h("button", { type: "submit", class: "primary" }, "Phân tích & lập dàn ý")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!YOUTUBE.test(url.value)) { toast("Dán link một video YouTube.", "err"); url.focus(); return; }
    dlg.close();
    await startFromLink({ url: url.value.trim(), hint: hint.value, auto: auto.checked, same: same.checked, look: look.look() });
  });
  dlg.replaceChildren(form);
  dlg.onclose = null;
  dlg.showModal();
  url.focus();
}

function newVideo() {
  const dlg = document.getElementById("dialog");
  let scriptMode = "ai";
  let voiceMode = defaultVoice();
  const look = lookBox("new-look");
  const topic = h("input", { type: "text", required: true, placeholder: "Ví dụ: Walmart shelf price tags don't match the register" });
  const topicLabel = h("span", {}, "Chủ đề (tiếng Anh hoặc tiếng Việt)");
  const topicHelp = h("span", { class: "small muted" });
  const links = h("textarea", { rows: 2 });
  const notes = h("textarea", { rows: 2 });
  const script = h("textarea", { rows: 8, placeholder: "Dán kịch bản tiếng Anh vào đây." });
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
    const mine = scriptMode === "own";
    topicLabel.textContent = mine ? "Tiêu đề video của bạn (tiếng Anh)" : "Chủ đề (tiếng Anh hoặc tiếng Việt)";
    topic.placeholder = mine ? "Ví dụ: Homeowners Are FURIOUS After One Letter Ended Their Insurance"
      : "Ví dụ: Walmart shelf price tags don't match the register";
    topicHelp.textContent = mine ? "Giữ nguyên làm tiêu đề số 1 ở thẻ Đăng. AI dựa vào tiêu đề và kịch bản để lập dàn ý, tìm clip." : "";
    scriptBox.replaceChildren(...(mine
      ? [h("label", {}, h("span", {}, "Hoặc mở file .txt"), scriptFile), script, scriptCount,
        h("p", { class: "small muted" }, voiceMode === "own"
          ? "Có file giọng của bạn nên lời bình giữ đúng từng chữ theo giọng."
          : "Ở bước Dàn ý, AI đọc kịch bản trước: chỉ sửa lỗi chính tả, câu khó đọc, chữ không phải lời đọc (tiêu đề cảnh, [MUSIC]…), ghi lý do từng chỗ bằng tiếng Việt. Bản gốc được cất lại, bấm một nút là dùng lại.")]
      : [h("p", { class: "small muted" }, voiceMode === "own"
        ? "Không dán kịch bản: DClip chép lời từ file giọng và dùng làm kịch bản."
        : "AI nghiên cứu chủ đề và viết lời bình.")]));
    voiceBox.replaceChildren(...(voiceMode === "own"
      ? [voiceFiles, fileList, h("p", { class: "small muted" },
        "Một file cả bài, hoặc nhiều file ghép theo tên. DClip khớp giọng với kịch bản rồi cắt theo từng đoạn lời bình; chữ lời bình bị khoá theo giọng.")]
      : [h("p", { class: "small muted" }, VOICE_HELP[voiceMode])]));
  };
  draw();
  const form = h("form", { method: "dialog", class: "dlg wide" },
    h("h2", {}, "Video mới"),
    h("label", {}, topicLabel, topic, topicHelp),
    h("label", {}, h("span", {}, "Link bài báo hay nguồn bạn đã có (mỗi dòng một link, có thể để trống)"), links),
    h("label", {}, h("span", {}, "Ghi chú cho AI (góc nhìn, điều muốn nhấn mạnh…)"), notes),
    h("fieldset", {}, h("legend", {}, "Kịch bản"),
      radios("script-mode", [["ai", "AI viết"], ["own", "Kịch bản của tôi"]], scriptMode, (v) => { scriptMode = v; draw(); }),
      scriptBox),
    h("fieldset", {}, h("legend", {}, "Giọng"),
      radios("voice-mode", [...VOICE_CHOICES, ["own", "File giọng cả bài"]], voiceMode, (v) => { voiceMode = v; draw(); }),
      voiceBox),
    look.box,
    h("div", { class: "row end" },
      h("button", { type: "button", class: "ghost", onclick: () => dlg.close() }, "Huỷ"),
      h("button", { type: "submit", class: "primary" }, "Tạo video")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (scriptMode === "own" && !script.value.trim()) { toast("Dán kịch bản hoặc chọn file .txt.", "err"); return; }
    if (!topic.value.trim()) { toast(scriptMode === "own" ? "Nhập tiêu đề video." : "Nhập chủ đề video.", "err"); return; }
    if (voiceMode === "own" && !voiceFiles.files.length) { toast("Chọn file giọng.", "err"); return; }
    if (YOUTUBE.test(topic.value)) {  // dán link video vào ô chủ đề: chuyển sang đúng chỗ
      if (scriptMode === "own" || voiceMode === "own") { toast("Ô này cần tiêu đề, không phải link YouTube.", "err"); return; }
      linkVideo(topic.value.trim(), notes.value.trim());
      return;
    }
    dlg.close();
    const v = await act(() => api("POST", `/api/channels/${state.channel.id}/videos`,
      { topic: topic.value, title: scriptMode === "own" ? topic.value : "", links: links.value, notes: notes.value,
        voice_mode: voiceMode === "own" ? "" : voiceMode, look: look.look() }));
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
