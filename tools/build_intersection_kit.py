"""Build the intersection kit with Blender's Python module (pip install bpy).

Run:  python3 tools/build_intersection_kit.py      (--no-thumbs to skip renders, --only <part> ... for some)
Writes site/kit/intersection/: <part>.gltf + .bin per part, the shared tiling textures in textures/, thumbs/ and
kit.json.

The ground of the four-way intersection that tools/data/intersection.json lays out (DESIGN.md §9, Functional
placement: a dense intersection), in the café corner's frame (x east, y up from the road, z south): the café's
corner is the north-east one. Its walks are flags and curb stones placed one by one by the data's paving rows (the
street kit's flag and curb_stone); this kit makes what is poured or cast in place:
  roads      the avenue and the two arms of the side street, crowned as the café's are (road_y), with their
             crosswalks, stop bars and lane line, and the concrete gutters along every curb
  corners    each corner's pieces inside its curb return, one part each: the flags the return leaves whole, the cast
             ramp to each crosswalk with its warning pad, and the curved curb stones. The café's corner
             (paving_layout.corner), stopped at the return's tangent points so the walks' own flags take the rest,
             mirrored onto the other three
  alleys     the 16 ft concrete alley behind the north lots, poured in panels
  aprons     driveway aprons across a walk's outer strip (the data's site.aprons): the curb is let down there
  lots       the ground of each lot not under a building (site.lots)
Every part is modelled in the place's frame and carries pivot_at. The data's catch basin rows cut their grates' holes
in the roads and gutters: rebuild the kit after moving one.

Looks: Lit (as built) and X-ray (paving, asphalt and soil at 0.12 opacity, so the mains under the streets show).
"""
import json
import math
import os

import bpy  # noqa: F401  (before bmesh)
import bmesh

import build_street_kit as st
import paving_layout as pl
import textures as tx
from kitlib import B, V, flat, mat, run

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = json.load(open(os.path.join(ROOT, "tools", "data", "intersection.json")))
SITE = DATA["site"]
X0, Z0, X1, Z1 = SITE["extent"]
R = st.RETURN_R
WALK, CURB_W, GUTTER = st.WALK, st.CURB_W, st.GUTTER
XC, ZC = (st.CURB_SIDE + st.FAR_SIDE) / 2, (st.CURB_AV + st.FAR_AV) / 2      # the crossing's middle
XWB = st.FAR_SIDE - (st.WALL_OUT - st.CURB_SIDE)                               # the west building line
ZSB = st.FAR_AV + (st.CURB_AV - st.BLDG_Z)                                     # the south building line

TEX = st.TEX
MATERIALS = {k: st.MATERIALS[k] for k in ("sidewalk", "asphalt", "curb", "soil", "domes", "paint_white")}
MATERIALS["concrete"] = mat((1, 1, 1), rough=1.0, tile=2.0, **flat(tx.make_concrete(TEX, "concrete", tint=(0.50, 0.49, 0.47), seed=9)))
GROUND = ["sidewalk", "asphalt", "curb", "soil", "domes", "paint_white", "concrete"]
LOOKS = [
    {"id": "lit", "label": "Lit"},
    {"id": "xray", "label": "X-ray", "materials": {f"intersection_{m}": {"opacity": 0.12} for m in GROUND}},
]
SCENES = [
    {"id": "intersection", "label": "Intersection", "file": "scenes/intersection.json",
     "note": "One dense four-way crossing: a tavern and a rowhouse, a cast-iron loft, a Quonset garage and a salvage "
             "yard, every flag and curb stone its own piece"},
    # the same layout again, for reviewing the services: shells, floors and paving see-through, each run lit
    {"id": "intersection_services", "label": "Intersection, services traced", "file": "scenes/intersection.json",
     "note": "See-through walls and floors; every pipe, drain and circuit in its colour",
     "looks": {k: "xray" for k in ("intersection", "street", "masonry", "tavern", "rowhouse", "loft", "quonset",
                                   "salvage")} | {"intersection_runs": "traced"}},
]


# --------------------------------------------------------------------------- what the data says
def rows():
    return [r for layer in DATA["layers"] for r in layer["rows"]]


def row(rid):
    return next(r for r in rows() if r["id"] == rid)


def basin_holes():
    """A hole in the gutter and the road under each catch basin's grate (along the curb, out from it)."""
    out = []
    for r in rows():
        if r.get("part") == "catch_basin" and "at" in r:
            for x, _, z, yaw in r["at"]:
                hx, hz = (st.BASIN[0] / 2, st.BASIN[1] / 2) if round(yaw) % 180 == 0 else (st.BASIN[1] / 2, st.BASIN[0] / 2)
                out.append((x - hx, x + hx, z - hz, z + hz))
    return out


def in_holes(x, z, holes):
    return any(a < x < b and c < z < d for a, b, c, d in holes)


# --------------------------------------------------------------------------- the roads
def road_y(x, z):
    """The road's height over its gutters at (x, z): the café's crowns (st.road_y) on both arms of the side street.
    The avenue's crown runs through the crossing; the side street's fades out over st.TAPER before the avenue."""
    if st.CURB_AV <= z <= st.FAR_AV:
        return st.crown(z, st.CURB_AV, st.FAR_AV, st.CROWN_AV)
    if st.FAR_SIDE <= x <= st.CURB_SIDE:
        fade = st.CURB_AV - z if z < st.CURB_AV else z - st.FAR_AV
        return st.crown(x, st.FAR_SIDE, st.CURB_SIDE, st.CROWN_SIDE) * min(1.0, fade / st.TAPER)
    return 0.0


def _same_crowns():
    """road_y is the café's st.road_y wherever the café's streets reach."""
    for x in st.every(st.FAR_SIDE - 1.0, X1, 0.37):
        for z in st.every(Z0, st.FAR_AV, 0.37):
            assert abs(road_y(x, z) - st.road_y(x, z)) < 1e-9, (x, z)


def paint(bm, x0, x1, z0, z1):
    """A road marking 4 mm proud of the crowned road under it."""
    st.slab(bm, x0, x1, z0, z1, 0.0, 0.004, "paint_white", lift=road_y, cuts=(st.every(x0, x1), st.every(z0, z1)))


def mx(x):
    return 2 * XC - x


def mz(z):
    return 2 * ZC - z


XW_AV_E, XW_AV_W = st.XW_AV, (mx(st.XW_AV[1]), mx(st.XW_AV[0]))           # the avenue's crosswalks, east and west legs
XW_SIDE_N, XW_SIDE_S = st.XW_SIDE, (mz(st.XW_SIDE[1]), mz(st.XW_SIDE[0]))  # the side street's, north and south


def p_road_avenue(bm):
    """The avenue from end to end, through the crossing: 28 ft, its crown on every cut across it."""
    st.slab(bm, X0, X1, st.CURB_AV, st.FAR_AV, -0.25, 0.0, "asphalt", basin_holes(), lift=road_y,
            cuts=((), st.every(st.CURB_AV, st.FAR_AV)))
    for xs in (XW_AV_E, XW_AV_W):                     # ladder crosswalks: bars 0.6 wide, 0.6 apart, edge lines
        z = st.CURB_AV + 0.3
        while z + 0.6 <= st.FAR_AV - 0.2:
            paint(bm, *xs, z, z + 0.6)
            z += 1.2
        for x0 in (xs[0], xs[1] - 0.2):
            paint(bm, x0, x0 + 0.2, st.CURB_AV + 0.3, st.FAR_AV - 0.1)
    stop = XW_AV_E[1] + st.STOP_GAP                  # westbound traffic arrives from the east
    paint(bm, stop, stop + 0.6, st.LANES[1], st.LANES[3])
    x = stop + 0.6 + 3.0                              # the lane line: 3 m dashes, 9 m gaps, both sides of the crossing
    while x < X1 - 1:
        paint(bm, x, min(X1, x + 3.0), st.LANES[2] - 0.05, st.LANES[2] + 0.05)
        x += 12.0
    x = XW_AV_W[0] - 3.0
    while x - 3.0 > X0 + 1:
        paint(bm, x - 3.0, x, st.LANES[2] - 0.05, st.LANES[2] + 0.05)
        x -= 12.0


def side_arm(bm, near, far):
    """One arm of the side street, from the avenue's curb it meets (z = near) to its end (far), with the road in both
    corners' curb return squares at the avenue's end."""
    toward = 1 if far > near else -1            # +1: the south arm
    zr = near + toward * R
    beyond = sorted((zr, far))                  # outside the curb lines past the return squares: no road
    holes = [(st.FAR_SIDE - R, st.FAR_SIDE, *beyond), (st.CURB_SIDE, st.CURB_SIDE + R, *beyond)]
    st.slab(bm, st.FAR_SIDE - R, st.CURB_SIDE + R, *sorted((near, far)), -0.25, 0.0, "asphalt", holes + basin_holes(),
            lift=road_y, cuts=(st.every(st.FAR_SIDE, st.CURB_SIDE), st.every(*sorted((near, near + toward * st.TAPER)))))


def ladder_side(bm, zs):
    x = st.FAR_SIDE + 0.3
    while x + 0.6 <= st.CURB_SIDE - 0.3:
        paint(bm, x, x + 0.6, *zs)
        x += 1.2
    for z0 in (zs[0], zs[1] - 0.2):
        paint(bm, st.FAR_SIDE + 0.3, st.CURB_SIDE - 0.3, z0, z0 + 0.2)


def p_road_side_n(bm):
    side_arm(bm, st.CURB_AV, Z0)
    ladder_side(bm, XW_SIDE_N)
    stop = XW_SIDE_N[0] - st.STOP_GAP                 # southbound traffic arrives from the north
    paint(bm, *st.SIDE_LANE, stop - 0.6, stop)


def p_road_side_s(bm):
    side_arm(bm, st.FAR_AV, Z1)
    ladder_side(bm, XW_SIDE_S)


# the curb lines of the four corners: the side street's curb, the return, the avenue's curb (x, z, out x, out z)
QUADS = {"ne": (False, False), "nw": (True, False), "se": (False, True), "sw": (True, True)}


def curb_line(q):
    """A corner's curb line from the end of its side street walk, round its return, to the end of its avenue walk,
    with the way out to the road at each point."""
    fx, fz = QUADS[q]
    cx = mx(st.ARC_C[0]) if fx else st.ARC_C[0]
    cz = mz(st.ARC_C[1]) if fz else st.ARC_C[1]
    sx = -1 if fx else 1                       # the side street's curb lies toward -sx from the corner
    sz = -1 if fz else 1                       # the avenue's toward +sz
    xl = cx - sx * R                           # the side street's curb line
    zl = cz + sz * R                           # the avenue's
    zend = Z1 if fz else Z0
    xend = X0 if fx else X1
    pts = [(xl, z, -sx, 0.0) for z in st.every(zend, cz, 0.6)[:-1]]
    for t in pl.arc_angles(0.0, math.pi / 2):
        ox, oz = -math.cos(t) * sx, math.sin(t) * sz
        pts.append((cx + ox * R, cz + oz * R, ox, oz))
    pts += [(x, zl, 0.0, sz) for x in st.every(cx, xend, 0.6)[1:]]
    return pts


def p_gutters(bm):
    """The concrete gutters, GUTTER wide off every curb line, on the road's crown, the catch basins' grates cut out."""
    holes = basin_holes()
    for q in QUADS:
        line = curb_line(q)
        for (xa, za, oxa, oza), (xb, zb, oxb, ozb) in zip(line, line[1:]):
            pts = [(xa, za), (xa + oxa * GUTTER, za + oza * GUTTER), (xb + oxb * GUTTER, zb + ozb * GUTTER), (xb, zb)]
            mxz = (sum(p[0] for p in pts) / 4, sum(p[1] for p in pts) / 4)
            if in_holes(*mxz, holes):
                continue
            st._face(bm, [bm.verts.new(V((x, road_y(x, z) + 0.004, z))) for x, z in pts], "sidewalk", st.UP)
    st.paving_uvs(bm)


# --------------------------------------------------------------------------- the corners
# The café's corner, stopped at the return's tangent points: the walks' flags take the strips beyond them.
CORNER = pl.corner(st.PAVING, st.CURB_SIDE, st.ARC_C[0], st.BLDG_Z, st.CURB_AV, st.ARC_C, R, st.RAMP_RUN,
                   split=sum(st.RAMP_TH) / 2, name="corner")
PIECES = [f["id"].split("/")[1] for f in CORNER["flags"]] + [rp["id"].split("/")[1] for rp in CORNER["ramps"]] + \
         [s["id"].split("/")[1] for s in CORNER["stones"]]


def corner_piece(name):
    """One piece of the café's corner, in the café's frame."""
    surface = lambda r, t: st.ramp_y(R - r, t)          # noqa: E731

    def build(bm):
        for f in CORNER["flags"]:
            if f["id"].endswith("/" + name):
                st.flag(bm, f["poly"], WALK - st.CORNER_T, WALK, st.rect_uv(f["cell"], f["col"], f["row"]))
        for j, rp in enumerate(CORNER["ramps"]):
            if rp["id"].endswith("/" + name):
                span = (rp["a"], rp["b"], rp["r0"], rp["r1"])
                st.band(bm, st.ARC_C, pl.arc_angles(rp["a"], rp["b"]), st.every(rp["r0"], rp["r1"], 0.3), surface,
                        lambda rr, t: surface(rr, t) - st.CORNER_T, "sidewalk",
                        uv=lambda t, rr, s=span: ((t - s[0]) / (s[1] - s[0]), (rr - s[2]) / (s[3] - s[2])))
                th, half, foot = st.RAMP_TH[j], st.RAMP_W / 2 / R, R - CURB_W - 0.02
                st.band(bm, st.ARC_C, st.every(th - half, th + half, 0.04), st.every(foot - st.DOMES, foot, 0.2),
                        lambda r, t: surface(r, t) + 0.004, lambda r, t: surface(r, t) - 0.002, "domes")
        gap = st.CURB_JOINT / 2 / R
        for s in CORNER["stones"]:
            if s["id"].endswith("/" + name):
                ths = pl.arc_angles(s["a"] + gap, s["b"] - gap)
                line = [(pl.on_return(st.ARC_C, R, t), (-math.cos(t), math.sin(t))) for t in ths]
                st.curb_stone(bm, line, [st.ramp_y(0.0, t) for t in ths], [st.ramp_y(CURB_W, t) for t in ths],
                              WALK - st.CURB_D)
    return build


def onto(q, build):
    """A piece built in the café's frame, mirrored onto corner q (across the side street, the avenue, or both)."""
    fx, fz = QUADS[q]

    def piece(bm):
        tmp = bmesh.new()
        build(tmp)
        for v in tmp.verts:                    # Blender (x, y, z) is three.js (x, -z, y)
            if fx:
                v.co.x = mx(v.co.x)
            if fz:
                v.co.y = -mz(-v.co.y)
        if fx != fz:                           # one mirror turns faces inside out: turn them back
            bmesh.ops.reverse_faces(tmp, faces=tmp.faces)
        me = bpy.data.meshes.new("piece_tmp")
        tmp.to_mesh(me)
        tmp.free()
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
        st.paving_uvs(bm)
    return piece


# --------------------------------------------------------------------------- alleys, aprons and lots
def p_alley(rect):
    """A concrete alley poured in panels 8 ft across and about 10 ft along, each its own slab with tooled edges, its
    top level with the walks it meets."""
    x0, z0, x1, z1 = rect

    def build(bm):
        xs = st.every(x0, x1, 3.2)
        zs = st.every(z0, z1, 2.5)
        for i, (a, b) in enumerate(zip(xs, xs[1:])):
            for k, (c, d) in enumerate(zip(zs, zs[1:])):
                st.flag(bm, [(a, c), (b, c), (b, d), (a, d)], WALK - 0.18, WALK,
                        lambda x, z, a=a, c=c: ((x - a) / 2.0 + i * 0.37, (z - c) / 2.0 + k * 0.53), m="concrete")
        st.paving_uvs(bm)
    return build


def walk_frame(rid):
    pv = row(rid)["paving"]
    a, b = pv["from"], pv["to"]
    n = math.hypot(b[0] - a[0], b[2] - a[2])
    return a, ((b[0] - a[0]) / n, (b[2] - a[2]) / n), pv["out"], pv["width"]


def p_apron(ap):
    """A driveway apron (site.aprons): across the walk's outer `depth` and the curb's width, from the walk's level
    down to a 2 cm lip at the gutter, the lip rising back to the walk's level over the flares at each end."""
    a, d, o, width = walk_frame(ap["row"])
    u0, u1 = ap["u"]
    flare, depth, lip = ap["flare"], ap["depth"], 0.02
    v0, v1 = width - depth, width + CURB_W

    def top(u, v):
        f = min(1.0, max(0.0, (u - u0) / flare), max(0.0, (u1 - u) / flare))
        t = (v - v0) / (v1 - v0)
        return WALK - (WALK - lip) * f * t

    def xz(u, v):
        return a[0] + d[0] * u + o[0] * v, a[2] + d[1] * u + o[1] * v

    def build(bm):
        us, vs = st.every(u0, u1, 0.3), st.every(v0, v1, 0.25)
        T = [[bm.verts.new(V((*xz(u, v)[:1], top(u, v), xz(u, v)[1]))) for v in vs] for u in us]
        D = [[bm.verts.new(V((*xz(u, v)[:1], WALK - 0.18, xz(u, v)[1]))) for v in vs] for u in us]
        up = st.UP
        for i in range(len(us) - 1):
            for k in range(len(vs) - 1):
                q = ((i, k), (i + 1, k), (i + 1, k + 1), (i, k + 1))
                st._face(bm, [T[p][s] for p, s in q], "concrete", up)
                st._face(bm, [D[p][s] for p, s in q], "concrete", -up)
        for i in range(len(us) - 1):
            for k, sgn in ((0, -1), (len(vs) - 1, 1)):
                out = V((o[0] * sgn, 0.0, o[1] * sgn))
                st._face(bm, (T[i][k], T[i + 1][k], D[i + 1][k], D[i][k]), "concrete", out)
        for k in range(len(vs) - 1):
            for i, sgn in ((0, -1), (len(us) - 1, 1)):
                out = V((d[0] * sgn, 0.0, d[1] * sgn))
                st._face(bm, (T[i][k], T[i][k + 1], D[i][k + 1], D[i][k]), "concrete", out)
        st.paving_uvs(bm)
    return build


def p_lot(lot):
    x0, z0, x1, z1 = lot["rect"]
    y = lot["y"]
    m = {"concrete": "concrete", "soil": "soil", "asphalt": "asphalt"}[lot["ground"]]

    def build(bm):
        B(bm, (x0 + 0.005, x1 - 0.005), (min(y, 0.0) - 0.25, y), (z0 + 0.005, z1 - 0.005), m)
    return build


# =========================================================================== parts
PLACE = {"place_frame": True, "recenter": True, "bevel": 0}
PAVED = dict(PLACE, uv="own")
PARTS = [
    ("road_avenue", "Avenue", "roads", p_road_avenue, PLACE),
    ("road_side_n", "Side street, north arm", "roads", p_road_side_n, PLACE),
    ("road_side_s", "Side street, south arm", "roads", p_road_side_s, PLACE),
    ("gutters", "Gutters", "roads", p_gutters, PAVED),
]
for _q in QUADS:
    for _p in PIECES:
        _what = {"f": "flag", "r": "ramp", "k": "curved curb stone"}[_p[0]]
        PARTS.append((f"corner_{_q}_{_p}", f"Corner {_q.upper()}, {_what} {_p}", "corners", onto(_q, corner_piece(_p)),
                      PAVED))
for _a in SITE["alleys"]:
    PARTS.append((_a["id"], f"Alley ({_a['id'][-2:].upper()})", "alleys", p_alley(_a["rect"]), PAVED))
for _ap in SITE["aprons"]:
    PARTS.append((_ap["id"], "Driveway apron: " + _ap["id"][6:].replace("_", " "), "aprons", p_apron(_ap), PAVED))
for _lt in SITE["lots"]:
    PARTS.append((_lt["id"], "Lot: " + _lt["id"][4:].replace("_", " "), "lots", p_lot(_lt), PLACE))

if __name__ == "__main__":
    _same_crowns()
    run("intersection", "Intersection", MATERIALS, PARTS, fmt="gltf", uv="cube", image_format="JPEG", crease=50,
        extra={"looks": LOOKS, "scenes": SCENES,
               "composites": {"corners": st.paving_entry(corner=CORNER, of="corner_<ne|nw|se|sw>_: the street kit's "
                                                         "corner, stopped at its tangent points, mirrored onto each "
                                                         "corner")},
               "place": {"frame": "the café corner's: x east, y up from the road, z south (the café's corner is the "
                                  "north-east one)", "data": "tools/data/intersection.json", "sidewalk": WALK,
                         "crossing": [round(XC, 4), round(ZC, 4)],
                         "building_lines": {"east": st.WALL_OUT, "west": round(XWB, 4), "north": st.BLDG_Z,
                                            "south": round(ZSB, 4)}}})
