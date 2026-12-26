// Residents: whatever lives in a place, live. The simulation (life.js) runs as the clock plays, on what
// tools/residents.py prepared from the place (its world file), and this draws it: a capsule per resident, sized by its
// kind (a person stands, a raccoon's long body lies along the way it faces) and in a bright colour of its own, moved
// along the tracks the simulation writes, and what each resident is doing, why, and how its needs stand. Each one
// flies a flag with its name: a pole straight up from its head to one height above the place's highest point, so
// every name reads on one level against the sky and its pole leads down to where it is (drawn faint through walls
// and roofs); where flags would cover each other on screen, some fly on the other side or rise just enough to clear.
// A new run starts everyone from slightly different needs, so their days unfold differently. Pieces of the place
// they move (the trace's `moves`) are shown by stand-ins that share the placed part's geometry, the placed part
// hidden from view while it's away. Nothing here is saved with the scene or exported: the placed parts stay where
// they are.
import * as THREE from "three";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { disposeTree } from "./dispose.js";
import { Life } from "./life.js";

const SPEEDS = [60, 600, 3600];              // simulated seconds per second
const POSE_STAND = 0, POSE_SIT = 1, POSE_LIE = 2;
const UP = new THREE.Vector3(0, 1, 0);
// one bright colour per resident, in order, then round again: saturated, so the tone mapping leaves them bright, and
// all light enough for dark text
const COLORS = ["#ff3b30", "#ffd60a", "#2f7bff", "#00e676", "#ff2d95", "#ff9f0a", "#00e5ff", "#bf5af2", "#a8ff3e"];
const SKY_M = 6;                             // the flags fly this far above the place's highest point
const POLE_PX = 3;                           // pole width on screen (CSS px), however far away
const FLAG_H = 0.024;                        // flag height (m) per metre from the camera: one size on screen

/** The last index i with list[i][0] <= t (list sorted by its first item), or -1. */
function before(list, t) {
  let lo = 0, hi = list.length - 1, i = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (list[mid][0] <= t) { i = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return i;
}

/** A flag with a resident's name in its colour, flying from the top of its pole (the pole runs up one edge).
 *  Always the same size on screen, and drawn over everything. */
function flag(text, color) {
  const c = document.createElement("canvas");
  const g = c.getContext("2d");
  const font = "700 56px -apple-system, Segoe UI, Roboto, sans-serif";
  g.font = font;
  c.width = Math.ceil(g.measureText(text).width) + 48; c.height = 88;
  g.fillStyle = "#0d0f12";                   // a dark rim keeps it clear against a pale sky
  g.beginPath(); g.roundRect(0, 0, c.width, c.height, 12); g.fill();
  g.fillStyle = color;
  g.beginPath(); g.roundRect(5, 5, c.width - 10, c.height - 10, 8); g.fill();
  g.font = font; g.fillStyle = "#0d0f12";
  g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(text, c.width / 2, c.height / 2 + 3);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true,
    sizeAttenuation: false, toneMapped: false }));
  s.center.set(0, 1);                        // its top left corner at the pole's top (top right: on the left)
  s.scale.set((FLAG_H * c.width) / c.height, FLAG_H, 1);
  s.renderOrder = 11;
  return s;
}

/** A pole one metre tall, from its base up (scaled to its length), POLE_PX wide on screen: solid where it's seen, and
 *  faint where walls or roofs hide it, so it can be followed down to its resident. */
function pole(geo, color) {
  const line = (opts) => new LineSegments2(geo, new LineMaterial({ color, linewidth: POLE_PX, toneMapped: false,
    ...opts }));
  const solid = line({});
  const faint = line({ depthTest: false, transparent: true, opacity: 0.4 });
  faint.renderOrder = 10;
  solid.add(faint);
  return solid;
}

/** Turns layer 0 (drawn and picked) on or off for an object and everything under it. */
function shown(obj, on) {
  obj.traverse((o) => (on ? o.layers.enable(0) : o.layers.disable(0)));
}

export class Residents {
  /** find(id): the placed part with that record id, if the scene holds it; parts(place): the place's placed parts. */
  constructor(scene, find = () => null, parts = () => []) {
    this.scene = scene;
    this.find = find;
    this.parts = parts;
    this.moved = [];                         // { keys, obj, ghost, q }: placed parts the residents move
    this.group = new THREE.Group();
    this.group.name = "residents";
    scene.add(this.group);
    this.data = null;
    this.t = 0;
    this.playing = false;
    this.speed = SPEEDS[1];
    this.onChange = null;                    // the panel redraws on load, clear and play/pause
    this._last = performance.now();
  }

  get speeds() { return SPEEDS; }
  get loaded() { return !!this.data; }

  /** Loads a place's world file and starts its residents from the data as written, playing. */
  async load(url) {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`Couldn't load the residents (${res.status})`);
    const world = await res.json();
    if (world.format !== "kitbash-residents-world") throw new Error("Not a residents file");
    this.clear();
    this.world = world;
    this.run(0);
  }

  /** Starts the residents over: seed 0 from the data as written, any other from needs shuffled by that seed. */
  run(seed = 1 + Math.floor(Math.random() * 99999)) {
    const world = this.world;
    this.clear();
    this.world = world;
    this.life = new Life(world, seed);
    const data = this.data = this.life.trace;
    // a kind's body: size [width, height, length] (m); upright when it's taller than long, else lying along Z
    this.kinds = Object.fromEntries(data.kinds.map((k) => {
      const [w, h, l] = k.size, long = l > h, r = (long ? h : w) / 2;
      return [k.id, { ...k, long, r, h, geo: new THREE.CapsuleGeometry(r, (long ? l : h) - 2 * r, 4, 12) }];
    }));
    // the flags' one height: above the place's highest point (its roofs, chimneys and trees)
    const box = new THREE.Box3();
    for (const o of this.parts(data.place)) box.expandByObject(o);
    this.sky = (box.isEmpty() ? 0 : box.max.y) + SKY_M;
    const poleGeo = new LineSegmentsGeometry().setPositions([0, 0, 0, 0, 1, 0]);
    this.people = data.residents.map((r, i) => {
      const kind = this.kinds[r.kind];
      const color = COLORS[i % COLORS.length];
      const body = new THREE.Mesh(kind.geo, new THREE.MeshStandardMaterial({ color, emissive: color,
        emissiveIntensity: 0.45, roughness: 0.55 }));   // lit from within too: bright by night as well as by day
      body.name = r.label;
      const stick = pole(poleGeo, color);
      const tag = flag(r.label, color);
      const node = new THREE.Group();
      node.add(body, stick, tag);
      node.userData.resident = r.id;
      this.group.add(node);
      return { r, kind, color, node, body, pole: stick, tag, top: 0, lift: 0 };
    });
    this.seen = 0;                           // the trace's moves given a stand-in so far
    this.setTime(data.start);
    this.play(true);
  }

  /** Stand-ins for pieces the residents have started to move since the last look. */
  _standIns() {
    const moves = this.data.moves;
    for (; this.seen < moves.length; this.seen++) {
      const m = moves[this.seen];
      const obj = this.find(m.id);
      if (!obj) continue;
      obj.updateWorldMatrix(true, true);
      const ghost = obj.clone(true);         // shares the part's geometry and materials: never freed from here
      ghost.userData = { standsIn: m.id };
      const q = new THREE.Quaternion(), s = new THREE.Vector3();
      obj.matrixWorld.decompose(new THREE.Vector3(), q, s);
      ghost.scale.copy(s);
      ghost.visible = false;
      this.group.add(ghost);
      this.moved.push({ keys: m.keys, obj, ghost, q });
    }
  }

  clear() {
    for (const m of this.moved) {            // the placed parts come back; their stand-ins leave before the freeing
      shown(m.obj, true);
      this.group.remove(m.ghost);
    }
    this.moved = [];
    disposeTree(this.group);
    this.group.clear();
    this.data = null;
    this.life = null;
    this.world = null;
    this.people = [];
    this.playing = false;
    this.onChange?.();
  }

  play(on = !this.playing) {
    if (!this.data) return;
    if (on && this.t >= this.data.end) this.t = this.data.start;
    this.playing = on;
    this._last = performance.now();
    this.onChange?.();
  }

  /** Sets the clock, running the residents' lives on to it first if they haven't got that far. */
  setTime(t) {
    if (!this.data) return;
    this.t = Math.min(this.data.end, Math.max(this.data.start, t));
    this.life.advance(this.t + 1);            // every minute up to and including the clock's
    this._standIns();
    for (const p of this.people) this._place(p);
    for (const m of this.moved) this._move(m);
  }

  _move({ keys, obj, ghost, q }) {
    const i = before(keys, this.t);
    const away = i >= 0;                     // before its first key a piece is where it was placed
    shown(obj, !away);
    ghost.visible = away;
    if (!away) return;
    const a = keys[i], b = keys[Math.min(i + 1, keys.length - 1)];
    const f = b[0] > a[0] ? Math.min(1, (this.t - a[0]) / (b[0] - a[0])) : 0;
    let turn = b[4] - a[4];
    turn -= Math.round(turn / (2 * Math.PI)) * 2 * Math.PI;
    ghost.position.set(a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f, a[3] + (b[3] - a[3]) * f);
    ghost.quaternion.setFromAxisAngle(UP, a[4] + turn * f).multiply(q);
  }

  /** Called every frame: advances the clock while playing, and keeps the flags clear of each other on screen. */
  tick(camera) {
    const now = performance.now();
    const dt = Math.min(0.25, (now - this._last) / 1000);
    this._last = now;
    if (!this.data) return;
    if (this.playing) {
      this.setTime(this.t + dt * this.speed);
      if (this.t >= this.data.end) this.play(false);
    }
    if (camera) this._lift(camera);
  }

  /** The flags all fly at the sky's height, to the right of their poles, unless some would cover others on screen:
   *  then each in turn (in the residents' order) flies on the left, or rises up its pole just far enough to clear
   *  those before it, so every name can be read. */
  _lift(camera) {
    camera.updateMatrixWorld();
    const tan = Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2);
    const h = FLAG_H / tan;                  // a flag's height on screen, in NDC (the view is 2 high)
    const v = new THREE.Vector3(), placed = [];
    const at = (x, y, z) => v.set(x, y, z).project(camera);
    for (const p of this.people) {
      p.lift = 0;
      p.tag.center.x = 0;
      const { x, z } = p.node.position;
      const depth = -v.set(x, this.sky, z).applyMatrix4(camera.matrixWorldInverse).z;
      if (depth > 0) {                       // in front of the camera
        const w = p.tag.scale.x / (tan * camera.aspect), m = FLAG_H * depth;   // its width on screen; its height, m
        const y0 = at(x, this.sky, z).y, rise = (at(x, this.sky + m, z).y - y0) / h;  // less when looking down
        const step = (1.15 * m) / Math.max(0.3, rise);  // about a flag's height on screen, in metres up the pole
        for (let k = 0; k < 2 * this.people.length; k++) {    // to the right of its pole, then the left, then higher
          const left = k % 2, { x: sx, y: sy } = at(x, this.sky + (k >> 1) * step, z);
          const r = [sx - left * w, sy - h, sx + (1 - left) * w, sy];
          if (placed.some((q) => r[0] < q[2] && q[0] < r[2] && r[1] < q[3] && q[1] < r[3])) continue;
          p.lift = (k >> 1) * step;
          p.tag.center.x = left;
          placed.push(r);
          break;
        }
      }
      this._fly(p);
    }
  }

  /** A resident's pole, from the top of its body up to its flag at the sky's height (plus its lift). */
  _fly(p) {
    const fly = this.sky + p.lift - p.node.position.y;
    p.pole.position.set(0, p.top, 0);
    p.pole.scale.set(1, Math.max(0.01, fly - p.top), 1);
    p.tag.position.set(0, fly, 0);
  }

  _place(p) {
    const { r, kind, node, body } = p;
    const tr = r.track;
    const i = Math.max(0, before(tr, this.t));
    const a = tr[i], b = tr[Math.min(i + 1, tr.length - 1)];
    const f = b[0] > a[0] ? Math.min(1, (this.t - a[0]) / (b[0] - a[0])) : 0;
    const x = a[1] + (b[1] - a[1]) * f, y = a[2] + (b[2] - a[2]) * f, z = a[3] + (b[3] - a[3]) * f;
    const pose = a[4];
    node.position.set(x, y, z);
    body.rotation.set(0, 0, 0);
    body.scale.set(1, 1, 1);
    const R = kind.r, H = kind.h;
    if (kind.long || pose === POSE_LIE) {    // on all fours along the way it faces (or its den), or along the bed
      body.rotation.set(Math.PI / 2, 0, 0);
      node.rotation.set(0, a[5], 0);
      body.position.set(0, R, 0);
      p.top = 2 * R;                         // the top of the body, where its pole starts
    } else if (pose === POSE_SIT) {           // shorter, its base on the seat
      node.rotation.set(0, 0, 0);
      body.scale.set(1, 0.72, 1);
      body.position.set(0, (H * 0.72) / 2 - 0.12, 0);
      p.top = H * 0.72 - 0.12;
    } else {
      node.rotation.set(0, 0, 0);
      body.position.set(0, H / 2, 0);
      p.top = H;
    }
    this._fly(p);
  }

  /** A resident's kind: its label, size, colour and needs ({id, label, unit?}, in its samples' order). */
  kind(r) { return this.kinds[r.kind]; }

  /** What each resident is doing at the clock's time: { r, color, body, act: [start, end, label, record, why],
   *  needs: [...] } (an act under way has no end yet). */
  now() {
    if (!this.data) return [];
    const d = this.data;
    const k = Math.min(Math.floor((this.t - d.start) / d.sample_s), d.residents[0].needs.length - 1);
    return this.people.map(({ r, color, body }) => {
      const j = before(r.acts, this.t);
      const act = j >= 0 && this.t < (r.acts[j][1] ?? Infinity) ? r.acts[j] : null;
      return { r, color, body, act, needs: r.needs[Math.max(0, k)] };
    });
  }

  /** Each stock's level at the clock's time. */
  stocks() {
    if (!this.data) return [];
    const d = this.data;
    const k = Math.max(0, Math.floor((this.t - d.start) / d.sample_s));
    return d.stocks.map((s) => ({ ...s, now: s.v[Math.min(k, s.v.length - 1)] }));
  }
}
