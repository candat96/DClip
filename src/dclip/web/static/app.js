// DClip — bộ định tuyến, gọi API, thông báo. Không có bước build: ES module thuần.
import * as videos from "./pages/videos.js";
import * as video from "./pages/video.js";
import * as channels from "./pages/channels.js";
import * as settings from "./pages/settings.js";

export const STATUS = {
  "chua-chay": "Chưa chạy", "dang-chay": "Đang chạy", "xong": "Xong", "loi": "Lỗi",
  "cho-ban": "Chờ bạn", "can-chay-lai": "Cần chạy lại", "da-dung": "Đã dừng",
};
export const STEP_NAMES = { outline: "Dàn ý", clips: "Nhận clip", edit: "Bảng dựng", voice: "Giọng", capcut: "CapCut" };
export const STEPS = Object.keys(STEP_NAMES);

export const state = { channels: [], channel: null, settings: null };

// ---------- DOM ----------
// Nút nào đang chờ máy chủ trả lời thì tự quay vòng và không nhận bấm lần hai.
function whileBusy(btn, fn, e) {
  if (btn.classList.contains("busy")) return;
  const out = fn(e);
  if (!out || typeof out.finally !== "function") return;
  btn.classList.add("busy");
  btn.setAttribute("aria-busy", "true");
  const done = () => { btn.classList.remove("busy"); btn.removeAttribute("aria-busy"); };
  out.then(done, done);
}

export function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (tag === "button" && k === "onclick" && typeof v === "function") el.addEventListener("click", (e) => whileBusy(el, v, e));
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = !!v;
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

// Như el.append nhưng trải mảng lồng nhau và bỏ null/false.
export function add(el, ...kids) {
  el.append(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false)
    .map((k) => (k instanceof Node ? k : document.createTextNode(String(k)))));
  return el;
}

export function fmtTime(sec) {
  sec = Math.max(0, Number(sec) || 0);
  const m = Math.floor(sec / 60), s = sec - m * 60;
  return `${m}:${s.toFixed(1).padStart(4, "0")}`;
}
export const fmtNum = (x, d = 1) => (Number(x) || 0).toFixed(d).replace(".", ",");

// ---------- API ----------
export async function api(method, path, body) {
  const opts = { method, headers: {} };
  if (body instanceof FormData) opts.body = body;
  else if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch {
    throw new Error("Không kết nối được DClip. App còn chạy không?");
  }
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = null; }
  if (!res.ok) {
    const msg = data && data.error ? data.error : `Lỗi ${res.status}. Xem nhật ký app.`;
    throw new Error(msg);
  }
  return data;
}

// Gọi API và báo lỗi bằng thông báo; trả undefined khi lỗi.
export async function act(fn, okMsg) {
  try {
    const out = await fn();
    if (okMsg) toast(okMsg, "ok");
    return out;
  } catch (err) {
    toast(err.message, "err");
    return undefined;
  }
}

export function toast(msg, kind = "info") {
  const box = document.getElementById("toasts");
  const el = h("div", { class: `toast ${kind}`, role: kind === "err" ? "alert" : "status" }, msg);
  box.append(el);
  setTimeout(() => el.remove(), kind === "err" ? 9000 : 3500);
}

// Hộp thoại đơn giản: fields = [{name, label, type, value, placeholder, rows}]
export function ask(title, fields, okLabel = "Lưu") {
  const dlg = document.getElementById("dialog");
  return new Promise((resolve) => {
    const inputs = {};
    const form = h("form", { method: "dialog", class: "dlg" },
      h("h2", {}, title),
      fields.map((f) => {
        const input = f.type === "textarea"
          ? h("textarea", { name: f.name, rows: f.rows || 4, placeholder: f.placeholder || "" })
          : h("input", { name: f.name, type: f.type || "text", placeholder: f.placeholder || "" });
        inputs[f.name] = input;
        if (f.type === "checkbox") { input.checked = !!f.value; return h("label", { class: "inline" }, input, " ", f.label); }
        input.value = f.value || "";
        return h("label", {}, h("span", {}, f.label), input);
      }),
      h("div", { class: "row end" },
        h("button", { type: "button", class: "ghost", onclick: () => { dlg.close(); resolve(null); } }, "Huỷ"),
        h("button", { type: "submit", class: "primary" }, okLabel)));
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const out = {};
      for (const [k, el] of Object.entries(inputs)) out[k] = el.type === "checkbox" ? el.checked : el.value;
      dlg.close();
      resolve(out);
    });
    dlg.replaceChildren(form);
    dlg.onclose = () => resolve(null);
    dlg.showModal();
    const first = Object.values(inputs)[0];
    if (first) first.focus();
  });
}

export function confirmBox(title, text, okLabel = "Đồng ý") {
  const dlg = document.getElementById("dialog");
  return new Promise((resolve) => {
    const form = h("form", { method: "dialog", class: "dlg" }, h("h2", {}, title), h("p", {}, text),
      h("div", { class: "row end" },
        h("button", { type: "button", class: "ghost", onclick: () => { dlg.close(); resolve(false); } }, "Huỷ"),
        h("button", { type: "submit", class: "primary" }, okLabel)));
    form.addEventListener("submit", (e) => { e.preventDefault(); dlg.close(); resolve(true); });
    dlg.replaceChildren(form);
    dlg.onclose = () => resolve(false);
    dlg.showModal();
  });
}

// ---------- dấu "đã đăng" ----------
const postedDay = (at) => `${at.slice(8, 10)}/${at.slice(5, 7)}/${at.slice(0, 4)}`;

export function postedBadge(at) {
  return at ? h("span", { class: "badge da-dang" }, `📤 Đã đăng ${postedDay(at)}`) : null;
}

// Đổi dấu đã đăng của một video; trả video mới, hoặc undefined khi lỗi hay bấm Huỷ.
export async function togglePosted(base, video) {
  if (video.posted && !(await confirmBox("Bỏ dấu đã đăng", "Video này đang ghi là đã đăng. Bỏ dấu thì dễ đăng nhầm lần nữa. Bỏ thật chứ?", "Bỏ dấu"))) return undefined;
  return act(() => api("PUT", base, { posted: !video.posted }), video.posted ? "Đã bỏ dấu đã đăng." : "Đã đánh dấu là đã đăng.");
}

// ---------- kênh ----------
export async function loadChannels() {
  state.channels = (await act(() => api("GET", "/api/channels"))) || [];
  const saved = localStorage.getItem("dclip-kenh");
  state.channel = state.channels.find((c) => c.id === saved) || state.channels[0] || null;
  drawChannelSelect();
}

function drawChannelSelect() {
  const sel = document.getElementById("channel-select");
  sel.replaceChildren(
    ...state.channels.map((c) => h("option", { value: c.id }, c.name)),
    h("option", { value: "__new" }, "＋ Kênh mới…"));
  sel.value = state.channel ? state.channel.id : "__new";
}

export async function newChannel() {
  const out = await ask("Kênh mới", [{ name: "name", label: "Tên kênh", placeholder: "Ví dụ: Fed Up America" },
    { name: "niche", label: "Kênh làm về chủ đề gì? (viết tiếng Việt được, đổi sau ở trang Kênh)", type: "textarea", rows: 3,
      placeholder: "Ví dụ: chuyện đi làm ở Mỹ: sa thải, lương, ca kíp, sếp và nhân viên" }], "Tạo kênh");
  if (!out) return null;
  const ch = await act(() => api("POST", "/api/channels", { name: out.name, niche: out.niche }), "Đã tạo kênh.");
  if (!ch) return null;
  await loadChannels();
  setChannel(ch.id);
  goVideos();
  return ch;
}

export function setChannel(id) {
  state.channel = state.channels.find((c) => c.id === id) || null;
  if (state.channel) localStorage.setItem("dclip-kenh", state.channel.id);
  drawChannelSelect();
}

// ---------- định tuyến ----------
let leaveGuard = null; // trang đang có thay đổi chưa lưu đặt hàm này
export function guardLeave(fn) { leaveGuard = fn; }
let currentHash = location.hash;
let cleanup = null;
export function onLeave(fn) { cleanup = fn; }

export async function route() {
  if (leaveGuard && leaveGuard() && !window.confirm("Có thay đổi chưa lưu. Bỏ thay đổi và rời trang?")) {
    history.replaceState(null, "", currentHash);
    return;
  }
  leaveGuard = null;
  if (cleanup) { cleanup(); cleanup = null; }
  currentHash = location.hash;
  const parts = (location.hash.replace(/^#\/?/, "") || "videos").split("/").map(decodeURIComponent);
  const [page, ...rest] = parts;
  for (const a of document.querySelectorAll("[data-nav]")) {
    a.classList.toggle("on", a.dataset.nav === page || (page === "video" && a.dataset.nav === "videos"));
  }
  const root = document.getElementById("app");
  root.replaceChildren();
  if (page === "cai-dat") return settings.render(root);
  if (!state.channel) return drawNoChannel(root);
  if (page === "kenh") return channels.render(root);
  if (page === "video" && rest[0]) return video.render(root, rest[0], rest[1] || "");
  return videos.render(root);
}

function drawNoChannel(root) {
  root.append(h("section", { class: "empty card" },
    h("h1", {}, "Chào bạn"),
    h("p", {}, "Tạo kênh đầu tiên để bắt đầu. Mỗi kênh có chủ đề, giọng đọc, màu và sổ phong cách riêng."),
    h("button", { class: "primary", onclick: newChannel }, "＋ Tạo kênh")));
}

function goVideos() {
  if (location.hash === "#/videos") route();
  else location.hash = "#/videos";
}

window.addEventListener("beforeunload", (e) => {
  if (leaveGuard && leaveGuard()) { e.preventDefault(); e.returnValue = ""; }
});

document.getElementById("theme").addEventListener("click", () => {
  const root = document.documentElement;
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("dclip-nen", root.dataset.theme);
});

async function start() {
  state.settings = await act(() => api("GET", "/api/settings"));
  const fake = !!(state.settings && state.settings.fake);
  document.getElementById("fake-banner").hidden = !fake;
  document.body.classList.toggle("fake", fake);
  await loadChannels();
  document.getElementById("channel-select").addEventListener("change", async (e) => {
    if (e.target.value === "__new") {
      if (!(await newChannel())) drawChannelSelect();
      return;
    }
    setChannel(e.target.value);
    goVideos();
  });
  window.addEventListener("hashchange", route);
  route();
}

start();

// Cửa sổ app: nhắn máy chủ rằng cửa sổ còn mở, và báo khi đóng, để đóng cửa sổ là tắt DClip.
// Máy chủ vừa bật lại với code mới (dấu code đổi): tự tải lại trang, trừ khi đang có thay đổi chưa lưu.
let serverCode = null;
let updateWarned = false;
let updatePendingShown = false;
function windowPing() {
  fetch("/app/ping", { method: "POST" })
    .then((r) => r.json())
    .then((data) => {
      if (!data || !data.code) return;
      if (data.update_pending && !updatePendingShown) {
        updatePendingShown = true;
        toast("Có bản DClip mới. DClip đang tìm/tải clip hoặc chạy một bước: xong việc sẽ tự cập nhật và tải lại trang.", "info");
      }
      if (serverCode === null) { serverCode = data.code; return; }
      if (data.code === serverCode) return;
      if (leaveGuard && leaveGuard()) {
        if (!updateWarned) toast("DClip vừa cập nhật. Lưu thay đổi rồi bấm F5 để dùng bản mới.", "info");
        updateWarned = true;
        return;
      }
      location.reload();
    })
    .catch(() => {});
}
windowPing();
setInterval(windowPing, 5000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) windowPing(); });
window.addEventListener("pagehide", () => {
  if (navigator.sendBeacon) navigator.sendBeacon("/app/bye");
});
