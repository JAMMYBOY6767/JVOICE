// The hand camera view: your camera (mirrored), your hand skeleton, and a ring menu that opens where
// your hands are. Jarvis sends each camera picture with the hands' 21 points and what they did
// (palms, tap, fist). This page only draws and hit-tests; it can ask Jarvis for a tab's content or to
// end the view, and nothing else. Everything from Jarvis is set with textContent, never as HTML.

const canvas = document.getElementById("view");
const ctx = canvas.getContext("2d");
const $ = (id) => document.getElementById(id);

const TABS = [
  { id: "news", label: "News", icon: "☰" },
  { id: "pc", label: "PC", icon: "▦" },
  { id: "clock", label: "Clock", icon: "◷" },
  { id: "weather", label: "Weather", icon: "☀" },
  { id: "exit", label: "Exit", icon: "✕" },
];
const BONES = [[0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8], [5, 9], [9, 10], [10, 11], [11, 12],
  [9, 13], [13, 14], [14, 15], [15, 16], [13, 17], [17, 18], [18, 19], [19, 20], [0, 17]];
const TIPS = new Set([4, 8, 12, 16, 20]);
const PALM = [0, 1, 5, 9, 13, 17];
const R_OUT = 150, R_IN = 60, DWELL_MS = 1000, SPAN = (Math.PI * 2) / TABS.length;
const START = -Math.PI / 2 - SPAN / 2; // the first tab is centred at the top

let ws = null;
let bitmap = null;
let hands = [];
let points = []; // fingertips of hands that are pointing: the only ones that pick a tab by hovering
let pinches = []; // where hands that are pinching right now hold on: how a window is dragged
let mirror = true;
let W = 0, H = 0;
let lastDraw = 0;

const menu = { open: false, x: 0, y: 0, since: 0, hover: -1, dwellStart: 0, dwellDone: false };
const windows = new Map(); // tab id -> { el, body, note, timer }: each tab is a window you can drag
let grab = null; // { id, dx, dy } while a pinch (or the mouse) holds a window

function send(msg) {
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg));
}

// ---------- camera picture and points -> screen ----------
function resize() {
  W = canvas.width = window.innerWidth;
  H = canvas.height = window.innerHeight;
}
window.addEventListener("resize", resize);
resize();

function fit() {
  const vw = bitmap ? bitmap.width : 4, vh = bitmap ? bitmap.height : 3;
  const s = Math.max(W / vw, H / vh); // fill the window, crop the rest
  return { dw: vw * s, dh: vh * s, ox: (W - vw * s) / 2, oy: (H - vh * s) / 2 };
}

function toScreen(p, f) {
  return [(mirror ? 1 - p[0] : p[0]) * f.dw + f.ox, p[1] * f.dh + f.oy];
}

// ---------- drawing ----------
function drawCamera(f) {
  if (bitmap) {
    ctx.save();
    if (mirror) { ctx.translate(W, 0); ctx.scale(-1, 1); }
    ctx.drawImage(bitmap, mirror ? W - f.ox - f.dw : f.ox, f.oy, f.dw, f.dh);
    ctx.restore();
    ctx.fillStyle = "rgba(10, 45, 80, 0.30)"; // a cool wash so the glass reads on any room
    ctx.fillRect(0, 0, W, H);
  } else {
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, "#0b2238");
    g.addColorStop(1, "#06131f");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = "rgba(226, 244, 255, 0.7)";
    ctx.font = "300 22px 'Segoe UI Variable Display', 'Segoe UI', sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("Waiting for the camera", W / 2, H / 2);
  }
}

function drawHands(f) {
  for (const h of hands) {
    const pts = h.map((p) => toScreen(p, f));
    ctx.save();
    ctx.shadowColor = "rgba(160, 225, 255, 0.9)";
    ctx.shadowBlur = 12;
    ctx.beginPath();
    PALM.forEach((i, k) => (k ? ctx.lineTo(pts[i][0], pts[i][1]) : ctx.moveTo(pts[i][0], pts[i][1])));
    ctx.closePath();
    ctx.fillStyle = "rgba(160, 220, 255, 0.14)";
    ctx.fill();
    ctx.strokeStyle = "rgba(190, 236, 255, 0.9)";
    ctx.lineWidth = 3;
    ctx.lineCap = "round";
    ctx.beginPath();
    for (const [a, b] of BONES) { ctx.moveTo(pts[a][0], pts[a][1]); ctx.lineTo(pts[b][0], pts[b][1]); }
    ctx.stroke();
    ctx.fillStyle = "rgba(240, 251, 255, 0.97)";
    pts.forEach((p, i) => {
      ctx.beginPath();
      ctx.arc(p[0], p[1], TIPS.has(i) ? 6.5 : 4, 0, Math.PI * 2);
      ctx.fill();
    });
    ctx.restore();
  }
}

function sectorAt(x, y) {
  const dx = x - menu.x, dy = y - menu.y, d = Math.hypot(dx, dy);
  if (d < R_IN || d > R_OUT + 24) return -1;
  let a = Math.atan2(dy, dx) - START;
  a = ((a % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2);
  return Math.min(TABS.length - 1, Math.floor(a / SPAN));
}

function arcPath(r0, r1, a0, a1) {
  ctx.beginPath();
  ctx.arc(menu.x, menu.y, r1, a0, a1);
  ctx.arc(menu.x, menu.y, r0, a1, a0, true);
  ctx.closePath();
}

function drawMenu(now) {
  if (!menu.open) return;
  const t = Math.min(1, (now - menu.since) / 200);
  const e = 1 - Math.pow(1 - t, 3);
  ctx.save();
  ctx.translate(menu.x, menu.y);
  ctx.scale(0.6 + 0.4 * e, 0.6 + 0.4 * e);
  ctx.translate(-menu.x, -menu.y);
  ctx.globalAlpha = e;
  const gap = 0.035;
  TABS.forEach((tab, i) => {
    const a0 = START + i * SPAN + gap, a1 = START + (i + 1) * SPAN - gap;
    arcPath(R_IN, R_OUT, a0, a1);
    const on = i === menu.hover, active = windows.has(tab.id);
    ctx.fillStyle = on ? "rgba(205, 240, 255, 0.40)" : active ? "rgba(190, 232, 255, 0.30)" : "rgba(150, 212, 250, 0.18)";
    ctx.fill();
    ctx.lineWidth = active || on ? 2 : 1;
    ctx.strokeStyle = active || on ? "rgba(235, 250, 255, 0.95)" : "rgba(200, 238, 255, 0.6)";
    ctx.stroke();
    const am = START + (i + 0.5) * SPAN, rm = (R_IN + R_OUT) / 2;
    const cx = menu.x + Math.cos(am) * rm, cy = menu.y + Math.sin(am) * rm;
    ctx.fillStyle = "rgba(240, 251, 255, 0.98)";
    ctx.textAlign = "center";
    ctx.font = "26px 'Segoe UI Symbol', 'Segoe UI', sans-serif";
    ctx.fillText(tab.icon, cx, cy + 2);
    ctx.font = "600 13px 'Segoe UI Variable Text', 'Segoe UI', sans-serif";
    ctx.fillText(tab.label, cx, cy + 22);
  });
  // the middle: where you are, and a ring that fills while you hold on a tab
  ctx.beginPath();
  ctx.arc(menu.x, menu.y, R_IN - 8, 0, Math.PI * 2);
  ctx.fillStyle = "rgba(150, 212, 250, 0.16)";
  ctx.fill();
  ctx.strokeStyle = "rgba(200, 238, 255, 0.6)";
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.fillStyle = "rgba(240, 251, 255, 0.95)";
  ctx.font = "300 15px 'Segoe UI Variable Display', 'Segoe UI', sans-serif";
  ctx.textAlign = "center";
  ctx.fillText(menu.hover >= 0 ? TABS[menu.hover].label : "Menu", menu.x, menu.y + 5);
  if (menu.hover >= 0 && menu.dwellStart && !menu.dwellDone) {
    const p = Math.min(1, (now - menu.dwellStart) / dwellFor(menu.hover));
    ctx.beginPath();
    ctx.arc(menu.x, menu.y, R_OUT + 10, START + menu.hover * SPAN + gap, START + menu.hover * SPAN + gap + (SPAN - 2 * gap) * p);
    ctx.strokeStyle = "rgba(255, 255, 255, 0.95)";
    ctx.lineWidth = 5;
    ctx.lineCap = "round";
    ctx.stroke();
  }
  ctx.restore();
}

// ---------- the menu ----------
function placeMenu(cx, cy, f) {
  const [sx, sy] = toScreen([cx, cy], f);
  const m = R_OUT + 24;
  menu.x = Math.max(m, Math.min(W - m, sx));
  menu.y = Math.max(m, Math.min(H - m, sy));
  if (!menu.open) { menu.open = true; menu.since = performance.now(); }
  menu.hover = -1;
  menu.dwellStart = 0;
  setHint();
}

function closeMenu() { // the windows stay where they are
  menu.open = false;
  menu.hover = -1;
  menu.dwellStart = 0;
  setHint();
}

function pick(i) {
  const tab = TABS[i];
  if (tab.id === "exit") { send({ type: "exit" }); return; }
  if (windows.has(tab.id)) closeWindow(tab.id); // picking an open tab shuts its window
  else openWindow(tab.id);
}

function dwellFor(i) {
  return TABS[i].id === "exit" ? DWELL_MS * 1.6 : DWELL_MS; // leaving the view takes a longer hold
}

function hoverStep(f, now) {
  if (!menu.open) return;
  let hit = -1;
  for (const p of points) {
    const [x, y] = toScreen(p, f);
    const s = sectorAt(x, y);
    if (s >= 0) { hit = s; break; }
  }
  if (hit !== menu.hover) {
    menu.hover = hit;
    menu.dwellStart = hit >= 0 ? now : 0;
    menu.dwellDone = false;
  } else if (hit >= 0 && !menu.dwellDone && now - menu.dwellStart >= dwellFor(hit)) {
    menu.dwellDone = true; // once per visit: move off and back to pick it again
    pick(hit);
  }
}

// ---------- the windows ----------
const WIN_W = 340;

function spot() {
  // beside the ring (the right if there's room), each new one a little lower so they don't hide each other
  const n = windows.size;
  const right = menu.x + R_OUT + 36 + WIN_W < W;
  const x = right ? menu.x + R_OUT + 36 : menu.x - R_OUT - 36 - WIN_W;
  return [x + (right ? 1 : -1) * n * 24, menu.y - 120 + n * 36];
}

function moveWindow(id, x, y) {
  const w = windows.get(id);
  if (!w) return;
  const r = w.el.getBoundingClientRect();
  w.el.style.left = `${Math.max(8, Math.min(W - r.width - 8, x))}px`;
  w.el.style.top = `${Math.max(8, Math.min(H - Math.min(r.height, H - 16) - 8, y))}px`;
}

function windowAt(x, y) {
  let hit = null;
  for (const [id, w] of windows) { // later windows are on top
    const r = w.el.getBoundingClientRect();
    if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) hit = id;
  }
  return hit;
}

function closeHit(x, y) {
  for (const [id, w] of windows) {
    const r = w.el.querySelector(".x").getBoundingClientRect();
    if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) return id;
  }
  return null;
}

function openWindow(id) {
  const el = document.createElement("section");
  el.className = "window glass";
  const head = document.createElement("div");
  head.className = "head";
  const title = document.createElement("h2");
  title.textContent = TABS.find((t) => t.id === id).label;
  const x = document.createElement("button");
  x.className = "x";
  x.type = "button";
  x.textContent = "\u2715";
  x.setAttribute("aria-label", `Close ${title.textContent}`);
  head.append(title, x);
  const body = document.createElement("div");
  const note = document.createElement("p");
  note.className = "note";
  el.append(head, body, note);
  const w = { el, body, note, title, timer: 0 };
  windows.set(id, w);
  $("windows").append(el);
  const [px, py] = spot();
  moveWindow(id, px, py);
  // the mouse drags it by the title and closes it with the cross
  x.addEventListener("click", (e) => { e.stopPropagation(); closeWindow(id); });
  head.addEventListener("pointerdown", (e) => {
    if (e.target === x) return;
    const r = el.getBoundingClientRect();
    grab = { id, dx: e.clientX - r.left, dy: e.clientY - r.top, mouse: true };
    el.classList.add("held");
    head.setPointerCapture(e.pointerId);
  });
  head.addEventListener("pointermove", (e) => { if (grab && grab.mouse && grab.id === id) moveWindow(id, e.clientX - grab.dx, e.clientY - grab.dy); });
  head.addEventListener("pointerup", () => { if (grab && grab.mouse) letGo(); });
  if (id === "clock") fillClock(w);
  else {
    w.note.textContent = "Loading";
    send({ type: "tab", id });
    if (id === "pc") w.timer = setInterval(() => send({ type: "tab", id: "pc" }), 3000);
  }
  setHint();
}

function closeWindow(id) {
  const w = windows.get(id);
  if (!w) return;
  clearInterval(w.timer);
  w.el.remove();
  windows.delete(id);
  if (grab && grab.id === id) grab = null;
  setHint();
}

function letGo() {
  if (grab && windows.has(grab.id)) windows.get(grab.id).el.classList.remove("held");
  grab = null;
}

// a pinch picks up the window under it and carries it until the fingers open
function dragStep(f) {
  if (grab && grab.mouse) return;
  if (!pinches.length) { if (grab) letGo(); return; }
  const [x, y] = toScreen(pinches[0], f);
  if (!grab) {
    if (menu.open && sectorAt(x, y) >= 0) return; // a pinch on the ring picks a tab, not a window
    const id = windowAt(x, y);
    if (!id || closeHit(x, y)) return;
    const r = windows.get(id).el.getBoundingClientRect();
    grab = { id, dx: x - r.left, dy: y - r.top, mouse: false };
    windows.get(id).el.classList.add("held");
    $("windows").append(windows.get(id).el); // on top
  }
  moveWindow(grab.id, x - grab.dx, y - grab.dy);
}

function fillWindow(id, title, rows, note) {
  const w = windows.get(id);
  if (!w) return;
  w.title.textContent = title;
  w.body.className = "";
  w.body.replaceChildren();
  for (const r of rows) {
    const row = document.createElement("div");
    row.className = "row";
    const k = document.createElement("span");
    const v = document.createElement("span");
    k.className = "k";
    v.className = "v";
    k.textContent = String(r[0]);
    v.textContent = String(r[1]);
    row.append(k, v);
    if (typeof r[2] === "number") {
      const bar = document.createElement("div");
      const fill = document.createElement("i");
      bar.className = "bar";
      fill.style.width = `${Math.max(0, Math.min(100, r[2]))}%`;
      bar.append(fill);
      row.append(bar);
    }
    w.body.append(row);
  }
  w.note.textContent = note || "";
}

function fillClock(w) {
  w.body.className = "clock";
  const time = document.createElement("div");
  const date = document.createElement("div");
  time.className = "time";
  date.className = "date";
  w.body.replaceChildren(time, date);
  w.note.textContent = "";
  const tick = () => {
    const d = new Date();
    time.textContent = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    date.textContent = d.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  };
  tick();
  w.timer = setInterval(tick, 1000);
}

function onData(m) {
  if (!windows.has(m.id)) return; // an old answer for a window that's been closed
  if (m.error) fillWindow(m.id, m.title || m.id, [], m.error);
  else fillWindow(m.id, m.title || m.id, m.rows || [], m.rows && m.rows.length ? "" : "Nothing to show");
}

// ---------- banner, toast, hints ----------
let toastTimer = 0;

let bannerTimer = 0;

function banner(text) {
  const b = $("banner");
  $("banner-text").textContent = text || "";
  b.hidden = !text;
  clearTimeout(bannerTimer);
  if (text) {
    const bar = $("banner-bar");
    bar.style.animation = "none";
    void bar.offsetWidth;
    bar.style.animation = "";
    bannerTimer = setTimeout(() => { b.hidden = true; }, 6200); // the question runs out when Jarvis stops waiting
  }
}

function toast(text) {
  const t = $("toast");
  t.textContent = text || "";
  t.hidden = !text;
  clearTimeout(toastTimer);
  if (text) toastTimer = setTimeout(() => { t.hidden = true; }, 6000);
}

function setHint() {
  $("hint").textContent = menu.open
    ? "Point a fingertip at a tab and hold, or pinch it. Make a fist to close the menu."
    : windows.size
      ? "Pinch a window and move your hand to drag it. Hold out both hands for the menu."
      : "Hold out both hands to open the menu.";
}

function status(text, on) {
  $("status-text").textContent = text;
  $("status").className = on ? "on" : "";
}

// ---------- events from Jarvis ----------
function onEvents(events) {
  const f = fit();
  for (const ev of events || []) {
    if (ev.type === "palms") placeMenu(ev.x, ev.y, f);
    else if (ev.type === "fist" && menu.open) closeMenu();
    else if (ev.type === "tap") {
      const [x, y] = toScreen([ev.x, ev.y], f);
      const cross = closeHit(x, y);
      const s = menu.open ? sectorAt(x, y) : -1;
      if (cross) closeWindow(cross);
      else if (s >= 0) pick(s);
    }
  }
}

function onBinary(buf) {
  const n = new DataView(buf).getUint32(0);
  let head;
  try { head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n))); } catch { return; }
  hands = head.hands || [];
  points = head.points || [];
  pinches = head.pinches || [];
  mirror = head.mirror !== false;
  if (buf.byteLength > 4 + n) {
    createImageBitmap(new Blob([buf.slice(4 + n)], { type: "image/jpeg" })).then((b) => {
      if (bitmap) bitmap.close();
      bitmap = b;
    }).catch(() => {});
  }
  onEvents(head.events);
}

const handlers = {
  "hud.confirm": (m) => banner(m.text),
  "hud.notice": (m) => toast(m.text),
  "hud.data": onData,
};

function connect() {
  ws = new WebSocket(`ws://${location.host}/link`);
  ws.binaryType = "arraybuffer";
  ws.onopen = () => {
    $("offline").hidden = true;
    status("Connected", true);
    send({ type: "ready" });
  };
  ws.onmessage = (ev) => {
    if (ev.data instanceof ArrayBuffer) { onBinary(ev.data); return; }
    let msg;
    try { msg = JSON.parse(ev.data); } catch { return; }
    const fn = msg && handlers[msg.type];
    if (fn) fn(msg);
  };
  ws.onclose = () => {
    ws = null;
    status("Not connected", false);
    $("offline").hidden = false;
    setTimeout(connect, 2000);
  };
}

// ---------- the mouse and keyboard work too ----------
canvas.addEventListener("click", (e) => {
  if (!menu.open) return;
  const s = sectorAt(e.clientX, e.clientY);
  if (s >= 0) pick(s);
});
window.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  if (menu.open) closeMenu();
  else if (windows.size) closeWindow([...windows.keys()].pop());
  else send({ type: "exit" });
});
window.addEventListener("beforeunload", () => send({ type: "closing" }));

// ---------- the loop ----------
function frame(now) {
  requestAnimationFrame(frame);
  if (now - lastDraw < 30) return; // about 30 a second is plenty and keeps the camera's CPU free
  lastDraw = now;
  const f = fit();
  hoverStep(f, now);
  dragStep(f);
  drawCamera(f);
  drawHands(f);
  drawMenu(now);
}

async function start() {
  setHint();
  const code = location.hash.slice(1);
  if (code) {
    history.replaceState(null, "", location.pathname);
    try {
      await fetch(`/auth?code=${encodeURIComponent(code)}`, { credentials: "same-origin" });
    } catch { /* the link below says it isn't connected */ }
  }
  connect();
  requestAnimationFrame(frame);
}

start();
