"""Build the city block kit with Blender's Python module (pip install bpy).

Run:  python3 tools/build_block_kit.py            (--no-thumbs to skip renders, --only <part> ... for some)
Writes site/kit/block/: <part>.gltf + .bin per part, the shared tiling textures in textures/, thumbs/ and kit.json.

The ground, yards and upper floors of the city block that tools/data/city_block.json lays out, in its frame: x east,
y up from the road, z south, origin at the middle of the block. The kit reads that data:
  site       the building lines, sidewalk and roadway widths, the yards and their fences
  tree pits  every row of tree_pit parts: the walk gets a hole under each pit (rebuild after moving one)
  masses     every mass_<width mm>_<depth mm>_<storeys>[_l|_r] part the rows use
The streets are the street kit's café corner (tools/build_street_kit.py), so the two places match: the same walk and
roadway widths and materials, and its corner, built by its own p_corner with the crosswalks and stop bar off its own
road parts, turned or mirrored onto each corner of the block. Ground parts are modelled in the block's frame and carry
pivot_at. Paved yards are the walks' concrete flags. The sash fills the masonry storey window bay's opening, in the
bay's frame, so the side walls' windows aren't holes. A mass is the floors above a lot's masonry ground storey, not modelled yet: a plain box from the storey up
to the roof, its front on the building line, with a parapet; below it a box set back behind the ground storey's wall
(and behind the side wall on a corner lot, the _l or _r side), so the shop windows don't show it. Pivot bottom centre,
front +z.

Looks: Lit (as built), X-ray (walks, curbs, asphalt, soil and paint at 0.12 opacity, so the mains and services
under the streets show), Upper floors ghosted (the masses at 0.15 opacity), and both together.
"""
import json
import math
import os
import re

import bpy  # noqa: F401  (before bmesh)
import bmesh

import build_street_kit as st
import textures as tx
from kitlib import B, _M, flat, mat, run

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = json.load(open(os.path.join(ROOT, "tools", "data", "city_block.json")))
SITE = DATA["site"]
X0, Z0, X1, Z1 = SITE["building_lines"]
X, Z = X1, Z1                                   # the block is symmetric about its middle
AVW, SDW = SITE["walk"]["avenue"], SITE["walk"]["side"]
AVR, SDR = SITE["road"]["avenue"], SITE["road"]["side"]
assert abs(AVW - (st.CURB_AV - st.BLDG_Z)) < 1e-6 and abs(SDW - (st.WALL_OUT - st.CURB_SIDE)) < 1e-6, \
    "the block's walks must be the café corner's (its corner part is reused)"
assert abs(AVR - (st.FAR_AV - st.CURB_AV)) < 1e-6 and abs(SDR - (st.CURB_SIDE - st.FAR_SIDE)) < 1e-6, \
    "the block's roadways must be the café corner's (its crosswalks are reused)"
CX, CZ = X + AVW, Z + SDW                       # near curb faces
FX, FZ = CX + AVR, CZ + SDR                     # far curb faces
REACH = SITE["reach"]                           # how far the roads run past the far curbs
WALK, CURB, GUTTER = st.WALK, 0.15, st.GUTTER
STOREY, FLOOR, PARAPET = 4.5, 3.05, 0.9        # masonry ground storey, floors above, parapet

TEX = st.TEX
MATERIALS = {k: st.MATERIALS[k] for k in ("sidewalk", "asphalt", "curb", "soil", "domes", "paint_white", "timber")}
MATERIALS.update({
    "fence": mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_wood(TEX, "fence", seed=251, tint=(0.40, 0.31, 0.21)))),
    "mass": mat((0.32, 0.30, 0.28), rough=0.9),
    "roof": mat((0.17, 0.17, 0.18), rough=0.95),
    "sash": mat((0.08, 0.16, 0.11), rough=0.6),
    "glass": mat((0.02, 0.025, 0.03), rough=0.25),
})
YARD_GROUND = {"paving": "sidewalk", "soil": "soil"}   # paved yards are concrete flags, like the walks
GROUND = ["sidewalk", "asphalt", "curb", "soil", "domes", "paint_white"]
_xray = {f"block_{m}": {"opacity": 0.12} for m in GROUND}
_ghost = {"block_mass": {"opacity": 0.15}, "block_roof": {"opacity": 0.15}}
LOOKS = [
    {"id": "lit", "label": "Lit"},
    {"id": "xray", "label": "X-ray", "materials": _xray},
    {"id": "ghost", "label": "Upper floors ghosted", "materials": _ghost},
    {"id": "xray_ghost", "label": "X-ray, upper floors ghosted", "materials": {**_xray, **_ghost}},
]
SCENES = [
    {"id": "city_block", "label": "City block", "file": "scenes/city_block.json",
     "note": "A whole block laid out by function: 25 lots, four streets, every pole, pit and cover where its job puts it"},
    {"id": "city_block_services", "label": "City block, services traced", "file": "scenes/city_block.json",
     "note": "The water, gas, power and sewer mains under the streets and each building's own services, glowing",
     "looks": {"block": "xray_ghost", "block_runs": "traced"}},
]


# --------------------------------------------------------------------------- what the data says
def rows():
    return [r for layer in DATA["layers"] for r in layer["rows"]]


def pit_holes():
    """A hole in the walk under each tree pit (the pit's soil sits 1 cm below the walk)."""
    out = []
    for r in rows():
        if r.get("part") == "tree_pit" and "at" in r:
            for x, _, z, yaw in r["at"]:
                hx, hz = (st.PIT[1] / 2, st.PIT[0] / 2) if round(yaw) % 180 == 0 else (st.PIT[0] / 2, st.PIT[1] / 2)
                out.append((x - hx, x + hx, z - hz, z + hz))
    return out


def mass_names():
    names = []
    for r in rows():
        for item in r.get("run", {}).get("parts", []):
            name = item["part"] if isinstance(item, dict) else item
            if name.startswith("mass_") and name not in names:
                names.append(name)
    return names


# --------------------------------------------------------------------------- the café corner, onto each corner
def to_block(sx, sz):
    """The café's frame to the block's, for the corner whose avenue curb lies toward sx (x) and side curb toward sz
    (z): a turn where sx * sz is 1, a mirror where it is -1."""
    return lambda x, z: (sx * (X + z - st.BLDG_Z), sz * (Z + st.WALL_OUT - x))


def onto(bm, sx, sz, build):
    """Builds a piece in the café's frame (three.js axes), then moves it onto the block's corner."""
    tmp = bmesh.new()
    build(tmp)
    f = to_block(sx, sz)
    for v in tmp.verts:            # Blender (x, y, z) is three.js (x, -z, y)
        nx, nz = f(v.co.x, -v.co.y)
        v.co = (nx, -nz, v.co.z)
    if sx * sz < 0:                # a mirror turns faces inside out: turn them back
        bmesh.ops.reverse_faces(tmp, faces=tmp.faces)
    me = bpy.data.meshes.new("corner_tmp")
    tmp.to_mesh(me)
    tmp.free()
    bm.from_mesh(me)
    bpy.data.meshes.remove(me)


def keep_paint(build, keep):
    """The paint off one of the café's road parts, kept where keep(centre) says (its crosswalk, its stop bar)."""
    def piece(bm):
        build(bm)
        drop = [f for f in bm.faces if f.material_index != _M["paint_white"] or not keep(f.calc_center_median())]
        bmesh.ops.delete(bm, geom=drop, context="FACES")
    return piece


def corner_fill(bm):
    """The road in the corner's cut beyond the curb return's gutter (the café's roads stop at the curb lines)."""
    cx, cz = st.ARC_C
    r = st.RETURN_R + GUTTER
    a0, a1 = math.acos((cx - st.CURB_SIDE) / r), math.asin((st.CURB_AV - cz) / r)
    q = bm.verts.new((st.CURB_SIDE, -st.CURB_AV, 0.0))
    arc = [bm.verts.new((cx - r * math.cos(a), -(cz + r * math.sin(a)), 0.0))
           for a in [a0 + (a1 - a0) * i / 12 for i in range(13)]]
    for a, b in zip(arc, arc[1:]):
        f = bm.faces.new((q, a, b))
        f.material_index = _M["asphalt"]
        f.normal_update()
        if f.normal.z < 0:
            f.normal_flip()


def p_corners(bm):
    # Blender y is -z (three.js): a face centre's three.js z is -c.y
    avenue_cross = keep_paint(st.p_road_avenue, lambda c: c.x < -1.0)
    avenue_stop = keep_paint(st.p_road_avenue, lambda c: -1.0 <= c.x < 1.0)
    side_cross = keep_paint(st.p_road_side, lambda c: -c.y > 1.5)
    side_stop = keep_paint(st.p_road_side, lambda c: -c.y <= 1.5)
    for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        for piece in (st.p_corner, corner_fill, avenue_cross, side_cross):
            onto(bm, sx, sz, piece)
        # traffic runs one way round the block, so each corner's stop bar is for the street arriving along it:
        # the avenue's where the corner is a turn of the café's, the side street's where it is a mirror
        onto(bm, sx, sz, avenue_stop if sx * sz > 0 else side_stop)


# --------------------------------------------------------------------------- walks and roads
def p_walks(bm):
    holes = pit_holes()
    for s in (-1, 1):
        # avenue walks (x = s * 45 .. s * 50.49), between the corners
        a, b = sorted((s * X, s * (CX - CURB)))
        st.slab(bm, a, b, -Z, Z, -0.1, WALK, "sidewalk", holes)
        B(bm, tuple(sorted((s * (CX - CURB), s * CX))), (-0.3, WALK), (-Z, Z), "curb")
        B(bm, tuple(sorted((s * CX, s * (CX + GUTTER)))), (-0.1, 0.004), (-Z, Z), "sidewalk")
        # side street walks (z = s * 30 .. s * 34.57)
        a, b = sorted((s * Z, s * (CZ - CURB)))
        st.slab(bm, -X, X, a, b, -0.1, WALK, "sidewalk", holes)
        B(bm, (-X, X), (-0.3, WALK), tuple(sorted((s * (CZ - CURB), s * CZ))), "curb")
        B(bm, (-X, X), (-0.1, 0.004), tuple(sorted((s * CZ, s * (CZ + GUTTER)))), "sidewalk")


def curb(bm, xs, zs):
    B(bm, tuple(sorted(xs)), (-0.3, WALK), tuple(sorted(zs)), "curb")


def p_roads(bm):
    ez, ex = FZ + REACH, FX + REACH
    for s in (-1, 1):
        # the avenues run on past both side streets; the intersections are theirs
        B(bm, tuple(sorted((s * CX, s * FX))), (-0.25, 0.0), (-ez, ez), "asphalt")
        # the side streets run between the avenues, and on past them a little
        for xs in ((-CX, CX), (-ex, -FX), (FX, ex)):
            B(bm, xs, (-0.25, 0.0), tuple(sorted((s * CZ, s * FZ))), "asphalt")
        # the avenues' dashed lane line, between the stop bars
        xl = s * (CX + st.LANES[2] - st.CURB_AV)
        z = -Z + 1.0
        while z < Z - 1.0:
            B(bm, (xl - 0.05, xl + 0.05), (0.0, 0.004), (z, min(z + 3.0, Z - 1.0)), "paint_white")
            z += 12.0
        # curbs this block doesn't own: the far sides, and the next blocks' beyond the side streets and avenues
        for zs in ((-ez, -FZ), (-CZ, CZ), (FZ, ez)):
            curb(bm, (s * FX, s * (FX + CURB)), zs)
        for zs in ((-ez, -FZ), (FZ, ez)):
            curb(bm, (s * CX, s * (CX - CURB)), zs)
        for xs in ((-ex, -FX), (-CX, CX), (FX, ex)):
            curb(bm, xs, (s * FZ, s * (FZ + CURB)))
        for xs in ((-ex, -FX), (FX, ex)):
            curb(bm, xs, (s * CZ, s * (CZ - CURB)))
        # the walks across the street, plain (the blocks over there aren't laid out)
        B(bm, tuple(sorted((s * (FX + CURB), s * (FX + AVW)))), (-0.1, WALK), (-CZ, CZ), "sidewalk")
        B(bm, (-CX, CX), (-0.1, WALK), tuple(sorted((s * (FZ + CURB), s * (FZ + SDW)))), "sidewalk")


# --------------------------------------------------------------------------- yards
def fence(bm, a, b, h):
    """A board fence along an axis-aligned line: posts every 2.4 m or less, two rails, boards to the top."""
    (x0, z0), (x1, z1) = a, b
    L = math.hypot(x1 - x0, z1 - z0)
    ux, uz = (x1 - x0) / L, (z1 - z0) / L
    y0 = SITE["yard_y"]
    inset = 0.03                                 # off the walls it runs to, so no face is shared
    n = max(1, math.ceil((L - 2 * inset) / 2.4))
    for i in range(n + 1):
        t = inset + (L - 2 * inset) * i / n
        cx, cz = x0 + ux * t, z0 + uz * t
        B(bm, (cx - 0.045, cx + 0.045), (y0, y0 + h), (cz - 0.045, cz + 0.045), "timber")

    def strip(off, w, ys, m):
        xa, xb = x0 + ux * inset, x1 - ux * inset
        za, zb = z0 + uz * inset, z1 - uz * inset
        if abs(ux) > 0.5:
            B(bm, (min(xa, xb), max(xa, xb)), ys, (z0 + off - w / 2, z0 + off + w / 2), m)
        else:
            B(bm, (x0 + off - w / 2, x0 + off + w / 2), ys, (min(za, zb), max(za, zb)), m)
    for y in (0.35, h - 0.35):
        strip(0.065, 0.04, (y0 + y - 0.045, y0 + y + 0.045), "timber")
    strip(0.1, 0.02, (y0 + 0.05, y0 + h), "fence")


def p_yards(bm):
    y = SITE["yard_y"]
    for yd in SITE["yards"]:
        x0, z0, x1, z1 = yd["rect"]
        B(bm, (x0 + 0.005, x1 - 0.005), (0.0, y), (z0 + 0.005, z1 - 0.005), YARD_GROUND[yd["ground"]])
    for f in SITE["fences"]:
        fence(bm, f["line"][0], f["line"][1], f["h"])


# --------------------------------------------------------------------------- side windows
def p_sash(bm):
    """A double-hung sash window for the masonry kit's storey window bay, in the bay's frame (the bay brings the
    stone sill and lintel): painted frame one brick in from the face, a meeting rail, dark glass."""
    x, y0, y1 = 0.75, 1.05, 3.375                  # the bay's opening: 1.5 m wide, from 1.05 m to 3.375 m
    mid = (y0 + y1) / 2
    for xs in ((-x, -x + 0.07), (x - 0.07, x)):
        B(bm, xs, (y0, y1), (-0.04, 0.04), "sash")
    B(bm, (-x, x), (y1 - 0.08, y1), (-0.04, 0.04), "sash")
    B(bm, (-x, x), (y0, y0 + 0.08), (-0.04, 0.04), "sash")
    B(bm, (-x + 0.07, x - 0.07), (mid - 0.035, mid + 0.035), (-0.02, 0.03), "sash")
    for ys in ((y0 + 0.08, mid - 0.035), (mid + 0.035, y1 - 0.08)):
        B(bm, (-x + 0.07, x - 0.07), ys, (-0.005, 0.005), "glass")


# --------------------------------------------------------------------------- the floors above, as masses
MASS = re.compile(r"mass_(\d+)_(\d+)_(\d+)(?:_([lr]))?$")


def p_mass(name):
    w, d, storeys, side = MASS.match(name).groups()
    w, d, storeys = int(w) / 1000, int(d) / 1000, int(storeys)
    top = STOREY + FLOOR * (storeys - 1)

    def build(bm):
        B(bm, (-w / 2, w / 2), (STOREY, top), (-d / 2, d / 2), "mass")
        lx = -w / 2 + (0.25 if side == "l" else 0.0)
        rx = w / 2 - (0.25 if side == "r" else 0.0)
        B(bm, (lx, rx), (0.0, STOREY), (-d / 2, d / 2 - 0.25), "mass")          # behind the ground storey's wall
        t = 0.3                                                                  # the parapet round the roof
        for xs, zs in (((-w / 2, w / 2), (d / 2 - t, d / 2)), ((-w / 2, w / 2), (-d / 2, -d / 2 + t)),
                       ((-w / 2, -w / 2 + t), (-d / 2 + t, d / 2 - t)), ((w / 2 - t, w / 2), (-d / 2 + t, d / 2 - t))):
            B(bm, xs, (top, top + PARAPET), zs, "mass")
        B(bm, (-w / 2 + t, w / 2 - t), (top, top + 0.03), (-d / 2 + t, d / 2 - t), "roof")
    return build


# =========================================================================== parts
PLACE = {"place_frame": True, "recenter": True, "bevel": 0}
PARTS = [
    ("walks", "Sidewalks", "ground", p_walks, PLACE),
    ("corners", "Corners, ramps and crosswalks", "ground", p_corners, PLACE),
    ("roads", "Roadways", "ground", p_roads, PLACE),
    ("yards", "Rear yards and fences", "yards", p_yards, PLACE),
    ("sash", "Sash window (storey window bay)", "windows", p_sash, {"recenter": False, "bevel": 0}),
]
for name in mass_names():
    w, d, storeys, side = MASS.match(name).groups()
    label = f"Upper floors, {int(w) / 1000:g} m lot, {storeys} storeys" + {"l": ", corner (left)", "r": ", corner (right)"}.get(side, "")
    PARTS.append((name, label, "masses", p_mass(name), {"recenter": True, "bevel": 0}))

if __name__ == "__main__":
    run("block", "City block", MATERIALS, PARTS, fmt="gltf", uv="cube", image_format="JPEG", crease=50,
        extra={"looks": LOOKS, "scenes": SCENES,
               "place": {"frame": "the city block's: x east, y up from the road, z south, origin at the middle of the "
                                  "block (building lines x = +-45, z = +-30)",
                         "data": "tools/data/city_block.json", "sidewalk": WALK},
               "notes": {"sash": "in the masonry storey window bay's frame: attach it to the bay with no offset",
                   "masses": "mass_<width mm>_<depth mm>_<storeys>[_l|_r]: the floors above a lot's masonry ground "
                                   "storey, front on the building line; _l and _r set the lower box back from a "
                                   "corner lot's side wall too"}})
