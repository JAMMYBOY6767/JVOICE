// The 3D side: renderer, lights, floor grid, the plinth, the object and what can be done to it.
import * as THREE from "./vendor/three.module.js";
import { GLTFLoader } from "./vendor/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "./vendor/addons/environments/RoomEnvironment.js";

const CYAN = 0x4fd8ff;
const BLUE = 0x2e7bff;
const IDLE_SPIN = THREE.MathUtils.degToRad(6); // a second, while nobody touches it
const IDLE_AFTER_MS = 3000;
const FIT = 2.2; // the object's largest side, in scene units
const MIN_SCALE = 0.25, MAX_SCALE = 4;
const FRAME_MS = 1000 / 30 - 2;

export class Scene {
  constructor(canvas) {
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
    this.renderer.setPixelRatio(1); // integrated graphics: keep it light, the camera needs the CPU too
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x060a12);
    this.scene.fog = new THREE.Fog(0x060a12, 9, 22);
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    this.scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    pmrem.dispose();

    this.camera = new THREE.PerspectiveCamera(40, 1, 0.05, 100);
    this.camera.position.set(0, 1.5, 5.6);
    this.camera.lookAt(0, 0.9, 0);

    const key = new THREE.DirectionalLight(0xffffff, 1.6);
    key.position.set(3, 6, 4);
    const rim = new THREE.DirectionalLight(CYAN, 1.2);
    rim.position.set(-4, 2, -4);
    this.scene.add(key, rim, new THREE.HemisphereLight(0x9fdcff, 0x060a12, 0.5));

    this._floor();

    // holder: what the hands move, turn and scale. model: what was loaded, centred and fitted inside it.
    this.holder = new THREE.Group();
    this.holder.position.set(0, 1.05, 0);
    this.scene.add(this.holder);
    this.model = null;
    this.parts = [];
    this.id = null;
    this.selected = null;
    this.hovered = null;
    this.touchedAt = 0;
    this.raycaster = new THREE.Raycaster();
    this.loader = new GLTFLoader();
    this.last = performance.now();
    this.onFrame = null;

    this._resize();
    window.addEventListener("resize", () => this._resize());
    this.renderer.setAnimationLoop(() => this._tick());
  }

  _floor() {
    const grid = new THREE.GridHelper(40, 80, CYAN, CYAN);
    grid.material.transparent = true;
    grid.material.opacity = 0.12;
    this.scene.add(grid);

    const plinth = new THREE.Group();
    const ringMat = new THREE.MeshBasicMaterial({ color: CYAN, transparent: true, opacity: 0.55, side: THREE.DoubleSide });
    const outer = new THREE.Mesh(new THREE.RingGeometry(1.55, 1.6, 96), ringMat);
    const inner = new THREE.Mesh(new THREE.RingGeometry(1.2, 1.22, 96), ringMat.clone());
    inner.material.opacity = 0.3;
    const ticks = new THREE.Group();
    for (let i = 0; i < 48; i++) {
      const t = new THREE.Mesh(new THREE.PlaneGeometry(0.012, i % 6 === 0 ? 0.14 : 0.07), ringMat);
      const a = (i / 48) * Math.PI * 2;
      t.position.set(Math.cos(a) * 1.7, Math.sin(a) * 1.7, 0);
      t.rotation.z = a + Math.PI / 2;
      ticks.add(t);
    }
    const disc = new THREE.Mesh(new THREE.CircleGeometry(1.55, 96),
      new THREE.MeshBasicMaterial({ color: BLUE, transparent: true, opacity: 0.06 }));
    plinth.add(outer, inner, ticks, disc);
    plinth.rotation.x = -Math.PI / 2;
    plinth.position.y = 0.002;
    this.plinthTicks = ticks;
    this.scene.add(plinth);
  }

  _resize() {
    const w = window.innerWidth, h = window.innerHeight;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  _tick() {
    const now = performance.now();
    if (now - this.last < FRAME_MS) return; // 30 a second is smooth enough and leaves room for hand tracking
    const dt = Math.min((now - this.last) / 1000, 0.1);
    this.last = now;
    this.plinthTicks.rotation.z += dt * IDLE_SPIN * 0.5;
    if (this.model && performance.now() - this.touchedAt > IDLE_AFTER_MS) {
      this.holder.rotation.y += dt * IDLE_SPIN;
    }
    if (this.onFrame) this.onFrame(dt);
    this.renderer.render(this.scene, this.camera);
  }

  touch() { this.touchedAt = performance.now(); }

  // ---------- what's shown ----------
  _clear() {
    if (!this.model) return;
    this.holder.remove(this.model);
    this.model.traverse((o) => {
      if (o.isMesh) {
        o.geometry.dispose();
        for (const m of [].concat(o.material)) {
          for (const v of Object.values(m)) if (v && v.isTexture) v.dispose();
          m.dispose();
        }
      }
    });
    this.model = null;
    this.parts = [];
    this.selected = this.hovered = null;
  }

  _place(root, id) {
    this._clear();
    // centre it and fit it to the plinth
    const box = new THREE.Box3().setFromObject(root);
    const size = box.getSize(new THREE.Vector3());
    const largest = Math.max(size.x, size.y, size.z) || 1;
    const fit = new THREE.Group();
    root.position.sub(box.getCenter(new THREE.Vector3()));
    fit.add(root);
    fit.scale.setScalar(FIT / largest);
    this.model = fit;
    this.holder.add(fit);
    this.resetView();
    this.id = id;

    // name the parts so voice and Jarvis can talk about them; repeats get a number
    const seen = new Map();
    root.traverse((o) => {
      if (!o.isMesh) return;
      o.material = [].concat(o.material).map((m) => m.clone()); // ours to tint
      if (o.material.length === 1) o.material = o.material[0];
      let owner = o.parent;
      while (owner && owner !== root && !owner.userData.part) owner = owner.parent;
      if (!o.name && owner && owner.userData.part) { // an unnamed piece of a named part (a fin, a blade)
        owner.userData.meshes.push(o);
        return;
      }
      let name = (o.name || (o.parent && o.parent.name) || "Part").replace(/_/g, " ").trim().slice(0, 60) || "Part";
      const n = (seen.get(name) || 0) + 1;
      seen.set(name, n);
      if (n > 1) name = `${name} ${n}`;
      o.userData.part = name;
      o.userData.meshes = [o];
      this.parts.push(o);
    });
    return this.parts.map((o) => o.userData.part);
  }

  resetView() {
    this.holder.rotation.set(0, 0, 0);
    this.holder.position.set(0, 1.05, 0);
    this.holder.scale.setScalar(1);
    this.touch();
  }

  showTest() {
    const g = new THREE.Group();
    const metal = (c, r = 0.35) => new THREE.MeshStandardMaterial({ color: c, metalness: 0.8, roughness: r });
    const add = (name, geo, mat, x, y, z) => {
      const m = new THREE.Mesh(geo, mat);
      m.name = name;
      m.position.set(x, y, z);
      g.add(m);
      return m;
    };
    add("Base", new THREE.BoxGeometry(2.4, 0.12, 1.2), metal(0x2a3340, 0.5), 0, 0, 0);
    add("Board", new THREE.BoxGeometry(2.2, 0.06, 1.0), new THREE.MeshStandardMaterial({ color: 0x0f4a3a, roughness: 0.6 }), 0, 0.1, 0);
    add("Chip", new THREE.BoxGeometry(0.42, 0.05, 0.42), metal(0x8d96a3, 0.25), -0.2, 0.16, 0);
    const cooler = add("Cooler", new THREE.BoxGeometry(1.5, 0.28, 0.9), metal(0xb7c2cf, 0.3), -0.2, 0.33, 0);
    for (let i = 0; i < 9; i++) {
      const fin = new THREE.Mesh(new THREE.BoxGeometry(0.02, 0.26, 0.88), cooler.material);
      fin.position.set(-0.7 + i * 0.17, 0.0, 0);
      cooler.add(fin);
    }
    const fan = add("Fan", new THREE.CylinderGeometry(0.34, 0.34, 0.08, 40), metal(0x1b2430, 0.6), 0.75, 0.52, 0);
    for (let i = 0; i < 7; i++) {
      const blade = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.02, 0.08), metal(0x4fd8ff, 0.4));
      blade.rotation.y = (i / 7) * Math.PI * 2;
      blade.position.y = 0.05;
      fan.add(blade);
    }
    const cover = add("Cover", new THREE.BoxGeometry(2.4, 0.5, 1.2),
      new THREE.MeshPhysicalMaterial({ color: 0x9fdcff, metalness: 0.1, roughness: 0.15, transparent: true, opacity: 0.18 }),
      0, 0.42, 0);
    cover.renderOrder = 2;
    return { parts: this._place(g, "test"), name: "Test assembly" };
  }

  load(url, id) {
    return new Promise((resolve, reject) => {
      this.loader.load(url, (gltf) => {
        try {
          resolve(this._place(gltf.scene, id));
        } catch (e) {
          reject(e);
        }
      }, undefined, (err) => reject(err));
    });
  }

  // ---------- pointing ----------
  partAt(nx, ny) {
    if (!this.parts.length) return null;
    this.scene.updateMatrixWorld(); // a turn or reset since the last frame drawn counts
    this.camera.updateMatrixWorld();
    this.raycaster.setFromCamera(new THREE.Vector2(nx * 2 - 1, -(ny * 2 - 1)), this.camera);
    const hits = this.raycaster.intersectObjects(this.parts, true);
    // a see-through shell (glass, a clear case) doesn't hide what's behind it from a tap
    const solid = (h) => [].concat(h.object.material).some((m) => !m.transparent || m.opacity >= 0.35);
    const hit = hits.find(solid) || hits[0];
    if (!hit) return null;
    let o = hit.object;
    while (o && !o.userData.part) o = o.parent;
    return o;
  }

  _tint(o, color, strength) {
    if (!o) return;
    for (const mesh of o.userData.meshes || [o]) {
      for (const m of [].concat(mesh.material)) {
        if (!m.emissive) continue;
        m.emissive.setHex(color);
        m.emissiveIntensity = strength;
      }
    }
  }

  hover(o) {
    if (o === this.hovered) return;
    if (this.hovered && this.hovered !== this.selected) this._tint(this.hovered, 0x000000, 0);
    this.hovered = o;
    if (o && o !== this.selected) this._tint(o, BLUE, 0.35);
  }

  select(o) {
    if (this.selected) this._tint(this.selected, 0x000000, 0);
    this.selected = o;
    if (o) this._tint(o, CYAN, 0.8);
    return o ? o.userData.part : null;
  }

  // ---------- moving it ----------
  turn(dx, dy) {
    this.holder.rotation.y += dx;
    this.holder.rotation.x = THREE.MathUtils.clamp(this.holder.rotation.x + dy, -1.3, 1.3);
    this.touch();
  }

  roll(d) {
    this.holder.rotation.z = THREE.MathUtils.clamp(this.holder.rotation.z + d, -1.2, 1.2);
    this.touch();
  }

  scaleBy(f) {
    const s = THREE.MathUtils.clamp(this.holder.scale.x * f, MIN_SCALE, MAX_SCALE);
    this.holder.scale.setScalar(s);
    this.touch();
  }

  moveBy(dx, dy) {
    this.holder.position.x = THREE.MathUtils.clamp(this.holder.position.x + dx, -3, 3);
    this.holder.position.y = THREE.MathUtils.clamp(this.holder.position.y + dy, 0.2, 3);
    this.touch();
  }
}
