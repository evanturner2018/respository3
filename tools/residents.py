"""Residents: whatever lives in a place, each moved only by its own needs (DESIGN.md §6.5).

    python3 tools/residents.py tools/data/residents.json             prepare, run, check, write the viewer's files
    python3 tools/residents.py tools/data/residents.json --dry       prepare, run and check only
    python3 tools/residents.py tools/data/residents.json --seed 7    run once more from shuffled starting needs
    python3 tools/residents.py tools/data/residents.json --plan walk.png   also draw each kind's walkable ground

The simulation itself is site/app/life.js, the one copy: the viewer runs it live when you press play, and this runs
the same file with node to check it. What it needs from the place's geometry is prepared here, once: each kind's
walkable ground (tools/navgrid.py, from its body), the spot where it stands to use each record a service names, and
the walks between those spots (their lengths, and each path as the cells it crosses). Hauling's pieces, scale and
load-out stack get their spots too.

Writes site/kit/residents/<place>.world.json (the data with what's prepared from the place; the viewer loads it) and
site/kit/residents/kit.json (the place's layout listed as a live scene). Prints each resident's three days and the
checks (each kind's own, then the place's); exits 1 if a check fails.
"""
import json
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import navgrid  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "site", "kit", "residents")
RUN = os.path.join(REPO, "tools", "life_run.mjs")
POSES = {"stand": 0, "sit": 1, "lie": 2}


def yaw_of(q):
    """The turn about Y of a record's quaternion (x, y, z, w), radians."""
    x, y, z, w = q
    return math.atan2(2 * (w * y + x * z), 1 - 2 * (y * y + z * z))


class Kind:
    """A kind's walkable ground (from its body) and its largest connected piece."""

    def __init__(self, kid, d, place, scene):
        self.id = kid
        self.nav = navgrid.Nav(scene, open_parts=d.get("open", place["open"]), keep_out=place.get("keep_out", ()),
                               body=d["body"])
        lab, self.sizes = self.nav.components()
        self.main = lab == 0
        self.nodes = {}                                       # nav node -> its index in the world file

    def node(self, n):
        return self.nodes.setdefault(n, len(self.nodes))


class Place:
    """What the simulation needs from the place's geometry, for every kind the data names."""

    def __init__(self, data):
        self.data = data
        place = data["place"]
        self.scene = json.load(open(os.path.join(REPO, place["scene"])))
        self.records = {r["id"]: r for r in json.load(open(os.path.join(REPO, place["records"])))["records"]}
        self.kinds = {k: Kind(k, d, place, self.scene) for k, d in data["kinds"].items()}
        self.problems = []
        self.used = set()                                     # record ids the world file carries
        self._slots()
        self._haul()

    def spot(self, kind, p, size):
        """The node a kind stands on to use something at p: on its main ground, within reach of the thing."""
        return kind.nav.spot(p, reach=0.5 * math.hypot(size[0], size[2]) + 0.6, among=kind.main)

    def _slots(self):
        """One offer per record (or bed side) and kind, for every service that names the record's part."""
        self.slots = []
        for rec in self.records.values():
            kp = f"{rec['kit']}/{rec['part']}"
            for svc in self.data["services"]:
                if kp not in svc["parts"] or (svc["at"] not in ("home", "any") and rec.get("serves") != svc["at"]):
                    continue
                if rec["id"] in svc.get("leave_out", {}):
                    continue
                for kind in (self.kinds[k] for k in svc["for"]):
                    node = self.spot(kind, rec["p"], navgrid.part_size(rec["kit"], rec["part"]))
                    if node is None:
                        self.problems.append(f"{rec['id']} ({svc['id']}): no spot for a {kind.id} to use it on "
                                             f"its walkable ground")
                        continue
                    for side in ((-1, 1) if svc.get("sides_m") else (0,)):
                        self.slots.append(self._slot(svc, rec, kind, node, side))

    def _slot(self, svc, rec, kind, node, side):
        p, yaw, pose = list(map(float, rec["p"])), yaw_of(rec["q"]), svc["pose"]
        if pose == "sit":
            seat = svc["seat_m"] if isinstance(svc["seat_m"], (int, float)) else svc["seat_m"][f"{rec['kit']}/{rec['part']}"]
            use_at = [p[0], p[1] + seat, p[2]]
        elif pose == "lie":
            off = side * svc.get("sides_m", 0.0)              # along the bed's width: its own x axis
            use_at = [p[0] + off * math.cos(yaw), p[1] + svc["lie_m"], p[2] - off * math.sin(yaw)]
        else:
            use_at = [round(float(v), 3) for v in kind.nav.pos[node]]
        self.used.add(rec["id"])
        return {"svc": svc["id"], "rec": rec["id"], "kind": kind.id, "node": kind.node(node), "side": side,
                "use_at": use_at, "yaw": yaw, "pose": POSES[pose], "_node": node}

    def _haul(self):
        """The pieces a hauling service moves, the scale they're weighed on and the stack they go to."""
        self.haul = None
        for svc in self.data["services"]:
            h = svc.get("haul")
            if not h:
                continue
            kind = self.kinds[svc["for"][0]]
            scale = self.records[h["scale"]]
            node = self.spot(kind, scale["p"], navgrid.part_size(scale["kit"], scale["part"]))
            self.used.add(scale["id"])
            haul = {"svc": svc["id"], "kind": kind.id, "pieces": [], "stack": [],
                    "scale": {"rec": scale["id"], "node": kind.node(node),
                              "top": [scale["p"][0], scale["p"][1] + h["platform_m"], scale["p"][2]]}}
            for rec in self.records.values():
                if f"{rec['kit']}/{rec['part']}" in h["parts"]:
                    node = self.spot(kind, rec["p"], navgrid.part_size(rec["kit"], rec["part"]))
                    if node is None:
                        self.problems.append(f"{rec['id']}: no spot to load it from")
                        continue
                    self.used.add(rec["id"])
                    haul["pieces"].append({"rec": rec["id"], "node": kind.node(node), "kg": rec["mass_kg"]})
            st = h["stack"]
            yaw = math.radians(st["yaw_deg"])
            for row in range(st["rows"]):
                for col in range(st["cols"]):
                    p = [st["origin"][0] + col * st["dx"], st["origin"][1], st["origin"][2] + row * st["dz"]]
                    node = kind.nav.spot(p, reach=st["reach_m"], among=kind.main)
                    if node is None:
                        self.problems.append(f"the load-out stack's place {row}/{col} has no spot to set a piece "
                                             f"down from")
                        continue
                    haul["stack"].append({"p": p, "yaw": yaw, "node": kind.node(node)})
            if len(haul["stack"]) < len(haul["pieces"]):
                self.problems.append(f"the load-out stack has {len(haul['stack'])} places for "
                                     f"{len(haul['pieces'])} pieces")
            self.haul = haul

    def walks(self, kind):
        """Every walk between the kind's spots: its length (m, with climbing's cost, for choosing) by [from][to], and
        for each pair (from before to) the path as the cells it crosses, [x, layer, z] flattened; the walk back is
        the same path reversed."""
        nav = kind.nav
        nodes = sorted(kind.nodes, key=kind.nodes.get)
        dist = [[None if math.isinf(d := nav.distance(a, b)) else round(d, 3) for b in nodes] for a in nodes]
        paths = []
        for i, a in enumerate(nodes):
            for b in nodes[i + 1:]:
                pts = nav.path(a, b)
                cells = [] if pts is None else [int(v) for p in pts for v in self._cell(nav, p)]
                paths.append(cells)
        return {"origin": [float(v) for v in nav.origin], "cell": [navgrid.CELL, navgrid.LAYER, navgrid.CELL],
                "nodes": [[int(v) for v in nav.cells[n]] for n in nodes], "dist": dist, "paths": paths}

    @staticmethod
    def _cell(nav, p):
        """The cell whose top is world point p (a node's position)."""
        return [round((p[0] - nav.origin[0]) / navgrid.CELL - 0.5), round((p[1] - nav.origin[1]) / navgrid.LAYER - 1),
                round((p[2] - nav.origin[2]) / navgrid.CELL - 0.5)]

    def world(self):
        d = self.data
        place = d["place"]
        keep = {k: d[k] for k in ("clock", "urge", "kinds", "services", "stocks", "residents")}
        recs = {rid: {"p": r["p"], "yaw": yaw_of(r["q"]), **({"serves": r["serves"]} if "serves" in r else {})}
                for rid, r in self.records.items() if rid in self.used}
        return {
            "format": "kitbash-residents-world", "version": 1,
            "note": "Made by tools/residents.py from tools/data/residents.json and the place; edit those, never this "
                    "file.",
            "place": {"id": place["id"], "label": place["label"], "note": place["note"]},
            "data": keep,
            "records": recs,
            "slots": [{k: v for k, v in s.items() if not k.startswith("_")} for s in self.slots],
            "haul": self.haul,
            "walks": {k.id: self.walks(k) for k in self.kinds.values()},
            "problems": self.problems,
        }


def kit_json(place):
    pid = place["id"]
    return {
        "kit": "residents", "label": "Residents", "units": "m",
        "note": "Made by tools/residents.py from tools/data/residents.json; edit the data, never this file.",
        "parts": [],
        "scenes": [{
            "id": f"residents_{pid}" if pid != "intersection" else "residents",
            "label": place["label"],
            "note": place["note"],
            "file": f"../{pid}/scenes/{pid}.json",
            "live": f"{pid}.world.json",
            "looks": place.get("looks", {}),
        }],
    }


def run(world_path, seed=0):
    """Runs site/app/life.js on a world file with node: {trace, checks, report, end}."""
    out = subprocess.run(["node", RUN, world_path, str(seed)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def write(path, obj, indent=None):
    with open(path, "w") as f:
        json.dump(obj, f, indent=indent, separators=None if indent else (",", ":"))
        f.write("\n")


def main(argv):
    data = json.load(open(argv[0]))
    place = Place(data)
    for k in place.kinds.values():
        print(f"walkable ground for a {k.id}: {len(k.nav.cells)} spots, main piece {k.sizes[0]}")
    world = place.world()
    pid = data["place"]["id"]
    dry = "--dry" in argv
    world_path = os.path.join(OUT if not dry else "/tmp", f"{pid}.world.json")
    write(world_path, world)
    if not dry:
        write(os.path.join(OUT, "kit.json"), kit_json(data["place"]), indent=1)
    seed = int(argv[argv.index("--seed") + 1]) if "--seed" in argv else 0
    res = run(world_path, seed)
    for line in res["report"] + res["checks"]:
        print(line)
    if "--plan" in argv:
        png = argv[argv.index("--plan") + 1]
        for k in place.kinds.values():
            marks = [(place.records[s["rec"]]["p"][0], place.records[s["rec"]]["p"][2], (255, 220, 60))
                     for s in place.slots if s["kind"] == k.id]
            k.nav.plan_png(png if len(place.kinds) == 1 else png.replace(".png", f"_{k.id}.png"), marks)
    return 1 if any(x.startswith("FAIL") for x in res["checks"]) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
