"""Build the street corner kit with Blender's Python module (pip install bpy).

Run:  python3 tools/build_street_kit.py            (--no-thumbs to skip renders, --only <part> ... for some)
Writes site/kit/street/: <part>.gltf + .bin per part, the shared tiling textures in textures/, thumbs/ and kit.json.

The street corner in front of the café (tools/build_cafe_kit.py): sidewalks, the corner with its ramps, the avenue
and the side street, a water-service dig in the avenue's parking lane, street furniture, a work zone and the
neighbours' ground floors. Spec: project file clutter/Street kit spec.md.

Ground parts (sidewalks, corner, roads, trench, hose) are modelled in the café's frame and carry pivot_at, the
spot they sit at. Frame: x east along the avenue (x = 0 is the café's side wall inner face, -0.33 its outer face),
y up from the road surface, z south toward the avenue (the building line is z = 0.1). The avenue is one-way
westbound, the side street one-way southbound. Props have their pivot at the bottom centre, front +z.

Looks: Lit (as built), Power off (every street light and signal dark), X-ray (paving, curb and soil at 0.12
opacity, so the buried mains and services show), and X-ray with the power off.
"""
import math
import random
import tempfile

import textures as tx
from kitlib import Matrix, Vector, box, cyl, lathe, loft, lump, mat, path_tube, ring, rod, run, rz

TEX = tempfile.mkdtemp(prefix="street_tex_")

# --------------------------------------------------------------------------- the plan (metres, café frame)
WALL_OUT = -0.33        # café side wall outer face (building line on the side street)
BLDG_Z = 0.1            # building line on the avenue
WALK = 0.15             # sidewalk top
CURB_AV = 5.59          # avenue curb face (z)
CURB_SIDE = -4.9        # side street curb face (x)
GUTTER = 0.3
FAR_AV = 17.2           # far curb of the avenue
FAR_SIDE = -14.0        # far edge of the side street
EAST, NORTH = 46.0, -28.0
RETURN_R = 3.0          # curb return radius at the corner
PIT = (1.52, 3.05)      # tree pit, z by x
PIT_Z = 4.55
PIT_X = (10.5, 18.5, 26.5, 34.5, 42.5)
CELLAR_HOLE = (-1.65, -0.45, -17.5, -16.1)   # x0, x1, z0, z1
TRENCH = (6.0, 7.3, 5.75, 7.6)               # x0, x1, z0, z1
TRENCH_BOT = -2.0
LANES = (5.59, 8.03, 11.38, 14.73, 17.2)     # parking, travel, travel, parking (z)
SIDE_LANE = (-11.5, -7.3)                    # the side street's travel lane (x)


# --------------------------------------------------------------------------- materials
def flat(tex):
    """Drops a texture set's normal map where the relief is too faint to see on a phone (saves kit size)."""
    return {k: v for k, v in tex.items() if k != "normal_tex"}


MATERIALS = {
    # tiling, at their real sizes (tile = metres per texture repeat)
    "sidewalk":       mat((1, 1, 1), rough=1.0, tile=1.524, **tx.make_flag(TEX, "sidewalk")),
    "sidewalk_ruined": mat((1, 1, 1), rough=1.0, tile=1.524, **tx.make_flag(TEX, "sidewalk_ruined", seed=173, ruin=1.0)),
    "asphalt":        mat((1, 1, 1), rough=1.0, tile=3.0, **tx.make_asphalt(TEX, "asphalt")),
    "asphalt_ruined": mat((1, 1, 1), rough=1.0, tile=3.0, **tx.make_asphalt_ruined(TEX)),
    "curb":           mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_granite(TEX, "curb"))),
    "soil":           mat((1, 1, 1), rough=1.0, tile=1.5, **tx.make_soil(TEX, "soil")),
    "mud":            mat((1, 1, 1), rough=1.0, tile=1.5, **flat(tx.make_soil(TEX, "mud", seed=205, wet=1.0))),
    "domes":          mat((1, 1, 1), rough=1.0, tile=0.1, **tx.make_domes(TEX)),
    "brick":          mat((1, 1, 1), rough=1.0, tile=0.4064, **tx.make_brick_wall(TEX, "brick", tint=(0.42, 0.22, 0.15))),
    "brick_b":        mat((1, 1, 1), rough=1.0, tile=0.4064, **flat(tx.make_brick_wall(TEX, "brick_b", seed=93, tint=(0.52, 0.36, 0.24)))),
    "rust":           mat((1, 1, 1), metal=0.6, rough=1.0, tile=0.8, **tx.make_rust(TEX)),
    "diamond":        mat((1, 1, 1), metal=0.85, rough=1.0, tile=0.12, **tx.make_diamond_plate(TEX)),
    "steel":          mat((1, 1, 1), metal=0.85, rough=1.0, tile=0.8, **flat(tx.make_metal(TEX, "steel"))),
    "gate":           mat((1, 1, 1), metal=0.7, rough=1.0, tile=0.6, **tx.make_gate(TEX)),
    "plywood":        mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_wood(TEX, "plywood", seed=241, tint=(0.55, 0.42, 0.26)))),
    "timber":         mat((1, 1, 1), rough=1.0, tile=0.8, **flat(tx.make_wood(TEX, "timber", seed=243, tint=(0.36, 0.26, 0.15)))),
    # plain
    "paint_white":    mat((0.85, 0.85, 0.82), rough=0.6),
    "paint_white_worn": mat((0.48, 0.48, 0.45), rough=0.8),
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
    "glass":          mat((0.05, 0.07, 0.07), rough=0.03, alpha=0.35),
    "screen":         mat((0.04, 0.06, 0.07), rough=0.15),
    "water":          mat((0.05, 0.06, 0.04), rough=0.02, alpha=0.85),
    "bark":           mat((0.30, 0.27, 0.22), rough=0.9),
    "bark_pale":      mat((0.20, 0.19, 0.15), rough=0.85),
    "leaf":           mat((0.06, 0.17, 0.04), rough=0.7),
    "leaf_b":         mat((0.09, 0.21, 0.05), rough=0.7),
    "hose":           mat((0.12, 0.25, 0.55), rough=0.55),
    "hose_black":     mat((0.04, 0.04, 0.04), rough=0.6),
    # powered: these go dark with the "Power off" look
    "glow_lamp":      mat((1.0, 0.82, 0.55), rough=0.3, emit=(1.0, 0.70, 0.40), strength=2.0),
    "glow_red":       mat((1.0, 0.10, 0.05), rough=0.3, emit=(1.0, 0.06, 0.02), strength=1.8),
    "glow_amber":     mat((1.0, 0.55, 0.05), rough=0.3, emit=(1.0, 0.45, 0.02), strength=1.8),
    "glow_green":     mat((0.30, 1.0, 0.60), rough=0.3, emit=(0.10, 1.0, 0.50), strength=1.8),
}

GROUND = ["sidewalk", "sidewalk_ruined", "asphalt", "asphalt_ruined", "curb", "soil", "mud", "domes"]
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
def V(p):
    return Vector((p[0], -p[2], p[1]))


def B(bm, xs, ys, zs, m, rot=None):
    """Axis-aligned box spanning the given ranges (any order)."""
    (x0, x1), (y0, y1), (z0, z1) = sorted(xs), sorted(ys), sorted(zs)
    return box(bm, (x1 - x0, z1 - z0, y1 - y0), V(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)), m, rot)


def Bc(bm, size, c, m, yaw=0.0, tilt=0.0, roll=0.0):
    """Box of size (w, h, d) centred at c, turned yaw degrees about Y, then tilted about its own X, rolled about Z."""
    rot = rz(yaw) @ Matrix.Rotation(math.radians(tilt), 3, "X") @ Matrix.Rotation(math.radians(roll), 3, "Y")
    return box(bm, (size[0], size[2], size[1]), V(c), m, rot)


def R(bm, a, b, r, m, segs=8):
    return rod(bm, V(a), V(b), r, m, segs)


def Cy(bm, r, h, base, m, segs=16, r2=None):
    """Upright cylinder (or cone) standing on base."""
    return cyl(bm, r, h, V((base[0], base[1] + h / 2, base[2])), m, segs=segs, r2=r2)


def Cx(bm, r, length, c, m, segs=12):
    return cyl(bm, r, length, V(c), m, axis="X", segs=segs)


def Cz(bm, r, length, c, m, segs=12):
    return cyl(bm, r, length, V(c), m, axis="Y", segs=segs)


def Tube(bm, pts, r, m, segs=8):
    path_tube(bm, [V(p) for p in pts], r, m, segs=segs)


def Lathe(bm, profile, base, m, segs=20, cap_start=True, cap_end=True, squash=(1, 1)):
    """Solid of revolution about the vertical through base: profile [(radius, height), ...] bottom to top."""
    return lathe(bm, profile, V(base), m, segs=segs, cap_start=cap_start, cap_end=cap_end, squash=squash)


def Ring(bm, radius, t, c, m, axis="y", segs=24):
    ring(bm, radius, t, V(c), m, axis={"y": "Z", "z": "Y", "x": "X"}[axis], segs=segs, tube_segs=6)


def Lump(bm, r, c, m, squash=(1, 1, 1), rough=0.18, seed=0, subdiv=2):
    return lump(bm, r, V(c), m, squash=(squash[0], squash[2], squash[1]), rough=rough, seed=seed, subdiv=subdiv)


def glyphs(bm, count, origin, cell, m, seed, depth=0.006, vertical=False, yaw=0.0):
    """Made-up characters (no real text or brands): strokes on a 3 x 5 grid, facing +z (turned by yaw about Y
    around origin). origin = (left x, bottom y, face z)."""
    rng = random.Random(seed)
    strokes = [((0, 4), (2, 4)), ((0, 2), (2, 2)), ((0, 0), (2, 0)), ((0, 0), (0, 4)), ((2, 0), (2, 4)),
               ((1, 0), (1, 4)), ((0, 2), (0, 4)), ((2, 0), (2, 2)), ((0, 0), (0, 2)), ((2, 2), (2, 4)),
               ((0, 4), (2, 2)), ((0, 0), (2, 2)), ((1, 2), (2, 4))]
    t = cell * 0.35
    Y = rz(yaw)
    o = Vector(origin)
    for g in range(count):
        ox = (0 if vertical else g * cell * 3)
        oy = -(g * cell * 5.5 if vertical else 0)
        picks = rng.sample(strokes, rng.randint(3, 5))
        if not any(a[0] == b[0] for a, b in picks):
            picks.append(((1, 0), (1, 4)))
        for (x0, y0), (x1, y1) in picks:
            a = (ox + x0 * cell, oy + y0 * cell)
            b = (ox + x1 * cell, oy + y1 * cell)
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            local = Vector(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0))
            off = Y @ V(local)
            box(bm, (length + t, depth, t), V(o) + off, m,
                rot=Y @ Matrix.Rotation(-math.radians(ang), 3, "Y"))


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


def rects_minus(x0, x1, z0, z1, holes):
    """Splits a rectangle into rectangles that leave out the holes (x0, x1, z0, z1): strips along x."""
    hs = [(max(a, x0), min(b, x1), max(c, z0), min(d, z1)) for a, b, c, d in holes]
    hs = [h for h in hs if h[0] < h[1] and h[2] < h[3]]
    xs = sorted({x0, x1, *[h[0] for h in hs], *[h[1] for h in hs]})
    out = []
    for a, b in zip(xs, xs[1:]):
        cuts = sorted((h[2], h[3]) for h in hs if h[0] < b and h[1] > a)
        z = z0
        for c, d in cuts:
            if c > z:
                out.append((a, b, z, c))
            z = max(z, d)
        if z < z1:
            out.append((a, b, z, z1))
    return out


def slab(bm, x0, x1, z0, z1, y0, y1, m, holes=()):
    for a, b, c, d in rects_minus(x0, x1, z0, z1, holes):
        B(bm, (a, b), (y0, y1), (c, d), m)


# =========================================================================== ground (modelled in the café's frame)
def heaved(rng, cx, cz, n=3):
    """Flags lifted by a street tree's roots beside its pit: footprints and tilts (for the ruined sidewalk)."""
    out = []
    f = 1.524
    spots = [(cx - PIT[1] / 2 - f / 2, cz), (cx + PIT[1] / 2 + f / 2, cz), (cx, cz - PIT[0] / 2 - f / 2 - 0.05)]
    for x, z in rng.sample(spots, n):
        out.append((x - f / 2 + 0.01, x + f / 2 - 0.01, z - f / 2 + 0.01, z + f / 2 - 0.01,
                    rng.uniform(-9, 9), rng.uniform(-6, 6), rng.uniform(0.04, 0.12)))
    return out


def lift_flags(bm, flags, m):
    for x0, x1, z0, z1, tilt, roll, lift in flags:
        Bc(bm, (x1 - x0, 0.1, z1 - z0), ((x0 + x1) / 2, WALK - 0.05 + lift, (z0 + z1) / 2), m, tilt=tilt, roll=roll)


def p_avenue_sidewalk(bm, ruined=False):
    walk = "sidewalk_ruined" if ruined else "sidewalk"
    pits = [(x - PIT[1] / 2, x + PIT[1] / 2, PIT_Z - PIT[0] / 2, PIT_Z + PIT[0] / 2) for x in PIT_X]
    flags = []
    if ruined:
        rng = random.Random(303)
        for x in PIT_X:
            flags += heaved(rng, x, PIT_Z, n=rng.choice((1, 2, 2, 3)))
    curb_in = CURB_AV - 0.15
    slab(bm, WALL_OUT, EAST, BLDG_Z, curb_in, -0.1, WALK, walk, pits + [f[:4] for f in flags])
    lift_flags(bm, flags, walk)
    B(bm, (WALL_OUT, EAST), (-0.3, WALK), (curb_in, CURB_AV), "curb")                  # granite curb
    slab(bm, WALL_OUT, EAST, CURB_AV, CURB_AV + GUTTER, -0.1, 0.004, walk,            # concrete gutter strip
         [(TRENCH[0], TRENCH[1], TRENCH[2], TRENCH[3])])


def p_avenue_sidewalk_ruined(bm):
    p_avenue_sidewalk(bm, ruined=True)


def p_side_sidewalk(bm, ruined=False):
    walk = "sidewalk_ruined" if ruined else "sidewalk"
    flags = []
    if ruined:
        rng = random.Random(307)
        f = 1.524
        for z in (-6.0, -22.5):
            x = CURB_SIDE + 0.15 + f / 2 + 0.2
            flags.append((x - f / 2, x + f / 2, z - f / 2, z + f / 2, rng.uniform(-6, 6), rng.uniform(-8, 8),
                          rng.uniform(0.03, 0.08)))
    curb_in = CURB_SIDE + 0.15
    slab(bm, curb_in, WALL_OUT, NORTH, BLDG_Z, -0.1, WALK, walk, [CELLAR_HOLE] + [f[:4] for f in flags])
    lift_flags(bm, flags, walk)
    B(bm, (CURB_SIDE, curb_in), (-0.3, WALK), (NORTH, BLDG_Z), "curb")
    B(bm, (CURB_SIDE - GUTTER, CURB_SIDE), (-0.1, 0.004), (NORTH, BLDG_Z), walk)


def p_side_sidewalk_ruined(bm):
    p_side_sidewalk(bm, ruined=True)


# the corner: a heightfield over the quadrant, its outside points pulled onto the curb line
CX0, CX1, CZ0, CZ1 = CURB_SIDE, WALL_OUT, BLDG_Z, CURB_AV
ARC_C = (CURB_SIDE + RETURN_R, CURB_AV - RETURN_R)
RAMP_W, RAMP_RUN, DOMES = 1.2, 1.8, 0.6
RAMP_AV_X, RAMP_SIDE_Z = -2.7, 3.1


def curb_dist(x, z):
    """Signed distance inside the curb line (straight runs and the 3 m return), metres."""
    cx, cz = ARC_C
    if x < cx and z > cz:
        return RETURN_R - math.hypot(x - cx, z - cz)
    return min(CURB_AV - z, x - CURB_SIDE)


def to_curb(x, z):
    """The nearest point on the curb line, for a point outside it."""
    cx, cz = ARC_C
    if x < cx and z > cz:
        d = math.hypot(x - cx, z - cz)
        return cx + (x - cx) * RETURN_R / d, cz + (z - cz) * RETURN_R / d
    return (x, min(z, CURB_AV)) if CURB_AV - z < x - CURB_SIDE else (max(x, CURB_SIDE), z)


def ramp_at(x, z):
    """Height drop and surface for a point: (top y, material) — ramps run down to the road at the curb."""
    d = curb_dist(x, z)
    y, m = WALK, "sidewalk"
    for along, centre in (("x", RAMP_AV_X), ("z", RAMP_SIDE_Z)):
        off = abs((x if along == "x" else z) - centre)
        if off > RAMP_W / 2 + 0.6:
            continue
        k = min(1.0, max(0.0, d / RAMP_RUN))
        side = max(0.0, (off - RAMP_W / 2) / 0.6)                   # flared sides
        ry = WALK * max(k, side)
        if ry < y:
            y = ry
    if d < 0.15 and y >= WALK - 1e-6:
        m = "curb"
    return y, m


def p_corner(bm, ruined=False):
    walk = "sidewalk_ruined" if ruined else "sidewalk"
    step = 0.1
    nx, nz = int(round((CX1 - CX0) / step)), int(round((CZ1 - CZ0) / step))
    xs = [CX0 + (CX1 - CX0) * i / nx for i in range(nx + 1)]
    zs = [CZ0 + (CZ1 - CZ0) * k / nz for k in range(nz + 1)]
    pt = {}
    for i, x in enumerate(xs):
        for k, z in enumerate(zs):
            inside = curb_dist(x, z) >= 0
            px, pz = (x, z) if inside else to_curb(x, z)
            pt[i, k] = (px, ramp_at(px, pz)[0] if inside else ramp_at(px, pz)[0], pz, inside)
    from kitlib import _M
    verts = {key: bm.verts.new(V((p[0], p[1], p[2]))) for key, p in pt.items()}
    for i in range(nx):
        for k in range(nz):
            keys = [(i, k), (i, k + 1), (i + 1, k + 1), (i + 1, k)]
            if not any(pt[q][3] for q in keys):
                continue
            vs = [verts[q] for q in keys]
            if len({tuple(round(c, 5) for c in v.co) for v in vs}) < 3:
                continue
            try:
                f = bm.faces.new(vs)
            except ValueError:
                continue
            f.normal_update()
            if f.normal.z < 0:
                f.normal_flip()
            cxm = sum(pt[q][0] for q in keys) / 4
            czm = sum(pt[q][2] for q in keys) / 4
            m = ramp_at(cxm, czm)[1]
            f.material_index = _M[walk if m == "sidewalk" else m]
    # curb face: down from the top to the road along the curb line, then the gutter strip outside it
    line = [(CURB_SIDE, z) for z in [CZ0 + (ARC_C[1] - CZ0) * t / 8 for t in range(8)]]
    line += [(ARC_C[0] - RETURN_R * math.cos(a), ARC_C[1] + RETURN_R * math.sin(a))
             for a in [math.pi / 2 * t / 24 for t in range(25)]]
    line += [(x, CURB_AV) for x in [ARC_C[0] + (CX1 - ARC_C[0]) * t / 8 for t in range(1, 9)]]
    for (x0, z0), (x1, z1) in zip(line, line[1:]):
        y0, y1 = ramp_at(x0, z0 - 1e-4 if z0 >= CURB_AV else z0)[0], ramp_at(x1, z1)[0]
        if max(y0, y1) > 0.002:
            f = quad(bm, [(x0, -0.3, z0), (x1, -0.3, z1), (x1, max(y1, 0.0), z1), (x0, max(y0, 0.0), z0)], "curb")
            f.normal_update()
        # gutter: 0.3 m outward of the curb line
        def out(x, z):
            nxo, nzo = (x - ARC_C[0], z - ARC_C[1]) if (x < ARC_C[0] and z > ARC_C[1]) else \
                ((0, 1) if z >= CURB_AV - 1e-6 else (-1, 0))
            ln = math.hypot(nxo, nzo)
            return x + nxo / ln * GUTTER, z + nzo / ln * GUTTER
        a, b = out(x0, z0), out(x1, z1)
        quad(bm, [(x0, 0.004, z0), (a[0], 0.004, a[1]), (b[0], 0.004, b[1]), (x1, 0.004, z1)], walk)
    # detectable-warning pads: the bottom 0.6 m of each ramp, a few mm proud of its surface
    for along, centre in (("x", RAMP_AV_X), ("z", RAMP_SIDE_Z)):
        n = 8
        prev = None
        for i in range(n + 1):
            u = centre - RAMP_W / 2 + RAMP_W * i / n
            if along == "x":
                zc = to_curb(u, CURB_AV + 1)[1] - 0.02
                a, b = (u, zc - DOMES), (u, zc)
            else:
                xc = to_curb(CURB_SIDE - 1, u)[0] + 0.02
                a, b = (xc + DOMES, u), (xc, u)
            ya, yb = ramp_at(*a)[0] + 0.004, ramp_at(*b)[0] + 0.004
            cur = ((a[0], ya, a[1]), (b[0], yb, b[1]))
            if prev:
                f = quad(bm, [prev[0], prev[1], cur[1], cur[0]], "domes")
            prev = cur
    import bmesh
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bm.normal_update()
    for f in bm.faces:            # every face of the corner looks up or outward
        if f.normal.z < -0.1:
            f.normal_flip()


def p_corner_ruined(bm):
    p_corner(bm, ruined=True)


def p_road_avenue(bm, ruined=False):
    ash = "asphalt_ruined" if ruined else "asphalt"
    paint = "paint_white_worn" if ruined else "paint_white"
    slab(bm, FAR_SIDE, EAST, CURB_AV, FAR_AV, -0.25, 0.0, ash, [TRENCH])
    # far curb, on the other side of the avenue
    B(bm, (FAR_SIDE, EAST), (-0.3, WALK), (FAR_AV, FAR_AV + 0.15), "curb")
    # dashed lane line at z 11.38 (3 m dash, 9 m gap), from the stop bar east
    x = 0.4 + 3.0
    while x < EAST - 1:
        B(bm, (x, min(EAST, x + 3.0)), (0.0, 0.004), (LANES[2] - 0.05, LANES[2] + 0.05), paint)
        x += 12.0
    # ladder crosswalk across the avenue: bars along x, 0.6 wide with 0.6 gaps, between two edge lines
    z = CURB_AV + 0.3
    while z + 0.6 <= FAR_AV - 0.2:
        B(bm, (-4.4, -1.4), (0.0, 0.004), (z, z + 0.6), paint)
        z += 1.2
    for x0 in (-4.4, -1.6):
        B(bm, (x0, x0 + 0.2), (0.0, 0.004), (CURB_AV + 0.3, FAR_AV - 0.1), paint)
    B(bm, (-0.2, 0.4), (0.0, 0.004), (LANES[1], LANES[3]), paint)                        # stop bar


def p_road_avenue_ruined(bm):
    p_road_avenue(bm, ruined=True)


def p_road_side(bm):
    slab(bm, FAR_SIDE, CURB_SIDE, NORTH, CURB_AV, -0.25, 0.0, "asphalt")
    x = FAR_SIDE + 0.3
    while x + 0.6 <= CURB_SIDE - 0.3:
        B(bm, (x, x + 0.6), (0.0, 0.004), (1.6, 4.6), "paint_white")
        x += 1.2
    for z0 in (1.6, 4.4):
        B(bm, (FAR_SIDE + 0.3, CURB_SIDE - 0.3), (0.0, 0.004), (z0, z0 + 0.2), "paint_white")
    B(bm, SIDE_LANE, (0.0, 0.004), (0.6, 1.2), "paint_white")                              # stop bar


# --------------------------------------------------------------------------- the dig
def p_trench(bm, state="as_left"):
    x0, x1, z0, z1 = TRENCH
    bot = TRENCH_BOT
    # soil walls (faces looking into the trench) and the floor, as thin slabs so both sides read
    for xs, zs in (((x0 - 0.05, x0), (z0, z1)), ((x1, x1 + 0.05), (z0, z1)),
                   ((x0 - 0.05, x1 + 0.05), (z0 - 0.05, z0)), ((x0 - 0.05, x1 + 0.05), (z1, z1 + 0.05))):
        B(bm, xs, (bot, -0.25), zs, "soil")
    B(bm, (x0, x1), (bot - 0.05, bot), (z0, z1), "mud")
    if state == "ruined":                                           # silted up nearly to the road
        B(bm, (x0, x1), (bot, -0.35), (z0, z1), "mud")
    else:
        Lump(bm, 0.25, (x0 + 0.35, bot + 0.01, z0 + 0.5), "water", squash=(1.4, 0.02, 1.0), rough=0.1, seed=3, subdiv=2)
    if state == "damaged":                                          # standing water to -0.9
        B(bm, (x0 + 0.001, x1 - 0.001), (bot, -0.9), (z0 + 0.001, z1 - 0.001), "water")
    # shoring: plywood sheets on the long (z) walls, uprights, and two hydraulic struts across x
    t = 0.019
    top = -0.25 if state != "ruined" else -0.15
    for xp, s in ((x0, 1), (x1, -1)):
        B(bm, (xp, xp + s * t), (bot + 0.1, top + 0.15), (z0 + 0.05, z1 - 0.05), "plywood")
        for zc in (z0 + 0.45, z1 - 0.45):
            B(bm, (xp + s * t, xp + s * (t + 0.09)), (bot + 0.15, top + 0.2), (zc - 0.045, zc + 0.045), "timber")
    for zc in (z0 + 0.45, z1 - 0.45):
        for i, yy in enumerate((-0.6, -1.4)):
            a = x0 + t + 0.09
            b = x1 - t - 0.09
            if state == "damaged" and zc > z0 + 1 and i == 0:       # this strut let go and lies in the water
                R(bm, (a + 0.1, bot + 0.07, zc - 0.2), (b - 0.05, bot + 0.3, zc + 0.15), 0.035, "plastic_yellow")
                continue
            Cx(bm, 0.04, (b - a) * 0.55, (a + (b - a) * 0.275, yy, zc), "plastic_yellow", segs=10)
            Cx(bm, 0.022, (b - a) * 0.5, (a + (b - a) * 0.75, yy, zc), "galv", segs=8)
            for xe, s in ((a, 1), (b, -1)):
                B(bm, (xe, xe + s * 0.02), (yy - 0.08, yy + 0.08), (zc - 0.06, zc + 0.06), "galv")


def p_trench_damaged(bm):
    p_trench(bm, "damaged")


def p_trench_ruined(bm):
    p_trench(bm, "ruined")


PUMP = (8.3, 0.0, 7.2)


def p_pump_hose(bm):
    # suction: a stiff ribbed hose up from the trench bottom, over the edge, to the pump's inlet
    Tube(bm, [(6.4, -1.85, 6.9), (6.4, -1.6, 7.3), (6.4, -0.6, 7.5), (6.4, -0.1, 7.56), (6.4, 0.05, 7.62),
              (6.6, 0.05, 7.72), (7.3, 0.04, 7.7), (7.9, 0.06, 7.45), (PUMP[0] - 0.3, 0.2, PUMP[2] + 0.05)],
         0.038, "hose_black", segs=10)
    # discharge: lay-flat hose from the pump's outlet, round the dig, west along the gutter to the catch basin
    pts = [(PUMP[0] + 0.05, 0.3, PUMP[2] - 0.2), (PUMP[0] + 0.15, 0.1, PUMP[2] - 0.5), (PUMP[0], 0.012, PUMP[2] - 0.9),
           (8.0, 0.012, 6.2), (7.75, 0.012, 5.72), (7.45, 0.012, 5.67)]
    pts += [(x, 0.012, 5.67) for x in (7.0, 6.5, 6.0)]
    pts += [(5.6, 0.012, 5.71), (5.2, 0.012, 5.75)]
    pts += [(x, 0.012, 5.75) for x in (4.0, 2.5, 1.3)]
    pts += [(0.75, 0.012, 5.75), (0.55, 0.02, 5.75)]
    ribbon(bm, pts, 0.11, 0.018, "hose", segs=8)


# =========================================================================== props (pivot bottom centre, front +z)
def tree(bm, height, spread, trunk, seed, limbs, blobs):
    """A street tree: tapered trunk, limbs from a clear stem, leaf masses at the limb ends."""
    rng = random.Random(seed)
    clear = height * 0.38
    Lathe(bm, [(trunk * 0.75, 0), (trunk * 0.55, 0.25), (trunk / 2, clear * 0.6), (trunk * 0.42, clear)], (0, 0, 0),
          "bark_pale", segs=10, cap_start=False)
    top = (0, height * 0.75, 0)
    R(bm, (0, clear - 0.05, 0), top, trunk * 0.32, "bark_pale", segs=8)
    tips = []
    for i in range(limbs):
        a = 2 * math.pi * (i + rng.uniform(-0.2, 0.2)) / limbs
        y0 = clear + (height * 0.75 - clear) * i / limbs * 0.8
        reach = spread / 2 * rng.uniform(0.6, 0.95)
        rise = height * rng.uniform(0.2, 0.35)
        mid = (math.cos(a) * reach * 0.5, y0 + rise * 0.6, math.sin(a) * reach * 0.5)
        tip = (math.cos(a) * reach, min(height * 0.9, y0 + rise), math.sin(a) * reach)
        R(bm, (0, y0, 0), mid, trunk * 0.22, "bark_pale", segs=6)
        R(bm, mid, tip, trunk * 0.12, "bark_pale", segs=5)
        tips += [tip, mid]
    tips.append((0, height * 0.82, 0))
    for k in range(blobs):
        c = tips[k % len(tips)]
        j = spread * 0.12
        c = (c[0] + rng.uniform(-j, j), c[1] + rng.uniform(-j * 0.6, j), c[2] + rng.uniform(-j, j))
        r = spread * rng.uniform(0.17, 0.24)
        Lump(bm, r, c, rng.choice(("leaf", "leaf_b")), squash=(1, 0.75, 1), rough=0.3, seed=seed + k, subdiv=3)
    # crown cap so it reads as one canopy from a distance
    Lump(bm, spread * 0.42, (0, height - spread * 0.32, 0), "leaf", squash=(1, 0.6, 1), rough=0.25, seed=seed + 99, subdiv=3)


def p_street_tree(bm):
    tree(bm, 6.0, 2.5, 0.15, 11, limbs=6, blobs=13)


def p_street_tree_grown(bm):
    tree(bm, 10.0, 5.6, 0.42, 17, limbs=9, blobs=15)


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


def signal_head(bm, c, facing_yaw):
    """Three-light vehicle signal (red, amber, green, top down) facing along yaw (0 = +z), centred at c."""
    Bc(bm, (0.36, 1.05, 0.25), c, "signal_yellow", yaw=facing_yaw)
    Y = rz(facing_yaw)
    for i, m in enumerate(("glow_red", "glow_amber", "glow_green")):
        y = c[1] + 0.33 - i * 0.33
        off = Y @ V((0, 0, 0.13))
        lens = Vector(V((c[0], y, c[2]))) + off
        cyl(bm, 0.105, 0.02, lens, m, axis=Y @ Matrix.Rotation(math.pi / 2, 3, "X"), segs=14)
        vis = Vector(V((c[0], y + 0.07, c[2]))) + Y @ V((0, 0, 0.25))
        box(bm, (0.25, 0.22, 0.015), vis, "black", rot=Y @ Matrix.Rotation(math.radians(-10), 3, "X"))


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
        Yr = rz(yaw if s > 0 else yaw + 180)
        start = Vector(V(c)) + Yr @ V((-0.48, -0.06, 0.012))
        glyphs_at(bm, 7, start, 0.026, "sign_white", seed2, Yr)


def glyphs_at(bm, count, origin_blender, cell, m, seed, Yr):
    """glyphs() with a Blender-space origin and a turn (for faces that don't look along +z)."""
    rng = random.Random(seed)
    strokes = [((0, 4), (2, 4)), ((0, 2), (2, 2)), ((0, 0), (2, 0)), ((0, 0), (0, 4)), ((2, 0), (2, 4)),
               ((1, 0), (1, 4)), ((0, 2), (0, 4)), ((2, 0), (2, 2)), ((0, 0), (0, 2)), ((2, 2), (2, 4)),
               ((0, 4), (2, 2)), ((0, 0), (2, 2))]
    t = cell * 0.4
    for g in range(count):
        picks = rng.sample(strokes, rng.randint(3, 4))
        for (x0, y0), (x1, y1) in picks:
            a = (g * cell * 3.2 + x0 * cell, y0 * cell)
            b = (g * cell * 3.2 + x1 * cell, y1 * cell)
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            p = origin_blender + Yr @ V(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0))
            box(bm, (length + t, 0.004, t), p, m, rot=Yr @ Matrix.Rotation(-math.radians(ang), 3, "Y"))


def p_signal_pole(bm):
    h = 6.6
    pole(bm, h, 0.14, 0.11, m="pole")
    Lathe(bm, [(0.13, 0), (0.0, 0.12)], (0, h, 0), "pole", segs=12, cap_start=False)
    arm_y = 5.9
    R(bm, (0, arm_y, 0), (0, arm_y + 0.15, 6.0), 0.085, "pole", segs=10)        # mast arm over the avenue
    R(bm, (0, arm_y + 0.55, 0), (0, arm_y + 0.12, 2.6), 0.03, "pole", segs=6)    # tie rod
    for z in (3.3, 5.6):                                                        # heads face +x (westbound traffic)
        R(bm, (0, arm_y + 0.1, z), (0, arm_y - 0.15, z), 0.02, "black", segs=6)
        signal_head(bm, (0, arm_y - 0.7, z), 90)
    ped_signal(bm, (0, 2.6, 0.28), 0)                                           # across the avenue
    ped_signal(bm, (-0.28, 2.6, 0), -90)                                        # across the side street
    Bc(bm, (0.12, 0.2, 0.08), (0.16, 1.05, 0.04), "signal_yellow", yaw=45)      # push button
    Cz(bm, 0.03, 0.01, (0.18, 1.07, 0.09), "galv", segs=10)
    blade(bm, (0.6, h - 0.35, 0), 0, 41)                                        # along the avenue
    blade(bm, (0, h - 0.1, -0.6), 90, 43)                                       # along the side street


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
    """Curb-inlet catch basin: the grate in the gutter (0.9 x 0.6, top flush at y 0) and the iron hood in the curb
    face behind it (the -z edge of the part sits at the curb face)."""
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
    B(bm, (-0.45, 0.45), (0.0, 0.15), (-0.32, -0.3), "castiron")          # curb hood, opening below its lip
    B(bm, (-0.45, 0.45), (0.1, 0.15), (-0.3, -0.24), "castiron")
    B(bm, (-0.4, 0.4), (0.0, 0.1), (-0.33, -0.32), "black")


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


def p_cellar_doors(bm, rust=False):
    plate = "rust" if rust else "diamond"
    w, d = 1.2, 1.4
    for x0, x1 in ((-w / 2 + 0.05, -0.005), (0.005, w / 2 - 0.05)):
        B(bm, (x0, x1), (-0.012, 0.0), (-d / 2 + 0.05, d / 2 - 0.05), plate)
        for z in (-0.4, 0.4):                                             # strap hinges along the outer edge
            xe = x0 if x0 < 0 else x1
            B(bm, (xe - 0.01 if x0 < 0 else xe - 0.18, xe + 0.18 if x0 < 0 else xe + 0.01), (0.0, 0.006),
              (z - 0.025, z + 0.025), "rust" if rust else "castiron")
    Ring(bm, 0.04, 0.008, (-0.06, 0.006, 0.2), "castiron" if not rust else "rust", axis="y", segs=12)  # lift ring
    # angle-iron frame around the opening, flush with the walk
    for xs, zs in (((-w / 2, w / 2), (-d / 2, -d / 2 + 0.05)), ((-w / 2, w / 2), (d / 2 - 0.05, d / 2)),
                   ((-w / 2, -w / 2 + 0.05), (-d / 2, d / 2)), ((w / 2 - 0.05, w / 2), (-d / 2, d / 2))):
        B(bm, xs, (-0.1, 0.0), zs, "rust" if rust else "steel")


def p_cellar_doors_rust(bm):
    p_cellar_doors(bm, rust=True)


# --------------------------------------------------------------------------- work zone
def p_cone(bm):
    h = 0.71
    B(bm, (-0.19, 0.19), (0, 0.03), (-0.19, 0.19), "black")
    prof = [(0.14, 0.03), (0.035, h)]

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


def p_road_plate(bm, rust=False):
    B(bm, (-0.76, 0.76), (0, 0.025), (-1.525, 1.525), "rust" if rust else "diamond")
    for x in (-0.6, 0.6):                                                  # pick holes
        Cy(bm, 0.03, 0.002, (x, 0.025, -1.4), "black", segs=10)


def p_road_plate_rust(bm):
    p_road_plate(bm, rust=True)


def p_spoil_pile(bm):
    Lump(bm, 0.5, (0, 0.0, 0), "soil", squash=(2.0, 1.4, 1.6), rough=0.22, seed=91, subdiv=3)
    for k in range(6):
        rng = random.Random(k + 5)
        Lump(bm, 0.12, (rng.uniform(-0.8, 0.8), rng.uniform(0.0, 0.3), rng.uniform(-0.6, 0.6)), "soil",
             squash=(1.2, 0.8, 1), seed=k, subdiv=1)
    B(bm, (-0.25, 0.1), (0.48, 0.55), (0.25, 0.35), "rust", rot=Matrix.Rotation(0.3, 3, "Z"))   # chunk of asphalt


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


# --------------------------------------------------------------------------- neighbours (front face at z = +0.1)
FAC_H, FAC_BACK, FAC_FRONT = 4.42, -0.3, 0.1


def facade(bm, w, layout, seed, brick="brick"):
    """A cheap ground floor: brick piers, openings (gate, door, window), sign band with glyphs, cornice, brick
    to the cut. layout: list of (kind, x0, x1); kinds: gate, door, window."""
    rng = random.Random(seed)
    head = 3.05
    sign = (3.15, 3.65)
    # brick around the openings
    holes = [(x0, x1, 0.0, head) for _, x0, x1 in layout]
    xs = sorted({-w / 2, w / 2, *[h[0] for h in holes], *[h[1] for h in holes]})
    for a, b in zip(xs, xs[1:]):
        if not any(h[0] <= a and h[1] >= b for h in holes):
            B(bm, (a, b), (0, sign[0]), (FAC_BACK, FAC_FRONT), brick)
        else:
            B(bm, (a, b), (head, sign[0]), (FAC_BACK, FAC_FRONT), brick)
    B(bm, (-w / 2, w / 2), (sign[1] + 0.2, FAC_H), (FAC_BACK, FAC_FRONT), brick)
    # sign band and cornice
    B(bm, (-w / 2, w / 2), sign, (FAC_BACK, FAC_FRONT + 0.06), rng.choice(("green", "red", "black", "plastic_blue")))
    n = int((w - 1.2) / (0.1 * 3.4))
    glyphs(bm, min(n, 12), (-min(n, 12) * 0.15, sign[0] + 0.12, FAC_FRONT + 0.065), 0.05, "sign_white", seed,
           depth=0.006)
    B(bm, (-w / 2, w / 2), (sign[1], sign[1] + 0.2), (FAC_BACK, FAC_FRONT + 0.16), "steel")
    B(bm, (-w / 2, w / 2), (sign[1] + 0.12, sign[1] + 0.2), (FAC_BACK, FAC_FRONT + 0.22), "steel")
    B(bm, (-w / 2, w / 2), (0.0, 0.18), (FAC_BACK, FAC_FRONT + 0.03), "curb")              # granite base course
    for kind, x0, x1 in layout:
        if kind == "gate":                                                   # closed roll-down gate + its box
            B(bm, (x0, x1), (0.0, head - 0.3), (FAC_FRONT - 0.05, FAC_FRONT - 0.03), "gate")
            B(bm, (x0, x1), (head - 0.3, head), (FAC_FRONT - 0.18, FAC_FRONT), "steel")
            for xx in (x0, x1 - 0.06):
                B(bm, (xx, xx + 0.06), (0.0, head - 0.3), (FAC_FRONT - 0.06, FAC_FRONT), "steel")
            B(bm, (x0 + 0.05, x1 - 0.05), (0.0, 0.06), (FAC_FRONT - 0.06, FAC_FRONT - 0.02), "steel")  # bottom bar
            Bc(bm, (0.08, 0.06, 0.04), ((x0 + x1) / 2, 0.15, FAC_FRONT - 0.01), "castiron")           # padlock
        elif kind == "door":                                                 # residential door in a frame
            B(bm, (x0, x1), (0.0, head), (FAC_BACK + 0.05, FAC_BACK + 0.1), "timber")
            B(bm, (x0 + 0.05, x1 - 0.05), (0.05, 2.3), (FAC_BACK + 0.1, FAC_BACK + 0.15), "green")
            B(bm, (x0 + 0.05, x1 - 0.05), (2.35, head - 0.05), (FAC_BACK + 0.1, FAC_BACK + 0.11), "glass")
            B(bm, (x0 + 0.05, x1 - 0.05), (2.3, 2.35), (FAC_BACK + 0.1, FAC_BACK + 0.15), "timber")
            Cz(bm, 0.02, 0.05, (x1 - 0.15, 1.05, FAC_BACK + 0.17), "galv", segs=8)
            for i, y in enumerate((0.0, 0.17)):                              # two steps up from the walk
                B(bm, (x0 - 0.05, x1 + 0.05), (y, y + 0.17), (FAC_BACK + 0.1, FAC_FRONT + 0.3 - i * 0.3), "curb")
            for xx in (x1 - 0.12,):                                          # buzzer panel
                B(bm, (xx - 0.05 + 0.2, xx + 0.05 + 0.2), (1.2, 1.45), (FAC_FRONT, FAC_FRONT + 0.01), "galv")
        elif kind == "window":
            B(bm, (x0, x1), (0.8, head), (FAC_BACK + 0.1, FAC_BACK + 0.12), "glass")
            B(bm, (x0, x1), (0.0, 0.8), (FAC_BACK + 0.1, FAC_BACK + 0.2), brick)
            B(bm, (x0, x1), (0.8, 0.85), (FAC_BACK + 0.1, FAC_FRONT + 0.03), "curb")
            for xx in (x0, (x0 + x1) / 2 - 0.03, x1 - 0.06):
                B(bm, (xx, xx + 0.06), (0.85, head), (FAC_BACK + 0.1, FAC_BACK + 0.16), "steel")
            B(bm, (x0, x1), (2.4, 2.46), (FAC_BACK + 0.1, FAC_BACK + 0.16), "steel")


def p_facade_a(bm):
    facade(bm, 7.6, [("gate", -3.2, 3.2)], 101)


def p_facade_b(bm):
    facade(bm, 7.6, [("gate", -3.3, 1.7), ("door", 2.3, 3.3)], 103, brick="brick_b")


def p_facade_c(bm):
    facade(bm, 7.6, [("door", -3.3, -2.3), ("window", -1.8, 0.6), ("gate", 1.0, 3.3)], 107)


def p_facade_side(bm):
    facade(bm, 6.0, [("window", -2.5, -0.3), ("door", 0.3, 1.3), ("window", 1.8, 2.6)], 109, brick="brick_b")


# =========================================================================== parts
PLACE = {"place_frame": True, "recenter": True, "bevel": 0}
PARTS = [
    ("avenue_sidewalk", "Avenue sidewalk", "ground", p_avenue_sidewalk, PLACE),
    ("avenue_sidewalk_ruined", "Avenue sidewalk, 30 years", "ground", p_avenue_sidewalk_ruined, PLACE),
    ("side_sidewalk", "Side street sidewalk", "ground", p_side_sidewalk, PLACE),
    ("side_sidewalk_ruined", "Side street sidewalk, 30 years", "ground", p_side_sidewalk_ruined, PLACE),
    ("corner", "Corner and ramps", "ground", p_corner, PLACE),
    ("corner_ruined", "Corner and ramps, 30 years", "ground", p_corner_ruined, PLACE),
    ("road_avenue", "Avenue", "ground", p_road_avenue, PLACE),
    ("road_avenue_ruined", "Avenue, 30 years", "ground", p_road_avenue_ruined, PLACE),
    ("road_side", "Side street", "ground", p_road_side, PLACE),
    ("trench", "Service dig", "work", p_trench, PLACE),
    ("trench_damaged", "Service dig, flooded", "work", p_trench_damaged, PLACE),
    ("trench_ruined", "Service dig, silted up", "work", p_trench_ruined, PLACE),
    ("pump_hose", "Pump hoses", "work", p_pump_hose, PLACE),
    ("street_tree", "Street tree", "street", p_street_tree, {}),
    ("street_tree_grown", "Street tree, 30 years", "street", p_street_tree_grown, {}),
    ("tree_pit", "Tree pit and guard", "street", p_tree_pit, {}),
    ("hydrant", "Hydrant", "street", p_hydrant, {}),
    ("lamp_pole", "Street light", "street", p_lamp_pole, {}),
    ("signal_pole", "Signal pole", "street", p_signal_pole, {}),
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
    ("cellar_doors_rust", "Cellar doors, rusted", "street", p_cellar_doors_rust, {}),
    ("cone", "Cone", "work", p_cone, {}),
    ("drum", "Drum", "work", p_drum, {}),
    ("barricade", "Barricade", "work", p_barricade, {}),
    ("sign_stand", "Sign stand", "work", p_sign_stand, {}),
    ("road_plate", "Road plate", "work", p_road_plate, {}),
    ("road_plate_rust", "Road plate, rusted", "work", p_road_plate_rust, {}),
    ("spoil_pile", "Spoil pile", "work", p_spoil_pile, {}),
    ("trench_ladder", "Ladder", "work", p_trench_ladder, {}),
    ("pipe_stock", "Pipe stock", "work", p_pipe_stock, {}),
    ("job_box", "Job box", "work", p_job_box, {}),
    ("trash_pump", "Trash pump", "work", p_trash_pump, {}),
    ("facade_a", "Neighbour A", "neighbours", p_facade_a, {}),
    ("facade_b", "Neighbour B", "neighbours", p_facade_b, {}),
    ("facade_c", "Neighbour C", "neighbours", p_facade_c, {}),
    ("facade_side", "Neighbour, side street", "neighbours", p_facade_side, {}),
]

# Flush parts (catch basin, covers, cellar doors) are modelled with their top at y = 0, and that is their pivot,
# so they place at the surface they sit in. Facades keep their own frame: pivot at x centre, y 0, z 0, with the
# front face at z = +0.1, so placing one at z = 0 puts its front on the building line.
FLUSH = {"catch_basin", "manhole_cover", "valve_box", "cellar_doors", "cellar_doors_rust"}
FACADES = {"facade_a", "facade_b", "facade_c", "facade_side"}
BOXY = {"muni_meter", "job_box",
        "road_plate", "road_plate_rust", "cellar_doors", "cellar_doors_rust"}


def opts_for(pid, o):
    if o.get("place_frame"):
        return o
    out = {"recenter": pid not in FLUSH and pid not in FACADES, "bevel": 0.004 if pid in BOXY else 0}
    if pid in FLUSH:
        out["meta"] = {"flush": True}
    return out


if __name__ == "__main__":
    run("street", "Street corner", MATERIALS, [(*p[:4], opts_for(p[0], p[4])) for p in PARTS], fmt="gltf", uv="cube",
        image_format="JPEG",
        extra={"looks": LOOKS,
               "place": {"frame": "the café's: x east along the avenue from the café's side wall inner face, y up "
                                  "from the road, z south (building line z = 0.1, curb face z = 5.59)",
                         "sidewalk": WALK, "curb_avenue": CURB_AV, "curb_side": CURB_SIDE,
                         "traffic": "avenue one-way westbound, side street one-way southbound"},
               "notes": {"flush": "catch_basin, manhole_cover, valve_box and cellar_doors have their pivot at their "
                                  "top surface: place them at the surface they sit in (y 0 in the gutter, 0.15 in "
                                  "the walk)",
                         "facades": "pivot at x centre, y 0, z 0 with the front face at z +0.1 and the back at -0.3: "
                                    "place at z 0, yaw 0 on the avenue; the base runs from the road level y 0 "
                                    "behind the sidewalk"}})
