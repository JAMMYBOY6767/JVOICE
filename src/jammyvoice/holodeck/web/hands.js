// Hand frames from Jarvis (about 15 a second) -> cursors and what they do to the object.
// Positions are 0..1 across the window. Cursors glide towards each frame (0.58 of the way per
// screen frame), and movement is measured on the gliding cursors so the object moves smoothly.
const LERP = 0.58; // per drawn frame at 30 a second (the same glide as 0.35 at 60)
const AHEAD_S = 0.15; // between camera frames, keep going the way the hand was moving, this far at most
const TURN = 4.0;   // radians per window width
const MOVE_X = 5.0, MOVE_Y = 3.5; // scene units per window width/height
const LABELS = { tap: "Select", release: "Let go", pause: "Paused", resume: "Resumed",
                 swipe_left: "Previous", swipe_right: "Next" };
const RING = 2 * Math.PI * 17;

export class Hands {
  constructor(scene, panels, send) {
    this.scene = scene;
    this.panels = panels;
    this.send = send;
    this.layer = document.getElementById("cursors");
    this.els = [];
    this.target = [];
    this.cur = [];
    this.prev = null;   // previous cursor positions while pinching: {mode, pts, rolls}
    this.rolls = [];
    this.pinch = [];
    this.paused = false;
    this.hold = 0;
    this.frameN = 0;
    this.labelUntil = 0;
  }

  _el(i) {
    if (!this.els[i]) {
      const d = document.createElement("div");
      d.className = "hand";
      d.innerHTML = '<svg viewBox="0 0 44 44"><circle class="ring" cx="22" cy="22" r="17"/>' +
        '<circle class="hold" cx="22" cy="22" r="17" stroke-dasharray="0 999"/>' +
        '<circle class="core" cx="22" cy="22" r="3"/></svg><span class="hand-label"></span>';
      this.layer.append(d);
      this.els[i] = d;
    }
    return this.els[i];
  }

  // a frame from Jarvis
  frame(f) {
    const hands = f.hands || [];
    const now = performance.now() / 1000;
    const dt = this.seenAt ? now - this.seenAt : 0;
    this.vel = hands.map((h, i) => {
      const old = this.target[i];
      if (!old || hands.length !== this.target.length || dt <= 0 || dt > 0.6) return [0, 0];
      return [(h.x - old[0]) / dt, (h.y - old[1]) / dt];
    });
    this.seenAt = now;
    this.target = hands.map((h) => [h.x, h.y]);
    this.rolls = hands.map((h) => h.roll);
    const pinch = hands.map((h) => !!h.pinch);
    if (pinch.length !== this.pinch.length || pinch.some((p, i) => p !== this.pinch[i])) this.prev = null;
    this.pinch = pinch;
    this.hold = f.hold || 0;
    if (f.paused !== this.paused) {
      this.paused = !!f.paused;
      this.panels.status(this.paused ? "Hands paused: make a fist to resume" : "Connected", this.paused ? "paused" : "on");
    }
    while (this.cur.length < this.target.length) this.cur.push([...this.target[this.cur.length]]);
    this.cur.length = this.target.length;
    if (f.gesture) this._gesture(f.gesture, f.who ?? 0);
  }

  _gesture(g, who) {
    const at = this.target[who] || this.cur[who]; // where the hand is now, not where its cursor has glided to
    if (g === "tap" && at) {
      const part = this.scene.select(this.scene.partAt(at[0], at[1]));
      this.panels.selection(part);
      this.send({ type: "selected", part });
    } else if (g === "release") {
      this.prev = null;
      if (this.scene.selected) {
        this.scene.select(null);
        this.panels.selection(null);
        this.send({ type: "selected", part: null });
      }
    } else if (g === "swipe_left" || g === "swipe_right") {
      this.send({ type: "step", delta: g === "swipe_right" ? 1 : -1 });
    }
    const el = this.els[who];
    if (el && LABELS[g]) {
      el.querySelector(".hand-label").textContent = LABELS[g];
      this.labelUntil = performance.now() + 900;
    }
  }

  // every screen frame
  tick() {
    const n = this.cur.length;
    const ahead = Math.min(performance.now() / 1000 - (this.seenAt || 0), AHEAD_S);
    for (let i = 0; i < n; i++) {
      const v = (this.vel && this.vel[i]) || [0, 0];
      const aim = [Math.min(1, Math.max(0, this.target[i][0] + v[0] * ahead)),
                   Math.min(1, Math.max(0, this.target[i][1] + v[1] * ahead))];
      this.cur[i][0] += (aim[0] - this.cur[i][0]) * LERP;
      this.cur[i][1] += (aim[1] - this.cur[i][1]) * LERP;
    }
    this._draw();
    if (this.paused || !n) {
      this.prev = null;
      return;
    }
    const pinched = this.cur.map((_, i) => i).filter((i) => this.pinch[i]);
    if (pinched.length >= 2) this._twoHands(pinched[0], pinched[1]);
    else if (pinched.length === 1) this._oneHand(pinched[0]);
    else this.prev = null;

    // hover: what the first open hand points at (every third frame: ray tests cost on this GPU)
    if (++this.frameN % 3 === 0) {
      const open = this.cur.findIndex((_, i) => !this.pinch[i]);
      this.scene.hover(open >= 0 ? this.scene.partAt(this.cur[open][0], this.cur[open][1]) : null);
    }
  }

  _oneHand(i) {
    const p = this.cur[i], r = this.rolls[i];
    if (this.prev && this.prev.mode === 1) {
      this.scene.turn((p[0] - this.prev.p[0]) * TURN, (p[1] - this.prev.p[1]) * TURN);
      let dr = r - this.prev.r;
      if (dr > Math.PI) dr -= 2 * Math.PI;
      if (dr < -Math.PI) dr += 2 * Math.PI;
      if (Math.abs(dr) > 0.01) this.scene.roll(-dr);
    }
    this.prev = { mode: 1, p: [...p], r };
  }

  _twoHands(a, b) {
    const A = this.cur[a], B = this.cur[b];
    const mid = [(A[0] + B[0]) / 2, (A[1] + B[1]) / 2];
    const d = Math.hypot(A[0] - B[0], A[1] - B[1]);
    if (this.prev && this.prev.mode === 2 && this.prev.d > 0.02) {
      this.scene.scaleBy(d / this.prev.d);
      this.scene.moveBy((mid[0] - this.prev.mid[0]) * MOVE_X, -(mid[1] - this.prev.mid[1]) * MOVE_Y);
    }
    this.prev = { mode: 2, mid, d };
  }

  _draw() {
    const w = window.innerWidth, h = window.innerHeight;
    const now = performance.now();
    this.els.forEach((el, i) => {
      const c = this.cur[i];
      el.hidden = !c;
      if (!c) return;
      el.style.transform = `translate(${c[0] * w}px, ${c[1] * h}px)`;
      el.classList.toggle("pinch", !!this.pinch[i]);
      el.classList.toggle("paused", this.paused);
      const hold = el.querySelector(".hold");
      hold.setAttribute("stroke-dasharray", `${(i === 0 ? this.hold : 0) * RING} 999`);
      if (now > this.labelUntil) el.querySelector(".hand-label").textContent = "";
    });
    for (let i = this.els.length; i < this.cur.length; i++) this._el(i);
  }
}
