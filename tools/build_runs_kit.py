"""Build a place's service runs as a kit: one part per pipe, drain, duct or circuit.

Run:  python3 tools/place.py tools/data/cafe_corner.json              (writes the runs)
      python3 tools/build_runs_kit.py cafe_corner [--no-thumbs]       (builds them)
      python3 tools/place.py tools/data/cafe_corner.json              (again, now the run parts exist)

Reads site/kit/<place kit>/scenes/<place>.runs.json (written by tools/place.py) and writes the kit named by
the place's "runs_kit" (site/kit/<runs_kit>/). Every run is modelled in the place's frame (place_frame), so its record
sits at its pivot_at. Pipes are drawn at their real outside diameter, with elbows at corners, hubs on cast iron, and a
fitting where a branch ends: a stop valve on a fixture supply, a gate valve on equipment, a check valve on a pump.
Indirect wastes simply end over their receptor (the air gap). Mains can carry "marks": valves, the house trap,
cleanouts.

Looks: Plain (the materials as installed: copper, cast iron, black steel, EMT, PVC) and Traced (each service glows in
its own colour: cold blue, hot red, drain brown, vent teal, gas yellow, steam magenta, power green).
"""
import json
import math
import os
import sys

sys.argv, _args = sys.argv[:1] + [a for a in sys.argv[1:] if a.startswith("--")], [a for a in sys.argv[1:] if not a.startswith("--")]

from kitlib import V, Vector, lump, mat, rod, run  # noqa: E402  (kitlib imports bpy first)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# base finish by pipe material, glow by service (the Traced look raises emission from 0)
FINISH = {
    "copper": dict(color=(0.72, 0.42, 0.26), metal=1.0, rough=0.35),
    "cast_iron": dict(color=(0.11, 0.11, 0.11), metal=0.5, rough=0.75),
    "steel": dict(color=(0.09, 0.09, 0.09), metal=0.7, rough=0.55),
    "emt": dict(color=(0.62, 0.63, 0.65), metal=0.9, rough=0.35),
    "pvc": dict(color=(0.9, 0.9, 0.88), metal=0.0, rough=0.5),
    "vcp": dict(color=(0.52, 0.27, 0.15), metal=0.0, rough=0.7),    # vitrified clay sewer pipe
}
# linear and fully saturated: the viewer's filmic tone mapping washes paler glows out to white
GLOW = {"cold": (0.0, 0.08, 1.0), "hot": (1.0, 0.01, 0.0), "drain": (0.3, 0.09, 0.01), "vent": (0.0, 0.5, 0.4),
        "gas": (1.0, 0.55, 0.0), "steam": (0.7, 0.0, 0.55), "power": (0.02, 0.7, 0.03)}
SERVICE_LABEL = {"cold": "Cold", "hot": "Hot", "drain": "Drain", "vent": "Vent", "gas": "Gas", "steam": "Steam",
                 "power": "Power"}


def finish_of(run_):
    if run_["service"] == "power":      # conduit in buildings, PVC duct under the street
        return "pvc" if run_.get("material") == "pvc" else "emt"
    return run_.get("material") if run_.get("material") in FINISH else "copper"


def mat_key(run_):
    return f"{run_['service']}_{finish_of(run_)}"


def seg_dir(a, b):
    d = Vector(b) - Vector(a)
    return d.normalized() if d.length > 1e-9 else Vector((0, 1, 0))


def along(a, b, t):
    return [a[i] + (b[i] - a[i]) * t for i in range(3)]


def short_rod(bm, c, d, length, r, m, segs=10):
    """A cylinder of `length` centred on c along direction d (three.js axes)."""
    a = [c[i] - d[i] * length / 2 for i in range(3)]
    b = [c[i] + d[i] * length / 2 for i in range(3)]
    rod(bm, V(a), V(b), r, m, segs)


def fitting(bm, kind, c, d, r):
    """A valve or fitting at c on a pipe running along d (three.js unit vector)."""
    if kind in ("stop", "valve"):
        body = max(r * 1.9, 0.014)
        short_rod(bm, c, d, 0.05 if kind == "stop" else 0.09, body, "brass")
        up = [0, 1, 0] if abs(d[1]) < 0.9 else [1, 0, 0]
        stem = [c[i] + up[i] * (body + 0.03) for i in range(3)]
        rod(bm, V(c), V(stem), body * 0.25, "brass", 6)
        if kind == "valve":                      # handwheel
            short_rod(bm, stem, up, 0.01, body * 1.6, "brass", 12)
        else:                                    # oval handle
            short_rod(bm, stem, up, 0.012, body * 1.1, "brass", 8)
    elif kind == "check":
        short_rod(bm, c, d, 0.12, r * 1.8, "fitting", 10)
    elif kind == "trap":                         # a running trap: a deeper, fatter body with two cleanout plugs
        short_rod(bm, c, d, 0.35, r * 1.35, "fitting", 12)
        for s in (-0.12, 0.12):
            p = [c[i] + d[i] * s for i in range(3)]
            rod(bm, V(p), V([p[0], p[1] + r * 2.2, p[2]]), r * 0.8, "fitting", 10)
    elif kind == "cleanout":
        rod(bm, V(c), V([c[0], c[1] + r * 2.0, c[2]]), r * 0.85, "fitting", 10)


def on_path(path, p):
    """The segment of path that point p lies on (or is nearest)."""
    best = None
    for a, b in zip(path, path[1:]):
        ab = Vector(b) - Vector(a)
        L2 = ab.length_squared or 1e-12
        t = max(0.0, min(1.0, (Vector(p) - Vector(a)).dot(ab) / L2))
        q = Vector(a) + ab * t
        dist = (q - Vector(p)).length
        if best is None or dist < best[0]:
            best = (dist, a, b)
    return best[1], best[2]


def builder(run_):
    path, r, key = run_["path"], run_["od_m"] / 2, mat_key(run_)
    hubs = finish_of(run_) == "cast_iron"

    def build(bm):
        segs = 12 if r > 0.03 else 8
        for a, b in zip(path, path[1:]):
            if math.dist(a, b) < 1e-4:
                continue
            rod(bm, V(a), V(b), r, key, segs)
            if hubs and math.dist(a, b) > 0.3:   # a bell-and-spigot hub at the start of each length
                d = seg_dir(a, b)
                short_rod(bm, [a[i] + d[i] * 0.05 for i in range(3)], d, 0.08, r * 1.28, key, segs)
        for p in path[1:-1]:                     # elbows and tees
            lump(bm, r * 1.12, V(p), key, rough=0.0, subdiv=1)
        end = run_.get("end")
        if run_["kind"] == "branch" and end in ("stop", "valve", "check") and len(path) >= 2:
            # the fitting sits on the supply's last leg (or the drain's first: a pump's check valve)
            a, b = (path[-2], path[-1]) if not run_.get("drain") else (path[0], path[1])
            L = math.dist(a, b)
            if L > 1e-4:
                d = seg_dir(a, b)
                back = min({"stop": 0.1, "valve": 0.25, "check": 0.35}[end], L * 0.6)
                c = [b[i] - d[i] * back for i in range(3)] if not run_.get("drain") else [a[i] + d[i] * back for i in range(3)]
                fitting(bm, end, c, list(d), r)
        for mk in run_.get("marks", []):
            a, b = on_path(path, mk["at"])
            fitting(bm, mk["kind"], mk["at"], list(seg_dir(a, b)), r)
    return build


def label_of(run_):
    who = run_.get("serves", "").split("/")
    who = who[1] if len(who) > 1 else run_["id"]
    name = who.replace("_", " ")
    if run_["kind"] != "branch":
        name = run_["id"].replace("_", " ")
    return f"{SERVICE_LABEL.get(run_['service'], run_['service'])}: {name}"


def main():
    if not _args:
        raise SystemExit("usage: build_runs_kit.py <place id> [--no-thumbs]")
    place_id = _args[0]
    data = None
    for f in os.listdir(os.path.join(ROOT, "tools", "data")):
        if f.endswith(".json"):
            d = json.load(open(os.path.join(ROOT, "tools", "data", f)))
            if isinstance(d.get("place"), dict) and d["place"].get("id") == place_id:
                data = d
    if data is None:
        raise SystemExit(f"no tools/data/*.json has place id {place_id}")
    kit_id = data["place"]["runs_kit"]
    runs = json.load(open(os.path.join(ROOT, "site", "kit", data["place"]["kit"], "scenes", f"{place_id}.runs.json")))["runs"]
    runs = [r_ for r_ in runs if r_["kind"] != "receptor" and r_.get("draw") is not False]

    keys = sorted({mat_key(r_) for r_ in runs})
    materials = {}
    for k in keys:
        service, fin = k.split("_", 1)
        materials[k] = mat(emit=GLOW.get(service, (1, 1, 1)), strength=1.0, **FINISH[fin])
    materials["brass"] = mat((0.78, 0.6, 0.25), metal=1.0, rough=0.3)
    materials["fitting"] = mat((0.35, 0.36, 0.37), metal=0.6, rough=0.5)

    looks = [{"id": "plain", "label": "Plain", "materials": {f"{kit_id}_*": {"emissiveIntensity": 0}}},
             {"id": "traced", "label": "Traced",  # a dark matte pipe under the glow, so each one shows its service's colour
              "materials": {f"{kit_id}_*": {"color": "#141414", "emissiveIntensity": 1, "metalness": 0, "roughness": 1,
                                             "envMapIntensity": 0}}}]
    opts = {"place_frame": True, "recenter": True, "bevel": 0}
    parts = [(r_["part"], label_of(r_), r_["service"], builder(r_), dict(opts)) for r_ in runs]
    run(kit_id, f"{data['place']['id'].replace('_', ' ').capitalize()}: services", materials, parts, uv="cube",
        extra={"looks": looks, "place": {"id": place_id, "frame": "the place's frame (see its kit)"},
               "notes": "Generated from the place's runs by tools/build_runs_kit.py; one part per run, each sits at its pivot_at."})


if __name__ == "__main__":
    main()
