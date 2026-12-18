// Trang một video: dải 5 bước, nút chạy, nhật ký, và một thẻ cho từng bước.
import { act, add, api, ask, confirmBox, guardLeave, h, onLeave, state, STATUS, STEP_NAMES, STEPS, toast } from "../app.js";
import * as outline from "./outline.js";
import * as clips from "./clips.js";
import * as edit from "./edit.js";
import * as voice from "./voice.js";
import * as capcut from "./capcut.js";

const TABS = { outline, clips, edit, voice, capcut };
const TAB_TITLES = { outline: "Dàn ý & tìm clip", clips: "Clip", edit: "Bảng dựng", voice: "Giọng", capcut: "CapCut" };
const POLL_MS = 1500;

export async function render(root, vid, tab) {
  const cid = state.channel.id;
  const base = `/api/channels/${cid}/videos/${encodeURIComponent(vid)}`;
  let data = await act(() => api("GET", base));
  if (!data) {
    add(root, h("div", { class: "card" }, h("p", {}, "Không mở được video này."), h("a", { href: "#/videos" }, "← Về danh sách")));
    return;
  }
  let current = TABS[tab] ? tab : (data.next || "capcut");
  let lastSig = "";
  let timer = null;
  let alive = true;
  const tabState = { dirty: false };

  const title = h("h1", {}, data.video.topic);
  const strip = h("div", { class: "steps" });
  const why = h("div");
  const runBtn = h("button", { class: "primary", onclick: () => runOn() }, "▶ Chạy tiếp");
  const stopBtn = h("button", { onclick: () => stop() }, "⏸ Tạm dừng");
  const rerun = h("select", { "aria-label": "Chạy lại từ bước", onchange: (e) => rerunFrom(e) },
    h("option", { value: "" }, "Chạy lại từ…"), STEPS.map((s) => h("option", { value: s }, STEP_NAMES[s])));
  const jobLine = h("span", { class: "muted small" });
  const logBox = h("div", { class: "log", tabindex: "0", "aria-label": "Nhật ký" });
  const tabBox = h("div");
  const ownBox = h("div", { class: "row" });
  const ownCard = h("details", { class: "card" }, h("summary", {}, "Kịch bản & giọng"), ownBox);

  add(root, 
    h("p", {}, h("a", { href: "#/videos" }, "← Video")),
    h("div", { class: "row between" }, h("div", { class: "grow" }, title,
      h("p", { class: "muted small" }, `${data.video.id} · thư mục: ${data.folder}`)),
      h("button", { class: "ghost", onclick: () => editTopic() }, "Sửa chủ đề")),
    strip,
    h("div", { class: "row" }, runBtn, stopBtn, rerun, jobLine,
      h("span", { class: "grow" }),
      h("button", { class: "ghost", onclick: () => act(() => api("POST", `${base}/open-folder/video`)) }, "📂 Mở thư mục video")),
    why,
    ownCard,
    h("details", { class: "card", open: true }, h("summary", {}, "Nhật ký"), logBox),
    tabBox);

  const ctx = {
    base, cid, vid,
    get data() { return data; },
    refresh: () => poll(true),
    setDirty: (on) => { tabState.dirty = on; },
    go: (t) => showTab(t),
  };

  function drawStrip() {
    const steps = data.state.steps;
    strip.replaceChildren(...STEPS.map((s, i) => {
      const st = steps[s] || { status: "chua-chay" };
      return h("button", { class: `step${s === current ? " on" : ""}`, onclick: () => showTab(s) },
        h("span", { class: "n" }, `Bước ${i + 1}`),
        h("span", { class: "name" }, TAB_TITLES[s]),
        h("span", { class: `badge ${st.status}` }, STATUS[st.status] || st.status));
    }));
    const running = data.job && ["cho", "chay"].includes(data.job.status);
    runBtn.disabled = running || !data.next;
    stopBtn.disabled = !running;
    rerun.disabled = running;
    jobLine.textContent = running ? `Đang chạy: ${data.job.title}…` : (data.next ? "" : "Đã xong cả 5 bước.");
    const msgs = [];
    for (const s of STEPS) {
      const st = steps[s];
      if (st && st.status === "cho-ban" && st.why) msgs.push(h("div", { class: "why" }, h("b", {}, `${STEP_NAMES[s]}: `), st.why));
      if (st && st.status === "loi" && st.error) msgs.push(h("div", { class: "why loi" }, h("b", {}, `${STEP_NAMES[s]} lỗi: `), st.error));
    }
    why.replaceChildren(...msgs);
  }

  async function drawLog() {
    const out = await api("GET", `${base}/log`).catch(() => null);
    if (!out) return;
    const atBottom = logBox.scrollTop + logBox.clientHeight >= logBox.scrollHeight - 24;
    const text = out.lines.join("\n") || "(chưa có nhật ký)";
    if (logBox.textContent !== text) {
      logBox.textContent = text;
      if (atBottom) logBox.scrollTop = logBox.scrollHeight;
    }
  }

  function showTab(t) {
    if (t === current && tabBox.childElementCount) return;
    if (tabState.dirty && !window.confirm("Có thay đổi chưa lưu. Bỏ thay đổi?")) return;
    tabState.dirty = false;
    current = t;
    history.replaceState(null, "", `#/video/${encodeURIComponent(vid)}/${t}`);
    drawStrip();
    drawTab();
  }

  function drawTab() {
    tabBox.replaceChildren();
    const el = h("section", { class: "card" }, h("h2", {}, TAB_TITLES[current]));
    tabBox.append(el);
    TABS[current].render(el, ctx);
  }

  async function poll(force = false) {
    const fresh = await api("GET", base).catch(() => null);
    if (!alive || !fresh) return;
    data = fresh;
    const sig = JSON.stringify([data.state.steps, data.job && data.job.status]);
    drawStrip();
    drawLog();
    if ((force || sig !== lastSig) && !tabState.dirty) drawTab();
    lastSig = sig;
  }

  async function runOn() {
    const out = await act(() => api("POST", `${base}/continue`));
    if (out && !out.job) toast("Đã xong cả 5 bước.");
    poll();
  }

  async function rerunFrom(e) {
    const step = e.target.value;
    e.target.value = "";
    if (!step) return;
    const ok = await confirmBox("Chạy lại", `Chạy lại từ bước ${STEP_NAMES[step]}? Các bước sau sẽ phải chạy lại.`, "Chạy lại");
    if (!ok) return;
    await act(() => api("POST", `${base}/continue`, { from: step }));
    poll(true);
  }

  async function stop() {
    await act(() => api("POST", `${base}/stop`), "Sẽ dừng ở chỗ dừng được gần nhất.");
    poll();
  }

  async function drawOwn() {
    const own = await api("GET", `${base}/own`).catch(() => null);
    if (!own) return;
    const scriptText = own.script ? `Kịch bản của bạn: ${own.lines} câu.` : "Kịch bản: AI viết.";
    const voiceText = own.voice_files.length
      ? `Giọng của bạn: ${own.voice_files.length} file${own.locked ? ", chữ lời bình khoá theo giọng" : ""}.`
      : "Giọng: đọc bằng giọng của kênh.";
    ownCard.querySelector("summary").textContent = `Kịch bản & giọng · ${own.script ? "của bạn" : "AI viết"} · ${own.voice_files.length ? "giọng của bạn" : "giọng kênh"}`;
    const pick = h("input", { type: "file", multiple: true, accept: ".mp3,.wav,.m4a,.ogg,.flac,.aac", hidden: true,
      onchange: async (e) => {
        if (!e.target.files.length) return;
        const fd = new FormData();
        for (const f of e.target.files) fd.append("files", f, f.name);
        if (await act(() => api("POST", `${base}/own-voice`, fd), "Đã lưu file giọng. Chạy lại từ bước Giọng.")) { drawOwn(); poll(); }
      } });
    ownBox.replaceChildren(
      h("div", { class: "grow" }, h("div", {}, scriptText), h("div", {}, voiceText)),
      h("button", { class: "ghost", onclick: () => editScript(own.script || "") }, own.script ? "Sửa kịch bản" : "Dán kịch bản"),
      pick,
      h("button", { class: "ghost", onclick: () => pick.click() }, own.voice_files.length ? "Đổi file giọng" : "Dùng file giọng của tôi"),
      own.voice_files.length ? h("button", { class: "ghost", onclick: () => dropVoice() }, "Bỏ giọng của tôi") : null);
  }

  async function editScript(text) {
    const out = await ask("Kịch bản của bạn", [
      { name: "text", label: "Lời bình giữ đúng từng chữ. Để trống thì AI viết.", type: "textarea", rows: 14, value: text },
    ]);
    if (!out) return;
    if (await act(() => api("PUT", `${base}/script`, out), "Đã lưu kịch bản. Chạy lại từ Bảng dựng để dựng theo kịch bản mới.")) { drawOwn(); poll(); }
  }

  async function dropVoice() {
    if (!await confirmBox("Bỏ giọng của bạn", "Video sẽ đọc bằng giọng của kênh. File giọng đã tải lên bị xoá khỏi video này.", "Bỏ giọng")) return;
    if (await act(() => api("DELETE", `${base}/own-voice`), "Đã bỏ giọng của bạn.")) { drawOwn(); poll(); }
  }

  async function editTopic() {
    const out = await ask("Sửa chủ đề", [
      { name: "topic", label: "Chủ đề", value: data.video.topic },
      { name: "links", label: "Link nguồn (mỗi dòng một link)", type: "textarea", rows: 3, value: (data.video.links || []).join("\n") },
      { name: "notes", label: "Ghi chú cho AI", type: "textarea", rows: 3, value: data.video.notes || "" },
    ]);
    if (!out) return;
    const v = await act(() => api("PUT", base, out), "Đã lưu. Chạy lại Dàn ý nếu muốn AI dùng chủ đề mới.");
    if (v) title.textContent = v.topic;
    poll();
  }

  guardLeave(() => tabState.dirty);
  onLeave(() => { alive = false; clearInterval(timer); });
  history.replaceState(null, "", `#/video/${encodeURIComponent(vid)}/${current}`);
  drawStrip();
  drawOwn();
  drawTab();
  lastSig = JSON.stringify([data.state.steps, data.job && data.job.status]);
  drawLog();
  timer = setInterval(() => poll(), POLL_MS);
}

