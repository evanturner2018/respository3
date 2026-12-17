"""The place model every layer reads and writes: the place's data, the kits its parts come from, and the records
placed so far. One record per placed thing (DESIGN.md §5, §9): an id from the place path, its kit entry, its
transform, what it serves and why.

A part's function data comes from two places, merged here: kit.json (written by the kit builder: ports, surfaces,
mount, pivot_at, size, origin) and the place data's "parts" entry (material, tags, mass; anything the kit can't know).
"""
import copy
import json
import math
import os

from .geom import add, qrot

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KIT_KEYS = ("ports", "surfaces", "mount", "pivot_at", "size", "origin")


class Rec:
    """A placed thing. `serves` is the id of the record it serves, or the name of the need it meets
    ("customers", "barista"): following `serves` from any record ends at a need."""

    def __init__(self, rid, kit, part, p, q, row, serves=None, s=1.0, why="", locked=False):
        self.id, self.kit, self.part, self.p, self.q, self.row = rid, kit, part, list(p), list(q), row
        self.serves, self.s, self.why, self.locked = serves, s, why, locked
        self.gone, self.state, self.events = False, {}, []

    def copy(self):
        r = copy.copy(self)
        r.p, r.q, r.state, r.events = list(self.p), list(self.q), dict(self.state), list(self.events)
        return r


class Place:
    def __init__(self, data, root=ROOT):
        """data: a place data file's path, or its parsed contents."""
        self.data = json.load(open(data)) if isinstance(data, str) else data
        self.root = root
        self.pid = self.data["place"]["id"]
        self.states = list(self.data["place"].get("states") or ["as_left", "damaged", "ruined"])
        self.kits = {}
        self.recs = []          # in placement order
        self.by_row = {}
        self.runs = []          # service runs (layer services.py)
        self.log = []           # notes: things worth a look that aren't wrong
        self.fail = []          # broken rules: the build exits non-zero

    # ---- kits and parts
    def kit(self, kid):
        if kid not in self.kits:
            k = json.load(open(os.path.join(self.root, "site", "kit", kid, "kit.json")))
            self.kits[kid] = {p["id"]: p for p in k["parts"]}
        return self.kits[kid]

    def meta(self, part, kid=None):
        """What the layout knows about a part: kit.json's function data, then the place data's entry on top."""
        kid = kid or self.kit_of(part)
        e = self.kit(kid).get(part, {})
        m = {k: e[k] for k in KIT_KEYS if k in e}
        m.update(self.data["parts"].get(part, {}))
        return m

    def kit_of(self, part):
        return self.data["parts"].get(part, {}).get("kit", self.data["place"]["kit"])

    def size(self, kid, part):
        e = self.kit(kid).get(part)
        if e is None:
            raise SystemExit(f"part {kid}/{part} isn't in site/kit/{kid}/kit.json (build the kit first)")
        return e["size"]

    # ---- where things are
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

    def port(self, rec, name):
        """A port of a placed record (where a service connects), in the place's frame."""
        ports = self.meta(rec.part).get("ports", {})
        if name not in ports:
            raise SystemExit(f"{rec.part} has no port '{name}' (needed by a run)")
        return self.world(rec, ports[name])

    def floor_y(self, x, z):
        """The floor at a spot: the last of the data's "floors" rectangles that holds it (later ones win)."""
        y = 0.0
        for f in self.data.get("floors", []):
            x0, z0, x1, z1 = f["rect"]
            if x0 <= x <= x1 and z0 <= z <= z1:
                y = f["y"]
        return y

    def gap(self, a, b):
        """Distance in plan between two records' boxes (0 if they overlap)."""
        la, ha = self.aabb(a)
        lb, hb = self.aabb(b)
        dx = max(0, lb[0] - ha[0], la[0] - hb[0])
        dz = max(0, lb[2] - ha[2], la[2] - hb[2])
        return math.hypot(dx, dz)

    def live(self):
        return [r for r in self.recs if not r.gone]

    def rows_recs(self, rows):
        """The records of one row id or a list of them, in placement order."""
        return [r for k in listify(rows) for r in self.by_row.get(k, [])]


def listify(v):
    return v if isinstance(v, list) else [v]
