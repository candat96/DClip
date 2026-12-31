// Trang một video: dải 5 bước, nút chạy, nhật ký, và một thẻ cho từng bước.
import { act, add, api, ask, confirmBox, guardLeave, h, onLeave, postedBadge, state, STATUS, STEP_NAMES, STEPS, toast, togglePosted } from "../app.js";
import * as outline from "./outline.js";
import * as clips from "./clips.js";
import * as edit from "./edit.js";
import * as voice from "./voice.js";
import * as capcut from "./capcut.js";
import * as publish from "./publish.js";
import * as preview from "./preview.js";

const TABS = { outline, clips, edit, voice, capcut, preview, publish };
const TAB_TITLES = { outline: "Dàn ý & tìm clip", clips: "Clip", edit: "Bảng dựng", voice: "Giọng", capcut: "CapCut", preview: "🎬 Xem thử", publish: "Đăng" };
const VOICE_MODE_NAMES = { "": "theo kênh", tts: "giọng AI", segments: "tải từng đoạn" };
const topicText = (v) => v.topic || (v.rival ? "Chủ đề từ link YouTube" : "AI đang chọn chủ đề…");
const POLL_MS = 1500;
const STATUS_ICON = { "xong": "✓", "dang-chay": "", "cho-ban": "✋", "loi": "⚠", "can-chay-lai": "↻", "chua-chay": "○", "da-dung": "⏸" };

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

  const title = h("h1", {}, topicText(data.video));
  const viBox = h("div", { class: "vi-box" });
  const azBox = h("div");
  const rivalBox = h("div");
  const strip = h("div", { class: "steps" });
  const postedBtn = h("button", { class: "ghost", onclick: () => markPosted() });
  const postedBox = h("div");
  const actionBox = h("div");
  const logBox = h("div", { class: "log", tabindex: "0", "aria-label": "Nhật ký" });
  const logCard = h("details", { class: "card" }, h("summary", {}, "Nhật ký (DClip đang làm gì)"), logBox);
  let wasRunning = null;
  const rerun = h("select", { class: "small", "aria-label": "Chạy lại từ bước", onchange: (e) => rerunFrom(e) },
    h("option", { value: "" }, "↻ Làm lại từ bước…"), STEPS.map((s, i) => h("option", { value: s }, `Bước ${i + 1} · ${STEP_NAMES[s]}`)));
  const tabBox = h("div");
  const ownBox = h("div", { class: "row" });
  const reviewBox = h("div");
  const ownCard = h("details", { class: "card" }, h("summary", {}, "Kịch bản & giọng"), reviewBox, ownBox);
  let reviewOpened = false;

  add(root, 
    h("p", {}, h("a", { href: "#/videos" }, "← Video")),
    h("div", { class: "row between" }, h("div", { class: "grow video-title" }, viBox, title,
      h("p", { class: "muted small" }, `${data.video.id} · thư mục: ${data.folder}`)),
      h("div", { class: "row" }, data.video.auto || data.video.rival ? h("button", { class: "ghost", onclick: () => newTopic() }, data.video.rival ? "🔁 Phân tích lại" : "🎲 Chủ đề khác") : null,
      postedBtn,
      h("button", { class: "ghost", onclick: () => editTopic() }, "Sửa chủ đề"),
      h("button", { class: "ghost danger", onclick: () => removeVideo() }, "🗑 Xoá video"))),
    postedBox,
    actionBox,
    strip,
    azBox,
    rivalBox,
    ownCard,
    logCard,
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
    const here = data.action && data.action.step;
    strip.replaceChildren(...STEPS.map((s, i) => {
      const st = steps[s] || { status: "chua-chay" };
      const isHere = s === here;
      return h("button", { class: `step${s === current ? " on" : ""}${isHere ? " here" : ""}`, onclick: () => showTab(s),
        title: "Bấm để xem thẻ của bước này" },
        h("span", { class: "n" }, `Bước ${i + 1}`, isHere ? h("b", { class: "here-tag" }, " ◀ đang ở đây") : null),
        h("span", { class: "name" }, TAB_TITLES[s]),
        h("span", { class: `badge ${st.status}` }, STATUS_ICON[st.status] || "", " ", STATUS[st.status] || st.status));
    }), h("button", { class: `step extra${current === "preview" ? " on" : ""}`, onclick: () => showTab("preview") },
      h("span", { class: "n" }, "Duyệt nhanh"), h("span", { class: "name" }, "🎬 Xem thử"),
      h("span", { class: `badge${data.preview && data.preview.stale ? " can-chay-lai" : ""}` },
        !data.preview || !data.preview.ready ? "chưa ghép" : data.preview.stale ? "↻ bản cũ" : "✓ mới nhất")),
    h("button", { class: `step extra${current === "publish" ? " on" : ""}`, onclick: () => showTab("publish") },
      h("span", { class: "n" }, "Sau cùng"), h("span", { class: "name" }, "Đăng"),
      h("span", { class: `badge${data.publish && data.publish.stale && !data.video.posted ? " can-chay-lai" : data.publish && data.publish.ready ? " xong" : ""}` },
        !data.publish || !data.publish.ready ? "chưa viết" : data.publish.stale && !data.video.posted ? "↻ nên xem lại" : "✓ đã viết")));
    title.textContent = topicText(data.video);
    drawPosted();
    drawAz();
    drawRival();
    drawVi();
    drawAction();
  }

  function drawPosted() {
    const at = data.video.posted;
    postedBtn.textContent = at ? "Bỏ dấu đã đăng" : "📤 Đánh dấu đã đăng";
    postedBox.replaceChildren(...(at ? [h("div", { class: "posted-note" }, postedBadge(at), " Video này đã lên YouTube, đừng đăng lại.")] : []));
  }

  async function markPosted() {
    const out = await togglePosted(base, data.video);
    if (!out) return;
    data.video = out;
    drawPosted();
    if (current === "publish") drawTab();
    poll();  // khung việc cần làm đổi theo dấu đã đăng
  }
  ctx.markPosted = markPosted;

  // Khung "Việc của bạn bây giờ": máy chủ nói việc cần làm, ở đây chỉ vẽ và bấm đúng nút.
  let actionSig = null;
  const nowLine = h("div", { class: "now-line", "aria-live": "polite" });  // dòng nhật ký mới nhất: đang làm tới đâu
  function drawAction() {
    const a = data.action;
    if (!a) return;
    const running = data.job && ["cho", "chay"].includes(data.job.status);
    const sig = JSON.stringify([a, running]);
    if (sig === actionSig) return;
    actionSig = sig;
    rerun.disabled = running;
    if (running !== wasRunning) { logCard.open = running; wasRunning = running; }  // đang chạy thì mở nhật ký
    const button = (b, primary) => h("button", { class: primary ? "primary big" : "ghost", onclick: (e) => doAction(b.do, e.currentTarget) }, b.label);
    actionBox.replaceChildren(h("div", { class: `card next-action ${a.tone}` },
      h("div", { class: "na-kicker" }, a.tone === "done" ? "Xong" : a.tone === "busy" ? "Đang làm" : "Việc của bạn bây giờ"),
      h("div", { class: "na-title" }, running ? h("span", { class: "spin" }) : null, a.title),
      h("div", { class: "na-detail" }, a.detail),
      running ? h("div", { class: "run-bar", role: "progressbar", "aria-label": a.title }) : null,
      running ? nowLine : null,
      h("div", { class: "row na-buttons" }, button(a.primary, true), ...(a.secondary || []).map((b) => button(b, false)),
        h("span", { class: "grow" }),
        rerun,
        h("button", { class: "ghost small", onclick: () => act(() => api("POST", `${base}/open-folder/video`)) }, "📂 Thư mục video"))));
  }

  async function doAction(what, btn) {
    if (what.startsWith("tab:")) { showTab(what.slice(4)); tabBox.scrollIntoView({ behavior: "smooth" }); return; }
    if (what === "stop") return stop();
    if (what === "preview") {
      if (btn) btn.disabled = true;
      if (await act(() => api("POST", `${base}/preview`), "Đang ghép bản xem thử… Xem tiến độ ở Nhật ký.")) {
        showTab("preview");
      }
      actionSig = null;
      poll(true);
      return;
    }
    if (what === "report") {
      await act(() => api("POST", "/api/report", { cid, vid }), "Đã gói xong và mở thư mục. Gửi file DClip-bao-loi mới nhất cho người hỗ trợ.");
      return;
    }
    if (what === "open-capcut") { await act(() => api("POST", "/api/open-capcut"), "Đang mở CapCut…"); return; }
    if (what === "approve" && tabState.dirty) {
      toast("Bảng dựng có thay đổi chưa lưu. Bấm 💾 Lưu ở dưới trước, rồi bấm Duyệt.", "err");
      return;
    }
    if (btn) btn.disabled = true;
    const url = what === "approve" ? `${base}/approve/edit` : what === "lock" ? `${base}/approve/clips` : `${base}/continue`;
    const out = await act(() => api("POST", url));
    if (out && !out.job) toast("Đã xong cả 5 bước.");
    actionSig = null;
    poll(true);
  }

  // Bản tiếng Việt của chủ đề (AI dịch sau khi lập dàn ý; video cũ thì bấm nút dịch).
  let viSig = null;
  function drawVi() {
    const vi = data.vi;
    const sig = JSON.stringify([vi && vi.topic, vi && vi.why, vi && vi.stale, !!data.video.topic]);
    if (sig === viSig) return;
    viSig = sig;
    if (!data.video.topic) { viBox.replaceChildren(); return; }
    const go = h("button", { class: "small", title: "AI dịch chủ đề, hướng kể, tên chương và mô tả từng ô clip sang tiếng Việt (một lượt AI ngắn, không tìm web)",
      onclick: async () => {
        go.disabled = true; go.textContent = "Đang dịch…";
        const out = await act(() => api("POST", `${base}/vi`), "Đã dịch sang tiếng Việt.");
        if (out) { data.vi = out; viSig = null; drawVi(); } else { go.disabled = false; go.textContent = "🇻🇳 Dịch sang tiếng Việt"; }
      } }, vi ? "🇻🇳 Dịch lại" : "🇻🇳 Dịch sang tiếng Việt");
    title.classList.toggle("en-title", !!(vi && vi.topic));
    viBox.replaceChildren(...[
      vi && vi.topic ? h("div", { class: "vi-topic" }, h("span", { class: "vi-flag" }, "Tiếng Việt"), " ", vi.topic) : null,
      vi && vi.why ? h("details", { class: "small vi-why-now" }, h("summary", {}, "Vì sao chọn chủ đề này lúc này"), vi.why) : null,
      !vi || vi.stale ? h("div", { class: "small muted row" }, vi ? "Chủ đề hoặc dàn ý đã đổi sau lần dịch." : "Chưa có bản tiếng Việt.", go) : null,
    ].filter(Boolean));
  }

  function drawAz() {
    const v = data.video;
    if (!v.auto) { azBox.replaceChildren(); return; }
    azBox.replaceChildren(h("div", { class: "card az" },
      h("b", {}, "✨ AI làm từ A–Z"),
      v.hint ? h("span", { class: "muted" }, ` · hướng gợi ý: ${v.hint}`) : null,
      v.notes ? h("details", { class: "small" }, h("summary", {}, "Ghi chú của AI về chủ đề (tiếng Anh)"),
        h("p", { style: { whiteSpace: "pre-wrap", margin: ".3rem 0 0" } }, v.notes)) : null));
  }

  // Bản phân tích video YouTube mẫu (tiếng Việt).
  let rivalSig = null;
  function drawRival() {
    const link = data.video.rival;
    const r = data.rival;
    const busy = !!(data.job && ["cho", "chay"].includes(data.job.status));
    const sig = JSON.stringify([link, r, busy && !data.video.topic]);
    if (sig === rivalSig) return;
    rivalSig = sig;
    if (!link) { rivalBox.replaceChildren(); return; }
    const open = h("a", { href: link, target: "_blank", rel: "noreferrer" }, "Mở video mẫu ↗");
    if (!r || !data.video.topic) {
      rivalBox.replaceChildren(h("div", { class: "card az" }, h("b", {}, "🔗 Video mẫu"), " ", open,
        h("p", { class: "small muted" }, busy ? "AI đang đọc và phân tích video này. Bản tiếng Việt sẽ hiện ở đây khi xong."
          : "Chưa phân tích xong. Bấm nút chạy ở khung trên để thử lại.")));
      return;
    }
    const list = (name, items) => (items || []).length
      ? h("div", {}, h("b", {}, name), h("ul", { class: "small" }, items.map((x) => h("li", {}, x)))) : null;
    const line = (name, text) => text ? h("p", {}, h("b", {}, `${name}: `), text) : null;
    const seen = [r.channel, r.views ? `${r.views.toLocaleString("vi-VN")} lượt xem` : "", r.minutes ? `${r.minutes} phút` : "",
      r.date ? `đăng ${r.date.split("-").reverse().join("/")}` : ""].filter(Boolean).join(" · ");
    rivalBox.replaceChildren(h("details", { class: "card az rival", open: true },
      h("summary", {}, h("b", {}, "🔗 Phân tích video mẫu"), r.vi.title ? ` · ${r.vi.title}` : ""),
      h("p", { class: "small muted" }, seen, " · ", open),
      r.captions ? null : h("p", { class: "small" }, "⚠ Video này không có phụ đề đọc được, nên AI chỉ dựa vào tiêu đề và mô tả."),
      line("Nói về gì", r.vi.about), line("Vì sao hút", r.vi.why_hot),
      h("div", { class: "rival-cols" }, list("Mạch kể", r.vi.flow), list("Nên học", r.vi.strong), list("Điểm yếu", r.vi.weak)),
      line(data.video.same ? "Video của mình (làm đúng chủ đề này)" : "Video của mình khác ở chỗ", r.vi.ours)));
  }

  async function removeVideo() {
    const ok = await confirmBox("Xoá video",
      "Đưa cả video này (dàn ý, clip đã tải, giọng, bảng dựng, bản xem thử) vào Thùng rác của Windows. "
      + "Lỡ tay thì mở Thùng rác, chọn thư mục video rồi bấm Khôi phục. Bản nháp trong CapCut vẫn giữ nguyên.", "🗑 Xoá video");
    if (!ok) return;
    if (await act(() => api("DELETE", base), "Đã đưa video vào Thùng rác.")) location.hash = "#/videos";
  }

  async function newTopic() {
    const link = !!data.video.rival;
    const out = await ask(link ? "Phân tích lại video mẫu" : "Chủ đề khác", [
      ...(link ? [{ name: "same", type: "checkbox", value: true, label: "Làm đúng chủ đề và mạch kể của video mẫu, không tự đổi sang chủ đề khác" }] : []),
      { name: "hint", label: "Hướng gợi ý cho AI (để trống thì AI tự chọn)", value: data.video.hint || "" },
    ], link ? "Phân tích lại" : "Chọn lại");
    if (!out) return;
    if (await act(() => api("POST", `${base}/new-topic`, out), link ? "AI đang phân tích lại video mẫu…" : "AI đang tìm chủ đề khác…")) poll(true);
  }

  async function drawLog() {
    const out = await api("GET", `${base}/log`).catch(() => null);
    if (!out) return;
    const atBottom = logBox.scrollTop + logBox.clientHeight >= logBox.scrollHeight - 24;
    const text = out.lines.join("\n") || "(chưa có nhật ký)";
    nowLine.textContent = out.lines.length ? out.lines[out.lines.length - 1] : "";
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
    const info = data.steps_info && data.steps_info[current];
    if (info) el.append(statusPanel(current, info));
    tabBox.append(el);
    TABS[current].render(el, ctx);
  }

  // Khung trạng thái đầu mỗi thẻ: bước này đang thế nào, vì sao, đổi trạng thái hoặc chạy lại ở đâu.
  function statusPanel(step, info) {
    const run = async (a) => {
      if (a.do === "report") return doAction("report");
      if (tabState.dirty) { toast("Thẻ này có thay đổi chưa lưu. Bấm 💾 Lưu trước.", "err"); return; }
      if (a.do === "rerun") {
        if (!await confirmBox(`Chạy lại từ bước ${STEP_NAMES[step]}`, `${a.note} Các bước sau cũng chạy lại theo.`, "Chạy lại")) return;
        await act(() => api("POST", `${base}/continue`, { from: step }), "Đang chạy lại…");
      } else {
        const to = a.do.slice(5);
        if (!await confirmBox("Đổi trạng thái", `${STEP_NAMES[step]}: ${info.label} → ${STATUS[to]}. ${a.note}`, "Đổi")) return;
        await act(() => api("POST", `${base}/status/${step}`, { status: to }), `Đã đổi ${STEP_NAMES[step]} sang ${STATUS[to]}.`);
      }
      poll(true);
    };
    return h("div", { class: `step-status ${info.status}` },
      h("div", { class: "row" }, h("span", { class: `badge ${info.status}` }, STATUS_ICON[info.status] || "", " ", info.label),
        h("span", { class: "small muted grow" }, info.what)),
      h("p", {}, info.detail),
      info.actions.length ? h("div", { class: "row" }, info.actions.map((a) =>
        h("button", { class: "small", title: a.note || "", onclick: () => run(a) }, a.label))) : null);
  }

  async function poll(force = false) {
    const fresh = await api("GET", base).catch(() => null);
    if (!alive || !fresh) return;
    data = fresh;
    const sig = JSON.stringify([data.state.steps, data.job && data.job.status, data.clips_seen, data.publish]);
    drawStrip();
    drawLog();
    const typing = tabBox.contains(document.activeElement) && document.activeElement.matches("textarea, input:not([type=checkbox])");
    if (typing && !force) return;  // đang gõ @tên hay link thì chưa vẽ lại thẻ, kẻo mất chữ
    if ((force || sig !== lastSig) && !tabState.dirty) drawTab();
    lastSig = sig;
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
    const mode = data.video.voice_mode || "";
    const voiceText = own.voice_files.length
      ? `Giọng của bạn: ${own.voice_files.length} file${own.locked ? ", chữ lời bình khoá theo giọng" : ""}.`
      : null;
    const modeSel = h("select", { "aria-label": "Cách đọc giọng", onchange: async (e) => {
      const v = await act(() => api("PUT", base, { voice_mode: e.target.value }), "Đã đổi cách đọc giọng. Chạy lại từ bước Giọng.");
      if (v) { data.video = v; drawOwn(); poll(); } else e.target.value = mode;
    } }, Object.entries({ "": "Theo kênh", tts: "Giọng AI (khoá API)", segments: "Tải từng đoạn" })
      .map(([value, label]) => h("option", { value, selected: value === mode }, label)));
    ownCard.querySelector("summary").textContent = `Kịch bản & giọng · ${own.script ? "của bạn" : "AI viết"} · ${own.voice_files.length ? "file giọng cả bài" : VOICE_MODE_NAMES[mode]}`;
    const pick = h("input", { type: "file", multiple: true, accept: ".mp3,.wav,.m4a,.ogg,.flac,.aac", hidden: true,
      onchange: async (e) => {
        if (!e.target.files.length) return;
        const fd = new FormData();
        for (const f of e.target.files) fd.append("files", f, f.name);
        if (await act(() => api("POST", `${base}/own-voice`, fd), "Đã lưu file giọng. Chạy lại từ bước Giọng.")) { drawOwn(); poll(); }
      } });
    ownBox.replaceChildren(
      h("div", { class: "grow" }, h("div", {}, scriptText),
        voiceText ? h("div", {}, voiceText) : h("label", { class: "inline" }, "Giọng: ", modeSel)),
      h("button", { class: "ghost", onclick: () => editScript(own.script || "") }, own.script ? "Sửa kịch bản" : "Dán kịch bản"),
      pick,
      h("button", { class: "ghost", onclick: () => pick.click() }, own.voice_files.length ? "Đổi file giọng" : "Dùng file giọng của tôi"),
      own.voice_files.length ? h("button", { class: "ghost", onclick: () => dropVoice() }, "Bỏ giọng của tôi") : "");
    drawReview(own);
  }

  function drawReview(own) {
    const r = own.review;
    if (!own.script || !r) {
      reviewBox.replaceChildren(own.script && !own.locked ? h("p", { class: "small muted" },
        "AI sẽ đọc và soát kịch bản này ở bước Dàn ý (sửa lỗi, ghi lý do bằng tiếng Việt).") : "");
      return;
    }
    if (!reviewOpened && (r.changes.length || r.notes_vi.length)) { ownCard.open = true; reviewOpened = true; }
    const head = r.edited_after
      ? (r.has_original ? "Bạn đang dùng kịch bản đã đổi sau lần AI soát (bản gốc hoặc bản bạn sửa tay)." : "Kịch bản đã đổi sau lần AI soát.")
      : r.changes.length ? `AI đã đọc kịch bản và sửa ${r.changes.length} chỗ:` : "AI đã đọc kịch bản: không cần sửa chỗ nào.";
    reviewBox.replaceChildren(h("div", { class: "script-review" },
      own.title ? h("p", {}, h("b", {}, "Tiêu đề của bạn: "), own.title,
        r.title_vi ? h("span", { class: "muted" }, ` — ${r.title_vi}`) : null) : null,
      r.summary_vi ? h("p", {}, h("b", {}, "Kịch bản nói gì: "), r.summary_vi) : null,
      h("p", { class: "sr-head" }, head),
      !r.edited_after && r.changes.length ? h("ol", { class: "sr-changes" }, ...r.changes.map((c) => h("li", {},
        h("div", { class: "sr-why" }, c.why_vi),
        h("div", { class: "sr-diff" }, h("del", {}, c.before || "(không có)"), " → ",
          c.after ? h("ins", {}, c.after) : h("i", { class: "muted" }, "bỏ đi"))))) : null,
      r.notes_vi.length ? h("div", { class: "why" }, h("b", {}, "AI lưu ý: "), ...r.notes_vi.flatMap((n, i) => [i ? h("br") : null, `• ${n}`])) : null,
      h("div", { class: "row" },
        !r.edited_after && r.changes.length && r.has_original
          ? h("button", { class: "ghost", onclick: () => restoreScript() }, "↩ Dùng lại bản gốc của tôi") : null)));
  }

  async function restoreScript() {
    if (!await confirmBox("Dùng lại bản gốc", "Bỏ các chỗ AI đã sửa, dùng đúng kịch bản bạn dán vào. Bảng dựng, giọng và CapCut sẽ phải làm lại.", "Dùng bản gốc")) return;
    if (await act(() => api("POST", `${base}/script/restore`), "Đã dùng lại kịch bản gốc của bạn.")) { drawOwn(); poll(); }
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
      { name: "title", label: "Tiêu đề YouTube của bạn (để trống thì AI đặt ở thẻ Đăng)", value: data.video.title || "" },
      { name: "links", label: "Link nguồn (mỗi dòng một link)", type: "textarea", rows: 3, value: (data.video.links || []).join("\n") },
      { name: "notes", label: "Ghi chú cho AI", type: "textarea", rows: 3, value: data.video.notes || "" },
    ]);
    if (!out) return;
    const v = await act(() => api("PUT", base, out), "Đã lưu. Chạy lại Dàn ý nếu muốn AI dùng chủ đề mới.");
    if (v) { title.textContent = topicText(v); data.video = v; viSig = null; drawVi(); }
    poll();
  }

  guardLeave(() => tabState.dirty);
  onLeave(() => { alive = false; clearInterval(timer); });
  history.replaceState(null, "", `#/video/${encodeURIComponent(vid)}/${current}`);
  drawStrip();
  drawOwn();
  drawTab();
  lastSig = JSON.stringify([data.state.steps, data.job && data.job.status, data.clips_seen, data.publish]);
  drawLog();
  timer = setInterval(() => poll(), POLL_MS);
}

