"""Build the Quonset kit with Blender's Python module (pip install bpy).

Run:  python3 tools/build_quonset_kit.py      (--no-thumbs to skip renders, --only <part> ... for some)

A postwar Quonset 40 turned repair garage (DESIGN.md §9, Functional placement: a dense intersection; research in the
project files' intersection/Intersection building types.md): steel arch ribs every four feet with corrugated sheets
between them, a 40 ft span cut to 60 ft long, its round shoulders hidden from the side street behind a false front.
Every piece is its own part:
  shell      one arch rib (set at every rib line), one bay of corrugated skin with its lining (set between every two
             ribs; some with translucent sheets for daylight), the footings, the plywood end wall at the back
  front      the false front with its sign band left blank, the overhead door, the shop door and windows
  shop       the slab with its grease pit and steps, the two-post lift, a workbench, the office in the front corner,
             the office's stove and its flue out through the arch, the air compressor
  yard       the chain-link fence and gates of the yard where cars wait on the side street
Frame: origin at the false front's corner on the avenue, on the walk; x along the front (away from the avenue), z out
of the front (toward the side street; the hut runs to -z), y up. Every part but the loose equipment (lift, bench,
compressor: bottom centre) keeps that origin (kit.json origin); a rib or a bay is modelled at the first rib line and
set again at every other. Openings are modelled at their opening: origin at its bottom middle on the false front's
centre line, +z out.
"""
import math
import tempfile

import bpy  # noqa: F401  (before bmesh)

import buildlib as bl
import kitlib
import textures as tx
from kitlib import B, Cy, Lathe, R, V, _M, bmesh, flat, mat, run

TEX = tempfile.mkdtemp(prefix="quonset_tex_")
MATERIALS = {
    "sheet":    mat((1, 1, 1), metal=0.7, rough=1.0, tile=1.5, **flat(tx.make_metal(TEX, "sheet", seed=301))),
    "rib":      mat((1, 1, 1), metal=0.5, rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "rib", (0.30, 0.32, 0.30), 303))),
    "light":    mat((0.62, 0.70, 0.55), rough=0.4, alpha=0.55),
    "lining":   mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_paint(TEX, "lining", (0.52, 0.42, 0.30), 305))),
    "stucco":   mat((1, 1, 1), rough=1.0, tile=2.0, **flat(tx.make_plaster(TEX, "stucco", paint=(0.84, 0.80, 0.68)))),
    "band":     mat((1, 1, 1), rough=1.0, tile=1.5, **flat(tx.make_paint(TEX, "band", (0.55, 0.12, 0.08), 307))),
    "trim":     mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "trim", (0.10, 0.25, 0.30), 309))),
    "door":     mat((1, 1, 1), metal=0.4, rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "door", (0.78, 0.74, 0.62), 311))),
    "steel":    mat((0.25, 0.26, 0.27), metal=0.8, rough=0.5),
    "glass":    mat((1, 1, 1), rough=1.0, alpha=0.3, tile=1.7, **flat(tx.make_glass(TEX))),
    "concrete": mat((1, 1, 1), rough=1.0, tile=2.0, **flat(tx.make_concrete(TEX, "concrete", seed=313))),
    "plywood":  mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_wood(TEX, "plywood", seed=315, tint=(0.56, 0.44, 0.30)))),
    "bench":    mat((1, 1, 1), rough=1.0, tile=0.8, **flat(tx.make_wood(TEX, "bench", seed=317, tint=(0.34, 0.25, 0.16)))),
    "red":      mat((1, 1, 1), metal=0.3, rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "red", (0.50, 0.06, 0.04), 319))),
    "black":    mat((0.03, 0.03, 0.03), rough=0.6),
    "chain":    mat((0.55, 0.56, 0.56), metal=0.9, rough=0.4),
    "brass":    mat((0.78, 0.60, 0.30), metal=1.0, rough=0.3),
}
LOOKS = [{"id": "as_built", "label": "As built", "materials": {}},
         # for tracing services: the shell and floors see-through, the fittings and furniture as they are
         {"id": "xray", "label": "X-ray", "materials": {f"quonset_{m}": {"opacity": 0.12} for m in (
             "concrete", "sheet", "lining", "stucco", "band", "plywood")}}]

# --------------------------------------------------------------------------- the hut's numbers (its frame)
FT = 0.3048
WIDTH, LENGTH = 40 * FT, 60 * FT        # the lot: the span across the front, the length back from it
CX, RAD, SPRING = WIDTH / 2, 6.0, 0.15  # the arch: its middle across, its outer radius, the footings' top
FRONT_T = 0.3                           # the false front's thickness
NB = 15                                 # bays between ribs
BAY = (LENGTH - FRONT_T) / NB
RIB0 = -FRONT_T                         # the first rib line, behind the false front
TOP = 7.2                               # the false front's top
DOOR = (WIDTH / 2 - 6 * FT, WIDTH / 2 + 6 * FT, 12 * FT)     # the overhead door: 12 ft wide and high
SHOP_DOOR = (3.0, 3.9, 2.1)
WINDOWS = [(0.9, 2.7), (9.4, 11.2)]
WIN_Y = (0.9, 2.4)
PIT = (5.4, 6.4, -9.2, -4.6, 1.5)       # the grease pit: x0, x1, z0, z1, depth
OFFICE = (0.36, 3.95, -3.6)             # x0, x1 and its back partition (z); it runs from the front
STOVE = (1.2, -2.6)


def arch_y(x, r=RAD):
    """The arch's height over the footings' top at x across (0 at its springing)."""
    d = x - CX
    return math.sqrt(max(0.0, r * r - d * d))


# --------------------------------------------------------------------------- the shell
def _arch_quads(bm, r0, r1, z0, z1, m, n=32, a0=0.0, a1=180.0):
    """A curved band of the arch from angle a0 to a1 (0 = the avenue side's foot), between radii r0..r1 and z0..z1."""
    for k in range(n):
        p = a0 + (a1 - a0) * k / n
        q = a0 + (a1 - a0) * (k + 1) / n
        pts = []
        for a, rr in ((p, r0), (q, r0), (q, r1), (p, r1)):
            ang = math.radians(180 - a)
            pts.append((CX + rr * math.cos(ang), SPRING + rr * math.sin(ang)))
        bl.prism(bm, pts, z0, z1, m)


def p_rib(bm):
    """One arch rib: a steel channel bent to the arch, bolted to the footing at each foot (modelled at the first
    rib line; set again at every other)."""
    _arch_quads(bm, RAD - 0.12, RAD - 0.005, RIB0 - 0.03, RIB0 + 0.03, "rib", n=36)
    for x in (CX - RAD + 0.06, CX + RAD - 0.06):
        B(bm, (x - 0.1, x + 0.1), (SPRING, SPRING + 0.012), (RIB0 - 0.08, RIB0 + 0.08), "rib")


def bay(lights=()):
    def build(bm):
        z0, z1 = RIB0 - BAY, RIB0
        n_ang, waves = 36, 16
        amp = 0.018
        rings = []
        for k in range(n_ang + 1):
            ang = math.radians(180 - 180 * k / n_ang)
            row = []
            for j in range(2 * waves + 1):
                z = z0 + (z1 - z0) * j / (2 * waves)
                rr = RAD + amp * (j % 2)
                row.append(bm.verts.new(V((CX + rr * math.cos(ang), SPRING + rr * math.sin(ang), z))))
            rings.append(row)
        for k in range(n_ang):
            a_mid = 180 * (k + 0.5) / n_ang
            m = "light" if any(lo <= a_mid <= hi for lo, hi in lights) else "sheet"
            for j in range(2 * waves):
                f = bm.faces.new((rings[k][j], rings[k][j + 1], rings[k + 1][j + 1], rings[k + 1][j]))
                f.material_index = _M[m]
        faces = [f for f in bm.faces]
        out = []
        for f in faces:                                     # face every sheet outward, away from the arch's middle
            c = f.calc_center_median()
            nrm = f.normal
            radial = kitlib.Vector((c.x - CX, 0.0, c.z - SPRING))
            if nrm.dot(radial) < 0:
                out.append(f)
        bmesh.ops.reverse_faces(bm, faces=out)
        _arch_quads(bm, RAD - 0.14, RAD - 0.125, z0 + 0.03, z1 - 0.03, "lining", n=n_ang)
    build.__doc__ = ("One bay of the arch's skin between two ribs (modelled behind the first rib; set again down "
                     "the hut): curved corrugated steel sheets, ridges up and over, and the fibreboard lining "
                     "inside on the ribs." + (" Some sheets are translucent, for daylight on the benches."
                                               if lights else ""))
    return build


def p_footings(bm):
    """The concrete footings the ribs stand on, along both sides."""
    for x0, x1 in ((0.0, 0.36), (WIDTH - 0.36, WIDTH)):
        B(bm, (x0, x1), (-0.45, SPRING), (-LENGTH, RIB0 + 0.05), "concrete")


def p_end_wall(bm):
    """The back's end wall: plywood on studs filling the arch, a door, two steel sash and a louvre at the top."""
    z = -LENGTH
    door = (2.0, 2.95, 2.1)
    wins = [(4.6, 6.1), (7.2, 8.7)]
    wy = (1.6, 2.9)
    pts = [(CX - RAD + 0.01, SPRING)] + [(CX + RAD * math.cos(math.radians(a)), SPRING + RAD * math.sin(math.radians(a)))
                                          for a in range(180, -1, -10)][1:-1] + [(CX + RAD - 0.01, SPRING)]
    # the wall as boards cut round its openings: one vertical sheet a 1.2 m strip
    xs = [CX - RAD + i * 1.2 for i in range(11)] + [CX + RAD]
    holes = [(door[0], door[1], SPRING, SPRING + door[2])] + [(a, b, wy[0], wy[1]) for a, b in wins] + \
            [(CX - 0.6, CX + 0.6, SPRING + RAD - 1.3, SPRING + RAD - 0.7)]
    def edge(x):
        return SPRING + arch_y(x, RAD - 0.13)
    for a, b in zip(xs, xs[1:]):
        low = min(edge(a), edge(b))
        cuts = [h for h in holes if h[0] < b and h[1] > a]
        ys = sorted({SPRING, low} | {y for h in cuts for y in h[2:4] if SPRING < y < low})
        for y0, y1 in zip(ys, ys[1:]):                     # each band of the sheet, cut round what crosses it
            for xa, xb in bl._cuts(a, b, [(h[0], h[1]) for h in cuts if h[2] < y1 - 1e-6 and h[3] > y0 + 1e-6]):
                B(bm, (xa + 0.002, xb - 0.002), (y0, y1), (z, z + 0.02), "plywood")
        xa, xb = a + 0.002, b - 0.002                      # the sheet's top, cut to the arch
        if abs(edge(xa) - edge(xb)) > 0.005:
            bl.prism(bm, [(xa, low), (xb, low), (xb, edge(xb)), (xa, edge(xa))], z, z + 0.02, "plywood")
    for x in xs[1:-1]:                                                # studs
        B(bm, (x - 0.025, x + 0.025), (SPRING, SPRING + arch_y(x, RAD - 0.13) - 0.02), (z + 0.02, z + 0.11), "bench")
    B(bm, (CX - RAD + 0.2, CX + RAD - 0.2), (SPRING, SPRING + 0.05), (z + 0.02, z + 0.11), "bench")
    for (a, b) in wins:
        bl.plate(bm, a, b, wy[0], wy[1], z - 0.01, "steel", "glass", bar=0.04, depth=0.05, cols=3, rows=3, muntin=0.02)
    for k in range(6):                                                # the louvre
        y = SPRING + RAD - 1.25 + k * 0.1
        B(bm, (CX - 0.58, CX + 0.58), (y, y + 0.06), (z - 0.04, z + 0.02), "steel")
    dx = (door[0] + door[1]) / 2
    bl.door_leaf(bm, door[0] + 0.03, door[1] - 0.03, SPRING + 0.01, SPRING + door[2] - 0.02, z - 0.02, z + 0.02,
                 "trim", panels=4)
    B(bm, (door[0] - 0.05, door[1] + 0.05), (SPRING + door[2], SPRING + door[2] + 0.08), (z - 0.04, z + 0.02), "trim")
    B(bm, (dx - 0.8, dx + 0.8), (-0.1, SPRING), (z - 1.0, z), "concrete")   # a step outside


# --------------------------------------------------------------------------- the false front and its openings
def p_false_front(bm):
    """The false front on the side street: stucco on a frame, square to hide the arch's round shoulders, a sign band
    across its top (left blank), a coping, pilasters at its ends, and the openings for the overhead door, the shop
    door and two windows."""
    z0, z1 = -FRONT_T, 0.0
    ops = [(DOOR[0], DOOR[1], 0.0, DOOR[2]), (SHOP_DOOR[0], SHOP_DOOR[1], 0.0, SHOP_DOOR[2])] + \
          [(a, b, WIN_Y[0], WIN_Y[1]) for a, b in WINDOWS]
    ys = sorted({0.0, TOP} | {o[2] for o in ops} | {o[3] for o in ops})
    for y0, y1 in zip(ys, ys[1:]):
        cuts = [(o[0], o[1]) for o in ops if o[2] < y1 - 1e-6 and o[3] > y0 + 1e-6]
        for a, b in bl._cuts(0.0, WIDTH, cuts):
            B(bm, (a, b), (y0, y1), (z0, z1), "stucco")
    B(bm, (0.2, WIDTH - 0.2), (5.0, 6.4), (z1, z1 + 0.05), "band")                   # the sign band
    B(bm, (0.15, WIDTH - 0.15), (6.4, 6.5), (z1, z1 + 0.09), "trim")
    B(bm, (0.15, WIDTH - 0.15), (4.9, 5.0), (z1, z1 + 0.09), "trim")
    B(bm, (0.002, WIDTH - 0.002), (TOP, TOP + 0.1), (z0 - 0.05, z1 + 0.08), "trim")    # the coping
    for a in (0.0, WIDTH - 0.4):                                                       # pilasters
        B(bm, (a, a + 0.4), (0.0, TOP), (z1, z1 + 0.06), "stucco")
    for a, b in WINDOWS:                                                               # sills
        B(bm, (a - 0.05, b + 0.05), (WIN_Y[0] - 0.06, WIN_Y[0]), (z1 - 0.05, z1 + 0.06), "trim")
    for a, b, h in (DOOR, SHOP_DOOR):                                                  # door heads
        B(bm, (a - 0.08, b + 0.08), (h, h + 0.12), (z1, z1 + 0.05), "trim")
    # the frame behind the stucco, tied back to the first rib
    for x in (0.6, DOOR[0] - 0.1, DOOR[1] + 0.1, WIDTH - 0.6):
        B(bm, (x - 0.05, x + 0.05), (0.0, TOP - 0.1), (z0 - 0.1, z0), "bench")


def p_door_overhead(bm):
    """The overhead door, 12 ft square: four steel sections on rollers, a row of lights in the third, a lift
    handle, the track up under the arch behind it (origin at the opening's bottom middle)."""
    w, h = DOOR[1] - DOOR[0], DOOR[2]
    z = -FRONT_T / 2
    n = 4
    for k in range(n):
        y0, y1 = h * k / n + 0.005, h * (k + 1) / n - 0.005
        B(bm, (-w / 2 + 0.03, w / 2 - 0.03), (y0, y1), (z - 0.03, z + 0.01), "door")
        for a in range(4):
            xa = -w / 2 + 0.08 + (w - 0.16) * a / 4
            xb = -w / 2 + 0.08 + (w - 0.16) * (a + 1) / 4 - 0.06
            if k == 2:
                B(bm, (xa + 0.03, xb - 0.03), (y0 + 0.12, y1 - 0.12), (z + 0.005, z + 0.012), "glass")
            else:
                B(bm, (xa, xb), (y0 + 0.1, y1 - 0.1), (z + 0.01, z + 0.02), "door")
    B(bm, (-0.15, 0.15), (0.3, 0.34), (z + 0.01, z + 0.06), "steel")
    for sx in (-1, 1):
        x = sx * (w / 2 + 0.05)
        B(bm, (x - 0.04, x + 0.04), (0.0, h + 0.2), (z - 0.12, z - 0.04), "steel")
        B(bm, (x - 0.04, x + 0.04), (h + 0.2, h + 0.26), (-4.0, z - 0.04), "steel")


def p_door_shop(bm):
    """The shop door, 0.9 x 2.1 m: steel with a wired-glass upper light, its closer."""
    w, h = SHOP_DOOR[1] - SHOP_DOOR[0], SHOP_DOOR[2]
    bl.door_frame(bm, w, h, "trim", face=0.0, reveal=0.06)
    bl.door_leaf(bm, -w / 2 + 0.05, w / 2 - 0.05, 0.02, h - 0.05, -0.2, -0.15, "door", "glass", panels=1,
                 glass_top=0.4)
    B(bm, (w / 2 - 0.35, w / 2 - 0.08), (h - 0.2, h - 0.12), (-0.26, -0.2), "steel")


def p_window_shop(bm):
    """A front window, 1.8 x 1.5 m: a steel sash of twelve lights, the middle four hinged as a vent."""
    w, h = WINDOWS[0][1] - WINDOWS[0][0], WIN_Y[1] - WIN_Y[0]
    bl.plate(bm, -w / 2, w / 2, 0.0, h, -0.05, "steel", "glass", bar=0.045, depth=0.05, cols=4, rows=3, muntin=0.022)


# --------------------------------------------------------------------------- the shop
def p_slab(bm):
    """The shop's concrete slab at the walk's level, its grease pit open between the door and the back: concrete
    walls, a steel angle round the edge, steps down at the back end."""
    x0, x1, z0, z1, dp = PIT
    for (a, b), (c, d) in (((0.36, x0), (-LENGTH + 0.05, RIB0)), ((x1, WIDTH - 0.36), (-LENGTH + 0.05, RIB0)),
                           ((x0, x1), (-LENGTH + 0.05, z0)), ((x0, x1), (z1, RIB0))):
        B(bm, (a, b), (-0.15, 0.0), (c, d), "concrete")
    B(bm, (x0 - 0.2, x0), (-dp - 0.15, -0.15), (z0, z1), "concrete")
    B(bm, (x1, x1 + 0.2), (-dp - 0.15, -0.15), (z0, z1), "concrete")
    B(bm, (x0, x1), (-dp - 0.15, -dp), (z0, z1), "concrete")
    B(bm, (x0, x1), (-dp - 0.15, -0.15), (z1, z1 + 0.2), "concrete")
    n = 7
    for i in range(n - 1):                                                    # the steps down at the back end
        top = -(i + 1) * dp / n
        B(bm, (x0, x1), (-dp, top), (z0, z0 + (n - 1 - i) * 0.24), "concrete")
    for x in (x0, x1):
        B(bm, (x - 0.04, x + 0.04), (-0.04, 0.005), (z0, z1), "steel")


def p_lift(bm):
    """A two-post lift: posts with their carriages, swing arms down at the floor, the cross-beam overhead with the
    hydraulic lines (origin at its bottom middle; cars drive in along z)."""
    half = 1.35
    for sx in (-1, 1):
        x = sx * half
        B(bm, (x - 0.15, x + 0.15), (0.0, 3.3), (-0.15, 0.15), "red")
        B(bm, (x - 0.25, x + 0.25), (0.0, 0.02), (-0.3, 0.3), "steel")
        B(bm, (x - sx * 0.2 - 0.08, x - sx * 0.2 + 0.08), (0.12, 0.42), (-0.12, 0.12), "steel")
        for dz in (-1, 1):
            a = (x - sx * 0.2, 0.15, 0.0)
            b = (x - sx * 1.0, 0.15, dz * 0.75)
            R(bm, a, b, 0.045, "steel", segs=8)
            Cy(bm, 0.07, 0.06, (b[0], 0.15, b[2]), "black", segs=10)
    B(bm, (-half - 0.15, half + 0.15), (3.3, 3.45), (-0.1, 0.1), "red")
    R(bm, (-half, 3.25, 0.13), (half, 3.25, 0.13), 0.015, "black", segs=6)
    B(bm, (half + 0.15, half + 0.45), (0.0, 0.6), (-0.2, 0.2), "steel")              # the power unit


def p_bench(bm):
    """A workbench along the arch's low side: a heavy top on legs, a shelf under it, a vise on one end, a pegboard
    of hooks behind (origin at its bottom middle; its back to the arch)."""
    L, d, h = 2.4, 0.7, 0.88
    B(bm, (-L / 2, L / 2), (h - 0.06, h), (-d / 2, d / 2), "bench")
    for x in (-L / 2 + 0.06, L / 2 - 0.06):
        for z in (-d / 2 + 0.06, d / 2 - 0.06):
            B(bm, (x - 0.045, x + 0.045), (0.0, h - 0.06), (z - 0.045, z + 0.045), "bench")
    B(bm, (-L / 2 + 0.05, L / 2 - 0.05), (0.2, 0.24), (-d / 2 + 0.05, d / 2 - 0.05), "bench")
    x = L / 2 - 0.25
    B(bm, (x - 0.1, x + 0.1), (h, h + 0.1), (d / 2 - 0.15, d / 2 + 0.05), "steel")
    B(bm, (x - 0.08, x + 0.08), (h + 0.02, h + 0.1), (d / 2 + 0.05, d / 2 + 0.12), "steel")
    R(bm, (x, h + 0.06, d / 2 + 0.16), (x, h + 0.06, d / 2 - 0.3), 0.012, "steel", segs=6)
    B(bm, (-L / 2, L / 2), (h, h + 0.9), (-d / 2 - 0.02, -d / 2), "plywood")


def p_office(bm):
    """The office in the front corner behind the shop window and door: plywood partitions on studs, an inside
    window onto the shop floor, a door, no ceiling (the stove's heat goes up into the arch)."""
    x0, x1, zb = OFFICE
    h = 2.4
    for a, b in ((x0, 1.3), (3.0, x1)):
        B(bm, (a, b), (0.0, h), (zb - 0.05, zb + 0.05), "plywood")
    B(bm, (1.3, 3.0), (0.0, 1.0), (zb - 0.05, zb + 0.05), "plywood")
    B(bm, (1.3, 3.0), (2.1, h), (zb - 0.05, zb + 0.05), "plywood")
    bl.plate(bm, 1.3, 3.0, 1.0, 2.1, zb + 0.03, "trim", "glass", bar=0.05, depth=0.06, cols=2)
    dz0, dz1 = -1.6, -0.7
    for a, b in ((zb, dz0), (dz1, RIB0)):
        B(bm, (x1 - 0.05, x1 + 0.05), (0.0, h), (a, b), "plywood")
    B(bm, (x1 - 0.05, x1 + 0.05), (2.1, h), (dz0, dz1), "plywood")
    before = set(bm.verts)
    bl.door_leaf(bm, -0.42, 0.42, 0.01, 2.08, -0.02, 0.02, "plywood", panels=1)
    a = math.radians(35)
    for v in [v for v in bm.verts if v not in before]:        # into the partition's line, hinged at its back end
        u, y, t = v.co.x + 0.42, v.co.z, -v.co.y              # and swung 35 degrees out onto the shop floor
        v.co = V((x1 + u * math.sin(a) + t * math.cos(a), y, dz0 + u * math.cos(a) - t * math.sin(a)))
    for x in (x0 + 0.6, 1.3, 3.0):
        B(bm, (x - 0.03, x + 0.03), (h, h + 0.03), (zb - 0.05, RIB0), "bench")


def p_stove(bm):
    """The office's pot-belly stove on its sheet-metal pad, and its flue straight up through the arch's skin to a
    rain cap above it."""
    x, z = STOVE
    B(bm, (x - 0.5, x + 0.5), (0.0, 0.01), (z - 0.5, z + 0.5), "steel")
    Lathe(bm, [(0.18, 0.0), (0.2, 0.12), (0.26, 0.3), (0.28, 0.5), (0.24, 0.72), (0.16, 0.85), (0.1, 0.92),
               (0.08, 1.0), (0.0, 1.0)], (x, 0.01, z), "black", segs=16)
    for k in range(4):
        a = math.radians(45 + 90 * k)
        R(bm, (x + 0.16 * math.cos(a), 0.1, z + 0.16 * math.sin(a)), (x + 0.22 * math.cos(a), 0.0, z + 0.22 * math.sin(a)),
          0.02, "black", segs=6)
    top = SPRING + arch_y(x) + 0.7
    R(bm, (x, 1.0, z), (x, top, z), 0.075, "black", segs=12)
    Lathe(bm, [(0.2, 0.0), (0.0, 0.15)], (x, top + 0.08, z), "steel", segs=12)
    for k in range(3):
        a = math.radians(120 * k)
        R(bm, (x + 0.07 * math.cos(a), top, z + 0.07 * math.sin(a)), (x + 0.15 * math.cos(a), top + 0.08, z + 0.15 * math.sin(a)),
          0.01, "steel", segs=4)
    Lathe(bm, [(0.2, 0.0), (0.1, 0.05), (0.08, 0.06)], (x, SPRING + arch_y(x) + 0.02, z), "steel", segs=12)


def p_compressor(bm):
    """An air compressor: a horizontal tank on feet, the pump and its belt guard and motor on top, the pressure
    switch and gauge (origin at its bottom middle)."""
    L, r = 1.5, 0.3
    kitlib.cyl(bm, r, L, V((0.0, r + 0.1, 0.0)), "red", axis="X", segs=16)
    for x in (-L / 2 + 0.2, L / 2 - 0.2):
        B(bm, (x - 0.05, x + 0.05), (0.0, 0.2), (-0.22, 0.22), "steel")
    B(bm, (-0.45, 0.05), (2 * r + 0.1, 2 * r + 0.42), (-0.15, 0.15), "black")
    B(bm, (0.1, 0.5), (2 * r + 0.1, 2 * r + 0.35), (-0.14, 0.14), "steel")
    B(bm, (-0.05, 0.1), (2 * r + 0.15, 2 * r + 0.5), (0.15, 0.2), "red")
    Cy(bm, 0.04, 0.02, (0.6, 2 * r + 0.1, 0.0), "chain", segs=10)


def p_chainlink(bm):
    """The yard's fence on the side street, past the hut's south end: chain-link on pipe posts under a top rail,
    and its pair of gates swung open into the yard for the tow truck (in the hut's frame)."""
    z = -0.05
    x_a, x_b = WIDTH, WIDTH + 6.85
    g0, g1 = 13.59, 17.19                    # the gates (metres along the front from the hut's avenue corner)
    for a, b in ((x_a, g0), (g1, x_b)):
        n = max(1, round((b - a) / 2.4))
        for k in range(n + 1):
            x = a + (b - a) * k / n
            Cy(bm, 0.03, 1.85, (x, 0.0, z), "chain", segs=8)
        R(bm, (a, 1.8, z), (b, 1.8, z), 0.02, "chain", segs=6)
        B(bm, (a, b), (0.05, 1.78), (z - 0.002, z + 0.002), "chain")
    for x, sg in ((g0, 1), (g1, -1)):                      # the gates, each 1.8 m, swung 80 degrees in
        Cy(bm, 0.045, 1.95, (x, 0.0, z), "chain", segs=8)
        a = math.radians(80)
        w = (g1 - g0) / 2 - 0.03
        tip = (x + sg * w * math.cos(a), z - w * math.sin(a))
        for y in (0.08, 1.8):
            R(bm, (x, y, z), (tip[0], y, tip[1]), 0.02, "chain", segs=6)
        R(bm, (tip[0], 0.08, tip[1]), (tip[0], 1.8, tip[1]), 0.02, "chain", segs=6)
        bl.prism(bm, [(0, 0.1), (w, 0.1), (w, 1.78), (0, 1.78)], -0.002, 0.002, "chain",
                 f=lambda u, v, ww, x=x, sg=sg: (x + sg * u * math.cos(a), v, z - u * math.sin(a) + ww))


# =========================================================================== parts
BUILDING = {"recenter": True, "keep_origin": True, "bevel": 0}
OPENING = {"recenter": True, "keep_origin": True, "bevel": 0}
LOOSE = {"recenter": True, "bevel": 0}
PARTS = [
    ("rib", "Arch rib", "shell", p_rib, BUILDING),
    ("arch_bay", "Arch bay, corrugated", "shell", bay(), BUILDING),
    ("arch_bay_light", "Arch bay, daylight sheets", "shell", bay([(32, 52), (128, 148)]), BUILDING),
    ("footings", "Footings", "shell", p_footings, BUILDING),
    ("end_wall", "Back end wall", "shell", p_end_wall, BUILDING),
    ("false_front", "False front", "front", p_false_front, BUILDING),
    ("door_overhead", "Overhead door", "front", p_door_overhead, OPENING),
    ("door_shop", "Shop door", "front", p_door_shop, OPENING),
    ("window_shop", "Shop window", "front", p_window_shop, OPENING),
    ("slab_pit", "Slab and grease pit", "shop", p_slab, BUILDING),
    ("lift", "Two-post lift", "shop", p_lift, dict(LOOSE, meta={"ports": {"power": [1.8, 0.45, 0.0]}})),
    ("bench", "Workbench", "shop", p_bench, LOOSE),
    ("office", "Office partitions", "shop", p_office, BUILDING),
    ("stove", "Stove and flue", "shop", p_stove, BUILDING),
    ("compressor", "Air compressor", "shop", p_compressor, dict(LOOSE, meta={"ports": {"power": [-0.2, 0.86, 0.15]}})),
    ("chainlink", "Yard fence and gates", "yard", p_chainlink, BUILDING),
]

if __name__ == "__main__":
    run("quonset", "Quonset garage", MATERIALS, PARTS, fmt="gltf", uv="cube", image_format="JPEG", crease=50,
        extra={"looks": LOOKS,
               "frames": {"building": "origin at the false front's corner on the avenue, on the walk; x along the "
                                      "front away from the avenue, z out of the front toward the side street (the hut "
                                      "runs to -z), y up; place at that corner (a rib or bay again at every rib line)",
                          "opening": "origin at the opening's bottom middle on the false front's centre line, +z out",
                          "bay": round(BAY, 4),
                          "size": [round(WIDTH, 3), TOP + 0.1, round(LENGTH, 3)]}})
