// Entry: sign in with the launch code, keep the link to Jarvis, and act on its messages.
import { Scene } from "./scene.js";
import { panels } from "./panels.js";
import { Hands } from "./hands.js";

const scene = new Scene(document.getElementById("view"));
let ws = null;

function send(msg) {
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg));
}

const hands = new Hands(scene, panels, send);
scene.onFrame = () => hands.tick();

// what's on the stage, in order: {id, name, author, license}
let metas = [];

function describe() {
  if (!metas.length) return null;
  if (metas.length === 1) return metas[0];
  const credit = (m) => [m.author && `${m.name} by ${m.author}`, m.license].filter(Boolean).join(", ");
  return { name: metas.map((m) => m.name).join(" + "), author: "", license: metas.map(credit).join("; ") };
}

function showTest() {
  metas = [];
  const t = scene.showTest();
  panels.object({ name: t.name, hint: "Say “show me” and a thing to bring up a real model." });
  panels.clearInfo();
  send({ type: "loaded", id: "test", parts: t.parts });
}

async function show(msg) {
  const meta = msg.meta || {};
  panels.loading(meta.name || "the model");
  try {
    const how = ["add", "swap"].includes(msg.how) ? msg.how : "set";
    const parts = await scene.load(msg.url, msg.id, how, msg.swap || null);
    const mine = { id: msg.id, name: meta.name, author: meta.author, license: meta.license };
    if (how === "set") metas = [mine];
    else metas = [...metas.filter((m) => m.id !== msg.swap && m.id !== msg.id), mine];
    panels.object(describe());
    panels.clearInfo();
    send({ type: "loaded", id: msg.id, parts });
  } catch (e) {
    send({ type: "failed", why: String((e && e.message) || e).slice(0, 200) });
  } finally {
    panels.loading(null);
  }
}

const handlers = {
  "scene.show": show,
  "scene.reset": () => scene.resetView(),
  "scene.remove": (m) => {
    for (const id of m.ids || []) scene.remove(id);
    metas = metas.filter((x) => (m.ids || []).indexOf(x.id) < 0);
    panels.selection(scene.selected ? scene.selected.userData.part : null);
    if (!scene.items.length) showTest();
    else panels.object(describe());
    send({ type: "loaded", id: scene.id, parts: scene.parts.map((o) => o.userData.part) });
  },
  "scene.test": showTest,
  "panel.specs": (m) => panels.specs(m.rows, m.source),
  "panel.explain": (m) => panels.explain(m.title, m.text, m.source),
  notice: (m) => panels.notice(m.text),
  confirm: (m) => panels.confirm(m.text),
  mode: (m) => document.body.classList.toggle("hybrid", m.mode === "hybrid"),
  hands: (m) => hands.frame(m),
};

function connect() {
  ws = new WebSocket(`ws://${location.host}/link`);
  ws.onopen = () => {
    panels.offline(false);
    panels.status("Connected", "on");
    send({ type: "ready" });
    send({ type: "loaded", id: scene.id, parts: scene.parts.map((o) => o.userData.part) });
  };
  ws.onmessage = (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch { return; }
    const fn = msg && handlers[msg.type];
    if (fn) fn(msg);
  };
  ws.onclose = () => {
    ws = null;
    panels.status("Not connected", "");
    panels.offline(true);
    setTimeout(connect, 2000);
  };
}

// the mouse works too: drag to turn, wheel to zoom, click to select
function mouse() {
  const c = document.getElementById("view");
  let last = null, moved = 0;
  c.addEventListener("pointerdown", (e) => {
    last = [e.clientX, e.clientY]; moved = 0; c.setPointerCapture(e.pointerId);
    scene.activateAt(e.clientX / innerWidth, e.clientY / innerHeight); // drag the model you grabbed
  });
  c.addEventListener("pointermove", (e) => {
    if (!last) {
      scene.hover(scene.partAt(e.clientX / innerWidth, e.clientY / innerHeight));
      return;
    }
    const dx = (e.clientX - last[0]) / innerWidth, dy = (e.clientY - last[1]) / innerHeight;
    moved += Math.abs(dx) + Math.abs(dy);
    scene.turn(dx * 4, dy * 4);
    last = [e.clientX, e.clientY];
  });
  c.addEventListener("pointerup", (e) => {
    if (last && moved < 0.01) {
      const part = scene.select(scene.partAt(e.clientX / innerWidth, e.clientY / innerHeight));
      panels.selection(part);
      send({ type: "selected", part });
    }
    last = null;
  });
  c.addEventListener("wheel", (e) => { e.preventDefault(); scene.scaleBy(e.deltaY < 0 ? 1.08 : 1 / 1.08); }, { passive: false });
}

window.addEventListener("beforeunload", () => send({ type: "closing" }));

async function start() {
  showTest();
  mouse();
  const code = location.hash.slice(1);
  if (code) {
    history.replaceState(null, "", location.pathname);
    try {
      await fetch(`/auth?code=${encodeURIComponent(code)}`, { credentials: "same-origin" });
    } catch { /* the link below says it isn't connected */ }
  }
  connect();
}

start();
