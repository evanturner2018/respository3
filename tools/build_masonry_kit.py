"""Masonry kit: one brick and the wall bays built from it, all from tools/data/masonry.json.

    pip install bpy
    python3 tools/build_masonry_kit.py            # writes site/kit/masonry/
    python3 tools/masonry_layout.py               # just the layout check

The first composite part (DESIGN.md in ImmSim1, §9 Composite parts): a bay is a brick plus a layout rule
(running bond, openings), never a list of bricks. Every brick is modelled (about 20 triangles, front edges
chamfered, closed so a loose brick is whole). Damaged and Ruined are seeded states of the same layout:
missing, loose and fallen bricks, a broken top, and anything left unsupported falls. Each brick's id is
"<bay>/c<course>s<slot>", the index a save would use.
"""
import json
import math
import os
import random
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitlib  # noqa: E402  (imports bpy first)
from kitlib import Matrix, Vector, mat, run  # noqa: E402
import masonry_layout as ml  # noqa: E402

SPEC = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "masonry.json")))
MM = 0.001
BL, BD, BH = SPEC["brick"]["size_mm"]
CH = SPEC["brick"]["chamfer_mm"] * MM
REC = SPEC["mortar"]["recess_mm"] * MM
FRONT = -BD * MM                     # brick faces at y = -0.115, outer wythe back at 0
BACK = SPEC["backing_mm"] * MM       # inner wythe from 0 to +0.115: the wall is 230 mm and centred on y = 0

MATERIALS = {  # linear colours (sRGB about 0.45-0.6 red-brown, mortar mid grey)
    "brick_a": mat((0.24, 0.055, 0.03), rough=0.82),
    "brick_b": mat((0.30, 0.075, 0.04), rough=0.85),
    "brick_c": mat((0.18, 0.045, 0.028), rough=0.8),
    "brick_d": mat((0.33, 0.11, 0.06), rough=0.88),
    "mortar":  mat((0.30, 0.29, 0.26), rough=0.95),
    "backing": mat((0.09, 0.045, 0.03), rough=0.95),
    "stone":   mat((0.42, 0.40, 0.35), rough=0.8),
}
LOOKS = [
    {"id": "dry", "label": "Dry", "materials": {}},
    {"id": "wet", "label": "Rain-soaked", "materials": {
        "masonry_brick_*": {"roughness": 0.3, "envMapIntensity": 1.6},
        "masonry_mortar": {"roughness": 0.45}, "masonry_stone": {"roughness": 0.25, "envMapIntensity": 1.6}}},
]


# --------------------------------------------------------------------------- geometry
def _quad(bm, pts, m):
    """One quad with its own vertices, so every face is flat-shaded (kitlib marks faces smooth)."""
    f = bm.faces.new([bm.verts.new(p) for p in pts])
    f.material_index = kitlib._M[m]


def block(bm, lo, hi, m, chamfer=0.0, faces="all", xf=None):
    """An axis-aligned block from lo to hi (Blender metres). chamfer bevels the four front (-Y) edges.
    faces: "all", or a set of "front back left right top bottom" to keep. xf(Vector) -> Vector moves it."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    c = min(chamfer, (x1 - x0) / 3, (z1 - z0) / 3)
    keep = {"front", "back", "left", "right", "top", "bottom"} if faces == "all" else set(faces.split())
    t = xf or (lambda v: v)
    V = lambda x, y, z: t(Vector((x, y, z)))  # noqa: E731
    fy = y0 + c  # the sides start behind the chamfer
    f = [V(x0 + c, y0, z0 + c), V(x1 - c, y0, z0 + c), V(x1 - c, y0, z1 - c), V(x0 + c, y0, z1 - c)]  # front, inset
    r = [V(x0, fy, z0), V(x1, fy, z0), V(x1, fy, z1), V(x0, fy, z1)]                                  # chamfer ring
    b = [V(x0, y1, z0), V(x1, y1, z0), V(x1, y1, z1), V(x0, y1, z1)]                                  # back
    if "front" in keep:
        _quad(bm, f, m)
        if c > 0:
            for i in range(4):
                j = (i + 1) % 4
                _quad(bm, (r[i], r[j], f[j], f[i]), m)
    if "back" in keep:
        _quad(bm, (b[1], b[0], b[3], b[2]), m)
    sides = {"bottom": (0, 1), "right": (1, 2), "top": (2, 3), "left": (3, 0)}
    for name, (i, j) in sides.items():
        if name in keep:
            _quad(bm, (r[j], r[i], b[i], b[j]), m)


def brick_mat(bid):
    return "brick_" + "abcd"[zlib.crc32(bid.encode()) % 4]


def brick_at(bm, p, W, xf=None):
    lo = ((p["x0"] - W / 2) * MM, FRONT, p["z0"] * MM)
    hi = ((p["x1"] - W / 2) * MM, 0.0, p["z1"] * MM)
    block(bm, lo, hi, brick_mat(p["id"]), chamfer=CH, xf=xf)


def stone_at(bm, p, W, xf=None):
    lo = ((p["x0"] - W / 2) * MM, FRONT - p["proud"] * MM, p["z0"] * MM)
    hi = ((p["x1"] - W / 2) * MM, 0.0, p["z1"] * MM)
    block(bm, lo, hi, "stone", chamfer=CH, xf=xf)


def _turn(center, deg, out):
    """Loose brick: pushed `out` metres out of the face and turned about its own vertical axis."""
    R = Matrix.Rotation(math.radians(deg), 3, "Z")
    return lambda v: R @ (v - center) + center + Vector((0, -out, 0))


def _runs(intervals_cols, top, c, off, W):
    """Splits an x interval into the runs of 125 mm columns that still stand at course c."""
    out = []
    for x0, x1 in intervals_cols:
        x = x0
        while x < x1:
            j = min(len(top) - 1, x // off)
            nxt = min(x1, (j + 1) * off)
            if c < top[j]:
                if out and out[-1][1] == x:
                    out[-1] = (out[-1][0], nxt)
                else:
                    out.append((x, nxt))
            x = nxt
    return out


def bay_builder(bay, state=None):
    lay = ml.layout(SPEC, bay)
    W = bay["width_mm"]
    off = SPEC["bond"]["offset_mm"]
    h = SPEC["mortar"]["joint_mm"] // 2

    def build(bm):
        if state is None:
            kept = {b["id"] for b in lay["bricks"]} | {s["id"] for s in lay["stones"]}
            loose, fallen, top = {}, [], [lay["courses"]] * (W // off)
        else:
            kept, loose, fallen, top = ml.damage(SPEC, lay, SPEC["states"][state])
        # bricks and stones in place
        for p in lay["bricks"]:
            if p["id"] not in kept:
                continue
            xf = None
            if p["id"] in loose:
                out, deg = loose[p["id"]]
                cx, cz = ((p["x0"] + p["x1"]) / 2 - W / 2) * MM, (p["z0"] + p["z1"]) / 2 * MM
                xf = _turn(Vector((cx, FRONT / 2, cz)), deg, out * MM)
            brick_at(bm, p, W, xf)
        for s in lay["stones"]:
            if s["id"] in kept:
                stone_at(bm, s, W)
        # mortar: half beds and head joints, set back by the recess; gone where the wall above is gone
        for m in lay["mortar"]:
            for x0, x1 in _runs([(m["x0"], m["x1"])], top, m["course"], off, W):
                lo = ((x0 - W / 2) * MM, FRONT + REC, m["z0"] * MM)
                hi = ((x1 - W / 2) * MM, 0.0, m["z1"] * MM)
                head = m["z1"] - m["z0"] > 2 * h
                block(bm, lo, hi, "mortar", faces="front left right" if head else "front top bottom left right")
        # inner wythe (backing), in column runs so a ruined top steps down with the bricks
        opening = [v for v in lay["voids"] if v["kind"] == "opening"]
        cols = len(top)
        j = 0
        while j < cols:
            # backing stops a course below the face bricks so the broken top reads as brick
            t = max(0, top[j] - (0 if top[j] == lay["courses"] else 1))
            k = j
            while k + 1 < cols and max(0, top[k + 1] - (0 if top[k + 1] == lay["courses"] else 1)) == t:
                k += 1
            x0, x1 = j * off, (k + 1) * off
            # an opening only cuts the columns it covers: split the run at the opening's edges
            xs = sorted({x0, x1, *[v[e] for v in opening for e in ("x0", "x1") if x0 < v[e] < x1]})
            for a, b in zip(xs, xs[1:]):
                inside = [v for v in opening if v["x0"] <= a and v["x1"] >= b]
                zz = [(0, t * ml.module(SPEC)[1])]
                for v in inside:
                    zz = ml._minus(zz, [(v["z0"], v["z1"])])
                for z0, z1 in zz:
                    if z1 > z0:
                        block(bm, ((a - W / 2) * MM, 0.0, z0 * MM), ((b - W / 2) * MM, BACK, z1 * MM), "backing")
            j = k + 1
        # fallen bricks and stones: a rubble mound at the foot of the wall
        if fallen:
            rubble(bm, fallen, W, SPEC["states"][state]["seed"])

    return build, lay


def rubble(bm, pieces, W, seed):
    rng = random.Random(seed + 2)
    cell = 0.025
    nx, ny = int(W * MM / cell), int(1.4 / cell)
    hf = [[0.0] * ny for _ in range(nx)]
    for p in sorted(pieces, key=lambda p: -p["z1"]):  # the highest came down first and lies lowest... roughly
        L = (p["x1"] - p["x0"]) * MM
        D = (BD + p.get("proud", 0)) * MM if p.get("kind") != "brick" else BD * MM
        Hh = (p["z1"] - p["z0"]) * MM
        flat = p.get("kind") != "brick" or rng.random() < 0.75
        dims = (L, D, Hh) if flat else (L, Hh, D)
        cx = ((p["x0"] + p["x1"]) / 2 - W / 2) * MM + rng.gauss(0, 0.35)
        cx = max(-W * MM / 2 + L / 2 + 0.05, min(W * MM / 2 - L / 2 - 0.05, cx))
        cy = FRONT - 0.06 - abs(rng.gauss(0, 0.32 + p["z0"] * MM * 0.12))
        cy = max(FRONT - 1.3, cy)
        yaw = rng.uniform(0, 180)
        # footprint cells (axis-aligned box around the turned brick)
        r = math.radians(yaw)
        ex = abs(dims[0] / 2 * math.cos(r)) + abs(dims[1] / 2 * math.sin(r))
        ey = abs(dims[0] / 2 * math.sin(r)) + abs(dims[1] / 2 * math.cos(r))
        i0, i1 = int((cx - ex + W * MM / 2) / cell), int((cx + ex + W * MM / 2) / cell)
        k0, k1 = int((FRONT - (cy + ey)) / cell), int((FRONT - (cy - ey)) / cell)
        cells = [(i, k) for i in range(max(0, i0), min(nx, i1 + 1)) for k in range(max(0, k0), min(ny, k1 + 1))]
        base = max((hf[i][k] for i, k in cells), default=0.0)
        tilt_x, tilt_y = rng.uniform(-8, 8) if base > 0 else 0, rng.uniform(-8, 8) if base > 0 else 0
        R = Matrix.Rotation(math.radians(yaw), 3, "Z") @ Matrix.Rotation(math.radians(tilt_x), 3, "X") @ \
            Matrix.Rotation(math.radians(tilt_y), 3, "Y")
        c = Vector((cx, cy, base + dims[2] / 2))
        xf = (lambda R, c: (lambda v: R @ v + c))(R, c)
        lo, hi = (-dims[0] / 2, -dims[1] / 2, -dims[2] / 2), (dims[0] / 2, dims[1] / 2, dims[2] / 2)
        if p.get("kind") == "brick":
            block(bm, lo, hi, brick_mat(p["id"]), chamfer=CH, xf=xf)
        else:
            block(bm, lo, hi, "stone", chamfer=CH, xf=xf)
        for i, k in cells:
            hf[i][k] = max(hf[i][k], base + dims[2] * 0.9)


def p_brick(bm):
    block(bm, (-BL / 2 * MM, -BD / 2 * MM, 0), (BL / 2 * MM, BD / 2 * MM, BH * MM), "brick_b", chamfer=CH)


def composite_entry(bay, lay, state, facts):
    e = {"child": "brick", "child_id": f"{bay['id']}/c<course>s<slot>", "bond": SPEC["bond"]["kind"],
         "size_mm": [bay["width_mm"], bay["height_mm"]], "openings": bay["openings"],
         "bricks": len(lay["bricks"]), "check": facts}
    if state:
        kept, loose, fallen, _ = ml.damage(SPEC, lay, SPEC["states"][state])
        e.update(state=state, seed=SPEC["states"][state]["seed"],
                 delta={"gone": len([b for b in lay["bricks"] if b["id"] not in kept]), "loose": len(loose),
                        "fallen_shown": len(fallen)})
    return e


if __name__ == "__main__":
    bays = {b["id"]: b for b in SPEC["bays"]}
    parts, composites = [("brick", "Brick", "parts", p_brick, {"bevel": 0})], {}
    for pid, label, bay_id, state in (("bay_plain", "Wall bay", "bay_plain", None),
                                      ("bay_window", "Window bay", "bay_window", None),
                                      ("bay_window_damaged", "Window bay, damaged", "bay_window", "damaged"),
                                      ("bay_window_ruined", "Window bay, ruined", "bay_window", "ruined")):
        fn, lay = bay_builder(bays[bay_id], state)
        facts = ml.check(SPEC, lay)
        composites[pid] = composite_entry(bays[bay_id], lay, state, facts)
        parts.append((pid, label, "walls", fn, {"bevel": 0}))
    for f in composites["bay_window"]["check"]:
        print("check:", f)
    bv = BL * BD * BH * 1e-9
    dens = SPEC["materials"][SPEC["brick"]["material"]]["density_kg_m3"]
    extra = {"looks": LOOKS, "model": "recipe + deltas (DESIGN.md §9 Composite parts); data in tools/data/masonry.json",
             "materials_table": SPEC["materials"],
             "brick": dict(SPEC["brick"], mass_kg=round(bv * dens, 2)),
             "composites": composites}
    run("masonry", "Masonry (brick up)", MATERIALS, parts, extra=extra, bevel=0, uv="cube", fmt="glb", recenter=False)
