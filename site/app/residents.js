// Residents: whatever lives in a place, live. The simulation (life.js) runs as the clock plays, on what
// tools/residents.py prepared from the place (its world file), and this draws it: capsules with their names, one size
// and colour per kind (a person stands, a raccoon's long body lies along the way it faces), moved along the tracks the
// simulation writes, and what each resident is doing, why, and how its needs stand. A new run starts everyone from
// slightly different needs, so their days unfold differently. Pieces of the place they move (the trace's `moves`)
// are shown by stand-ins that share the placed part's geometry, the placed part hidden from view while it's away.
// Nothing here is saved with the scene or exported: the placed parts stay where they are.
import * as THREE from "three";
import { disposeTree } from "./dispose.js";
import { Life } from "./life.js";

const SPEEDS = [60, 600, 3600];              // simulated seconds per second
const POSE_STAND = 0, POSE_SIT = 1, POSE_LIE = 2;
const UP = new THREE.Vector3(0, 1, 0);

/** The last index i with list[i][0] <= t (list sorted by its first item), or -1. */
function before(list, t) {
  let lo = 0, hi = list.length - 1, i = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (list[mid][0] <= t) { i = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return i;
}

function nameTag(text) {
  const c = document.createElement("canvas");
  c.width = 256; c.height = 64;
  const g = c.getContext("2d");
  g.fillStyle = "rgba(20, 23, 29, 0.78)";
  g.beginPath(); g.roundRect(4, 8, 248, 48, 24); g.fill();
  g.fillStyle = "#e6e9ee"; g.font = "600 30px -apple-system, Segoe UI, Roboto, sans-serif";
  g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(text, 128, 33);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  // drawn over everything, so a resident inside a building can still be found
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true }));
  s.scale.set(0.9, 0.225, 1);
  s.renderOrder = 10;
  return s;
}

/** Turns layer 0 (drawn and picked) on or off for an object and everything under it. */
function shown(obj, on) {
  obj.traverse((o) => (on ? o.layers.enable(0) : o.layers.disable(0)));
}

export class Residents {
  /** find(id): the placed part with that record id, if the scene holds it. */
  constructor(scene, find = () => null) {
    this.scene = scene;
    this.find = find;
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
      return [k.id, { ...k, long, r, h, geo: new THREE.CapsuleGeometry(r, (long ? l : h) - 2 * r, 4, 12),
        mat: new THREE.MeshStandardMaterial({ color: k.color, roughness: 0.75 }) }];
    }));
    this.people = data.residents.map((r) => {
      const kind = this.kinds[r.kind];
      const body = new THREE.Mesh(kind.geo, kind.mat);
      body.name = r.label;
      const tag = nameTag(r.label);
      const node = new THREE.Group();
      node.add(body, tag);
      node.userData.resident = r.id;
      this.group.add(node);
      return { r, kind, node, body, tag };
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

  /** Called every frame: advances the clock while playing. */
  tick() {
    const now = performance.now();
    const dt = Math.min(0.25, (now - this._last) / 1000);
    this._last = now;
    if (!this.data || !this.playing) return;
    this.setTime(this.t + dt * this.speed);
    if (this.t >= this.data.end) this.play(false);
  }

  _place({ r, kind, node, body, tag }) {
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
    if (kind.long) {                         // on all fours, along the way it faces (or its den), whatever the pose
      body.rotation.set(Math.PI / 2, 0, 0);
      node.rotation.set(0, a[5], 0);
      body.position.set(0, R, 0);
      tag.position.set(0, H + 0.25, 0);
    } else if (pose === POSE_LIE) {          // along the bed, head to its head end, on the mattress
      body.rotation.set(Math.PI / 2, 0, 0);
      node.rotation.set(0, a[5], 0);
      body.position.set(0, R, 0);
      tag.position.set(0, 0.6, 0);
    } else if (pose === POSE_SIT) {           // shorter, its base on the seat
      node.rotation.set(0, 0, 0);
      body.scale.set(1, 0.72, 1);
      body.position.set(0, (H * 0.72) / 2 - 0.12, 0);
      tag.position.set(0, H * 0.72 + 0.25, 0);
    } else {
      node.rotation.set(0, 0, 0);
      body.position.set(0, H / 2, 0);
      tag.position.set(0, H + 0.25, 0);
    }
  }

  /** A resident's kind: its label, size, colour and needs ({id, label, unit?}, in its samples' order). */
  kind(r) { return this.kinds[r.kind]; }

  /** What each resident is doing at the clock's time: { r, act: [start, end, label, record, why], needs: [...] }
   *  (an act under way has no end yet). */
  now() {
    if (!this.data) return [];
    const d = this.data;
    const k = Math.min(Math.floor((this.t - d.start) / d.sample_s), d.residents[0].needs.length - 1);
    return this.people.map(({ r, node }) => {
      const j = before(r.acts, this.t);
      const act = j >= 0 && this.t < (r.acts[j][1] ?? Infinity) ? r.acts[j] : null;
      return { r, node, act, needs: r.needs[Math.max(0, k)] };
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
