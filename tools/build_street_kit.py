"""Build the street corner kit with Blender's Python module (pip install bpy).

Run:  python3 tools/build_street_kit.py            (--no-thumbs to skip renders, --only <part> ... for some)
Writes site/kit/street/: <part>.gltf + .bin per part, the shared tiling textures in textures/, thumbs/ and kit.json.

The street corner in front of the café (tools/build_cafe_kit.py): sidewalks, the corner with its ramps, the avenue
and the side street, a water-service dig in the avenue's parking lane, street furniture, a work zone and the
neighbours' shopfronts. Spec: project file clutter/Street kit spec.md. The neighbours' brick fronts are the masonry
kit's front bays; the shopfront parts here fit and dress their openings, read from the same bays.

Ground parts (sidewalks, corner, roads, trench, hose) are modelled in the café's frame and carry pivot_at, the
spot they sit at. The sidewalks and the corner are composites (DESIGN.md §9): concrete flags and granite curb stones
from tools/data/paving.json, laid by tools/paving_layout.py (flags along each building's frontage, the corner its own
pour with a cast ramp each side), listed in kit.json's composites; the flag and the curb stone are parts too. Frame: x east along the avenue (x = 0 is the café's side wall inner face, -0.33 its outer face),
y up from the road surface, z south toward the avenue (the building line is z = 0.1). The avenue is one-way
westbound, the side street one-way southbound. Props have their pivot at the bottom centre, front +z.

Looks: Lit (as built), Power off (every street light and signal dark), X-ray (paving, curb and soil at 0.12
opacity, so the buried mains and services show), and X-ray with the power off.
"""
import json
import math
import os
import random
import tempfile

import masonry_layout as ml
import paving_layout as pl
import textures as tx
from kitlib import B, Bc, Cx, Cy, Cz, Lathe, Lump, Matrix, R, Ring, Tube, V, Vector, box, cyl, flat, glyphs, mat, run, rz, weld

TEX = tempfile.mkdtemp(prefix="street_tex_")

# --------------------------------------------------------------------------- the plan (metres, café frame)
FT = 0.3048
WALL_OUT = -0.33        # café side wall outer face (building line on the side street)
BLDG_Z = 0.1            # building line on the avenue
WALK = 0.15             # sidewalk top
PARK, LANE = 8 * FT, 10 * FT                 # parking and travel lanes (NACTO: 7-9 ft parking, 10 ft travel)
CURB_AV = BLDG_Z + 12 * FT                   # avenue curb face (z): a 12 ft sidewalk
CURB_SIDE = WALL_OUT - 10 * FT               # side street curb face (x): a 10 ft sidewalk
GUTTER = 0.3
FAR_AV = CURB_AV + PARK + 2 * LANE           # far curb of the avenue: 28 ft, parking on the café side only
FAR_SIDE = CURB_SIDE - 2 * PARK - LANE       # far edge of the side street: 26 ft, parking both sides
EAST, NORTH = 46.0, -28.0
RETURN_R = 3.0          # curb return radius at the corner
PIT = (4 * FT, 10 * FT)                      # tree pit, z by x: 4 x 10 ft on a 12 ft walk
PIT_Z = CURB_AV - 0.28 - PIT[0] / 2          # pits touch the curb's back
PIT_X = (10.5, 18.5, 26.5, 34.5, 42.5)
CELLAR_HOLE = (-1.65, -0.45, -17.5, -16.1)   # x0, x1, z0, z1
TRENCH = (6.0, 7.3, CURB_AV + 0.16, CURB_AV + 2.01)   # x0, x1, z0, z1: the dig, in the parking lane
TRENCH_BOT = -2.0
LANES = (CURB_AV, CURB_AV + PARK, CURB_AV + PARK + LANE, FAR_AV, FAR_AV)   # parking, travel, travel, parking (z)
SIDE_LANE = (CURB_SIDE - PARK - LANE, CURB_SIDE - PARK)                    # the side street's travel lane (x)
XW_AV = (WALL_OUT - 3.66, WALL_OUT - 0.66)   # the crosswalk across the avenue (x), 10 ft, leaving the corner
                                             # signal pole room by the building line
XW_SIDE = (CURB_AV - 3.4, CURB_AV - 0.4)     # the crosswalk across the side street (z)
STOP_GAP = 1.2                               # stop bars 4 ft before the crosswalk (MUTCD 2009 §3B.16)
# Crowns (LA's cross-section standard: C = 0.006 W + 0.10 ft), parabolic, highest on the centreline and level with
# the gutters at the curbs. The avenue's runs through the intersection; the side street's fades out over TAPER
# before it meets the avenue's edge.
CROWN_AV = (0.006 * 28 + 0.10) * FT
CROWN_SIDE = (0.006 * 26 + 0.10) * FT
TAPER = 4.0
# Curb inlets (catch basins): each grate's centre, in the gutter by its street's stop bar, reaching upstream of it
BASIN = (0.9, 0.6)                           # grate along the curb, out from it
BASINS = ((XW_AV[1] + STOP_GAP + 0.7, CURB_AV + 0.015 + BASIN[1] / 2, "avenue"),
          (CURB_SIDE - 0.015 - BASIN[1] / 2, XW_SIDE[0] - STOP_GAP - 0.7, "side"))


def crown(t, a, b, c):
    """A parabolic crown c high over the cross-section a..b, at t: 0 at both gutters."""
    if not a <= t <= b:
        return 0.0
    u = (2 * t - a - b) / (b - a)
    return c * (1 - u * u)


def road_y(x, z):
    """How far the road surface at (x, z) stands above its gutters' level (read from the plan on every call)."""
    if CURB_AV <= z <= FAR_AV:
        return crown(z, CURB_AV, FAR_AV, CROWN_AV)
    if FAR_SIDE <= x <= CURB_SIDE and z < CURB_AV:
        return crown(x, FAR_SIDE, CURB_SIDE, CROWN_SIDE) * min(1.0, (CURB_AV - z) / TAPER)
    return 0.0


def every(a, b, step=0.5):
    """Cut positions dividing a..b into equal pieces at most step long, ends included."""
    n = max(1, math.ceil(abs(b - a) / step - 1e-9))
    return [a + (b - a) * i / n for i in range(n + 1)]


def basin_holes():
    """The catch basins' grates as holes (x0, x1, z0, z1) for the gutters and roads they sit in."""
    out = []
    for x, z, street in BASINS:
        a, d = (BASIN[0] / 2, BASIN[1] / 2) if street == "avenue" else (BASIN[1] / 2, BASIN[0] / 2)
        out.append((x - a, x + a, z - d, z + d))
    return out


# --------------------------------------------------------------------------- materials
MATERIALS = {
    # tiling, at their real sizes (tile = metres per texture repeat)
    "sidewalk":       mat((1, 1, 1), rough=1.0, tile=1.524, **tx.make_flag(TEX, "sidewalk")),
    "asphalt":        mat((1, 1, 1), rough=1.0, tile=3.0, **tx.make_asphalt(TEX, "asphalt")),
    "curb":           mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_granite(TEX, "curb"))),
    "soil":           mat((1, 1, 1), rough=1.0, tile=1.5, **tx.make_soil(TEX, "soil")),
    "mud":            mat((1, 1, 1), rough=1.0, tile=1.5, **flat(tx.make_soil(TEX, "mud", seed=205, wet=1.0))),
    "domes":          mat((1, 1, 1), rough=1.0, tile=0.1, **tx.make_domes(TEX)),
    "rust":           mat((1, 1, 1), metal=0.6, rough=1.0, tile=0.8, **tx.make_rust(TEX)),
    "diamond":        mat((1, 1, 1), metal=0.85, rough=1.0, tile=0.12, **tx.make_diamond_plate(TEX)),
    "steel":          mat((1, 1, 1), metal=0.85, rough=1.0, tile=0.8, **flat(tx.make_metal(TEX, "steel"))),
    "gate":           mat((1, 1, 1), metal=0.7, rough=1.0, tile=0.6, **tx.make_gate(TEX)),
    "plywood":        mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_wood(TEX, "plywood", seed=241, tint=(0.55, 0.42, 0.26)))),
    "timber":         mat((1, 1, 1), rough=1.0, tile=0.8, **flat(tx.make_wood(TEX, "timber", seed=243, tint=(0.36, 0.26, 0.15)))),
    # plain
    "paint_white":    mat((0.85, 0.85, 0.82), rough=0.6),
    "paint_yellow":   mat((0.85, 0.62, 0.06), rough=0.55),
    "orange":         mat((0.95, 0.30, 0.02), rough=0.45),
    "reflective":     mat((0.95, 0.95, 0.95), metal=0.3, rough=0.2),
    "black":          mat((0.03, 0.03, 0.035), rough=0.5),
    "pole":           mat((0.36, 0.37, 0.38), metal=0.5, rough=0.5),
    "castiron":       mat((0.06, 0.06, 0.06), metal=0.6, rough=0.6),
    "galv":           mat((0.62, 0.63, 0.64), metal=0.9, rough=0.35),
    "aluminium":      mat((0.78, 0.79, 0.80), metal=0.95, rough=0.3),
    "hydrant":        mat((0.62, 0.62, 0.60), metal=0.5, rough=0.45),
    "hydrant_cap":    mat((0.55, 0.06, 0.04), rough=0.5),
    "green":          mat((0.05, 0.22, 0.12), metal=0.2, rough=0.45),
    "sign_white":     mat((0.90, 0.90, 0.88), rough=0.4),
    "sign_red":       mat((0.70, 0.05, 0.04), rough=0.4),
    "sign_green":     mat((0.05, 0.36, 0.18), rough=0.4),
    "signal_yellow":  mat((0.80, 0.62, 0.08), metal=0.2, rough=0.45),
    "plastic_yellow": mat((0.88, 0.70, 0.08), rough=0.45),
    "plastic_blue":   mat((0.08, 0.22, 0.45), rough=0.45),
    "red":            mat((0.55, 0.07, 0.05), rough=0.45),
    "paint_green":    mat((0.10, 0.22, 0.13), metal=0.3, rough=0.55),
    "glass":          mat((1, 1, 1), rough=1.0, alpha=0.35, tile=1.7, **flat(tx.make_glass(TEX, seed=307))),
    "screen":         mat((0.04, 0.06, 0.07), rough=0.15),
    "water":          mat((0.05, 0.06, 0.04), rough=0.02, alpha=0.85),
    "hose":           mat((0.12, 0.25, 0.55), rough=0.55),
    "hose_black":     mat((0.04, 0.04, 0.04), rough=0.6),
    # powered: these go dark with the "Power off" look
    "glow_lamp":      mat((1.0, 0.82, 0.55), rough=0.3, emit=(1.0, 0.70, 0.40), strength=2.0),
    "glow_red":       mat((1.0, 0.10, 0.05), rough=0.3, emit=(1.0, 0.06, 0.02), strength=1.8),
    "glow_amber":     mat((1.0, 0.55, 0.05), rough=0.3, emit=(1.0, 0.45, 0.02), strength=1.8),
    "glow_green":     mat((0.30, 1.0, 0.60), rough=0.3, emit=(0.10, 1.0, 0.50), strength=1.8),
}

GROUND = ["sidewalk", "asphalt", "curb", "soil", "mud", "domes"]
_dark = {"street_glow_*": {"emissiveIntensity": 0}}
_xray = {f"street_{m}": {"opacity": 0.12} for m in GROUND}
LOOKS = [
    {"id": "lit", "label": "Lit"},
    {"id": "dark", "label": "Power off", "materials": _dark},
    {"id": "xray", "label": "X-ray", "materials": _xray},
    {"id": "xray_dark", "label": "X-ray, power off", "materials": {**_xray, **_dark}},
]


# --------------------------------------------------------------------------- helpers in three.js axes
# (the café kit's helpers: x right, y up, z toward the viewer = the part's front; V() turns a point into Blender's)
def quad(bm, pts, m):
    """One face through points given in three.js axes (counter-clockwise seen from where it should face)."""
    from kitlib import _M
    f = bm.faces.new([bm.verts.new(V(p)) for p in pts])
    f.material_index = _M[m]
    return f


def ribbon(bm, pts, w, h, m, segs=10):
    """A flattened tube (lay-flat hose) along a polyline: elliptical, w wide and h thick, lying flat."""
    from kitlib import _M
    P = [Vector(p) for p in pts]
    rings = []
    for i, p in enumerate(P):
        t = (P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)]).normalized()
        up = Vector((0, 1, 0))
        side = t.cross(up)
        if side.length < 1e-4:
            side = Vector((1, 0, 0))
        side.normalize()
        nrm = side.cross(t).normalized()
        rings.append([bm.verts.new(V(p + side * (w / 2) * math.cos(a) + nrm * (h / 2) * math.sin(a)))
                      for a in [2 * math.pi * k / segs for k in range(segs)]])
    faces = []
    for a, b in zip(rings, rings[1:]):
        for k in range(segs):
            faces.append(bm.faces.new((a[k], a[(k + 1) % segs], b[(k + 1) % segs], b[k])))
    faces.append(bm.faces.new(list(reversed(rings[0]))))
    faces.append(bm.faces.new(rings[-1]))
    import bmesh
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    for f in faces:
        f.material_index = _M[m]


def slab(bm, x0, x1, z0, z1, y0, y1, m, holes=(), lift=None, cuts=((), ())):
    """A slab with rectangular holes, as one welded mesh: blocks on a grid cut at every hole edge and at the extra
    cuts (xs, zs) inside it (so the top has no seam lines where blocks meet), the blocks in a hole left out.
    lift(x, z) raises the top surface there (a road's crown); the cuts let it follow the curve."""
    x0, x1, z0, z1 = min(x0, x1), max(x0, x1), min(z0, z1), max(z0, z1)
    hs = [(max(a, x0), min(b, x1), max(c, z0), min(d, z1)) for a, b, c, d in holes]
    hs = [h for h in hs if h[0] < h[1] and h[2] < h[3]]
    xs = sorted({x0, x1, *(v for h in hs for v in h[:2]), *(v for v in cuts[0] if x0 < v < x1)})
    zs = sorted({z0, z1, *(v for h in hs for v in h[2:]), *(v for v in cuts[1] if z0 < v < z1)})
    xs = [v for i, v in enumerate(xs) if i == 0 or v - xs[i - 1] > 1e-4]
    zs = [v for i, v in enumerate(zs) if i == 0 or v - zs[i - 1] > 1e-4]
    verts = []
    for a, b in zip(xs, xs[1:]):
        for c, d in zip(zs, zs[1:]):
            if not any(h[0] < (a + b) / 2 < h[1] and h[2] < (c + d) / 2 < h[3] for h in hs):
                verts += B(bm, (a, b), (y0, y1), (c, d), m)
    weld(bm, verts)
    if lift:
        for v in {v for v in verts if v.is_valid}:
            if v.co.z > y0 + 1e-6:                        # Blender axes: x, -z, y
                v.co.z += lift(v.co.x, -v.co.y)


def paint(bm, x0, x1, z0, z1, m="paint_white"):
    """A road marking, 4 mm proud of the crowned road under it."""
    slab(bm, x0, x1, z0, z1, 0.0, 0.004, m, lift=road_y, cuts=(every(x0, x1), every(z0, z1)))


# =========================================================================== paving (tools/paving_layout.py)
# The walks and the corner are composites (DESIGN.md §9 Composite parts): concrete flags and granite curb stones from
# tools/data/paving.json, laid by tools/paving_layout.py's rules. Each flag is its own piece, its top edge chamfered
# (a tooled joint) and its top's UVs spanning its own cell, so the sidewalk texture's drawn joint frames it.
PAVING = pl.load()
FLAG_T, CORNER_T, EDGE = (PAVING["flag"][k] for k in ("thickness_m", "corner_thickness_m", "edge_m"))
CURB_W, CURB_D, CURB_EDGE, CURB_JOINT = (PAVING["curb"][k] for k in ("top_m", "depth_m", "edge_m", "joint_m"))
OWN = "own_uv"          # face layer: 1 where a builder wrote the face's UVs; paving_uvs() projects every other face
UP = Vector((0, 0, 1))  # Blender's up


def _layers(bm):
    return bm.loops.layers.uv.verify(), bm.faces.layers.int.get(OWN) or bm.faces.layers.int.new(OWN)


def _face(bm, verts, m, out, uvs=None):
    """A face through Blender vertices, turned to look along `out` (Blender axes); uvs, if given, are its own."""
    from kitlib import _M
    layers = _layers(bm) if uvs is not None else None      # before the face: a new layer would orphan it
    f = bm.faces.new(verts)
    f.material_index = _M[m]
    f.normal_update()
    if f.normal.dot(out) < 0:
        f.normal_flip()
    if uvs is not None:
        uv, own = layers
        f[own] = 1
        at = dict(zip(verts, uvs))
        for loop in f.loops:
            loop[uv].uv = at[loop.vert]
    return f


def paving_uvs(bm):
    """UVs for every face no builder gave its own (curbs, gutters, the flags' sides): projected along the face's main
    axis at its material's tile size, as kitlib's "cube" mapping does for parts that write none."""
    from kitlib import _TILE
    uv, own = _layers(bm)
    bm.normal_update()
    for f in bm.faces:
        if f[own]:
            continue
        ax = max(range(3), key=lambda i: abs(f.normal[i]))
        k = 1.0 / _TILE.get(f.material_index, 2.0)
        for loop in f.loops:
            loop[uv].uv = tuple(loop.vert.co[i] * k for i in range(3) if i != ax)


def _inset(poly, e):
    """A convex polygon [(x, z), ...] moved in by e on every side."""
    cx, cz = sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)
    lines = []
    for p, q in zip(poly, poly[1:] + poly[:1]):
        dx, dz = q[0] - p[0], q[1] - p[1]
        n = math.hypot(dx, dz)
        nx, nz = -dz / n, dx / n
        if nx * (cx - p[0]) + nz * (cz - p[1]) < 0:
            nx, nz = -nx, -nz
        lines.append(((p[0] + nx * e, p[1] + nz * e), (dx / n, dz / n)))
    out = []
    for (p, d), (q, f) in zip(lines[-1:] + lines[:-1], lines):     # where each side meets the one before it
        den = d[0] * f[1] - d[1] * f[0]
        if abs(den) < 1e-9:
            out.append(q)
        else:
            s = ((q[0] - p[0]) * f[1] - (q[1] - p[1]) * f[0]) / den
            out.append((p[0] + d[0] * s, p[1] + d[1] * s))
    return out


def flag(bm, poly, y0, y1, uv, m="sidewalk", edge=EDGE):
    """A flag, or any piece cast flat: the convex polygon poly [(x, z), ...] from y0 up to y1, its top edge
    chamfered by `edge` (a tooled joint). uv(x, z) gives the top's UVs (its cell's, so the texture's drawn joint
    frames it). The top keeps its own vertices, so it shades flat while the chamfer shades round."""
    _layers(bm)
    top = _inset(poly, edge)
    cx, cz = sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)
    T = [bm.verts.new(V((x, y1, z))) for x, z in top]
    C = [bm.verts.new(V((x, y1, z))) for x, z in top]
    O = [bm.verts.new(V((x, y1 - edge, z))) for x, z in poly]
    D = [bm.verts.new(V((x, y0, z))) for x, z in poly]
    _face(bm, T, m, UP, [uv(x, z) for x, z in top])
    n = len(poly)
    for i in range(n):
        j = (i + 1) % n
        out = V(((poly[i][0] + poly[j][0]) / 2 - cx, 0.0, (poly[i][1] + poly[j][1]) / 2 - cz))
        _face(bm, (C[i], C[j], O[j], O[i]), m, out + UP * out.length, [uv(*top[i]), uv(*top[j]), uv(*poly[j]), uv(*poly[i])])
        _face(bm, (O[i], O[j], D[j], D[i]), m, out)
    _face(bm, D, m, -UP)


def rect_uv(cell, col, row):
    """A flag's UVs: its cell (a0, a1, b0, b1, in the coordinates uv is called with) is one texture tile, the tile
    (col, row), so the viewer's "turn" varies each flag on its own."""
    a0, a1, b0, b1 = cell
    return lambda a, b: (col + (a - a0) / (a1 - a0), row + (b - b0) / (b1 - b0))


def lay_walk(bm, lay, to_xz, y1=WALK, thick=FLAG_T):
    """Lays a walk's flags (paving_layout.walk) with their tops at y1: to_xz(u, v) puts the walk's coordinates in
    the part's frame (u along the walk, v out from the building line)."""
    for f in lay["flags"]:
        a, b, c, d = f["rect"]
        corners = [(a, c), (b, c), (b, d), (a, d)]
        at = rect_uv(f["cell"], f["col"], f["row"])
        pts = [to_xz(u, v) for u, v in corners]
        uvs = {p: at(u, v) for p, (u, v) in zip(pts, corners)}
        (p0, q0), (p1, q1), (p2, q2) = pts[0], pts[1], pts[3]       # the affine map back from x, z to u, v
        det = (p1 - p0) * (q2 - q0) - (p2 - p0) * (q1 - q0)

        def uv(x, z, p0=p0, q0=q0, p1=p1, q1=q1, p2=p2, q2=q2, det=det, pts=pts, uvs=uvs):
            s = ((x - p0) * (q2 - q0) - (p2 - p0) * (z - q0)) / det
            t = ((p1 - p0) * (z - q0) - (x - p0) * (q1 - q0)) / det
            (u0, v0), (u1, v1), (u2, v2) = uvs[pts[0]], uvs[pts[1]], uvs[pts[3]]
            return (u0 + s * (u1 - u0) + t * (u2 - u0), v0 + s * (v1 - v0) + t * (v2 - v0))
        flag(bm, pts, y1 - thick, y1, uv)


def curb_stone(bm, line, tops, backs, y0, m="curb", edge=CURB_EDGE):
    """A granite curb stone along `line` [((x, z) on the curb line, (x, z) out toward the road), ...], the curb's
    width deep behind it: its top at tops[i] on the curb line and backs[i] behind, the front edge rounded off (less
    where the curb is let down to a ramp), its bottom at y0."""
    rings = []
    for ((x, z), (ox, oz)), yf, yb in zip(line, tops, backs):
        e = min(edge, max(0.003, yf / 3))
        prof = [(0.0, y0), (0.0, yf - e), (e, yf), (CURB_W, yb), (CURB_W, y0)]     # (back from the curb line, up)
        rings.append([bm.verts.new(V((x - ox * s, y, z - oz * s))) for s, y in prof])
    for i in range(len(rings) - 1):
        o = line[i][1]
        ov = V((o[0], 0.0, o[1]))
        for k, (a, b) in enumerate(((1, 0), (1, 1), (0, 1), (-1, 0), (0, -1))):   # front, edge, top, back, bottom
            k1 = (k + 1) % 5
            _face(bm, (rings[i][k], rings[i + 1][k], rings[i + 1][k1], rings[i][k1]), m, ov * a + UP * b)
    (p, _), (q, _) = line[0], line[-1]
    t = V((q[0] - p[0], 0.0, q[1] - p[1]))
    _face(bm, rings[0], m, -t)
    _face(bm, rings[-1], m, t)


def lay_curb(bm, run, to_xz, out, y=WALK):
    """Lays a straight curb's stones (paving_layout.curb_run), their tops at y: to_xz(s) is the point s along the
    run on the curb line, out the way (x, z) to the road. Each stone stops half a joint short of its ends."""
    for s in run["stones"]:
        line = [(to_xz(s["a"] + CURB_JOINT / 2), out), (to_xz(s["b"] - CURB_JOINT / 2), out)]
        curb_stone(bm, line, [y, y], [y, y], y - CURB_D)


def band(bm, c, ths, rs, top, bottom, m, uv=None):
    """A piece over the band rs[0]..rs[-1] round the curb return's centre c, from angle ths[0] to ths[-1]
    (paving_layout.on_return): its top at top(r, th), its bottom at bottom(r, th); uv(th, r), if given, its top's
    own UVs. Closed: top, bottom, both arcs and both ends."""
    _layers(bm)

    def at(r, t, y):
        x, z = pl.on_return(c, r, t)
        return bm.verts.new(V((x, y, z)))
    T = [[at(r, t, top(r, t)) for r in rs] for t in ths]
    D = [[at(r, t, bottom(r, t)) for r in rs] for t in ths]
    ni, nk = len(ths), len(rs)
    for i in range(ni - 1):
        for k in range(nk - 1):
            q = ((i, k), (i + 1, k), (i + 1, k + 1), (i, k + 1))
            _face(bm, [T[a][b] for a, b in q], m, UP, [uv(ths[a], rs[b]) for a, b in q] if uv else None)
            _face(bm, [D[a][b] for a, b in q], m, -UP)

    def radial(t):
        return V((-math.cos(t), 0.0, math.sin(t)))

    def tangent(t):
        return V((math.sin(t), 0.0, math.cos(t)))
    for i in range(ni - 1):
        t = (ths[i] + ths[i + 1]) / 2
        for k, out in ((0, -radial(t)), (nk - 1, radial(t))):            # the inner and outer arcs
            _face(bm, (T[i][k], T[i + 1][k], D[i + 1][k], D[i][k]), m, out)
    for k in range(nk - 1):
        for i, out in ((0, -tangent(ths[0])), (ni - 1, tangent(ths[-1]))):    # the two ends
            _face(bm, (T[i][k], T[i][k + 1], D[i][k + 1], D[i][k]), m, out)


# =========================================================================== ground (modelled in the café's frame)
CAFE = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "cafe_corner.json")))
AV_PITS = [(x - PIT[1] / 2, x + PIT[1] / 2, PIT_Z - PIT[0] / 2, PIT_Z + PIT[0] / 2) for x in PIT_X]
# the avenue walk: u = x, v = z (out from the building line); the side street's: u = z, v = -x
AV_WALK = pl.walk(PAVING, WALL_OUT, EAST, BLDG_Z, CURB_AV - CURB_W, ends=pl.frontage_ends(CAFE, 0, BLDG_Z),
                  holes=AV_PITS, name="avenue_sidewalk")
SIDE_WALK = pl.walk(PAVING, NORTH, BLDG_Z, -WALL_OUT, -(CURB_SIDE + CURB_W), ends=pl.frontage_ends(CAFE, 2, WALL_OUT),
                    holes=[(z0, z1, -x1, -x0) for x0, x1, z0, z1 in [CELLAR_HOLE]], name="side_sidewalk")
# the curbs run from the curb return's tangent points (the corner sets the return's own stones)
AV_CURB = pl.curb_run(PAVING, CURB_SIDE + RETURN_R, EAST, name="avenue_sidewalk")
SIDE_CURB = pl.curb_run(PAVING, NORTH, CURB_AV - RETURN_R, name="side_sidewalk")


def p_avenue_sidewalk(bm):
    lay_walk(bm, AV_WALK, lambda u, v: (u, v))
    lay_curb(bm, AV_CURB, lambda s: (s, CURB_AV), (0.0, 1.0))
    slab(bm, WALL_OUT, EAST, CURB_AV, CURB_AV + GUTTER, -0.1, 0.004, "sidewalk",       # concrete gutter strip
         [TRENCH, *basin_holes()], lift=road_y)
    paving_uvs(bm)


def p_side_sidewalk(bm):
    lay_walk(bm, SIDE_WALK, lambda u, v: (-v, u))
    lay_curb(bm, SIDE_CURB, lambda s: (CURB_SIDE, s), (-1.0, 0.0))
    slab(bm, CURB_SIDE - GUTTER, CURB_SIDE, NORTH, BLDG_Z, -0.1, 0.004, "sidewalk", basin_holes(), lift=road_y,
         cuts=((), every(CURB_AV - TAPER, CURB_AV)))
    paving_uvs(bm)


# the corner quadrant, its own pour, round a curb return of RETURN_R
CX0, CX1, CZ0, CZ1 = CURB_SIDE, WALL_OUT, BLDG_Z, CURB_AV
ARC_C = (CURB_SIDE + RETURN_R, CURB_AV - RETURN_R)
RAMP_W, RAMP_RUN, FLARE, DOMES = 1.2, 1.8, 0.6, 0.6      # 1:12 down the 0.15 m curb; 2 ft of detectable warning
# Each ramp lands in its crosswalk, square to the curb, with its flares on the return (a flare past a tangent point
# would leave a step against the straight walk's flags): the avenue's 0.2 m off its crosswalk's middle toward the
# return's centre, the side street's 0.3 m off its own away from the avenue, or as near that as its flares allow.
# Angles round the return: 0 at the side street's tangent point, 90 degrees at the avenue's (paving_layout.on_return).
_EDGE = (RAMP_W / 2 + FLARE) / RETURN_R
RAMP_TH = (max(_EDGE, math.asin((sum(XW_SIDE) / 2 - 0.3 - ARC_C[1]) / RETURN_R)),                # the side street's
           min(math.pi / 2 - _EDGE, math.acos((ARC_C[0] - (sum(XW_AV) / 2 + 0.2)) / RETURN_R)))  # the avenue's
for _th, (_lo, _hi), _k in ((RAMP_TH[0], XW_SIDE, 1), (RAMP_TH[1], XW_AV, 0)):
    _ends = [pl.on_return(ARC_C, RETURN_R, _th + s * RAMP_W / 2 / RETURN_R)[_k] for s in (-1, 1)]
    assert _lo <= min(_ends) and max(_ends) <= _hi, "a corner ramp misses its crosswalk"
CORNER = pl.corner(PAVING, CX0, CX1, CZ0, CZ1, ARC_C, RETURN_R, RAMP_RUN, split=sum(RAMP_TH) / 2, name="corner")


def ramp_y(d, th):
    """The corner's surface d in from the curb line, th round the return: each ramp falls 1:12 to the gutter across
    RAMP_W, its flares rising back to the walk over FLARE either side; where the two flares meet, the lower wins."""
    k = min(1.0, max(0.0, d / RAMP_RUN))
    y = WALK
    for c in RAMP_TH:
        side = min(1.0, max(0.0, (abs(th - c) * RETURN_R - RAMP_W / 2) / FLARE))
        y = min(y, WALK * max(k, side))
    return y


def p_corner(bm):
    """The corner quadrant, its own 7 in pour (paving_layout.corner): flags scored from the curb return's tangent
    lines, a cast ramp for each crosswalk, falling to the gutter where the crosswalk meets the return, a detectable
    warning pad at each ramp's foot, curved granite stones round the return, and the gutter strip outside it."""
    for f in CORNER["flags"]:
        flag(bm, f["poly"], WALK - CORNER_T, WALK, rect_uv(f["cell"], f["col"], f["row"]))
    surface = lambda r, t: ramp_y(RETURN_R - r, t)          # noqa: E731
    for j, r in enumerate(CORNER["ramps"]):
        span = (r["a"], r["b"], r["r0"], r["r1"])
        band(bm, ARC_C, pl.arc_angles(r["a"], r["b"]), every(r["r0"], r["r1"], 0.3), surface,
             lambda rr, t: surface(rr, t) - CORNER_T, "sidewalk",
             uv=lambda t, rr, j=j, s=span: (j + (t - s[0]) / (s[1] - s[0]), (rr - s[2]) / (s[3] - s[2])))
    foot = RETURN_R - CURB_W - 0.02
    for th in RAMP_TH:
        half = RAMP_W / 2 / RETURN_R
        band(bm, ARC_C, every(th - half, th + half, 0.04), every(foot - DOMES, foot, 0.2),
             lambda r, t: surface(r, t) + 0.004, lambda r, t: surface(r, t) - 0.002, "domes")
    gap = CURB_JOINT / 2 / RETURN_R
    for s in CORNER["stones"]:
        ths = pl.arc_angles(s["a"] + gap, s["b"] - gap)
        line = [(pl.on_return(ARC_C, RETURN_R, t), (-math.cos(t), math.sin(t))) for t in ths]
        curb_stone(bm, line, [ramp_y(0.0, t) for t in ths], [ramp_y(CURB_W, t) for t in ths], WALK - CURB_D)
    # the concrete gutter strip, GUTTER out from the curb line, on the road's crown
    line = [(CURB_SIDE, z) for z in every(CZ0, ARC_C[1], 0.6)[:-1]]
    line += [pl.on_return(ARC_C, RETURN_R, t) for t in pl.arc_angles(0.0, math.pi / 2)]
    line += [(x, CURB_AV) for x in every(ARC_C[0], CX1, 0.6)[1:]]

    def out(x, z):
        if x < ARC_C[0] and z > ARC_C[1]:
            dx, dz = x - ARC_C[0], z - ARC_C[1]
        else:
            dx, dz = (0.0, 1.0) if z >= CURB_AV - 1e-6 else (-1.0, 0.0)
        n = math.hypot(dx, dz)
        return x + dx / n * GUTTER, z + dz / n * GUTTER
    for (x0, z0), (x1, z1) in zip(line, line[1:]):
        pts = [(x0, z0), out(x0, z0), out(x1, z1), (x1, z1)]
        _face(bm, [bm.verts.new(V((x, road_y(x, z) + 0.004, z))) for x, z in pts], "sidewalk", UP)
    paving_uvs(bm)


def p_road_avenue(bm):
    slab(bm, FAR_SIDE, EAST, CURB_AV, FAR_AV, -0.25, 0.0, "asphalt", [TRENCH, *basin_holes()], lift=road_y,
         cuts=((), every(CURB_AV, FAR_AV)))
    # far curb, on the other side of the avenue
    lay_curb(bm, pl.curb_run(PAVING, FAR_SIDE, EAST, name="road_avenue/far"), lambda s: (s, FAR_AV), (0.0, -1.0))
    # ladder crosswalk across the avenue: bars along x, 0.6 wide with 0.6 gaps, between two edge lines
    z = CURB_AV + 0.3
    while z + 0.6 <= FAR_AV - 0.2:
        paint(bm, *XW_AV, z, z + 0.6)
        z += 1.2
    for x0 in (XW_AV[0], XW_AV[1] - 0.2):
        paint(bm, x0, x0 + 0.2, CURB_AV + 0.3, FAR_AV - 0.1)
    stop = XW_AV[1] + STOP_GAP
    paint(bm, stop, stop + 0.6, LANES[1], LANES[3])                                        # stop bar
    x = stop + 0.6 + 3.0                     # dashed lane line between the travel lanes: 3 m dashes, 9 m gaps
    while x < EAST - 1:
        paint(bm, x, min(EAST, x + 3.0), LANES[2] - 0.05, LANES[2] + 0.05)
        x += 12.0


def p_road_side(bm):
    # the side street, and the road in the curb return's square (under the corner, showing outside its curb line)
    cx, cz = CURB_SIDE + RETURN_R, CURB_AV - RETURN_R
    slab(bm, FAR_SIDE, cx, NORTH, CURB_AV, -0.25, 0.0, "asphalt", [(CURB_SIDE, cx, NORTH, cz), *basin_holes()],
         lift=road_y, cuts=(every(FAR_SIDE, CURB_SIDE), every(CURB_AV - TAPER, CURB_AV)))
    x = FAR_SIDE + 0.3
    while x + 0.6 <= CURB_SIDE - 0.3:
        paint(bm, x, x + 0.6, *XW_SIDE)
        x += 1.2
    for z0 in (XW_SIDE[0], XW_SIDE[1] - 0.2):
        paint(bm, FAR_SIDE + 0.3, CURB_SIDE - 0.3, z0, z0 + 0.2)
    paint(bm, *SIDE_LANE, XW_SIDE[0] - STOP_GAP - 0.6, XW_SIDE[0] - STOP_GAP)              # stop bar


# --------------------------------------------------------------------------- the dig
def p_trench(bm):
    x0, x1, z0, z1 = TRENCH
    bot = TRENCH_BOT
    # soil walls (faces looking into the trench) and the floor, as thin slabs so both sides read
    for xs, zs in (((x0 - 0.05, x0), (z0, z1)), ((x1, x1 + 0.05), (z0, z1)),
                   ((x0 - 0.05, x1 + 0.05), (z0 - 0.05, z0)), ((x0 - 0.05, x1 + 0.05), (z1, z1 + 0.05))):
        B(bm, xs, (bot, -0.25), zs, "soil")
    B(bm, (x0, x1), (bot - 0.05, bot), (z0, z1), "mud")
    Lump(bm, 0.25, (x0 + 0.35, bot + 0.01, z0 + 0.5), "water", squash=(1.4, 0.02, 1.0), rough=0.1, seed=3, subdiv=2)
    # shoring: plywood sheets on the long (z) walls, uprights, and two hydraulic struts across x
    t = 0.019
    top = -0.25
    for xp, s in ((x0, 1), (x1, -1)):
        B(bm, (xp, xp + s * t), (bot + 0.1, top + 0.15), (z0 + 0.05, z1 - 0.05), "plywood")
        for zc in (z0 + 0.45, z1 - 0.45):
            B(bm, (xp + s * t, xp + s * (t + 0.09)), (bot + 0.15, top + 0.2), (zc - 0.045, zc + 0.045), "timber")
    for zc in (z0 + 0.45, z1 - 0.45):
        for yy in (-0.6, -1.4):
            a = x0 + t + 0.09
            b = x1 - t - 0.09
            Cx(bm, 0.04, (b - a) * 0.55, (a + (b - a) * 0.275, yy, zc), "plastic_yellow", segs=10)
            Cx(bm, 0.022, (b - a) * 0.5, (a + (b - a) * 0.75, yy, zc), "galv", segs=8)
            for xe, s in ((a, 1), (b, -1)):
                B(bm, (xe, xe + s * 0.02), (yy - 0.08, yy + 0.08), (zc - 0.06, zc + 0.06), "galv")


PUMP = (8.3, 0.0, CURB_AV + 1.61)


def on_road(pts):
    return [(x, y + road_y(x, z), z) for x, y, z in pts]


def p_pump_hose(bm):
    # suction: a stiff ribbed hose up from the trench bottom, over the edge, to the pump's inlet
    z1 = TRENCH[3]
    Tube(bm, on_road([(6.4, -1.85, z1 - 0.7), (6.4, -1.6, z1 - 0.3), (6.4, -0.6, z1 - 0.1), (6.4, -0.1, z1 - 0.04),
                      (6.4, 0.05, z1 + 0.02), (6.6, 0.05, z1 + 0.12), (7.3, 0.04, z1 + 0.1), (7.9, 0.06, z1 - 0.15),
                      (PUMP[0] - 0.3, 0.2, PUMP[2] + 0.05)]),
         0.038, "hose_black", segs=10)
    # discharge: lay-flat hose from the pump's outlet, round the dig, west along the gutter to the catch basin
    c = CURB_AV
    bx = BASINS[0][0]
    pts = [(PUMP[0] + 0.05, 0.3, PUMP[2] - 0.2), (PUMP[0] + 0.15, 0.1, PUMP[2] - 0.5), (PUMP[0], 0.012, PUMP[2] - 0.9),
           (8.0, 0.012, PUMP[2] - 1.0), (7.75, 0.012, c + 0.13), (7.45, 0.012, c + 0.08)]
    pts += [(x, 0.012, c + 0.08) for x in (7.0, 6.5, 6.0)]
    pts += [(5.6, 0.012, c + 0.12), (5.2, 0.012, c + 0.16)]
    pts += [(x, 0.012, c + 0.16) for x in (4.0, 3.0, bx + 1.0, bx + BASIN[0] / 2 + 0.05)]
    pts = on_road(pts) + [(bx + 0.25, 0.01, c + 0.16)]                                  # its end on the grate
    ribbon(bm, pts, 0.11, 0.018, "hose", segs=8)


# =========================================================================== props (pivot bottom centre, front +z)
def p_tree_pit(bm):
    w, d = PIT[1], PIT[0]
    B(bm, (-w / 2, w / 2), (0.0, 0.14), (-d / 2, d / 2), "soil")
    for k in range(14):                                   # mulch and leaf litter
        rng = random.Random(k)
        Lump(bm, 0.12, (rng.uniform(-w / 2 + 0.2, w / 2 - 0.2), 0.14, rng.uniform(-d / 2 + 0.2, d / 2 - 0.2)), "soil",
             squash=(1.5, 0.15, 1.2), seed=k, subdiv=1)
    # low iron guard on the three sides away from the building, 0.45 m, hairpin pickets
    g = 0.45
    for (ax, bx, az, bz) in ((-w / 2, w / 2, d / 2, d / 2), (-w / 2, -w / 2, -d / 2, d / 2), (w / 2, w / 2, -d / 2, d / 2)):
        R(bm, (ax, WALK + g - 0.15, az), (bx, WALK + g - 0.15, bz), 0.012, "castiron", segs=6)
        n = max(2, int(math.hypot(bx - ax, bz - az) / 0.6))
        for i in range(n + 1):
            x, z = ax + (bx - ax) * i / n, az + (bz - az) * i / n
            R(bm, (x, 0.05, z), (x, WALK + g - 0.15, z), 0.01, "castiron", segs=6)
            Cy(bm, 0.018, 0.02, (x, WALK + g - 0.15, z), "castiron", segs=6)


def p_hydrant(bm):
    m = "hydrant"
    Lathe(bm, [(0.15, 0), (0.15, 0.06), (0.12, 0.08), (0.11, 0.1), (0.11, 0.56), (0.13, 0.6), (0.13, 0.63),
               (0.12, 0.66), (0.09, 0.74), (0.04, 0.78), (0.0, 0.79)], (0, 0, 0), m, segs=20, cap_end=False)
    Cy(bm, 0.03, 0.05, (0, 0.77, 0), "hydrant_cap", segs=5)                  # pentagon operating nut
    for s in (-1, 1):                                                        # side hose nozzles + caps
        Cx(bm, 0.035, 0.1, (s * 0.15, 0.47, 0), m, segs=12)
        Cx(bm, 0.045, 0.04, (s * 0.21, 0.47, 0), "hydrant_cap", segs=12)
        Cx(bm, 0.014, 0.02, (s * 0.24, 0.47, 0), "hydrant_cap", segs=5)
        Tube(bm, [(s * 0.2, 0.44, 0.02), (s * 0.17, 0.36, 0.07), (s * 0.11, 0.42, 0.1)], 0.005, "galv", segs=4)
    Cz(bm, 0.055, 0.12, (0, 0.37, 0.15), m, segs=14)                          # front pumper nozzle
    Cz(bm, 0.07, 0.05, (0, 0.37, 0.22), "hydrant_cap", segs=14)
    Cz(bm, 0.018, 0.02, (0, 0.37, 0.255), "hydrant_cap", segs=5)
    Tube(bm, [(0.05, 0.34, 0.21), (0.1, 0.24, 0.17), (0.1, 0.3, 0.1)], 0.005, "galv", segs=4)
    Cy(bm, 0.2, 0.02, (0, 0, 0), m, segs=16)                                 # flange at grade


def pole(bm, h, r0, r1, m="pole", segs=14):
    Cy(bm, r0 * 1.6, 0.35, (0, 0, 0), m, segs=segs, r2=r0 * 1.15)            # base shroud
    Cy(bm, r0, h, (0, 0, 0), m, segs=segs, r2=r1)


def p_lamp_pole(bm):
    h = 9.0
    pole(bm, h, 0.11, 0.07)
    # davit arm: up and over, out 2.4 m toward +z, rising a little
    Tube(bm, [(0, h - 0.6, 0), (0, h - 0.1, 0.05), (0, h + 0.15, 0.4), (0, h + 0.25, 1.2), (0, h + 0.3, 2.3)],
         0.045, "pole", segs=10)
    c = (0, h + 0.22, 2.55)                                                  # cobra head
    Lump(bm, 0.36, c, "pole", squash=(0.55, 0.28, 1.0), rough=0.0, seed=1, subdiv=2)
    Lump(bm, 0.29, (c[0], c[1] - 0.06, c[2] + 0.02), "glow_lamp", squash=(0.55, 0.2, 0.95), rough=0.0, seed=2, subdiv=2)


def visor(bm, centre, fwd, up, r, t, length, m, gap_deg=60, droop_deg=3, segs=20):
    """A tunnel visor (Blender axes): a shell r inside and t thick, reaching `length` along fwd from centre, open
    gap_deg at the bottom and tilted droop_deg down (ITE: at least 3 degrees, so rain and snow run off)."""
    from kitlib import _M, bmesh
    f = Vector(fwd).normalized()
    u = Vector(up).normalized()
    d = math.radians(droop_deg)
    f2 = (f * math.cos(d) - u * math.sin(d)).normalized()
    side = f.cross(u).normalized()
    u2 = side.cross(f2).normalized()
    a0, a1 = math.radians(-90 + gap_deg / 2), math.radians(270 - gap_deg / 2)
    c = Vector(centre)
    rings = {}
    for key, rad, dep in (("ob", r + t, 0.0), ("of", r + t, length), ("ib", r, 0.0), ("if", r, length)):
        rings[key] = [bm.verts.new(c + f2 * dep + (side * math.cos(a) + u2 * math.sin(a)) * rad)
                      for a in [a0 + (a1 - a0) * i / segs for i in range(segs + 1)]]
    ob, of, ib, fi = rings["ob"], rings["of"], rings["ib"], rings["if"]
    faces = []
    for i in range(segs):
        faces += [bm.faces.new((ob[i], ob[i + 1], of[i + 1], of[i])), bm.faces.new((ib[i], fi[i], fi[i + 1], ib[i + 1])),
                  bm.faces.new((ob[i], ib[i], ib[i + 1], ob[i + 1])), bm.faces.new((of[i], of[i + 1], fi[i + 1], fi[i]))]
    faces += [bm.faces.new((ob[0], of[0], fi[0], ib[0])), bm.faces.new((ob[-1], ib[-1], fi[-1], of[-1]))]
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    for fc in faces:
        fc.material_index = _M[m]


def signal_head(bm, c, facing_yaw):
    """Three-section vehicle signal (red, amber, green, top down) facing along yaw (0 = +z), centred at c. Each
    section is its own housing: a door with a 12 in lens set in it and a tunnel visor over the lens, 9.5 in deep and
    open at the bottom (sizes from manufacturers' 12 in signal sheets and ITE's visor spec)."""
    Y = rz(facing_yaw)
    fwd = Y @ V((0, 0, 1))
    for i, m in enumerate(("glow_red", "glow_amber", "glow_green")):
        y = c[1] + 0.35 - i * 0.35
        sc = Vector(V((c[0], y, c[2])))
        Bc(bm, (0.36, 0.34, 0.24), (c[0], y, c[2]), "signal_yellow", yaw=facing_yaw)          # section housing
        box(bm, (0.34, 0.02, 0.32), sc + fwd * 0.125, "signal_yellow", rot=Y)                   # its door
        cyl(bm, 0.152, 0.012, sc + fwd * 0.138, "black", axis=Y @ Matrix.Rotation(math.pi / 2, 3, "X"), segs=24)
        cyl(bm, 0.145, 0.012, sc + fwd * 0.142, m, axis=Y @ Matrix.Rotation(math.pi / 2, 3, "X"), segs=24)  # lens
        visor(bm, sc + fwd * 0.135, fwd, Vector((0, 0, 1)), 0.158, 0.006, 0.24, "black")
    for y in (c[1] + 0.525, c[1] - 0.525):                                                      # top and bottom caps
        Bc(bm, (0.2, 0.03, 0.16), (c[0], y + (0.015 if y > c[1] else -0.015), c[2]), "signal_yellow", yaw=facing_yaw)


def ped_signal(bm, c, yaw):
    Bc(bm, (0.42, 0.42, 0.22), c, "signal_yellow", yaw=yaw)
    face = Vector(V(c)) + rz(yaw) @ V((0, 0, 0.115))
    box(bm, (0.34, 0.012, 0.34), face, "black", rot=rz(yaw))
    # the lit "hand" (amber) and the dark "walk" figure, as small panels on the face
    for dx, m in ((-0.08, "glow_amber"), (0.08, "black")):
        p = Vector(V(c)) + rz(yaw) @ V((dx, 0, 0.125))
        box(bm, (0.12, 0.01, 0.2), p, m, rot=rz(yaw))


def blade(bm, c, yaw, seed):
    """A street-name blade: green, white made-up glyphs on both faces, centred at c, running along yaw's x."""
    Bc(bm, (1.2, 0.22, 0.02), c, "sign_green", yaw=yaw)
    for s, seed2 in ((1, seed), (-1, seed + 1)):
        turn = yaw if s > 0 else yaw + 180
        start = Vector(V(c)) + rz(turn) @ V((-0.48, -0.06, 0.012))   # Blender axes; glyphs() takes three.js
        glyphs(bm, 7, (start.x, start.z, -start.y), 0.026, "sign_white", seed2, depth=0.004, yaw=turn)


SIGNAL_BACK = 0.49     # the signal pole stands this far behind the avenue's curb face


def p_signal_pole(bm):
    """Mast-arm signal for westbound traffic: the arm runs out over the avenue (+z) with a head over the middle of
    each travel lane; the push button, the ped signals and the avenue's name blade are on the crosswalk side (-x)."""
    h = 6.6
    pole(bm, h, 0.14, 0.11, m="pole")
    Lathe(bm, [(0.13, 0), (0.0, 0.12)], (0, h, 0), "pole", segs=12, cap_start=False)
    arm_y = 5.9
    heads = [(LANES[i] + LANES[i + 1]) / 2 - (CURB_AV - SIGNAL_BACK) for i in (1, 2)]
    arm = heads[-1] + 0.5
    R(bm, (0, arm_y, 0), (0, arm_y + 0.15, arm), 0.085, "pole", segs=10)      # mast arm over the avenue
    R(bm, (0, arm_y + 0.55, 0), (0, arm_y + 0.12, arm * 0.45), 0.03, "pole", segs=6)   # tie rod
    for z in heads:                                                             # heads face +x (westbound traffic)
        R(bm, (0, arm_y + 0.1, z), (0, arm_y - 0.15, z), 0.02, "black", segs=6)
        signal_head(bm, (0, arm_y - 0.7, z), 90)
    ped_signal(bm, (0, 2.6, 0.28), 0)                                           # across the avenue
    ped_signal(bm, (-0.28, 2.6, 0), -90)                                        # across the side street
    Bc(bm, (0.12, 0.2, 0.08), (-0.16, 1.05, 0.04), "signal_yellow", yaw=-45)    # push button
    Cz(bm, 0.03, 0.01, (-0.18, 1.07, 0.09), "galv", segs=10)
    blade(bm, (-0.6, h - 0.35, 0), 0, 41)                                       # along the avenue
    blade(bm, (0, h - 0.1, -0.6), 90, 43)                                       # along the side street


def p_signal_pole_side(bm):
    """Mast-arm signal for the side street's one southbound lane, from the corner on its west side (the intersection's
    north-west one). Built as the café's pole is, arm out along +z and the head facing +x, and turned 90 degrees where
    it stands, so the arm reaches over the side street and the head faces traffic arriving from the north. Ped
    signals for both crosswalks at its corner, a push button, and both streets' name blades."""
    h = 6.2
    pole(bm, h, 0.13, 0.1, m="pole")
    Lathe(bm, [(0.12, 0), (0.0, 0.11)], (0, h, 0), "pole", segs=12, cap_start=False)
    arm_y = 5.5
    head = sum(SIDE_LANE) / 2 - (FAR_SIDE - SIGNAL_BACK)       # over the lane's middle, the pole behind the west curb
    arm = head + 0.5
    R(bm, (0, arm_y, 0), (0, arm_y + 0.12, arm), 0.075, "pole", segs=10)              # mast arm over the side street
    R(bm, (0, arm_y + 0.5, 0), (0, arm_y + 0.1, arm * 0.45), 0.028, "pole", segs=6)   # tie rod
    R(bm, (0, arm_y + 0.1, head), (0, arm_y - 0.15, head), 0.02, "black", segs=6)
    signal_head(bm, (0, arm_y - 0.7, head), 90)
    ped_signal(bm, (0, 2.6, 0.28), 0)                                           # across the side street
    ped_signal(bm, (-0.28, 2.6, 0), -90)                                        # across the avenue
    Bc(bm, (0.12, 0.2, 0.08), (-0.16, 1.05, 0.04), "signal_yellow", yaw=-45)    # push button
    Cz(bm, 0.03, 0.01, (-0.18, 1.07, 0.09), "galv", segs=10)
    blade(bm, (0, h - 0.35, 0.6), 90, 45)                                       # along the avenue
    blade(bm, (-0.6, h - 0.1, 0), 0, 47)                                        # along the side street


def p_ped_post(bm):
    """A pedestrian signal post for a corner with no signal pole: a head facing across each of its crosswalks (+z and
    +x; the post is turned where it stands so they face the corners across the streets) and a push button for each
    crossing, on the side its people wait."""
    h = 3.1
    pole(bm, h, 0.065, 0.055, m="pole", segs=12)
    Lathe(bm, [(0.06, 0), (0.0, 0.05)], (0, h, 0), "pole", segs=10, cap_start=False)
    ped_signal(bm, (0, 2.6, 0.27), 0)
    ped_signal(bm, (0.27, 2.6, 0), 90)
    Bc(bm, (0.12, 0.2, 0.08), (-0.1, 1.05, 0.0), "signal_yellow", yaw=-90)
    Cx(bm, 0.03, 0.01, (-0.145, 1.07, 0.0), "galv", segs=10)
    Bc(bm, (0.12, 0.2, 0.08), (0.0, 1.05, -0.1), "signal_yellow", yaw=180)
    Cz(bm, 0.03, 0.01, (0.0, 1.07, -0.145), "galv", segs=10)


def sign_post(bm, h=3.0):
    B(bm, (-0.025, 0.025), (0, h), (-0.02, 0.02), "galv")
    B(bm, (-0.02, 0.02), (0, h), (-0.022, -0.018), "black")


def p_sign_pole(bm, hydrant=False):
    sign_post(bm)
    w, hgt, top = 0.3, 0.45, 2.95
    B(bm, (-w / 2, w / 2), (top - hgt, top), (0.022, 0.03), "sign_white")
    if hydrant:
        rows = (("sign_red", 6, 0.024), ("sign_red", 5, 0.016), ("sign_red", 5, 0.016), ("sign_red", 4, 0.016))
    else:
        rows = (("sign_red", 6, 0.02), ("sign_red", 5, 0.014), ("sign_green", 5, 0.018), ("sign_green", 6, 0.014),
                ("sign_green", 4, 0.014))
    y = top - 0.04
    for i, (m, n, cell) in enumerate(rows):
        y -= cell * 5 + 0.03
        glyphs(bm, n, (-n * cell * 1.5, y, 0.032), cell, m, 50 + i + (10 if hydrant else 0), depth=0.003)
    B(bm, (-w / 2 + 0.01, w / 2 - 0.01), (top - 0.03, top - 0.022), (0.03, 0.034), "sign_red" if hydrant else "sign_green")


def p_sign_pole_hydrant(bm):
    p_sign_pole(bm, hydrant=True)


def p_muni_meter(bm):
    B(bm, (-0.15, 0.15), (0, 0.04), (-0.12, 0.12), "castiron")
    B(bm, (-0.08, 0.08), (0.04, 0.85), (-0.07, 0.07), "galv")
    B(bm, (-0.17, 0.17), (0.85, 1.48), (-0.13, 0.13), "plastic_blue")
    B(bm, (-0.11, 0.11), (1.25, 1.4), (0.13, 0.135), "screen")
    B(bm, (-0.1, 0.1), (1.0, 1.18), (0.13, 0.14), "black")                   # keypad / card slot plate
    Cz(bm, 0.025, 0.02, (0.08, 1.2, 0.14), "galv", segs=8)
    B(bm, (-0.06, 0.06), (0.92, 0.95), (0.13, 0.15), "black")                # receipt slot
    R(bm, (0, 1.48, 0), (0, 1.55, 0), 0.015, "galv", segs=6)
    Bc(bm, (0.34, 0.015, 0.26), (0, 1.58, 0), "screen", tilt=-25)             # solar panel


def p_litter_basket(bm):
    h, r0, r1 = 0.9, 0.24, 0.29
    n = 16
    for i in range(n):
        a = 2 * math.pi * i / n
        R(bm, (r0 * math.cos(a), 0.04, r0 * math.sin(a)), (r1 * math.cos(a), h, r1 * math.sin(a)), 0.006, "green", segs=4)
    for y in (0.04, 0.25, 0.45, 0.65, h - 0.02):
        rr = r0 + (r1 - r0) * y / h
        Ring(bm, rr, 0.012 if y in (0.04, h - 0.02) else 0.006, (0, y, 0), "green", segs=20)
    Cy(bm, r0, 0.02, (0, 0.02, 0), "green", segs=16)
    Lump(bm, 0.2, (0, 0.55, 0), "black", squash=(1, 0.8, 1), seed=4, subdiv=1)  # a bag of rubbish inside


def p_letter_box(bm):
    for x in (-0.2, 0.2):
        for z in (-0.17, 0.17):
            B(bm, (x - 0.025, x + 0.025), (0, 0.25), (z - 0.025, z + 0.025), "green")
    B(bm, (-0.25, 0.25), (0.25, 1.0), (-0.22, 0.22), "green")
    rings = []
    for k in range(9):                                                     # rounded top
        a = math.pi * k / 8
        rings.append([(x, 1.0 + 0.22 * math.sin(a), 0.22 * math.cos(a)) for x in (-0.25, 0.25)])
    for a_, b_ in zip(rings, rings[1:]):
        quad(bm, [a_[0], a_[1], b_[1], b_[0]], "green")
    for side in (0, 1):
        quad(bm, [r[side] for r in rings] if side else [r[side] for r in reversed(rings)], "green")
    Bc(bm, (0.3, 0.12, 0.04), (0, 1.0, 0.2), "green", tilt=-45)            # pull-down chute handle
    B(bm, (-0.12, 0.12), (0.96, 0.975), (0.223, 0.23), "black")             # slot
    B(bm, (-0.14, 0.14), (0.55, 0.7), (0.221, 0.225), "sign_white")         # collection times plate
    glyphs(bm, 5, (-0.11, 0.61, 0.226), 0.012, "black", 61, depth=0.002)


def newsbox(bm, x, color, seed):
    B(bm, (x - 0.22, x + 0.22), (0.45, 1.15), (-0.2, 0.2), color)
    B(bm, (x - 0.17, x + 0.17), (0.7, 1.0), (0.2, 0.205), "glass")
    B(bm, (x - 0.17, x + 0.17), (0.72, 0.98), (0.17, 0.18), "sign_white")    # a paper behind the glass
    B(bm, (x - 0.2, x + 0.2), (1.05, 1.13), (0.2, 0.21), "sign_white")
    glyphs(bm, 5, (x - 0.12, 1.07, 0.212), 0.01, "black", seed, depth=0.002)
    B(bm, (x + 0.12, x + 0.2), (1.0, 1.04), (0.2, 0.22), "galv")              # coin box


def p_newsracks(bm):
    B(bm, (-0.6, 0.6), (0.4, 0.45), (-0.22, 0.22), "galv")
    for x in (-0.55, 0.55):
        B(bm, (x - 0.03, x + 0.03), (0, 0.4), (-0.03, 0.03), "galv")
        B(bm, (x - 0.08, x + 0.08), (0, 0.01), (-0.2, 0.2), "galv")
    newsbox(bm, -0.25, "red", 71)
    newsbox(bm, 0.25, "plastic_blue", 73)


def p_bike_rack(bm):
    pts = [(-0.3, 0, 0), (-0.3, 0.6, 0)] + [(-0.3 * math.cos(a), 0.6 + 0.3 * math.sin(a), 0)
                                             for a in [math.pi * k / 10 for k in range(1, 10)]] + [(0.3, 0.6, 0), (0.3, 0, 0)]
    Tube(bm, pts, 0.03, "galv", segs=10)
    for x in (-0.3, 0.3):
        Cy(bm, 0.06, 0.01, (x, 0, 0), "galv", segs=10)


def p_catch_basin(bm):
    """Curb-inlet catch basin: the grate in the gutter (0.9 x 0.6, its top at y 0, the depressed gutter's low point)
    and the iron hood on the curb face behind it, over the dark throat (the curb face is at z = -0.315)."""
    B(bm, (-0.45, 0.45), (-0.05, 0.0), (-0.3, -0.25), "castiron")
    B(bm, (-0.45, 0.45), (-0.05, 0.0), (0.25, 0.3), "castiron")
    B(bm, (-0.45, -0.4), (-0.05, 0.0), (-0.25, 0.25), "castiron")
    B(bm, (0.4, 0.45), (-0.05, 0.0), (-0.25, 0.25), "castiron")
    for i in range(13):                                                   # bars along the flow (x)
        z = -0.24 + i * 0.04
        B(bm, (-0.4, 0.4), (-0.04, -0.002), (z, z + 0.015), "castiron")
    for x in (-0.15, 0.15):
        B(bm, (x - 0.01, x + 0.01), (-0.04, -0.003), (-0.25, 0.25), "castiron")
    B(bm, (-0.4, 0.4), (-0.4, -0.04), (-0.25, 0.25), "black")             # the dark below
    B(bm, (-0.45, 0.45), (0.1, 0.15), (-0.32, -0.3), "castiron")          # curb hood, the throat below its lip
    B(bm, (-0.45, 0.45), (0.1, 0.15), (-0.3, -0.24), "castiron")
    for x in (-0.45, 0.4):
        B(bm, (x, x + 0.05), (0.0, 0.1), (-0.32, -0.3), "castiron")
    B(bm, (-0.4, 0.4), (0.0, 0.1), (-0.316, -0.31), "black")


def disc_cover(bm, r, seed):
    Cy(bm, r + 0.04, 0.03, (0, -0.03, 0), "castiron", segs=24)
    Cy(bm, r, 0.03, (0, -0.028, 0), "castiron", segs=24)
    for k in range(3):
        Ring(bm, r * (0.3 + 0.25 * k), 0.006, (0, 0.003, 0), "castiron", segs=20)
    for k in range(6):
        a = math.pi * k / 6
        B(bm, (-r * 0.85, r * 0.85), (0.0, 0.004), (-0.006, 0.006), "castiron",
          rot=Matrix.Rotation(a, 3, "Z"))


def p_manhole_cover(bm):
    disc_cover(bm, 0.375, 1)


def p_valve_box(bm):
    Cy(bm, 0.1, 0.03, (0, -0.03, 0), "castiron", segs=16)
    Cy(bm, 0.085, 0.03, (0, -0.028, 0), "castiron", segs=16)
    B(bm, (-0.06, 0.06), (0.0, 0.004), (-0.012, 0.012), "castiron")


def p_cellar_doors(bm):
    plate = "diamond"
    w, d = 1.2, 1.4
    for x0, x1 in ((-w / 2 + 0.05, -0.005), (0.005, w / 2 - 0.05)):
        B(bm, (x0, x1), (-0.012, 0.0), (-d / 2 + 0.05, d / 2 - 0.05), plate)
        for z in (-0.4, 0.4):                                             # strap hinges along the outer edge
            xe = x0 if x0 < 0 else x1
            B(bm, (xe - 0.01 if x0 < 0 else xe - 0.18, xe + 0.18 if x0 < 0 else xe + 0.01), (0.0, 0.006),
              (z - 0.025, z + 0.025), "castiron")
    Ring(bm, 0.04, 0.008, (-0.06, 0.006, 0.2), "castiron", axis="y", segs=12)  # lift ring
    # angle-iron frame around the opening, flush with the walk
    for xs, zs in (((-w / 2, w / 2), (-d / 2, -d / 2 + 0.05)), ((-w / 2, w / 2), (d / 2 - 0.05, d / 2)),
                   ((-w / 2, -w / 2 + 0.05), (-d / 2, d / 2)), ((w / 2 - 0.05, w / 2), (-d / 2, d / 2))):
        B(bm, xs, (-0.1, 0.0), zs, "steel")


# --------------------------------------------------------------------------- work zone
def p_cone(bm):
    h = 0.71
    B(bm, (-0.19, 0.19), (0, 0.03), (-0.19, 0.19), "black")

    def r_at(y):
        return 0.14 + (0.035 - 0.14) * (y - 0.03) / (h - 0.03)
    bands = [(0.03, 0.36, "orange"), (0.36, 0.51, "reflective"), (0.51, 0.55, "orange"), (0.55, 0.63, "reflective"),
             (0.63, h, "orange")]
    for y0, y1, m in bands:
        Lathe(bm, [(r_at(y0), y0), (r_at(y1), y1)], (0, 0, 0), m, segs=16, cap_start=False, cap_end=y1 == h)


def p_drum(bm):
    h = 0.91
    Cy(bm, 0.36, 0.1, (0, 0, 0), "black", segs=20, r2=0.33)
    y = 0.1
    k = 0
    while y < h - 0.01:
        y1 = min(h, y + (0.15 if k % 2 == 0 else 0.1))
        r0 = 0.3 - 0.02 * (y - 0.1) / (h - 0.1)
        r1 = 0.3 - 0.02 * (y1 - 0.1) / (h - 0.1)
        Lathe(bm, [(r0, y), (r1, y1)], (0, 0, 0), "orange" if k % 2 == 0 else "reflective", segs=20,
              cap_start=False, cap_end=y1 >= h - 1e-6)
        y, k = y1, k + 1
    Cy(bm, 0.08, 0.04, (0, h, 0), "orange", segs=10)                      # handle hub


def p_barricade(bm):
    w, h = 2.4, 1.5
    for x in (-0.95, 0.95):                                                # A-frame legs
        for s in (-1, 1):
            R(bm, (x, 0.02, s * 0.35), (x, h, 0.0), 0.025, "galv", segs=6)
        R(bm, (x, 0.4, -0.28), (x, 0.4, 0.28), 0.015, "galv", segs=6)
        B(bm, (x - 0.04, x + 0.04), (0, 0.03), (-0.4, 0.4), "black")
    for y in (0.5, 0.9, 1.3):                                              # three rails, striped orange and white
        n = 16
        for i in range(n):
            x0 = -w / 2 + w * i / n
            # stripes lean: a parallelogram looks right but boxes read fine at this scale
            B(bm, (x0, x0 + w / n), (y - 0.1, y + 0.1), (0.03, 0.055), "orange" if i % 2 == 0 else "reflective")
        B(bm, (-w / 2, w / 2), (y - 0.1, y + 0.1), (-0.05, 0.03), "reflective")


def p_sign_stand(bm):
    s = 0.914
    c = (0, 1.25, 0.03)
    Bc(bm, (s, s, 0.012), c, "orange", roll=45)
    Bc(bm, (s - 0.04, s - 0.04, 0.004), (0, c[1], 0.038), "black", roll=45)
    Bc(bm, (s - 0.08, s - 0.08, 0.004), (0, c[1], 0.04), "orange", roll=45)
    glyphs(bm, 1, (-0.06, c[1] - 0.12, 0.043), 0.05, "black", 81, depth=0.004)
    R(bm, (0, 0.55, 0.0), (0, c[1] - 0.1, 0.0), 0.02, "galv", segs=6)    # mast
    for a in (0, 90, 180, 270):                                            # spring legs
        ra = math.radians(a)
        R(bm, (0, 0.55, 0), (0.55 * math.cos(ra), 0.02, 0.55 * math.sin(ra)), 0.018, "galv", segs=6)
        B(bm, (0.55 * math.cos(ra) - 0.04, 0.55 * math.cos(ra) + 0.04), (0, 0.02),
          (0.55 * math.sin(ra) - 0.04, 0.55 * math.sin(ra) + 0.04), "black")
    Cy(bm, 0.05, 0.08, (0, 0.5, 0), "black", segs=10)                     # spring


def p_road_plate(bm):
    B(bm, (-0.76, 0.76), (0, 0.025), (-1.525, 1.525), "diamond")
    for x in (-0.6, 0.6):                                                  # pick holes
        Cy(bm, 0.03, 0.002, (x, 0.025, -1.4), "black", segs=10)


def p_spoil_pile(bm):
    """The dig's spoil in a steel mini container on timber planks, as NYC's street-storage rule asks (34 RCNY
    2-05(d): material in containers on planking, reflective markings on all four sides, the owner's name and phone
    on two sides, nothing piled above 5 ft). The spoil is heaped the way an excavator leaves it: a ridge with
    conical ends at loose soil's angle of repose (about 34 degrees), kept below the rim at the walls so none spills.
    Front +z is the side facing the sidewalk."""
    from kitlib import _M
    X, Z, Y0, RIM, T = 1.4, 0.75, 0.05, 0.95, 0.04        # outer half-length, half-width, base, rim, wall
    for x in (-1.15, 0.0, 1.15):                                                      # planks under it
        B(bm, (x - 0.1, x + 0.1), (0, Y0), (-0.8, 0.8), "timber")
    B(bm, (-X, X), (Y0, Y0 + 0.05), (-Z, Z), "paint_green")                            # floor
    for sz in (-1, 1):                                                                 # long walls
        B(bm, (-X, X), (Y0, RIM), (sz * (Z - T), sz * Z), "paint_green")
    for sx in (-1, 1):                                                                 # end walls
        B(bm, (sx * (X - T), sx * X), (Y0, RIM), (-Z + T, Z - T), "paint_green")
    for sx in (-1, 1):                                                                 # corner posts and lift lugs
        for sz in (-1, 1):
            B(bm, (sx * X - 0.05, sx * X + 0.05), (Y0, RIM + 0.03), (sz * Z - 0.05, sz * Z + 0.05), "paint_green")
            Ring(bm, 0.045, 0.012, (sx * (X + 0.045), RIM - 0.08, sz * (Z - 0.18)), "castiron", axis="z")
    for sz in (-1, 1):                                                                 # top rail, ribs
        B(bm, (-X - 0.03, X + 0.03), (RIM - 0.07, RIM), (sz * (Z - 0.01), sz * (Z + 0.03)), "paint_green")
        for x in (-1.0, -0.45, 0.45, 1.0):
            B(bm, (x - 0.03, x + 0.03), (Y0 + 0.05, RIM - 0.07), (sz * Z, sz * (Z + 0.03)), "paint_green")
    for sx in (-1, 1):
        B(bm, (sx * (X - 0.01), sx * (X + 0.03)), (RIM - 0.07, RIM), (-Z - 0.03, Z + 0.03), "paint_green")
    # conspicuity tape on the rail, all four sides: red and white in 0.3 m pieces
    for sz in (-1, 1):
        for k in range(9):
            x0 = -1.35 + k * 0.3
            B(bm, (x0, x0 + 0.3), (RIM - 0.06, RIM - 0.01), (sz * (Z + 0.03), sz * (Z + 0.034)),
              "reflective" if k % 2 else "red")
    for sx in (-1, 1):
        for k in range(5):
            z0 = -0.75 + k * 0.3
            B(bm, (sx * (X + 0.03), sx * (X + 0.034)), (RIM - 0.06, RIM - 0.01), (z0, z0 + 0.3),
              "reflective" if k % 2 else "red")
    # the owner's plate, name over phone in made-up glyphs, on both long sides
    for sz, yaw in ((1, 0), (-1, 180)):
        B(bm, (-0.2, 0.2), (0.45, 0.71), (sz * Z, sz * (Z + 0.006)), "sign_white")
        face = sz * (Z + 0.008)
        glyphs(bm, 6, (-0.13 * sz, 0.6, face), 0.014, "black", seed=61, yaw=yaw)
        glyphs(bm, 8, (-0.14 * sz, 0.5, face), 0.012, "black", seed=67, yaw=yaw)
    # the heap: a heightfield over the inside, the lower of a ridge-and-cones heap and the rim plus its slope
    slope = math.tan(math.radians(34))
    xi, zi = X - T, Z - T
    peak, ridge = RIM + 0.38, 0.55

    def h(x, z):
        dx = max(abs(x) - ridge, 0.0)
        heap = peak - slope * math.hypot(dx, z)
        wall = RIM - 0.08 + slope * min(xi - abs(x), zi - abs(z))
        bump = 0.018 * (math.sin(x * 7.1 + 1.3) * math.cos(z * 9.3 + 0.4) + math.sin(x * 15.7 - z * 11.1 + 2.0))
        return max(min(heap, wall), RIM - 0.13) + bump

    nx, nz = 48, 26
    grid = [[bm.verts.new(V((-xi + 2 * xi * i / nx, 0, -zi + 2 * zi * j / nz))) for j in range(nz + 1)]
            for i in range(nx + 1)]
    for i in range(nx + 1):
        for j in range(nz + 1):
            v = grid[i][j]
            x, z = v.co.x, -v.co.y
            v.co.z = h(x, z)
    for i in range(nx):
        for j in range(nz):
            f = bm.faces.new((grid[i][j], grid[i][j + 1], grid[i + 1][j + 1], grid[i + 1][j]))
            f.material_index = _M["soil"]
    rng = random.Random(91)
    for k in range(9):                                                                 # clods on the heap
        x, z = rng.uniform(-1.1, 1.1), rng.uniform(-0.5, 0.5)
        r = rng.uniform(0.05, 0.1)
        Lump(bm, r, (x, h(x, z) + r * 0.3, z), "soil", squash=(1.2, 0.7, 1.0), seed=k, subdiv=1)
    x, z = 0.35, 0.18                                                                  # a slab of the cut asphalt
    Bc(bm, (0.42, 0.06, 0.3), (x, h(x, z) + 0.02, z), "asphalt", yaw=24, tilt=-16)


def p_trench_ladder(bm):
    h = 3.6
    for x in (-0.22, 0.22):
        B(bm, (x - 0.012, x + 0.012), (0, h), (-0.04, 0.04), "aluminium")
        B(bm, (x - 0.03, x + 0.03), (0, 0.03), (-0.06, 0.06), "black")
    n = int(h / 0.3)
    for i in range(1, n):
        Cx(bm, 0.016, 0.44, (0, i * 0.3, 0), "aluminium", segs=8)


def p_pipe_stock(bm):
    for z in (-1.4, 1.4):
        B(bm, (-0.35, 0.35), (0, 0.1), (z - 0.05, z + 0.05), "timber")
    for x in (-0.14, 0.14):
        Cz(bm, 0.12, 4.0, (x, 0.22, 0), "steel", segs=16)
        Cz(bm, 0.105, 4.01, (x, 0.22, 0), "black", segs=16)


def p_job_box(bm):
    B(bm, (-0.6, 0.6), (0.04, 0.6), (-0.3, 0.3), "steel")
    B(bm, (-0.62, 0.62), (0.56, 0.62), (-0.32, 0.32), "steel")
    for x in (-0.55, 0.55):
        B(bm, (x - 0.05, x + 0.05), (0, 0.04), (-0.3, 0.3), "steel")
    B(bm, (-0.08, 0.08), (0.48, 0.56), (0.3, 0.33), "castiron")                   # hasp
    # a hard hat on the lid
    Lathe(bm, [(0.16, 0.0), (0.16, 0.01), (0.12, 0.02), (0.12, 0.05), (0.1, 0.11), (0.05, 0.14), (0.0, 0.15)],
          (0.2, 0.62, 0.0), "plastic_yellow", segs=16, squash=(1, 1.15))


def p_trash_pump(bm):
    for x in (-0.28, 0.28):                                                  # tube frame
        R(bm, (x, 0.02, -0.22), (x, 0.02, 0.22), 0.016, "black", segs=6)
        R(bm, (x, 0.02, -0.22), (x, 0.48, -0.22), 0.016, "black", segs=6)
        R(bm, (x, 0.02, 0.22), (x, 0.48, 0.22), 0.016, "black", segs=6)
        R(bm, (x, 0.48, -0.22), (x, 0.48, 0.22), 0.016, "black", segs=6)
    B(bm, (-0.2, 0.08), (0.1, 0.38), (-0.15, 0.15), "red")                   # engine
    Cy(bm, 0.07, 0.06, (-0.06, 0.38, 0), "red", segs=12)                     # fuel cap/tank top
    B(bm, (-0.2, 0.02), (0.38, 0.44), (-0.14, 0.1), "red")
    Cx(bm, 0.11, 0.12, (0.16, 0.2, 0), "galv", segs=16)                      # volute
    Cx(bm, 0.045, 0.1, (0.27, 0.2, 0.0), "galv", segs=10)                    # inlet toward the trench
    R(bm, (0.16, 0.3, 0), (0.16, 0.42, 0.0), 0.04, "galv", segs=10)          # outlet up
    Cy(bm, 0.05, 0.03, (-0.22, 0.2, 0.12), "black", segs=10)                 # recoil start


# --------------------------------------------------------------------------- neighbours' shopfronts
# A neighbour's ground floor is a front bay of the masonry kit (tools/data/masonry.json), laid by the place data.
# These parts fit and dress that bay, read from the same data: each opening by its use (a roll-down gate in a shop
# opening, a door and its steps, glass and mullions in a window), then a sign band, cornice and granite base on the
# face. Frame: the bay's (pivot at its x centre, y 0, wall centre z 0), so a shopfront placed on its bay fits it.
MASONRY = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "masonry.json")))
FRONTS = {b["id"]: b for b in MASONRY["bays"]}
FACE = ml.wall_mm(MASONRY) / 2000       # the bay's brick face (its wall is centred on z = 0)


def facade(bm, bay_id, seed):
    rng = random.Random(seed)
    bay = FRONTS[bay_id]
    w = bay["width_mm"] / 1000
    sign = (3.15, 3.65)
    B(bm, (-w / 2, w / 2), sign, (FACE, FACE + 0.06), rng.choice(("green", "red", "black", "plastic_blue")))
    n = min(12, int((w - 1.2) / (0.1 * 3.4)))
    glyphs(bm, n, (-n * 0.15, sign[0] + 0.12, FACE + 0.065), 0.05, "sign_white", seed, depth=0.006)
    B(bm, (-w / 2, w / 2), (sign[1], sign[1] + 0.2), (FACE, FACE + 0.16), "steel")                # cornice
    B(bm, (-w / 2, w / 2), (sign[1] + 0.12, sign[1] + 0.2), (FACE, FACE + 0.22), "steel")
    B(bm, (-w / 2, w / 2), (0.0, 0.18), (FACE, FACE + 0.03), "curb")                              # granite base
    for o in bay["openings"]:
        x0, x1 = o["x_mm"] / 1000 - w / 2, (o["x_mm"] + o["w_mm"]) / 1000 - w / 2
        y0, head = o["z_mm"] / 1000, (o["z_mm"] + o["h_mm"]) / 1000
        if o["use"] == "shop":                                       # closed roll-down gate and its box
            B(bm, (x0, x1), (0.0, 0.18), (-FACE + 0.02, FACE), "curb")                            # threshold
            B(bm, (x0, x1), (0.18, head - 0.3), (FACE - 0.05, FACE - 0.03), "gate")
            B(bm, (x0, x1), (head - 0.3, head), (FACE - 0.18, FACE), "steel")
            for xx in (x0, x1 - 0.06):
                B(bm, (xx, xx + 0.06), (0.18, head - 0.3), (FACE - 0.06, FACE), "steel")
            B(bm, (x0 + 0.05, x1 - 0.05), (0.18, 0.24), (FACE - 0.06, FACE - 0.02), "steel")     # bottom bar
            Bc(bm, (0.08, 0.06, 0.04), ((x0 + x1) / 2, 0.33, FACE - 0.01), "castiron")            # padlock
        elif o["use"] == "door":                                     # residential door in a frame, two steps up
            B(bm, (x0, x1), (y0, head), (-FACE + 0.05, -FACE + 0.1), "timber")
            B(bm, (x0 + 0.05, x1 - 0.05), (0.39, 2.3), (-FACE + 0.1, -FACE + 0.15), "green")
            B(bm, (x0 + 0.05, x1 - 0.05), (2.35, head - 0.05), (-FACE + 0.1, -FACE + 0.11), "glass")
            B(bm, (x0 + 0.05, x1 - 0.05), (2.3, 2.35), (-FACE + 0.1, -FACE + 0.15), "timber")
            Cz(bm, 0.02, 0.05, (x1 - 0.15, 1.25, -FACE + 0.17), "galv", segs=8)
            for i, y in enumerate((0.0, 0.17)):
                B(bm, (x0, x1), (y, y + 0.17), (-FACE + 0.1, FACE + 0.3 - i * 0.3), "curb")
            B(bm, (x1 + 0.08, x1 + 0.18), (1.2, 1.45), (FACE, FACE + 0.01), "galv")              # buzzer panel
        elif o["use"] == "window":                                   # plate glass in a steel frame
            B(bm, (x0, x1), (y0, head), (-FACE + 0.1, -FACE + 0.12), "glass")
            for yy in (y0, 2.4, head - 0.05):
                B(bm, (x0, x1), (yy, yy + 0.05), (-FACE + 0.1, -FACE + 0.16), "steel")
            for xx in (x0, (x0 + x1) / 2 - 0.03, x1 - 0.06):
                B(bm, (xx, xx + 0.06), (y0, head), (-FACE + 0.1, -FACE + 0.16), "steel")


def p_facade_a(bm):
    facade(bm, "front_shop", 101)


def p_facade_b(bm):
    facade(bm, "front_shop_door", 103)


def p_facade_c(bm):
    facade(bm, "front_mixed", 107)


def p_facade_side(bm):
    facade(bm, "front_house", 109)


# =========================================================================== the paving's primitives
def p_flag(col=0, row=0):
    """One 5 x 5 ft sidewalk flag, 4 in thick, its tooled edge. Its top is the texture's tile (col, row): the
    variants differ only in that, so the viewer's "turn" mirrors and tones each its own way, and a walk of them,
    turned at random, doesn't repeat (paving rows draw each flag from the variants, tools/placement/rows.py)."""
    def build(bm):
        h = PAVING["flag"]["nominal_m"] / 2
        flag(bm, [(-h, -h), (h, -h), (h, h), (-h, h)], 0.0, FLAG_T, rect_uv((-h, h, -h, h), col, row))
        paving_uvs(bm)
    return build


def p_curb_stone(bm):
    """One 12 ft granite curb stone, its rounded edge to the front (+z)."""
    h = PAVING["curb"]["straight_m"][1] / 2
    curb_stone(bm, [((-h, 0.0), (0.0, 1.0)), ((h, 0.0), (0.0, 1.0))], [CURB_D] * 2, [CURB_D] * 2, 0.0)
    paving_uvs(bm)


def paving_entry(walks=(), curbs=(), corner=None, of=None):
    """kit.json's record of a paved part (a composite): its children and their ids, its frontages, and what its
    layout's checks proved. of: the corner's ids are the street kit's corner's, under this prefix."""
    flags = [f for w in walks for f in w["flags"]] + (corner["flags"] if corner else [])
    stones = [s for c in curbs for s in c["stones"]] + (corner["stones"] if corner else [])
    e = {"model": "paving: tools/data/paving.json, laid by tools/paving_layout.py", "children": {}}
    if flags:
        e["children"]["flag"] = {"count": len(flags), "cut": sum(1 for f in flags if f["cut"]),
                                 "ids": "<walk>/f<row>-<col>, a letter after it for each piece of a cut flag"}
    if stones:
        e["children"]["curb_stone"] = {"count": len(stones), "ids": "<walk>/k<n>"}
    if corner:
        e["children"]["ramp"] = {"count": len(corner["ramps"]), "ids": "corner/ramp<n>"}
    if of:
        e["ids_under"] = of
    if walks:
        e["frontages"] = {w["name"]: [round(x, 3) for x in w["frontages"]] for w in walks}
    e["check"] = [f for w in walks for f in pl.check_walk(PAVING, w)] + \
        [f for c in curbs for f in pl.check_curb(PAVING, c)] + (pl.check_corner(PAVING, corner) if corner else [])
    return e


def paving_extra():
    """kit.json's paving recipe: the material table and the two primitives, with their masses."""
    f, c = PAVING["flag"], PAVING["curb"]
    rho = {k: v["density_kg_m3"] for k, v in PAVING["materials"].items()}
    return {"model": "recipe + deltas (DESIGN.md §9 Composite parts); data in tools/data/paving.json",
            "materials_table": PAVING["materials"],
            "flag": dict(f, mass_kg=round(f["nominal_m"] ** 2 * f["thickness_m"] * rho[f["material"]])),
            "curb": dict(c, mass_kg=round(c["straight_m"][1] * c["top_m"] * c["depth_m"] * rho[c["material"]]))}


# =========================================================================== parts
PLACE = {"place_frame": True, "recenter": True, "bevel": 0}
PAVED = dict(PLACE, uv="own")          # paved parts write their flags' UVs (paving_uvs projects the rest)
PARTS = [
    ("avenue_sidewalk", "Avenue sidewalk", "ground", p_avenue_sidewalk, PAVED),
    ("side_sidewalk", "Side street sidewalk", "ground", p_side_sidewalk, PAVED),
    ("corner", "Corner and ramps", "ground", p_corner, PAVED),
    ("road_avenue", "Avenue", "ground", p_road_avenue, PLACE),
    ("road_side", "Side street", "ground", p_road_side, PLACE),
    ("trench", "Service dig", "work", p_trench, PLACE),
    ("pump_hose", "Pump hoses", "work", p_pump_hose, PLACE),
    ("tree_pit", "Tree pit and guard", "street", p_tree_pit, {}),
    ("hydrant", "Hydrant", "street", p_hydrant, {}),
    ("lamp_pole", "Street light", "street", p_lamp_pole, {}),
    ("signal_pole", "Signal pole", "street", p_signal_pole, {}),
    ("signal_pole_side", "Signal pole, side street", "street", p_signal_pole_side, {}),
    ("ped_post", "Ped signal post", "street", p_ped_post, {}),
    ("sign_pole", "Parking sign", "street", p_sign_pole, {}),
    ("sign_pole_hydrant", "No standing sign", "street", p_sign_pole_hydrant, {}),
    ("muni_meter", "Parking meter", "street", p_muni_meter, {}),
    ("litter_basket", "Litter basket", "street", p_litter_basket, {}),
    ("letter_box", "Letter box", "street", p_letter_box, {}),
    ("newsracks", "Newsracks", "street", p_newsracks, {}),
    ("bike_rack", "Bike rack", "street", p_bike_rack, {}),
    ("catch_basin", "Catch basin", "street", p_catch_basin, {}),
    ("manhole_cover", "Manhole cover", "street", p_manhole_cover, {}),
    ("valve_box", "Valve box", "street", p_valve_box, {}),
    ("cellar_doors", "Cellar doors", "street", p_cellar_doors, {}),
    ("cone", "Cone", "work", p_cone, {}),
    ("drum", "Drum", "work", p_drum, {}),
    ("barricade", "Barricade", "work", p_barricade, {}),
    ("sign_stand", "Sign stand", "work", p_sign_stand, {}),
    ("road_plate", "Road plate", "work", p_road_plate, {}),
    ("spoil_pile", "Spoil container", "work", p_spoil_pile, {}),
    ("trench_ladder", "Ladder", "work", p_trench_ladder, {}),
    ("pipe_stock", "Pipe stock", "work", p_pipe_stock, {}),
    ("job_box", "Job box", "work", p_job_box, {}),
    ("trash_pump", "Trash pump", "work", p_trash_pump, {}),
    ("facade_a", "Shopfront for a shop front bay", "neighbours", p_facade_a, {}),
    ("facade_b", "Shopfront for a shop and door bay", "neighbours", p_facade_b, {}),
    ("facade_c", "Shopfront for a door, window and shop bay", "neighbours", p_facade_c, {}),
    ("facade_side", "Front for a house front bay", "neighbours", p_facade_side, {}),
    ("flag", "Sidewalk flag, 5 x 5 ft", "paving", p_flag(), {"recenter": True, "bevel": 0, "uv": "own"}),
    ("flag_b", "Sidewalk flag, 5 x 5 ft (b)", "paving", p_flag(1, 0), {"recenter": True, "bevel": 0, "uv": "own"}),
    ("flag_c", "Sidewalk flag, 5 x 5 ft (c)", "paving", p_flag(0, 1), {"recenter": True, "bevel": 0, "uv": "own"}),
    ("flag_d", "Sidewalk flag, 5 x 5 ft (d)", "paving", p_flag(1, 1), {"recenter": True, "bevel": 0, "uv": "own"}),
    ("curb_stone", "Granite curb stone, 12 ft", "paving", p_curb_stone, {"recenter": True, "bevel": 0, "uv": "own"}),
]

# Flush parts (catch basin, covers, cellar doors) are modelled with their top at y = 0, and that is their pivot,
# so they place at the surface they sit in. Shopfronts keep their masonry bay's frame, so they sit on their bay.
FLUSH = {"catch_basin", "manhole_cover", "valve_box", "cellar_doors"}
FACADES = {"facade_a", "facade_b", "facade_c", "facade_side"}
BOXY = {"muni_meter", "job_box", "road_plate", "cellar_doors"}


def opts_for(pid, o):
    if o.get("place_frame") or pid in ("flag", "flag_b", "flag_c", "flag_d", "curb_stone"):
        return o
    out = {"recenter": pid not in FLUSH and pid not in FACADES, "bevel": 0.004 if pid in BOXY else 0}
    if pid in FLUSH:
        out["meta"] = {"flush": True}
    return out


if __name__ == "__main__":
    run("street", "Street corner", MATERIALS, [(*p[:4], opts_for(p[0], p[4])) for p in PARTS], fmt="gltf", uv="cube",
        image_format="JPEG", crease=50,
        extra={"looks": LOOKS, "paving": paving_extra(),
               "composites": {"avenue_sidewalk": paving_entry([AV_WALK], [AV_CURB]),
                              "side_sidewalk": paving_entry([SIDE_WALK], [SIDE_CURB]),
                              "corner": paving_entry(corner=CORNER)},
               "place": {"frame": "the café's: x east along the avenue from the café's side wall inner face, y up "
                                  f"from the gutters, z south (building line z = {BLDG_Z}, curb face z = "
                                  f"{CURB_AV:.3f})",
                         "sidewalk": WALK, "curb_avenue": round(CURB_AV, 4), "curb_side": round(CURB_SIDE, 4),
                         "far_avenue": round(FAR_AV, 4), "far_side": round(FAR_SIDE, 4),
                         "lanes": [round(v, 4) for v in LANES], "side_lane": [round(v, 4) for v in SIDE_LANE],
                         "crown": {"avenue": round(CROWN_AV, 4), "side": round(CROWN_SIDE, 4), "taper": TAPER,
                                   "shape": "parabolic, 0 at the curbs; the avenue's runs through the "
                                            "intersection, the side street's fades out over the taper before it"},
                         "basins": [[round(x, 4), round(z, 4)] for x, z, _ in BASINS],
                         "traffic": "avenue one-way westbound, side street one-way southbound"},
               "notes": {"flush": "catch_basin, manhole_cover, valve_box and cellar_doors have their pivot at their "
                                  "top surface: place them at the surface they sit in (y 0 in the gutter, 0.15 in "
                                  "the walk)",
                         "facades": "shopfronts for the masonry kit's front bays (facade_a on front_shop, facade_b "
                                    "on front_shop_door, facade_c on front_mixed, facade_side on front_house): "
                                    "pivot at the bay's, so place one where its bay is, turned the same"}})
