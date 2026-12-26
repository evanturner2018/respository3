// Life: whatever lives in a place, each moved only by its own needs (DESIGN.md §6.5). The one copy of the
// simulation: the viewer runs it live as its clock plays, and tools/residents.py runs it with node to check it.
//
// Nothing here knows what a person or a raccoon is. The data names kinds; a kind is a body (its size and speed; the
// ground it fits was prepared from the place by tools/residents.py), its needs (levels that drain by the hour, or
// amounts it holds, like money), a body clock, and the checks it must pass. Services are what things offer, to the
// kinds they name: the place's records that offer them, the place they must serve, what using them takes once
// (`start`) and gives or takes by the hour (`per_h`, from the user's needs and holdings or the place's stocks), and
// when they're open. Each minute every resident's needs drain; when a resident is free it scores every offer it can
// reach by the most pressing need the offer meets, times a crowd factor for offers that count who is near (company
// draws people, people scare a raccoon off), less for a long walk, and walks to the best one. Hauling moves the
// place's own pieces. Nothing is scheduled.
//
// It writes what happens as a trace (format kitbash-residents v2, CLAUDE.md) that grows as it runs: each resident's
// track and acts (the act under way has no end yet), its needs every sample, the place's stocks, and the moves of
// the pieces hauled. No DOM or three.js here, so node can run it.

const POSES = { stand: 0, sit: 1, lie: 2 };
const GET_UP_S = 2;                                        // seconds to get up, or to sit or lie down
const SHUFFLE = { level: 0.15, held: 0.2 };                // a new run's starting needs: levels ± 0.15, holdings ± 20%

const r1 = (v) => Math.round(v * 10) / 10, r3 = (v) => Math.round(v * 1000) / 1000;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const fmod = (x, m) => { const v = x % m; return v && (m < 0) !== (v < 0) ? v + m : v; }; // as Python's %
const hypot2 = (dx, dz) => Math.hypot(dx, dz);

export function hhmm(t) {
  const d = Math.floor(Math.trunc(t) / 86400), s = Math.trunc(t) - d * 86400;
  const p = (n) => String(n).padStart(2, "0");
  return `day ${d + 1} ${p(Math.floor(s / 3600))}:${p(Math.floor((s % 3600) / 60))}`;
}

function names(people) {
  const l = people.map((p) => p.label);
  return l.length === 1 ? l[0] : l.slice(0, -1).join(", ") + " and " + l[l.length - 1];
}

/** A small seeded random number generator (mulberry32): the same seed gives the same run. */
function random(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** A kind of resident: its body, its needs, its body clock, and the walks prepared on its own ground. */
class Kind {
  constructor(id, d, data, walks) {
    this.id = id; this.d = d; this.label = d.label;
    this.body = d.body;
    this.speed = d.body.speed_mps;
    this.needs = d.needs;
    const ids = Object.keys(d.needs);
    this.drains = ids.filter((n) => !d.needs[n].held);
    this.order = [...this.drains, ...ids.filter((n) => d.needs[n].held)];
    this.u = data.urge;                                    // one choice rule for every kind
    this.near_m = d.near_m;
    this.walks = walks;
    this._paths = new Map();
  }

  pos(cell) {
    const { origin: o, cell: s } = this.walks;
    return [o[0] + (cell[0] + 0.5) * s[0], o[1] + (cell[1] + 1.0) * s[1], o[2] + (cell[2] + 0.5) * s[2]];
  }

  distance(a, b) { const d = this.walks.dist[a][b]; return d === null ? Infinity : d; }

  /** The walk from spot a to spot b as world points (rounded to the millimetre), or null if b can't be reached. */
  path(a, b) {
    if (a === b) return [this.pos(this.walks.nodes[a])];
    const key = a * 65536 + b;
    if (!this._paths.has(key)) {
      const n = this.walks.nodes.length, i = Math.min(a, b), j = Math.max(a, b);
      const cells = this.walks.paths[i * n - (i * (i + 1)) / 2 + (j - i - 1)];
      let pts = null;
      if (cells.length) {
        pts = [];
        for (let k = 0; k < cells.length; k += 3) pts.push(this.pos(cells.slice(k, k + 3)).map(r3));
        if (a > b) pts.reverse();                          // the walk back retraces the walk there
      }
      this._paths.set(key, pts);
    }
    return this._paths.get(key);
  }
}

/** One record (or one side of a bed) offering one service to one kind: where it is and the spot to use it. */
class Slot {
  constructor(s, svc, rec, kind) {
    this.svc = svc; this.rec = rec; this.kind = kind;
    this.id = s.rec;
    this.node = s.node;
    this.key = `${s.rec}|${s.side}`;                       // what one resident at a time can use, across services
    this.use_at = s.use_at;
    this.yaw = s.yaw;
    this.pose = s.pose;
  }

  get place() { return this.rec.serves; }
}

class Resident {
  constructor(d, kind, home, has) {
    this.d = d; this.kind = kind;
    this.id = d.id; this.label = d.label;
    this.home_slot = home; this.home = home.place;         // its own bed or den, and the place that serves
    this.has = has;                                        // need levels (0-1) and amounts held
    this.enough = d.enough || {};
    this.node = home.node;
    this.act = null;           // {svc, slot, start, arrive, end?, busy?, pay?, why, score, entry}
    this.track = []; this.acts = []; this.samples = [];
    this.low = {}; this.low_max = {};                      // the current and the longest run of minutes nearly empty
    for (const n of kind.drains) { this.low[n] = 0; this.low_max[n] = 0; }
    this.last_slot = null;
    this.shift = null;                                     // [service id, end]: a shift it comes back to
    this.times = {}; this.hours = {};                      // by service: acts started, hours spent using it
    this.hauled = 0;
    this.with_h = [];                                      // hours spent near others of its kind, by day
    this.close = {};                                       // check index -> minutes spent too close to what it avoids
  }
}

export class Life {
  /** world: what tools/residents.py prepared (the data, the records used, the offers' spots and the walks).
   *  seed: 0 runs the data as written; any other number shuffles each resident's starting needs a little. */
  constructor(world, seed = 0) {
    const data = world.data;
    this.world = world; this.data = data; this.seed = seed;
    this.records = world.records;
    this.kinds = {};
    for (const [k, d] of Object.entries(data.kinds)) this.kinds[k] = new Kind(k, d, data, world.walks[k]);
    this.svcs = {};
    for (const s of data.services) this.svcs[s.id] = s;
    this.stocks = {};
    for (const [k, v] of Object.entries(data.stocks)) this.stocks[k] = +v.start;
    this.users = new Map();                                // slot key -> the resident using it
    this.moves = new Map();                                // record id -> [[t, x, y, z, turn], ...]
    this.problems = [...world.problems];
    this.slots = {};
    for (const id of Object.keys(this.svcs)) this.slots[id] = [];
    for (const s of world.slots) this.slots[s.svc].push(new Slot(s, this.svcs[s.svc], this.records[s.rec], this.kinds[s.kind]));
    this._haul();
    this._residents(seed ? random(seed) : null);
    this._begin();
  }

  _haul() {
    const h = this.world.haul;
    this.pieces = []; this.stack = []; this.haul_svc = null;
    if (!h) return;
    this.haul_svc = this.svcs[h.svc];
    this.scale = { rec: this.records[h.scale.rec], node: h.scale.node, top: h.scale.top };
    this.pieces = h.pieces.map((p) => ({ rec: { id: p.rec, ...this.records[p.rec] }, node: p.node, kg: p.kg }));
    this.stack = h.stack.map((s) => ({ ...s, piece: null }));
  }

  /** Each resident starts asleep in its own home: a free side of the bed (or the den) the data names. */
  _residents(rand) {
    this.res = [];
    for (const rd of this.data.residents) {
      const kind = this.kinds[rd.kind];
      let home = null;
      for (const v of Object.values(this.slots)) {
        home = v.find((s) => s.kind === kind && s.id === rd.home && s.svc.own && s.svc.asleep && !this.users.has(s.key));
        if (home) break;
      }
      if (!home) {
        this.problems.push(`${rd.id}: home ${rd.home} isn't a reachable place for a ${kind.id} to sleep, with room free`);
        continue;
      }
      const has = {};
      for (const n of Object.keys(kind.needs)) {
        let v = +rd.start[n];
        if (rand) v = kind.needs[n].held ? v * (1 + (rand() * 2 - 1) * SHUFFLE.held)
          : clamp(v + (rand() * 2 - 1) * SHUFFLE.level, 0.05, 1);
        has[n] = v;
      }
      const r = new Resident(rd, kind, home, has);
      this.users.set(home.key, r);
      r.act = { svc: home.svc, slot: home, start: 0, arrive: 0, why: "Asleep at the start", score: 0 };
      this.res.push(r);
    }
  }

  // -- scoring
  walk_s(r, a, b) { return r.kind.distance(a, b) / r.kind.speed; }

  /** The body clock, -1 (most awake) to 1 (sleepiest), shifted by the resident's own. */
  night(r, t) {
    const bc = r.kind.d.body_clock;
    const h = fmod(t / 3600 - (r.d.clock_h ?? 0.0), 24);
    return Math.cos((2 * Math.PI * (h - bc.peak_h)) / 24);
  }

  clock(r, t) { return 1 + r.kind.d.body_clock.swing * this.night(r, t); }

  is_open(svc, t) {
    if (!("hours" in svc)) return true;
    const [a, b] = svc.hours;
    const h = fmod(t / 3600, 24);
    return a < b ? a <= h && h < b : h >= a || h < b;
  }

  /** A need's level, 0 to 1: held amounts as a share of what's enough for this resident. */
  level(r, need) { return r.kind.needs[need].held ? r.has[need] / r.enough[need] : r.has[need]; }

  urge(r, need) {
    return (1 - Math.min(1.0, Math.max(0.0, this.level(r, need)))) ** (r.kind.needs[need].power ?? r.kind.u.power);
  }

  /** How much of a need, a holding or a stock there is: the user's own, else the place's. */
  amount(r, name) { return name in r.has ? r.has[name] : this.stocks[name]; }

  /** Adds v to a need (kept within 0 to 1), a holding, or a stock of the place (within 0 and its most). */
  change(r, name, v) {
    if (name in r.has) {
      r.has[name] = r.kind.needs[name].held ? r.has[name] + v : Math.min(1.0, Math.max(0.0, r.has[name] + v));
    } else {
      this.stocks[name] = Math.min(this.data.stocks[name].most, Math.max(0.0, this.stocks[name] + v));
    }
  }

  /** How much the resident wants what svc offers now, before the walk, and the reason (the need that presses
   *  most, "clock", "shift" or "idle"): 0 when it can't have it. keep: for one already doing it, so a kitchen
   *  that has stopped hiring keeps its cook. */
  offer_urge(r, svc, t, keep = false) {
    if (!this.is_open(svc, t)) return [0.0, null];
    for (const [name, v] of Object.entries(svc.start || {})) if (v < 0 && this.amount(r, name) < -v) return [0.0, null];
    for (const [name, v] of Object.entries(svc.per_h || {})) {
      if (v < 0 && name in this.stocks && this.stocks[name] <= 0) return [0.0, null];
    }
    const full = svc.until_full;
    if (full && this.stocks[full] >= (keep ? this.data.stocks[full].most : svc.open_below)) return [0.0, null];
    if (svc.haul && !keep && !this.pieces.some((p) => !("taken" in p))) return [0.0, null];
    if (svc.idle) return [r.kind.u.idle, "idle"];
    let u = -Infinity, drive = null;
    for (const [n, w] of Object.entries(svc.urge)) {        // the most pressing (ties: as Python's max of tuples)
      const v = w * this.urge(r, n);
      if (v > u || (v === u && n > drive)) { u = v; drive = n; }
    }
    if (svc.clock) {
      u *= this.clock(r, t);
      const pull = r.kind.d.body_clock.pull * Math.max(0.0, this.night(r, t));
      if (pull > u) drive = "clock";
      u += pull;
    }
    const sh = r.shift;
    if (svc.shift && sh && sh[0] === svc.id && t < sh[1] && svc.shift > u) { u = svc.shift; drive = "shift"; }
    return [u, drive];
  }

  /** The other residents (of r's kind, or of the kinds `who` names) awake and settled within r's range of p, on
   *  the same floor, at time t. */
  others_near(r, p, t, who = null) {
    who = who || [r.kind.id];
    const out = [];
    for (const q of this.res) {
      if (q === r || !who.includes(q.kind.id) || !q.act || t < q.act.arrive || q.act.svc.asleep) continue;
      const u = q.act.slot.use_at;
      if (hypot2(u[0] - p[0], u[2] - p[2]) <= r.kind.near_m && Math.abs(u[1] - p[1]) <= 1.0) out.push(q);
    }
    return out;
  }

  /** An offer's crowd factor, 0 to 1, and who it counted: more where others are (company), or less (a wary animal
   *  near people). */
  crowd(r, svc, p, t) {
    const co = svc.crowd;
    const there = this.others_near(r, p, t, co.who);
    return [Math.max(0.0, Math.min(1.0, co.base + co.each * there.length)), there];
  }

  mine(r, slot) {
    if (slot.kind !== r.kind) return false;
    if (slot.svc.at === "home" && slot.place !== r.home) return false;
    if (slot.svc.own && slot.key !== r.home_slot.key) return false;
    const u = this.users.get(slot.key);
    return u === undefined || u === r;
  }

  /** The best offer: [score, svc, slot, walk seconds, urge, reason], or null. */
  best(r, t) {
    let best = null;
    for (const [sid, svc] of Object.entries(this.svcs)) {
      if (!svc.for.includes(r.kind.id)) continue;
      const [u0, drive] = this.offer_urge(r, svc, t);
      if (u0 <= 0) continue;
      for (const slot of this.slots[sid]) {
        if (!this.mine(r, slot)) continue;
        let u = u0;
        if ("crowd" in svc) {
          u *= this.crowd(r, svc, slot.use_at, t)[0];
          if (u <= 0) continue;
        }
        const w = this.walk_s(r, r.node, slot.node);
        if (!Number.isFinite(w)) continue;
        const score = u / (1 + w / 60 / r.kind.u.walk_min_half);
        if (best === null || score > best[0] + 1e-9) best = [score, svc, slot, w, u, drive];
      }
    }
    return best;
  }

  /** The reason for a choice, from the data's words: what pressed, what it chose, who's there, how far. */
  why(r, svc, slot, w, t, drive) {
    const lv = (n) => {
      const nd = r.kind.needs[n];
      if (nd.held) return `${nd.unit}${r.has[n].toFixed(0)} of ${nd.unit}${r.enough[n]}`;
      return `${nd.label.toLowerCase()} ${Math.round(100 * r.has[n])}%`;
    };
    let reason;
    if (drive === "idle") {
      reason = `Nothing pressing (${r.kind.order.map(lv).join(", ")})`;
      for (const s2 of Object.values(this.svcs)) {            // unless what presses is where it won't go
        if (s2.for.includes(r.kind.id) && (s2.crowd?.each ?? 0) < 0) {
          const [u, n] = this.offer_urge(r, s2, t);
          const there = new Map();
          for (const sl of this.slots[s2.id]) for (const q of this.crowd(r, s2, sl.use_at, t)[1]) there.set(q.id, q);
          if (u > r.kind.u.idle && there.size) reason = `${r.kind.needs[n].low} (${lv(n)}) but put off by ${names([...there.values()])}`;
        }
      }
    } else if (drive === "shift") {
      reason = "Back on shift";
    } else if (drive === "clock") {
      const need = Object.keys(svc.urge)[0];
      reason = `Night by the body clock at ${hhmm(t).slice(-5)} (${lv(need)})`;
    } else {
      reason = `${r.kind.needs[drive].low} (${lv(drive)})`;
    }
    let text = `${reason}: ${svc.label[0].toLowerCase()}${svc.label.slice(1)}`;
    if ("crowd" in svc) {
      const there = this.crowd(r, svc, slot.use_at, t)[1];
      if (there.length) text += svc.crowd.each > 0 ? `, with ${names(there)}` : `, though ${names(there)} near`;
    }
    return text + (w < 30 ? "" : `, ${Math.round(w / 60)} min walk`);
  }

  // -- acting
  start(r, t, choice) {
    const [score, svc, slot, w, , drive] = choice;
    let go = t, arrive = t + w;                              // when the walk starts, and ends
    const stay = r.last_slot !== null && slot.key === r.last_slot.key && slot.pose === r.last_slot.pose;
    if (!stay) {                                             // staying put (sitting on) needs no moves
      const last = r.track[r.track.length - 1];
      if (last[4]) {                                         // still seated or lying until now, then up
        this.key(r, t, last.slice(1, 4), last[4], last[5]);
        go += GET_UP_S;
        arrive += GET_UP_S;
      }
      this.walk(r, go, r.node, slot.node);
      if (slot.pose) this.key(r, arrive + GET_UP_S, slot.use_at, slot.pose, slot.yaw);
    }
    this.users.set(slot.key, r);
    for (const [name, v] of Object.entries(svc.start || {})) this.change(r, name, v);
    r.times[svc.id] = (r.times[svc.id] || 0) + 1;
    const act = { svc, slot, start: t, arrive, why: this.why(r, svc, slot, w, t, drive), score };
    if ("minutes" in svc) act.end = arrive + svc.minutes * 60;
    if (svc.shift && !(r.shift && r.shift[0] === svc.id && t < r.shift[1])) r.shift = [svc.id, arrive + svc.most_h * 3600];
    if (svc.asleep) r.shift = null;                          // going to sleep ends a shift
    r.act = act;
    r.node = slot.node;
    this._open(r, act);
  }

  /** The trace's entry for an act under way (no end yet), or the last one again when this act sits on in it. */
  _open(r, a) {
    const last = r.acts[r.acts.length - 1];
    a.merged = !!last && last[3] === a.slot.id && last[2] === a.svc.label && last[1] === Math.round(a.start);
    if (a.merged) {
      last[1] = null;                                        // sat on: one act, its first reason
      a.entry = last;
    } else {
      a.entry = [Math.round(a.start), null, a.svc.label, a.slot.id, a.why];
      r.acts.push(a.entry);
    }
  }

  /** Walks r from spot a to spot b starting at t, keying its track (facing the way it goes); carry: pieces it
   *  pushes ahead of it, each [record, metres ahead, lift]. Returns the arrival time. */
  walk(r, t, a, b, carry = []) {
    const path = r.kind.path(a, b);
    let total = 0;
    for (let i = 0; i < path.length - 1; i++) total += dist3(path[i], path[i + 1]);
    let done = 0.0;
    for (let i = 0; i < path.length; i++) {
      const p = path[i];
      if (i) done += dist3(path[i - 1], p);
      const at = t + done / r.kind.speed;
      const j = Math.min(i, path.length - 2);
      const [dx, dz] = path.length > 1 ? [path[j + 1][0] - path[j][0], path[j + 1][2] - path[j][2]] : [0.0, 0.0];
      const heading = dx || dz ? Math.atan2(dx, dz) : r.track[r.track.length - 1][5];
      this.key(r, at, p, 0, heading);
      if (carry.length && path.length > 1) {
        const n = hypot2(dx, dz) || 1.0;
        for (const [rec, ahead, lift] of carry) {
          this.move(rec, at, [p[0] + (dx / n) * ahead, p[1] + lift, p[2] + (dz / n) * ahead], Math.atan2(dx, dz));
        }
      }
    }
    return t + total / r.kind.speed;
  }

  /** Keys where a piece of the place is at time t: its pivot, and its turn from where it was placed. */
  move(rec, t, p, yaw) {
    const k = [r1(t), r3(p[0]), r3(p[1]), r3(p[2]), r3(fmod(yaw - rec.yaw + Math.PI, 2 * Math.PI) - Math.PI)];
    if (!this.moves.has(rec.id)) {
      this.moves.set(rec.id, []);
      this.trace.moves.push({ id: rec.id, keys: this.moves.get(rec.id) });
    }
    const keys = this.moves.get(rec.id);
    const l = keys[keys.length - 1];
    if (!l || l.some((v, i) => v !== k[i])) keys.push(k);
  }

  /** One haul: from the hand truck's spot to the nearest piece left, load it, wheel it to the scale and weigh it,
   *  set it on the load-out stack, and park the truck again. Keys everything; returns false if none is left. */
  trip(r, t, a) {
    const left = this.pieces.filter((p) => !("taken" in p));
    if (!left.length) return false;
    const h = a.svc.haul;
    const truck = a.slot;
    let piece = left[0];
    for (const p of left) if (r.kind.distance(truck.node, p.node) < r.kind.distance(truck.node, piece.node)) piece = p;
    piece.taken = t;
    const place = this.stack.find((s) => s.piece === null);
    place.piece = piece.rec.id;
    const trec = { id: truck.id, ...truck.rec }, prec = piece.rec;
    this.move(trec, t, trec.p, trec.yaw);
    let tt = this.walk(r, t, truck.node, piece.node, [[trec, h.truck_ahead_m, 0.0]]);
    tt += h.load_min * 60;
    this.move(prec, tt - 1, prec.p, prec.yaw);               // still in its row while it's strapped on
    const load = [[trec, h.truck_ahead_m, 0.0], [prec, h.load_ahead_m, h.load_lift_m]];
    tt = this.walk(r, tt, piece.node, this.scale.node, load);
    this.move(prec, tt + 1, this.scale.top, this.scale.rec.yaw);
    tt += h.weigh_min * 60;
    this.move(prec, tt, this.scale.top, this.scale.rec.yaw);
    tt = this.walk(r, tt, this.scale.node, place.node, load);
    tt += h.stack_min * 60;
    this.move(prec, tt, place.p, place.yaw);
    tt = this.walk(r, tt, place.node, truck.node, [[trec, h.truck_ahead_m, 0.0]]);
    this.move(trec, tt + 1, trec.p, trec.yaw);
    a.busy = tt + 2;
    a.pay = Object.fromEntries(Object.entries(h.pay_kg).map(([k, v]) => [k, piece.kg * v]));
    a.piece = piece;
    this.stocks[h.stock] -= 1;
    return true;
  }

  finish(r, t) {
    const a = r.act;
    this.users.delete(a.slot.key);
    if (a.merged || Math.round(t) > Math.round(a.start)) a.entry[1] = Math.round(t);
    else r.acts.pop();                                       // over as soon as it began: no act
    r.last_slot = a.slot;
    r.act = null;
  }

  key(r, t, p, pose, yaw) {
    const k = [r1(t), r3(p[0]), r3(p[1]), r3(p[2]), pose, r3(yaw)];
    const l = r.track[r.track.length - 1];
    if (l && l.every((v, i) => v === k[i])) return;
    r.track.push(k);
  }

  step(r, t, dt_h) {
    const a = r.act;
    const svc = a ? a.svc : null;
    const using = a !== null && t >= a.arrive;
    const asleep = using && !!svc.asleep;
    const near = using && !asleep && this.others_near(r, a.slot.use_at, t).length > 0;
    if (near) {
      const day = Math.floor((t - this.t0) / 86400);
      r.with_h[day] = (r.with_h[day] || 0) + dt_h;
    }
    for (const n of r.kind.drains) {
      const nd = r.kind.needs[n];
      if (near && "with_h" in nd) {                          // filled by others' company instead
        r.has[n] = Math.min(1.0, r.has[n] + dt_h / nd.with_h);
        continue;
      }
      const hours = asleep && "asleep_h" in nd ? nd.asleep_h : nd.awake_h;
      if (hours === null) continue;                          // doesn't drain in this state (rest, asleep)
      r.has[n] = Math.max(0.0, r.has[n] - ((r.d.pace || {})[n] ?? 1.0) / hours * dt_h);
    }
    if (using) {
      for (const [k, v] of Object.entries(svc.per_h || {})) this.change(r, k, v * dt_h);
      r.hours[svc.id] = (r.hours[svc.id] || 0.0) + dt_h;
    }
    (r.kind.d.checks || []).forEach((ck, i) => {              // how long it was too close to what it avoids
      if ("apart_from" in ck && using && !asleep) {
        const u = a.slot.use_at;
        if (this.others_near(r, u, t, ck.apart_from).some((q) => hypot2(q.act.slot.use_at[0] - u[0], q.act.slot.use_at[2] - u[2]) <= ck.m)) {
          r.close[i] = (r.close[i] || 0) + 1;
        }
      }
    });
    for (const n of r.kind.drains) {
      r.low[n] = r.has[n] < 0.05 ? r.low[n] + 1 : 0;
      r.low_max[n] = Math.max(r.low_max[n], r.low[n]);
    }
  }

  /** Ends what's done, and picks what's next (or keeps on, unless something is clearly better). */
  review(r, t) {
    let a = r.act;
    if (a && (t < a.arrive || t < (a.busy || 0))) return;
    if (a && a.pay) {                                        // a haul ends at the scale's ledger
      for (const [k, v] of Object.entries(a.pay)) this.change(r, k, v);
      delete a.pay;
      r.hauled += 1;
    }
    if (a && "end" in a) {
      if (t < a.end) return;
      this.finish(r, t);
      a = null;
    }
    if (a) {
      const svc = a.svc;
      const hours = (t - a.arrive) / 3600;
      const last = (svc.haul?.last_trip_min ?? 0) * 60;      // no haul is started that ends after closing
      let done = hours >= svc.most_h || !this.is_open(svc, t) || !this.is_open(svc, t + last)
        || (Object.entries(svc.until || {}).some(([k, v]) => this.level(r, k) >= v)
          && this.clock(r, t) <= (svc.wake_clock ?? Infinity))
        || Object.entries(svc.per_h || {}).some(([k, v]) => v < 0 && k in this.stocks && this.stocks[k] <= 0);
      const full = svc.until_full;
      if (full && this.stocks[full] >= this.data.stocks[full].most) done = true;
      if (!done) {
        if (!svc.haul && Math.trunc(t) % (r.kind.u.review_min * 60)) return;
        let keep = this.offer_urge(r, svc, t, true)[0];
        if ("crowd" in svc) {                                // worth staying while others are near, or not
          const [f, there] = this.crowd(r, svc, a.slot.use_at, t);
          keep = Math.max(keep * f, there.length ? svc.crowd.stay : 0.0);
        }
        if (svc.asleep) keep = Math.max(keep, svc.wake / r.kind.u.switch);   // a sleeper wakes only for a strong urge
        const nxt = this.best(r, t);
        if (nxt === null || nxt[2] === a.slot || nxt[0] <= r.kind.u.switch * keep) {
          if (!svc.haul || this.trip(r, t, a)) return;
        }
      }
      this.finish(r, t);
    }
    const choice = this.best(r, t);
    if (choice === null) {
      this.problems.push(`${r.id} has nothing it can do at ${hhmm(t)}`);
      return;
    }
    this.start(r, t, choice);
  }

  // -- running
  _begin() {
    const c = this.data.clock;
    this.t0 = c.start_h * 3600;
    this.t1 = this.t0 + c.days * 86400;
    this.dt = c.step_min * 60;
    this.t = this.t0;
    this.ended = false;
    this.trace = {
      format: "kitbash-residents", version: 2, place: this.world.place.id, seed: this.seed,
      start: this.t0, end: this.t1, sample_s: c.sample_min * 60,
      kinds: Object.values(this.kinds).map((k) => ({
        id: k.id, label: k.label, size: k.body.size_m, color: k.body.color,
        needs: k.order.map((n) => ({ id: n, label: k.needs[n].label, ...(k.needs[n].held ? { unit: k.needs[n].unit } : {}) })),
      })),
      stocks: Object.entries(this.data.stocks).map(([k, v]) => ({ id: k, label: v.label, most: v.most, v: [] })),
      residents: this.res.map((r) => ({ id: r.id, label: r.label, kind: r.kind.id, why: r.d.why, home: r.home_slot.id,
        enough: r.enough, track: r.track, acts: r.acts, needs: r.samples })),
      moves: [],
    };
    for (const r of this.res) {
      this.key(r, this.t0, r.home_slot.use_at, r.home_slot.pose, r.home_slot.yaw);
      r.act.start = r.act.arrive = this.t0;
      this._open(r, r.act);
    }
  }

  /** Runs on, a minute at a time, until the clock reaches t (or the days end). Returns the clock. */
  advance(t) {
    const c = this.data.clock;
    while (this.t < Math.min(t, this.t1)) {
      const now = this.t;
      if (Math.trunc(now - this.t0) % (c.sample_min * 60) === 0) {
        for (const r of this.res) r.samples.push(r.kind.order.map((n) => (r.kind.needs[n].held ? r1(r.has[n]) : r3(r.has[n]))));
        for (const s of this.trace.stocks) s.v.push(Math.round(this.stocks[s.id] * 100) / 100);
      }
      for (const r of this.res) this.step(r, now, this.dt / 3600);
      for (const r of this.res) this.review(r, now);
      for (const [k, v] of Object.entries(this.stocks)) if (v < -1e-9) this.problems.push(`${k} went below zero at ${hhmm(now)}`);
      this.t = now + this.dt;
    }
    if (this.t >= this.t1 && !this.ended) this._end();
    return this.t;
  }

  _end() {
    this.ended = true;
    for (const r of this.res) {
      if (r.act) {
        if (this.t1 < (r.act.busy || 0)) this.problems.push(`${r.id} is mid-haul when the days end`);
        this.finish(r, this.t1);
      }
      const last = r.track[r.track.length - 1];
      r.track.push([r1(this.t1), ...last.slice(1)]);
    }
  }

  // -- checks
  /** Hours a day (6:00 to 6:00) r spent at the services named. */
  day_hours(r, services) {
    const labels = new Set(services.map((s) => this.svcs[s].label));
    const out = [];
    for (let d = 0; d < this.data.clock.days; d++) {
      const a = this.t0 + d * 86400, b = this.t0 + (d + 1) * 86400;
      let s = 0;
      for (const [st, e, lab] of r.acts) if (labels.has(lab)) s += Math.max(0, Math.min(e, b) - Math.max(st, a));
      out.push(s / 3600);
    }
    return out;
  }

  /** The kinds' own checks (their data's `checks`), each need never nearly empty for long and nothing held spent
   *  below zero, then the place's: offers reachable, nothing over capacity, opening hours kept, hauls done. */
  checks() {
    const out = [];
    const ok = (cond, text) => out.push((cond ? "ok  " : "FAIL") + " " + text);
    const f1 = (x) => `${x.toFixed(1)} h`;
    ok(!this.problems.length, "every offer has a spot, every home is reachable, nobody was ever stuck"
      + (this.problems.length ? ": " + this.problems.slice(0, 5).join("; ") : ""));
    for (const [sid, slots] of Object.entries(this.slots)) ok(slots.length > 0, `${sid}: ${slots.length} offers on the walkable ground`);
    const days = this.data.clock.days;
    for (const r of this.res) {
      (r.kind.d.checks || []).forEach((ck, i) => {
        const what = `${r.label} ${ck.what}`;
        if ("hours_a_day" in ck) {
          const h = this.day_hours(r, ck.services);
          ok(h.every((x) => x >= ck.hours_a_day), `${what}: ${h.map(f1).join(", ")}`);
        } else if ("times_a_day" in ck) {
          const n = ck.services.map((s) => [s, r.times[s] || 0]);
          ok(n.reduce((a, [, v]) => a + v, 0) >= ck.times_a_day * days,
            `${what}: ${n.map(([s, v]) => `${v} ${this.svcs[s].label.toLowerCase()}`).join(", ")}`);
        } else if ("hours" in ck) {
          const h = ck.services.reduce((a, s) => a + (r.hours[s] || 0.0), 0);
          ok(h >= ck.hours, `${what}: ${f1(h)}`);
        } else if ("near_hours_a_day" in ck) {
          const w = Array.from({ length: days }, (_, d) => r.with_h[d] || 0);
          ok(Math.min(...w) >= ck.near_hours_a_day, `${what}: ${w.map(f1).join(", ")}`);
        } else if ("apart_from" in ck) {
          ok(!r.close[i], `${what}: never settled within ${ck.m} m of a ${ck.apart_from.join(" or ")} (${r.close[i] || 0} min)`);
        }
      });
      const body = r.kind.drains.filter((n) => "empty_h" in r.kind.needs[n]);
      if (body.length) {
        const worst = body.reduce((w, n) => (r.low_max[n] / 60 / r.kind.needs[n].empty_h > r.low_max[w] / 60 / r.kind.needs[w].empty_h ? n : w));
        ok(body.every((n) => r.low_max[n] <= 60 * r.kind.needs[n].empty_h),
          `${r.label} never goes long with ${body.join(", ")} nearly empty (longest: ${r.low_max[worst]} min of ${worst})`);
      }
      for (const n of r.kind.order.slice(r.kind.drains.length)) {
        const unit = r.kind.needs[n].unit;
        ok(r.has[n] >= 0, `${r.label} never spends ${n} they don't have (ends with ${unit}${r.has[n].toFixed(0)})`);
      }
    }
    // one resident a thing (a bed has two sides), and only while it's open
    const cap = new Map(), uses = new Map();
    for (const v of Object.values(this.slots)) for (const sl of v) (cap.get(sl.id) || cap.set(sl.id, new Set()).get(sl.id)).add(sl.key);
    for (const r of this.res) {
      for (const [s, e, , sid] of r.acts) {
        if (!uses.has(sid)) uses.set(sid, []);
        uses.get(sid).push([s, 1], [e, -1]);
      }
    }
    const over = [];
    for (const [sid, ev] of uses) {
      ev.sort((x, y) => x[0] - y[0] || x[1] - y[1]);
      let n = 0, most = 0;
      for (const [, d] of ev) { n += d; most = Math.max(most, n); }
      if (most > (cap.get(sid)?.size || 0)) over.push(sid);
    }
    ok(!over.length, "no more residents use a thing at once than it takes (a bed takes two)"
      + (over.length ? ": " + over.slice(0, 4).join(", ") : ""));
    const late = [];
    const byLabel = Object.fromEntries(Object.values(this.svcs).map((s) => [s.label, s]));
    for (const r of this.res) {
      for (const [s, e, lab] of r.acts) {
        const svc = byLabel[lab];
        if ("hours" in svc && !(this.is_open(svc, s) && ("minutes" in svc || this.is_open(svc, e - 61)))) late.push(`${r.label} ${lab} ${hhmm(s)}`);
      }
    }
    ok(!late.length, "every act at a service with opening hours starts while it's open and ends when it closes"
      + (late.length ? ": " + late.slice(0, 3).join("; ") : ""));
    if (this.pieces.length) {
      const moved = this.pieces.filter((p) => "taken" in p);
      const stacked = this.stack.filter((s) => s.piece);
      const same = (k, p) => [1, 2, 3].every((i) => k[i] === r3(p[i - 1]));
      const keysOf = (id) => this.moves.get(id);
      const ends = stacked.every((s) => same(keysOf(s.piece).at(-1), s.p));
      const truck = this.slots[this.haul_svc.id].filter((sl) => this.moves.has(sl.id)).every((sl) => same(keysOf(sl.id).at(-1), sl.rec.p));
      const kg = moved.reduce((a, p) => a + p.kg, 0);
      ok(moved.length === stacked.length && stacked.length === this.res.reduce((a, r) => a + r.hauled, 0) && ends && truck,
        `hauling: ${moved.length} of ${this.pieces.length} pieces wheeled to the scale, weighed, paid for and stacked (${kg} kg); the hand truck is back in its place`);
    }
    return out;
  }

  report() {
    const lines = [];
    for (const r of this.res) {
      const hours = Object.entries(r.hours).sort((a, b) => b[1] - a[1]).filter(([, h]) => h >= 0.05)
        .map(([s, h]) => `${this.svcs[s].label.toLowerCase()} ${h.toFixed(1)} h`).join(", ");
      const held = r.kind.order.slice(r.kind.drains.length).map((n) => `, ${r.kind.needs[n].unit}${r.has[n].toFixed(0)} at the end`).join("");
      const withH = r.with_h.reduce((a, b) => a + (b || 0), 0);
      lines.push(`${r.label} (${r.kind.label.toLowerCase()}): ${hours}; ${withH.toFixed(1)} h with others`
        + (r.hauled ? `, ${r.hauled} hauls` : "") + held);
    }
    lines.push("stocks at the end: " + Object.entries(this.stocks).map(([k, v]) => `${k} ${v.toFixed(1)}`).join(", "));
    return lines;
  }
}

function dist3(a, b) { return Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]); }
