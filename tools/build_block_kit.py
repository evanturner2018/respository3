"""Build the city block kit with Blender's Python module (pip install bpy).

Run:  python3 tools/build_block_kit.py            (--no-thumbs to skip renders, --only <part> ... for some)
Writes site/kit/block/: <part>.gltf + .bin per part, the shared tiling textures in textures/, thumbs/ and kit.json.

The ground, yards and upper floors of the city block that tools/data/city_block.json lays out, in its frame: x east,
y up from the road, z south, origin at the middle of the block. The kit reads that data:
  site          the building lines, sidewalk and roadway widths, the yards and their fences
  tree pits     every row of tree_pit parts: the walk gets a hole under each pit (rebuild after moving one)
  catch basins  every row of catch_basin parts: the gutter and the road get a hole under each grate
  masses        every mass_<width mm>_<depth mm>_<storeys>[_l|_r] part the rows use
The streets are the street kit's café corner (tools/build_street_kit.py), so the two places match: the same walk and
roadway widths, crowns and materials, and its corner, built by its own p_corner with the crosswalks and stop bar off
its own road parts, turned or mirrored onto each corner of the block. The roads are crowned as the café's are (road_y
below is its road_y on all four streets): the avenues' crowns run through the intersections, the side streets' fade
out before them, and the gutters and markings follow. The walks, corners and paved yards are the street kit's paving
composites (tools/data/paving.json): flags along each building's frontage (read from the place's wall runs), cut round
the tree pits, and granite curb stones from one curb return to the next; the walks across the streets are flags too.
Ground parts are modelled in the block's frame and carry pivot_at. The sash fills the masonry storey window bay's opening, in the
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
import paving_layout as pl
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
WALK, CURB, GUTTER = st.WALK, st.CURB_W, st.GUTTER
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


def holes_under(part, size):
    """A hole under each of a part's records, in the walk or the road: size is (along the part's x, along its z)."""
    out = []
    for r in rows():
        if r.get("part") == part and "at" in r:
            for x, _, z, yaw in r["at"]:
                hx, hz = (size[0] / 2, size[1] / 2) if round(yaw) % 180 == 0 else (size[1] / 2, size[0] / 2)
                out.append((x - hx, x + hx, z - hz, z + hz))
    return out


def pit_holes():
    """A hole in the walk under each tree pit (the pit's soil sits 1 cm below the walk)."""
    return holes_under("tree_pit", (st.PIT[1], st.PIT[0]))


def basin_holes():
    """A hole in the gutter and the road under each catch basin's grate (along the curb, out from it)."""
    return holes_under("catch_basin", st.BASIN)


def mass_names():
    names = []
    for r in rows():
        for item in r.get("run", {}).get("parts", []):
            name = item["part"] if isinstance(item, dict) else item
            if name.startswith("mass_") and name not in names:
                names.append(name)
    return names


# --------------------------------------------------------------------------- the café corner, onto each corner
CORNERS = ((-1, -1), (1, -1), (1, 1), (-1, 1))      # north-west, north-east, south-east, south-west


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


def road_y(x, z):
    """How far the road at (x, z) stands above its gutters: the café corner's crowns on every street. The avenues'
    run through the intersections; the side streets' fade out over st.TAPER before each avenue."""
    ax, az = abs(x), abs(z)
    if CX <= ax <= FX:
        return st.crown(ax, CX, FX, st.CROWN_AV)
    if CZ <= az <= FZ:
        fade = CX - ax if ax < CX else ax - FX
        return st.crown(az, CZ, FZ, st.CROWN_SIDE) * min(1.0, fade / st.TAPER)
    return 0.0


def _same_crowns():
    """road_y is the café's st.road_y, wherever the café's corner reaches, on every corner."""
    for sx, sz in CORNERS:
        f = to_block(sx, sz)
        for cx in st.every(st.FAR_SIDE - 1.0, st.WALL_OUT, 0.37):
            for cz in st.every(st.BLDG_Z, st.FAR_AV, 0.37):
                bx, bz = f(cx, cz)
                assert abs(road_y(bx, bz) - st.road_y(cx, cz)) < 1e-9, (sx, sz, cx, cz)


def paint(bm, x0, x1, z0, z1):
    """A road marking 4 mm proud of the crowned road under it (the street kit's paint, on the block's roads)."""
    st.slab(bm, x0, x1, z0, z1, 0.0, 0.004, "paint_white", lift=road_y, cuts=(st.every(x0, x1), st.every(z0, z1)))


def keep_paint(build, keep):
    """The paint off one of the café's road parts, kept where keep(centre) says (its crosswalk, its stop bar)."""
    def piece(bm):
        build(bm)
        drop = [f for f in bm.faces if f.material_index != _M["paint_white"] or not keep(f.calc_center_median())]
        bmesh.ops.delete(bm, geom=drop, context="FACES")
    return piece


def return_square(bm):
    """The road in the curb return's square, under the corner's cut (the café's side road part fills it; the block's
    roads stop at the curb lines)."""
    st.slab(bm, st.CURB_SIDE, st.CURB_SIDE + st.RETURN_R, st.CURB_AV - st.RETURN_R, st.CURB_AV, -0.25, 0.0, "asphalt")


def p_corners(bm):
    # in the café's frame: the avenue's crosswalk ends at x = XW_AV[1] and its stop bar comes after; the side street's
    # crosswalk starts at z = XW_SIDE[0] and its stop bar comes before. Blender y is -z: a face centre's z is -c.y
    xa, zs = st.XW_AV[1] + 0.1, st.XW_SIDE[0] - 0.1
    avenue_cross = keep_paint(st.p_road_avenue, lambda c: c.x < xa)
    avenue_stop = keep_paint(st.p_road_avenue, lambda c: xa <= c.x < st.XW_AV[1] + st.STOP_GAP + 1.0)
    side_cross = keep_paint(st.p_road_side, lambda c: -c.y > zs)
    side_stop = keep_paint(st.p_road_side, lambda c: -c.y <= zs)
    for sx, sz in CORNERS:
        for piece in (st.p_corner, return_square, avenue_cross, side_cross):
            onto(bm, sx, sz, piece)
        # traffic runs one way round the block, so each corner's stop bar is for the street arriving along it:
        # the avenue's where the corner is a turn of the café's, the side street's where it is a mirror
        onto(bm, sx, sz, avenue_stop if sx * sz > 0 else side_stop)
    st.paving_uvs(bm)


# --------------------------------------------------------------------------- walks and roads
def walk_runs():
    """The block's four walks (paving_layout.walk): flags along each building's frontage, cut round the tree pits;
    and their curbs, from one corner's curb return to the next. Each run: its layout, to_xz(u, v) (u along the walk,
    v out from the building line), its curb run, the curb line's to_xz(t), and the way out to the road."""
    pits, runs = pit_holes(), []
    for s, name in ((-1, "west"), (1, "east")):                 # u = z
        holes = [(z0, z1, *sorted((s * x0 - X, s * x1 - X))) for x0, x1, z0, z1 in pits]
        lay = pl.walk(st.PAVING, -Z, Z, 0.0, AVW - CURB, ends=pl.frontage_ends(DATA, 2, s * X), holes=holes,
                      name=f"walks/{name}")
        curb = pl.curb_run(st.PAVING, -(CZ - st.RETURN_R), CZ - st.RETURN_R, name=f"walks/{name}")
        runs.append((lay, lambda u, v, s=s: (s * (X + v), u), curb, lambda t, s=s: (s * CX, t), (s, 0.0)))
    for s, name in ((-1, "north"), (1, "south")):               # u = x
        holes = [(x0, x1, *sorted((s * z0 - Z, s * z1 - Z))) for x0, x1, z0, z1 in pits]
        lay = pl.walk(st.PAVING, -X, X, 0.0, SDW - CURB, ends=pl.frontage_ends(DATA, 0, s * Z), holes=holes,
                      name=f"walks/{name}")
        curb = pl.curb_run(st.PAVING, -(CX - st.RETURN_R), CX - st.RETURN_R, name=f"walks/{name}")
        runs.append((lay, lambda u, v, s=s: (u, s * (Z + v)), curb, lambda t, s=s: (t, s * CZ), (0.0, s)))
    return runs


def across_runs():
    """The walks across the streets: flags, with no frontages or pits (the blocks over there aren't laid out)."""
    runs = []
    for s, name in ((-1, "west"), (1, "east")):
        runs.append((pl.walk(st.PAVING, -CZ, CZ, 0.0, AVW - CURB, name=f"walks/across_{name}"),
                     lambda u, v, s=s: (s * (FX + AVW - v), u)))
    for s, name in ((-1, "north"), (1, "south")):
        runs.append((pl.walk(st.PAVING, -CX, CX, 0.0, SDW - CURB, name=f"walks/across_{name}"),
                     lambda u, v, s=s: (u, s * (FZ + SDW - v))))
    return runs


def road_curbs():
    """The curbs this block doesn't own: the far sides of its streets, and the next blocks' beyond the side streets
    and avenues. Each: its curb run, the curb line's to_xz(t), and the way out to the road."""
    ez, ex = FZ + REACH, FX + REACH
    out = []
    for s in (-1, 1):
        for zs in ((-ez, -FZ), (-CZ, CZ), (FZ, ez)):
            out.append((zs, lambda t, s=s: (s * FX, t), (-s, 0.0)))
        for zs in ((-ez, -FZ), (FZ, ez)):
            out.append((zs, lambda t, s=s: (s * CX, t), (s, 0.0)))
        for xs in ((-ex, -FX), (-CX, CX), (FX, ex)):
            out.append((xs, lambda t, s=s: (t, s * FZ), (0.0, -s)))
        for xs in ((-ex, -FX), (FX, ex)):
            out.append((xs, lambda t, s=s: (t, s * CZ), (0.0, s)))
    return [(pl.curb_run(st.PAVING, *ab, name=f"roads/curb{i}"), at, o) for i, (ab, at, o) in enumerate(out)]


WALKS, ACROSS, ROAD_CURBS = walk_runs(), across_runs(), road_curbs()


def p_walks(bm):
    basins = basin_holes()
    for lay, to_xz, curb, along, out in WALKS:
        st.lay_walk(bm, lay, to_xz)
        st.lay_curb(bm, curb, along, out)
    for lay, to_xz in ACROSS:
        st.lay_walk(bm, lay, to_xz)
    for s in (-1, 1):       # the gutters, which follow the roads' crowns
        st.slab(bm, s * CX, s * (CX + GUTTER), -Z, Z, -0.1, 0.004, "sidewalk", basins, lift=road_y)
        st.slab(bm, -X, X, s * CZ, s * (CZ + GUTTER), -0.1, 0.004, "sidewalk", basins, lift=road_y)
    st.paving_uvs(bm)


def p_roads(bm):
    ez, ex = FZ + REACH, FX + REACH
    basins = basin_holes()
    fade = st.every(CX - st.TAPER, CX) + st.every(FX, FX + st.TAPER)      # where the side streets' crowns fade out
    fade += [-v for v in fade]
    for s in (-1, 1):
        # the avenues run on past both side streets, crowned all the way: the intersections are theirs
        xs = sorted((s * CX, s * FX))
        st.slab(bm, *xs, -ez, ez, -0.25, 0.0, "asphalt", basins, lift=road_y, cuts=(st.every(*xs), ()))
        # the side streets run between the avenues, and on past them a little
        side = sorted((s * CZ, s * FZ))
        for x0, x1 in ((-CX, CX), (-ex, -FX), (FX, ex)):
            st.slab(bm, x0, x1, *side, -0.25, 0.0, "asphalt", basins, lift=road_y, cuts=(fade, st.every(*side)))
        # the dashed line between the avenue's travel lanes: the café's 3 m dashes and 9 m gaps, from 3 m past the stop
        # bar at the end traffic runs to (north on the west avenue, south on the east), along the block
        xl = s * (CX + st.LANES[2] - st.CURB_AV)
        first = Z + st.WALL_OUT - (st.XW_AV[1] + st.STOP_GAP + 0.6 + 3.0)     # the café's first dash, turned
        d = first
        while d - 3.0 >= -first:
            paint(bm, xl - 0.05, xl + 0.05, *sorted((s * d, s * (d - 3.0))))
            d -= 12.0
    for run, at, out in ROAD_CURBS:
        st.lay_curb(bm, run, at, out)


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


# paved yards are concrete flags, like the walks (u = x, v = z, no frontages)
YARDS = {i: pl.walk(st.PAVING, x0 + 0.005, x1 - 0.005, z0 + 0.005, z1 - 0.005, name=f"yards/{i}")
         for i, (x0, z0, x1, z1) in enumerate(yd["rect"] for yd in SITE["yards"]) if SITE["yards"][i]["ground"] == "paving"}


def p_yards(bm):
    y = SITE["yard_y"]
    for i, yd in enumerate(SITE["yards"]):
        x0, z0, x1, z1 = yd["rect"]
        if i in YARDS:
            st.lay_walk(bm, YARDS[i], lambda u, v: (u, v), y1=y)
        else:
            B(bm, (x0 + 0.005, x1 - 0.005), (0.0, y), (z0 + 0.005, z1 - 0.005), "soil")
    for f in SITE["fences"]:
        fence(bm, f["line"][0], f["line"][1], f["h"])
    st.paving_uvs(bm)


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
PAVED = dict(PLACE, uv="own")          # paved parts write their flags' UVs (st.paving_uvs projects the rest)
PARTS = [
    ("walks", "Sidewalks", "ground", p_walks, PAVED),
    ("corners", "Corners, ramps and crosswalks", "ground", p_corners, PAVED),
    ("roads", "Roadways", "ground", p_roads, PLACE),
    ("yards", "Rear yards and fences", "yards", p_yards, PAVED),
    ("sash", "Sash window (storey window bay)", "windows", p_sash, {"recenter": False, "bevel": 0}),
]
for name in mass_names():
    w, d, storeys, side = MASS.match(name).groups()
    label = f"Upper floors, {int(w) / 1000:g} m lot, {storeys} storeys" + {"l": ", corner (left)", "r": ", corner (right)"}.get(side, "")
    PARTS.append((name, label, "masses", p_mass(name), {"recenter": True, "bevel": 0}))

if __name__ == "__main__":
    _same_crowns()
    run("block", "City block", MATERIALS, PARTS, fmt="gltf", uv="cube", image_format="JPEG", crease=50,
        extra={"looks": LOOKS, "scenes": SCENES, "paving": "the street kit's (tools/data/paving.json)",
               "composites": {
                   "walks": st.paving_entry([w[0] for w in WALKS] + [a[0] for a in ACROSS], [w[2] for w in WALKS]),
                   "corners": st.paving_entry(corner=st.CORNER, of="corners/<nw|ne|se|sw>/: the street kit's corner, "
                                              "turned or mirrored onto each corner of the block"),
                   "roads": st.paving_entry(curbs=[c[0] for c in ROAD_CURBS]),
                   "yards": st.paving_entry(list(YARDS.values()))},
               "place": {"frame": "the city block's: x east, y up from the road, z south, origin at the middle of the "
                                  "block (building lines x = +-45, z = +-30)",
                         "data": "tools/data/city_block.json", "sidewalk": WALK},
               "notes": {"sash": "in the masonry storey window bay's frame: attach it to the bay with no offset",
                   "masses": "mass_<width mm>_<depth mm>_<storeys>[_l|_r]: the floors above a lot's masonry ground "
                                   "storey, front on the building line; _l and _r set the lower box back from a "
                                   "corner lot's side wall too"}})
