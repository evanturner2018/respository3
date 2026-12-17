"""Lays out a place (a street, a room) from data: every object is placed by what it serves.

Run:  python3 tools/clutter_layout.py tools/data/cafe_corner.json
      (after the kits it uses are built: their kit.json gives each part's size)

The data file (see its "about") holds, in DESIGN.md §9's recipe-plus-deltas model:
  - parts: per-part function data the kit can't know: surfaces things stand on, ports where services connect,
    material and tags for the world record;
  - layers of rows, run in order. A row places one kind of thing for one function, and names what it serves:
    "at" (fixed spots), "line" (repeated along a line: stools, cones, tree pits), "on" (on a surface of an
    earlier row's records: cups on tables, bottles on shelves), "attach" (offsets from each record of an earlier
    row: chairs round a table, soap by a hand sink), "scatter" (loose on a floor area);
  - runs: services. Mains are polylines; each branch starts on its main (a tee) and ends at its fixture's port,
    so every fixture has its own pipe, drain or circuit that connects back to a shared main;
  - checks: keep-clear zones, minimum distances and "within" rules from codes and standards;
  - decay: ordered events that turn the as-left place into ~10 yr and ~30 yr states (gone, swapped variants,
    fallen or turned objects, new debris), seeded from each record's id.

Writes site/kit/<kit>/scenes/<place>_<state>.json (kitbash-scene layouts the viewer loads, one per state),
<place>.records.json (the world records: id, part, what it serves, why, the source; per state only the deltas)
and <place>.runs.json (the service runs, read by tools/build_runs_kit.py). Exits non-zero if a check fails.
"""
import hashlib
import json
import math
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATES = ["as_left", "damaged", "ruined"]


# --------------------------------------------------------------------------- small maths
def rng_for(*keys):
    return random.Random(int(hashlib.sha1("/".join(map(str, keys)).encode()).hexdigest()[:12], 16))


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz]


def qaxis(axis, deg):
    h = math.radians(deg) / 2
    s = math.sin(h)
    return [axis[0] * s, axis[1] * s, axis[2] * s, math.cos(h)]


def qrot(q, v):
    x, y, z, w = q
    vx, vy, vz = v
    tx, ty, tz = 2 * (y * vz - z * vy), 2 * (z * vx - x * vz), 2 * (x * vy - y * vx)
    return [vx + w * tx + (y * tz - z * ty), vy + w * ty + (z * tx - x * tz), vz + w * tz + (x * ty - y * tx)]


def yaw_q(deg):
    return qaxis((0, 1, 0), deg)


def add(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def r4(v):
    return [round(x, 4) for x in v]


# --------------------------------------------------------------------------- records
class Rec:
    def __init__(self, rid, kit, part, p, q, row, serves=None, s=1.0, why="", locked=False):
        self.id, self.kit, self.part, self.p, self.q, self.row = rid, kit, part, list(p), list(q), row
        self.serves, self.s, self.why, self.locked = serves, s, why, locked
        self.gone, self.state, self.events = False, {}, []

    def copy(self):
        r = Rec(self.id, self.kit, self.part, self.p, self.q, self.row, self.serves, self.s, self.why, self.locked)
        r.gone, r.state, r.events = self.gone, dict(self.state), list(self.events)
        return r


class Place:
    def __init__(self, path):
        self.data = json.load(open(path))
        self.pid = self.data["place"]["id"]
        self.kits = {}
        self.recs = []          # in placement order
        self.by_row = {}
        self.runs = []
        self.log = []
        self.fail = []

    # ---- parts
    def kit(self, kid):
        if kid not in self.kits:
            k = json.load(open(os.path.join(ROOT, "site", "kit", kid, "kit.json")))
            self.kits[kid] = {p["id"]: p for p in k["parts"]}
        return self.kits[kid]

    def meta(self, part):
        return self.data["parts"].get(part, {})

    def kit_of(self, part):
        return self.meta(part).get("kit", self.data["place"]["kit"])

    def size(self, kid, part):
        e = self.kit(kid).get(part)
        if e is None:
            raise SystemExit(f"part {kid}/{part} isn't in site/kit/{kid}/kit.json (build the kit first)")
        return e["size"]

    def corners(self, r, size=None):
        w, h, d = size or self.size(r.kit, r.part)
        s = r.s if isinstance(r.s, list) else [r.s] * 3
        out = []
        for x in (-w / 2, w / 2):
            for y in (0, h):
                for z in (-d / 2, d / 2):
                    out.append(add(r.p, qrot(r.q, [x * s[0], y * s[1], z * s[2]])))
        return out

    def aabb(self, r):
        c = self.corners(r)
        return [min(v[i] for v in c) for i in range(3)], [max(v[i] for v in c) for i in range(3)]

    def world(self, r, local):
        return add(r.p, qrot(r.q, local))

    # ---- placement
    def new(self, row, part, p, q, serves=None, n=None, s=1.0, rid=None):
        n = len(self.by_row.get(row["id"], [])) if n is None else n
        rid = rid or (f"{serves.id}/{row['id']}{n:02d}" if serves is not None else f"{self.pid}/{row['id']}/{n:02d}")
        r = Rec(rid, self.kit_of(part), part, p, q, row["id"], serves.id if serves else row.get("serves", "place"),
                row.get("scale", s), row.get("why", ""), bool(row.get("locked")))
        self.size(r.kit, part)  # fails early on unknown parts
        self.recs.append(r)
        self.by_row.setdefault(row["id"], []).append(r)
        return r

    def pick_part(self, row, rng):
        parts = row["part"]
        if isinstance(parts, str):
            return parts
        total = sum(w for _, w in parts)
        x = rng.uniform(0, total)
        for name, w in parts:
            x -= w
            if x <= 0:
                return name
        return parts[-1][0]

    def place_row(self, row):
        kind = next(k for k in ("at", "line", "on", "attach", "scatter") if k in row)
        rng = rng_for(self.pid, row["id"])
        if kind == "at":
            for i, spot in enumerate(row["at"]):
                x, y, z, yaw = (spot + [0])[:4]
                if rng.random() <= row.get("chance", 1):
                    self.new(row, self.pick_part(row, rng), [x, y, z], yaw_q(yaw), n=i)
        elif kind == "line":
            ln = row["line"]
            a, b = ln["from"], ln["to"]
            dist = math.dist(a, b)
            count = ln.get("count") or int(dist / ln["pitch"] + 1e-6) + 1
            for i in range(count):
                t = i / (count - 1) if count > 1 else 0.5
                if "pitch" in ln and not ln.get("count"):
                    t = i * ln["pitch"] / dist if dist else 0
                if i in ln.get("skip", []) or rng.random() > row.get("chance", 1):
                    continue
                yaw = ln.get("yaw", 0) + rng.uniform(-1, 1) * ln.get("jitter", 0)
                self.new(row, self.pick_part(row, rng), [a[j] + (b[j] - a[j]) * t for j in range(3)], yaw_q(yaw), n=i)
        elif kind == "attach":
            at = row["attach"]
            for parent in [r for k in self.listify(at["to"]) for r in self.by_row.get(k, [])]:
                prng = rng_for(parent.id, row["id"])
                if prng.random() > row.get("chance_parent", 1):
                    continue
                for i, off in enumerate(at["offsets"]):
                    x, y, z, yaw = (off + [0])[:4]
                    if prng.random() > row.get("chance", 1):
                        continue
                    yaw += prng.uniform(-1, 1) * at.get("jitter", 0)
                    shift = [prng.uniform(-1, 1) * at.get("slide", 0), 0, prng.uniform(-1, 1) * at.get("slide", 0)]
                    self.new(row, self.pick_part(row, prng), self.world(parent, add([x, y, z], shift)),
                             qmul(parent.q, yaw_q(yaw)), serves=parent, n=i)
        elif kind == "on":
            self.place_on(row)
        elif kind == "scatter":
            sc = row["scatter"]
            x0, z0, x1, z1 = sc["region"]
            for i in range(self.count(row, rng)):
                p = [rng.uniform(x0, x1), sc["y"], rng.uniform(z0, z1)]
                q = qmul(yaw_q(rng.uniform(0, 360)), qaxis((1, 0, 0), rng.choice(sc.get("tilt", [0]))))
                self.new(row, self.pick_part(row, rng), p, q, n=i)

    @staticmethod
    def listify(v):
        return v if isinstance(v, list) else [v]

    def count(self, row, rng):
        c = row.get("count", 1)
        if isinstance(c, list):
            c = rng.randint(c[0], c[1])
        return sum(1 for _ in range(c) if rng.random() <= row.get("chance", 1))

    def place_on(self, row):
        """Items on a named surface of each record of an earlier row, packed without overlaps."""
        on = row["on"]
        for parent in [r for k in self.listify(on["of"]) for r in self.by_row.get(k, [])]:
            prng = rng_for(parent.id, row["id"])
            if prng.random() > row.get("chance_parent", 1):
                continue
            surf = self.meta(parent.part).get("surfaces", {}).get(on["surface"])
            if surf is None:
                self.fail.append(f"{row['id']}: {parent.part} has no surface '{on['surface']}'")
                continue
            x0, x1, z0, z1, y = surf
            taken = list(parent.__dict__.setdefault("_taken", {}).setdefault(on["surface"], []))
            n_want = self.count(row, prng)
            placed = 0
            margin = on.get("margin", 0.01)
            for i in range(n_want):
                part = self.pick_part(row, prng)
                w, h, d = self.size(self.kit_of(part), part)
                ok = False
                for _ in range(60):
                    turn = on.get("yaw", 0) + prng.uniform(-1, 1) * on.get("turn", 0)
                    c, s_ = abs(math.cos(math.radians(turn))), abs(math.sin(math.radians(turn)))
                    hw, hd = (w * c + d * s_) / 2 + margin, (w * s_ + d * c) / 2 + margin
                    if hw * 2 > x1 - x0 or hd * 2 > z1 - z0:
                        break
                    u = prng.uniform(x0 + hw, x1 - hw)
                    v = prng.uniform(z0 + hd, z1 - hd)
                    pref = on.get("prefer")
                    if pref in ("back", "front"):
                        v = z0 + hd if pref == "back" else z1 - hd
                        v += prng.uniform(0, on.get("depth", 0.0))
                    if pref in ("left", "right"):
                        u = x0 + hw + prng.uniform(0, on.get("depth", 0.0)) if pref == "left" else x1 - hw - prng.uniform(0, on.get("depth", 0.0))
                    box = (u - hw, u + hw, v - hd, v + hd)
                    if any(box[0] < b[1] and b[0] < box[1] and box[2] < b[3] and b[2] < box[3] for b in taken):
                        continue
                    taken.append(box)
                    self.new(row, part, self.world(parent, [u, y, v]), qmul(parent.q, yaw_q(turn)), serves=parent,
                             n=placed)
                    placed += 1
                    ok = True
                    break
                if not ok:
                    self.log.append(f"{row['id']}: no room on {parent.id} {on['surface']} for item {i + 1} of {n_want}")
            parent._taken[on["surface"]] = taken
            if placed < on.get("min", 0):
                self.fail.append(f"{row['id']}: only {placed} of the minimum {on['min']} fit on {parent.id}")

    # ---- services
    def port(self, rec, name):
        ports = self.meta(rec.part).get("ports", {})
        if name not in ports:
            raise SystemExit(f"{rec.part} has no port '{name}' (needed by a run)")
        return self.world(rec, ports[name])

    def main_point(self, main, near):
        """The point on a main's polyline closest to `near` (where a branch tees off)."""
        best, bd = None, 1e9
        for a, b in zip(main["path"], main["path"][1:]):
            ab = [b[i] - a[i] for i in range(3)]
            L2 = sum(c * c for c in ab) or 1e-9
            t = max(0.0, min(1.0, sum((near[i] - a[i]) * ab[i] for i in range(3)) / L2))
            p = [a[i] + ab[i] * t for i in range(3)]
            d = math.dist(p, near)
            if d < bd:
                best, bd = p, d
        return best

    def build_runs(self):
        mains = {}
        for m in self.data.get("mains", []):
            run = dict(m, kind="main", path=[list(p) for p in m["path"]])
            if m.get("from"):
                parent = mains[m["from"]]
                run["path"] = [self.main_point(parent, run["path"][0])] + run["path"]
            mains[m["id"]] = run
            self.runs.append(run)
        for b in self.data.get("branches", []):
            for rec in [r for k in self.listify(b["to"]) for r in self.by_row.get(k, [])]:
                end = self.port(rec, b["port"])
                main = mains[b["main"]]
                level = b.get("level", main["path"][0][1])
                if b.get("drain"):  # drains fall from the fixture to the main: path runs fixture -> main
                    tee = self.main_point(main, [end[0], main["path"][0][1], end[2]])
                    path = [end, [end[0], level, end[2]], [tee[0] if main.get("axis") == "x" else end[0], level, tee[2]], tee]
                else:
                    tee = self.main_point(main, [end[0], main["path"][0][1], end[2]])
                    path = [tee, [tee[0], level, tee[2]], [end[0], level, end[2]] if main.get("axis") != "x" else [end[0], level, end[2]], end]
                clean = [path[0]]
                for p in path[1:]:
                    if math.dist(p, clean[-1]) > 1e-4:
                        clean.append(p)
                rid = f"{rec.id}/{b['id']}"
                self.runs.append(dict(id=rid, kind="branch", service=b["service"], size_in=b["size_in"],
                                      material=b.get("material", main.get("material")), path=[r4(p) for p in clean],
                                      main=main["id"], serves=rec.id, end=b.get("end", "stop"),
                                      why=b.get("why", ""), source=b.get("source", ""), row=b["id"]))
        for r in self.runs:
            r["part"] = "run_" + r["id"].replace(self.pid + "/", "").replace("/", "_")
            r["path"] = [r4(p) for p in r["path"]]

    # ---- checks
    def check(self):
        notes = []
        cd = self.data.get("checks", {})
        live = [r for r in self.recs if not r.gone]
        for z in cd.get("clear", []):
            x0, z0, x1, z1 = z["rect"]
            y0, y1 = z.get("y", [-99, 99])
            allow = set(z.get("allow", []))
            hits = []
            for r in live:
                if r.row in allow or r.locked or self.meta(r.part).get("structure"):
                    continue
                lo, hi = self.aabb(r)
                if lo[0] < x1 and hi[0] > x0 and lo[2] < z1 and hi[2] > z0 and lo[1] < y1 and hi[1] > y0:
                    hits.append(r.id)
            (self.fail if hits else notes).append(
                f"clear zone {z['id']} ({z['why']}): " + (f"blocked by {', '.join(hits[:5])}" if hits else "clear"))
        for k in cd.get("apart", []):
            a = [r for r in live if r.row in self.listify(k["a"])]
            b = [r for r in live if r.row in self.listify(k["b"])]
            worst = min((self.gap(r, s), r.id, s.id) for r in a for s in b if r is not s) if a and b else None
            if worst is None:
                notes.append(f"apart {k['id']}: nothing to compare")
                continue
            ok = worst[0] >= k["min"] - 1e-6
            (notes if ok else self.fail).append(
                f"apart {k['id']} ({k['why']}): closest {worst[0]:.2f} m between {worst[1]} and {worst[2]}, needs {k['min']} m")
        for k in cd.get("within", []):
            a = [r for r in live if r.row in self.listify(k["a"])]
            b = [r for r in live if r.row in self.listify(k["b"])]
            for r in a:
                pa = self.port(r, k["port_a"]) if k.get("port_a") else r.p
                d = min(math.hypot(pa[0] - (self.port(s, k["port_b"]) if k.get("port_b") else s.p)[0],
                                   pa[2] - (self.port(s, k["port_b"]) if k.get("port_b") else s.p)[2]) for s in b)
                ok = d <= k["max"] + 1e-6
                (notes if ok else self.fail).append(f"within {k['id']} ({k['why']}): {r.id} is {d:.2f} m away, limit {k['max']} m")
        for k in cd.get("run_length", []):
            for run in [r for r in self.runs if r.get("row") == k["branch"]]:
                L = sum(math.dist(a, b) for a, b in zip(run["path"], run["path"][1:]))
                ok = L <= k["max"]
                (notes if ok else self.fail).append(f"run {run['id']} ({k['why']}): {L:.2f} m of pipe, limit {k['max']} m")
        # every branch starts on its main and ends at its fixture's port
        mains = {r["id"]: r for r in self.runs if r["kind"] == "main"}
        bad = []
        for run in self.runs:
            if run["kind"] != "branch":
                continue
            m = mains[run["main"]]
            tee = run["path"][-1] if run["end"] == "drain" else run["path"][0]
            if math.dist(self.main_point(m, tee), tee) > 1e-3:
                bad.append(run["id"])
        (self.fail if bad else notes).append(
            f"every one of {sum(1 for r in self.runs if r['kind'] == 'branch')} branches tees off its own main and ends at its fixture's port"
            + (f" (not: {bad})" if bad else ""))
        return notes

    def gap(self, a, b):
        la, ha = self.aabb(a)
        lb, hb = self.aabb(b)
        dx = max(0, lb[0] - ha[0], la[0] - hb[0])
        dz = max(0, lb[2] - ha[2], la[2] - hb[2])
        return math.hypot(dx, dz)

    # ---- decay
    def floor_y(self, x, z):
        y = 0.0
        for f in self.data.get("floors", []):
            x0, z0, x1, z1 = f["rect"]
            if x0 <= x <= x1 and z0 <= z <= z1:
                y = f["y"]
        return y

    def decay(self, recs, ev, state):
        sel = ev.get("select", {})
        rows, parts, tags = set(sel.get("rows", [])), set(sel.get("parts", [])), set(sel.get("tags", []))
        prefix = sel.get("id_prefix")
        hit = 0
        for r in recs:
            if r.gone:
                continue
            rtags = set(self.meta(r.part).get("tags", []))
            if not ((r.row in rows) or (r.part in parts) or (rtags & tags) or (prefix and r.id.startswith(prefix))):
                continue
            rng = rng_for(r.id, ev["id"])
            if rng.random() > ev.get("chance", 1):
                continue
            do = ev["do"]
            if do == "gone":
                r.gone = True
            elif "swap" in do:
                if r.part in do["swap"]:
                    r.part = do["swap"][r.part]
                else:
                    continue
            elif "fall" in do:
                f = do["fall"]
                ang = rng.uniform(0, 2 * math.pi)
                dist = rng.uniform(f.get("min", 0.0), f.get("radius", 0.5))
                x, z = r.p[0] + math.cos(ang) * dist, r.p[2] + math.sin(ang) * dist
                if "into" in f:  # into a surface region, e.g. the basin of a sink
                    x0, z0, x1, z1, fy = f["into"]
                    x, z = rng.uniform(x0, x1), rng.uniform(z0, z1)
                q = yaw_q(rng.uniform(0, 360))
                if f.get("lie"):
                    q = qmul(q, qaxis((1, 0, 0) if rng.random() < 0.5 else (0, 0, 1), rng.choice([90, -90])))
                elif f.get("tilt"):
                    q = qmul(q, qaxis((1, 0, 0), rng.uniform(-f["tilt"], f["tilt"])))
                r.q = q
                r.p = [x, 0, z]
                lo, _ = self.aabb(r)
                ground = f["into"][4] if "into" in f else (f["y"] if "y" in f else self.floor_y(x, z))
                r.p[1] += ground - lo[1]
            elif "turn" in do:
                t = do["turn"]
                r.q = qmul(r.q, yaw_q(rng.uniform(*t.get("yaw", [0, 0]))))
                if t.get("tilt"):
                    r.q = qmul(r.q, qaxis((1, 0, 0) if rng.random() < 0.5 else (0, 0, 1), rng.uniform(*t["tilt"])))
                if t.get("shift"):
                    r.p = [r.p[0] + rng.uniform(-t["shift"], t["shift"]), r.p[1], r.p[2] + rng.uniform(-t["shift"], t["shift"])]
                if t.get("drop"):
                    lo, _ = self.aabb(r)
                    r.p[1] += self.floor_y(r.p[0], r.p[2]) - lo[1]
            if "state" in ev:
                r.state.update(ev["state"])
            r.events.append(ev["id"])
            hit += 1
        return hit

    # ---- output
    def layout(self, recs, looks=None):
        out = {"format": "kitbash-scene", "version": 1, "units": "metres", "up": "+Y"}
        if looks:
            out["looks"] = looks
        out["objects"] = []
        for r in recs:
            if r.gone:
                continue
            o = {"kit": r.kit, "part": r.part, "p": r4(r.p), "q": [round(v, 6) for v in r.q],
                 "s": r.s if not isinstance(r.s, list) else r4(r.s), "id": r.id}
            if r.locked:
                o["l"] = 1
            out["objects"].append(o)
        return out

    def run(self):
        d = self.data
        for layer in d["layers"]:
            for row in layer["rows"]:
                row.setdefault("layer", layer["id"])
                self.place_row(row)
        self.build_runs()
        for run in self.runs:
            row = {"id": run["row"] if run["kind"] == "branch" else run["id"], "why": run.get("why", ""), "locked": 1}
            pa = run.get("pivot")
            rec = Rec(f"{self.pid}/{run['id']}" if run["kind"] == "main" else run["id"], d["place"]["runs_kit"],
                      run["part"], [0, 0, 0], [0, 0, 0, 1], row["id"], run.get("serves", run.get("from") or "place"),
                      why=run.get("why", ""), locked=True)
            rec.run = run
            self.recs.append(rec)
            self.by_row.setdefault(row["id"], []).append(rec)
        out_dir = os.path.join(ROOT, "site", "kit", d["place"]["kit"], "scenes")
        os.makedirs(out_dir, exist_ok=True)
        json.dump({"place": self.pid, "runs": self.runs}, open(os.path.join(out_dir, f"{self.pid}.runs.json"), "w"), indent=1)

        # run records sit where their built part's pivot is (needs build_runs_kit.py to have run)
        runs_kit = d["place"]["runs_kit"]
        try:
            built = self.kit(runs_kit)
        except FileNotFoundError:
            built = {}
        for r in self.recs:
            if hasattr(r, "run"):
                e = built.get(r.part)
                if e is None:
                    self.fail.append(f"run part {r.part} isn't built yet: run tools/build_runs_kit.py {self.pid}")
                    r.gone = True
                else:
                    r.p = e.get("pivot_at", [0, 0, 0])

        notes = self.check()
        states = {"as_left": [r.copy() for r in self.recs]}
        cur = [r.copy() for r in self.recs]
        looks = {}
        ev_log = {}
        for st in STATES[1:]:
            for ev in [e for e in d.get("decay", []) if e["state"] == st]:
                if "add" in ev:
                    before = len(self.recs)
                    for row in ev["add"]:
                        row.setdefault("layer", "decay")
                        self.place_row(row)
                    for r in self.recs[before:]:
                        r.events = [ev["id"]]
                        cur.append(r.copy())
                if "do" in ev:
                    ev_log[ev["id"]] = self.decay(cur, ev, st)
                looks.update(ev.get("looks", {}))
            states[st] = [r.copy() for r in cur]

        base = {r.id: r for r in states["as_left"]}
        rec_out = {"place": d["place"], "context": d.get("context", {}), "materials": d.get("materials", {}),
                   "check": notes, "records": [], "states": {}}
        for r in states["as_left"]:
            m = self.meta(r.part)
            e = {"id": r.id, "kit": r.kit, "part": r.part, "row": r.row, "serves": r.serves, "why": r.why,
                 "p": r4(r.p), "q": [round(v, 6) for v in r.q]}
            for k in ("material", "tags", "state", "mass_kg"):
                if k in m:
                    e[k] = m[k]
            if hasattr(r, "run"):
                e.update({k: r.run[k] for k in ("service", "size_in", "material", "main") if k in r.run})
            rec_out["records"].append(e)
        for st in STATES[1:]:
            deltas = []
            for r in states[st]:
                b = base.get(r.id)
                if b is None:
                    deltas.append({"id": r.id, "new": True, "part": r.part, "kit": r.kit, "p": r4(r.p),
                                   "q": [round(v, 6) for v in r.q], "serves": r.serves, "why": r.why, "events": r.events})
                    continue
                dlt = {}
                if r.gone:
                    dlt["gone"] = True
                else:
                    if r.part != b.part:
                        dlt["part"] = r.part
                    if r4(r.p) != r4(b.p) or [round(v, 6) for v in r.q] != [round(v, 6) for v in b.q]:
                        dlt["p"], dlt["q"] = r4(r.p), [round(v, 6) for v in r.q]
                if r.state:
                    dlt["state"] = r.state
                if dlt:
                    dlt = {"id": r.id, **dlt, "events": [e for e in r.events if e not in b.events]}
                    deltas.append(dlt)
            rec_out["states"][st] = {"label": d["place"]["states"][st], "deltas": deltas}
        rec_out["decay_events"] = [{"id": e["id"], "state": e["state"], "why": e.get("why", ""),
                                    "source": e.get("source", ""), "hit": ev_log.get(e["id"])} for e in d.get("decay", [])]
        json.dump(rec_out, open(os.path.join(out_dir, f"{self.pid}.records.json"), "w"), indent=1)

        state_looks = {"as_left": {}, "damaged": {}, "ruined": {}}
        for ev in d.get("decay", []):
            for st in STATES[STATES.index(ev["state"]):]:
                state_looks[st].update(ev.get("looks", {}))
        for st in STATES:
            json.dump(self.layout(states[st], state_looks[st]), open(os.path.join(out_dir, f"{self.pid}_{st}.json"), "w"))
        n = {st: sum(1 for r in states[st] if not r.gone) for st in STATES}
        print(f"{self.pid}: " + ", ".join(f"{st} {n[st]} objects" for st in STATES) + f", {len(self.runs)} service runs")
        for line in notes:
            print("  ok   " + line)
        for line in self.log:
            print("  note " + line)
        for line in self.fail:
            print("  FAIL " + line)
        return not self.fail


if __name__ == "__main__":
    ok = all([Place(p).run() for p in sys.argv[1:]])
    sys.exit(0 if ok else 1)
