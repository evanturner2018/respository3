"""Build the loft kit with Blender's Python module (pip install bpy).

Run:  python3 tools/build_loft_kit.py      (--no-thumbs to skip renders, --only <part> ... for some)

A SoHo store-and-loft building of the 1860s-70s (DESIGN.md §9, Functional placement: a dense intersection; research
in the project files' intersection/Intersection building types.md): a cast-iron front bolted to brick side and back
walls, iron columns down the middle under heavy timber floors, a paper house's stock on the ground floor and storage
above. Three storeys of 4.5 m. This kit is everything that isn't brick:
  front      the cast-iron front piece by piece: the ground storey's columns and entablature over a granite base,
             each upper storey's pilasters, arched heads and spandrel with its sill, and the bracketed cornice;
             painted to look like limestone, as they were
  openings   the shop front's plate glass and doors, rolling iron shutters, the upper storeys' paired sash under
             arched transoms, the side wall's sash with hinged iron shutters, the back's steel sash and freight doors
  street     the vault-light platform along the front at the ground floor's level, its steps
  frame      the ground floor's slab, the timber floors on girders and iron columns, the stair in the back corner,
             the roof with the stair's bulkhead, the wooden water tank on its stand
  back       the loading dock, the hoist beam over the stacked freight doors, the fire escape on the front
Two frames:
  building   pieces of the whole building are modelled in its frame: origin at the front's west end (on the vacant
             lot's side) on the walk; x along the front toward the side street, z out of the front (the building runs
             to -z), y up. Each keeps that origin (kit.json origin), so a place sets it at that corner. A storey's
             piece (iron_upper, frame_upper) is modelled for floor 2 and set again 4.5 m up for floor 3.
  opening    a window or door is modelled at its opening: origin at the opening's bottom middle on the wall's centre
             line (faces 0.122 either side), +z out of the wall.
"""
import math
import tempfile

import bpy  # noqa: F401  (before bmesh)

import buildlib as bl
import kitlib
import textures as tx
from kitlib import B, Cy, Cz, Lathe, R, flat, mat, run

TEX = tempfile.mkdtemp(prefix="loft_tex_")
MATERIALS = {
    "iron":     mat((1, 1, 1), metal=0.25, rough=1.0, tile=1.2, **flat(tx.make_paint(TEX, "iron", (0.74, 0.70, 0.60), 81))),
    "granite":  mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_granite(TEX, "granite", seed=83))),
    "frame":    mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "frame", (0.10, 0.16, 0.13), 85))),
    "sash":     mat((0.06, 0.08, 0.07), rough=0.5),
    "glass":    mat((1, 1, 1), rough=1.0, alpha=0.3, tile=1.7, **flat(tx.make_glass(TEX))),
    "shutter":  mat((1, 1, 1), metal=0.4, rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "shutter", (0.12, 0.13, 0.12), 87))),
    "rust":     mat((1, 1, 1), metal=0.3, rough=1.0, tile=1.0, **flat(tx.make_rust(TEX, "rust", seed=89))),
    "plank":    mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_wood(TEX, "plank", seed=151, tint=(0.38, 0.30, 0.22)))),
    "steel":    mat((0.26, 0.27, 0.28), metal=0.8, rough=0.5),
    "tank":     mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_wood(TEX, "tank", seed=153, tint=(0.42, 0.33, 0.25)))),
    "boards":   mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_wood(TEX, "boards", seed=155, tint=(0.44, 0.33, 0.21)))),
    "joist":    mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_wood(TEX, "joist", seed=157, tint=(0.50, 0.38, 0.24)))),
    "concrete": mat((1, 1, 1), rough=1.0, tile=2.0, **flat(tx.make_concrete(TEX, "concrete", seed=91))),
    "tar":      mat((1, 1, 1), rough=1.0, tile=2.0, **flat(tx.make_asphalt(TEX, "tar"))),
    "lens":     mat((0.55, 0.62, 0.55), rough=0.2, alpha=0.8),
    "rope":     mat((0.52, 0.44, 0.30), rough=1.0),
    "brass":    mat((0.78, 0.60, 0.30), metal=1.0, rough=0.3),
}
LOOKS = [{"id": "as_built", "label": "As built", "materials": {}},
         # for tracing services: the shell and floors see-through, the fittings and furniture as they are
         {"id": "xray", "label": "X-ray", "materials": {f"loft_{m}": {"opacity": 0.12} for m in (
             "boards", "concrete", "joist", "plank", "tar", "granite")}}]

# --------------------------------------------------------------------------- the building's numbers (its frame)
T = 0.244
W, D = 7.5 + T, 24.0 + T       # outside: the front's 7.5 m and the side wall's 24 m, each one wall more
FLOOR0, F2, F3, ROOF = 0.6, 4.5, 9.0, 13.5      # the ground floor (four risers over the walk), floors 2, 3, the roof
STOREY = 4.5
PIERS = [(0.0, 0.45), (2.35, 2.8), (4.7, 5.15), (7.05, 7.5)]
BAYS = [(0.45, 2.35), (2.8, 4.7), (5.15, 7.05)]
BAY_W = 1.9
UP_SILL, UP_H, ARCH = 0.75, 3.2, 0.25           # an upper storey's openings: sill over the floor, height, arch rise
PLAT = 0.6                     # the vault-light platform, out from the front
STEPS_X = 6.3                  # where the platform ends and its steps go down toward the corner
GX = W / 2                     # the girder line down the middle
COLS_Z = (-4.0, -8.0, -12.0, -16.0, -20.0)
WELL = (T, 2.5, -23.75, -19.1)                  # the stair's well [x0, x1, z0, z1]
TANK = (4.6, -15.0)            # the water tank's middle on the roof


# --------------------------------------------------------------------------- the cast-iron front
def p_iron_ground(bm):
    """The ground storey's cast iron on a granite base: four columns with moulded caps on plinths at the piers,
    the entablature across the top carrying the floors above."""
    B(bm, (0.0, 7.5), (0.0, FLOOR0), (-T, 0.0), "granite")
    for a, b in PIERS:
        xc = (a + b) / 2
        B(bm, (a, b), (FLOOR0, 4.0), (-T, -0.06), "iron")                            # the pier behind
        bl.column(bm, (xc, FLOOR0, 0.0), 4.0 - FLOOR0, 0.13, "iron", cap=0.16, plinth=0.12)
    B(bm, (0.0, 7.5), (4.0, 4.38), (-T, 0.06), "iron")                                # architrave and frieze
    B(bm, (-0.02, 7.52), (4.38, 4.5), (-T, 0.14), "iron")                             # its cornice


def arch_spandrels(bm, y_spring, x0, x1, rise, z0, z1, m):
    """The iron between an opening's square top and its segmental arch, both sides of the crown."""
    w = x1 - x0
    (cx, cy), r, half = bl.segmental(w, rise)
    xm = (x0 + x1) / 2
    pts = bl.arc(xm + cx, y_spring + cy, r, 90 + half, 90 - half, 12)
    top = y_spring + rise + 0.02
    left = [(x0, top), (x0, y_spring)] + [p for p in pts if p[0] <= xm + 1e-6]
    right = [(xm, top)] + [p for p in pts if p[0] >= xm - 1e-6] + [(x1, y_spring), (x1, top)]
    bl.prism(bm, left, z0, z1, m)
    bl.prism(bm, right, z0, z1, m)


def p_iron_upper(bm):
    """An upper storey's cast iron (modelled for floor 2; set again for floor 3): the spandrel panel under the
    windows with its projecting sill course, a pilaster with an engaged column at each pier, the segmental arched
    heads with keystones, and the band over them."""
    y0 = F2
    B(bm, (0.0, 7.5), (y0, y0 + UP_SILL - 0.08), (-T, 0.03), "iron")
    for a, b in BAYS:                                                                  # recessed panels
        B(bm, (a + 0.12, b - 0.12), (y0 + 0.12, y0 + UP_SILL - 0.2), (0.03, 0.05), "iron")
    B(bm, (-0.02, 7.52), (y0 + UP_SILL - 0.08, y0 + UP_SILL), (-T, 0.13), "iron")      # the sill course
    top = y0 + UP_SILL + UP_H
    for a, b in PIERS:
        B(bm, (a, b), (y0 + UP_SILL, top), (-T, 0.02), "iron")
        xc = (a + b) / 2
        Lathe(bm, [(0.12, 0), (0.1, 0.08), (0.085, 0.16), (0.075, UP_H - 0.3), (0.1, UP_H - 0.2), (0.12, UP_H - 0.1),
                   (0.12, UP_H)], (xc, y0 + UP_SILL, 0.04), "iron", segs=12)
    for a, b in BAYS:
        arch_spandrels(bm, top - ARCH, a, b, ARCH, -T, 0.02, "iron")
        xm = (a + b) / 2
        B(bm, (xm - 0.09, xm + 0.09), (top - 0.12, top + 0.06), (0.02, 0.08), "iron")    # the keystone
    B(bm, (0.0, 7.5), (top, y0 + STOREY), (-T, 0.05), "iron")
    B(bm, (-0.02, 7.52), (y0 + STOREY - 0.12, y0 + STOREY - 0.04), (-T, 0.12), "iron")


def p_iron_cornice(bm):
    """The iron cornice over the front: a deep frieze (its sign band left blank), paired brackets at the piers,
    dentils and a crown, returning a little along the side street."""
    y = ROOF
    B(bm, (0.0, W), (y, y + 0.62), (-T, 0.08), "iron")
    B(bm, (0.15, 7.35), (y + 0.12, y + 0.5), (0.08, 0.1), "iron")                     # the sign band
    B(bm, (-0.05, W + 0.65), (y + 0.62, y + 0.7), (-T, 0.45), "iron")
    B(bm, (-0.08, W + 0.75), (y + 0.7, y + 0.92), (-T, 0.7), "iron")
    B(bm, (-0.1, W + 0.78), (y + 0.92, y + 0.98), (-T, 0.74), "iron")
    for k in range(40):
        x = 0.05 + (W + 0.55) * k / 39
        B(bm, (x - 0.03, x + 0.03), (y + 0.62, y + 0.7), (0.45, 0.52), "iron")
    B(bm, (W, W + 0.65), (y, y + 0.62), (-1.2, 0.08), "iron")                         # the return on the side
    for a, b in PIERS:
        for dx in (-0.1, 0.1):
            x = (a + b) / 2 + dx
            pts = [(0, 0), (0.68, 0), (0.68, -0.08), (0.36, -0.2), (0.14, -0.62), (0.0, -0.66)]
            bl.prism(bm, pts, -0.05, 0.05, "iron", f=lambda u, v, w, x=x: (x + w, y + 0.7 + v, 0.06 + u))
    B(bm, (0.0, W), (y + 0.62, ROOF + 0.98), (-T - 0.02, -T + 0.02), "iron")


# --------------------------------------------------------------------------- the ground storey's openings
def p_shopfront(bm):
    """The ground storey's fronts between the columns: plate glass over a panelled base with transoms in the two
    outer bays, a pair of panelled doors under a transom in the middle, all set back behind the columns."""
    zf = -0.12
    for i, (a, b) in enumerate(BAYS):
        a, b = a + 0.02, b - 0.02
        if i == 1:
            B(bm, (a, a + 0.06), (FLOOR0, 3.25), (zf - 0.1, zf), "frame")
            B(bm, (b - 0.06, b), (FLOOR0, 3.25), (zf - 0.1, zf), "frame")
            B(bm, (a, b), (3.15, 3.25), (zf - 0.1, zf), "frame")
            half = (b - a - 0.12) / 2
            bl.door_leaf(bm, a + 0.06, a + 0.06 + half, FLOOR0 + 0.02, 3.15, zf - 0.08, zf - 0.03, "frame", "glass",
                         panels=2, glass_top=0.5)
            bl.door_leaf(bm, b - 0.06 - half, b - 0.06, FLOOR0 + 0.02, 3.15, zf - 0.08, zf - 0.03, "frame", "glass",
                         panels=2, glass_top=0.5)
        else:
            B(bm, (a, b), (FLOOR0, FLOOR0 + 0.5), (zf - 0.08, zf), "frame")
            B(bm, (a + 0.08, b - 0.08), (FLOOR0 + 0.08, FLOOR0 + 0.42), (zf, zf + 0.012), "frame")
            bl.plate(bm, a, b, FLOOR0 + 0.5, 3.25, zf, "frame", "glass", bar=0.07, depth=0.08)
        bl.plate(bm, a, b, 3.25, 3.86, zf, "frame", "glass", bar=0.05, depth=0.07, cols=3)


def shutter(down, doc):
    """A rolling iron shutter for a ground bay (origin at the bay's bottom middle, at the platform's level): its
    coil box under the entablature, guides down each side, the curtain of slats rolled down to `down` of the way."""
    def build(bm):
        w = BAY_W
        top = 4.0 - FLOOR0
        B(bm, (-w / 2, w / 2), (top - 0.32, top), (0.0, 0.3), "shutter")                  # the coil's box
        for sx in (-1, 1):
            B(bm, (sx * w / 2 - 0.04, sx * w / 2 + 0.04), (0.0, top - 0.32), (0.02, 0.08), "shutter")
        h = (top - 0.32) * down
        n = max(1, round(h / 0.075))
        for k in range(n):
            y1 = top - 0.32 - k * 0.075
            B(bm, (-w / 2 + 0.03, w / 2 - 0.03), (y1 - 0.07, y1), (0.035, 0.06 - 0.01 * (k % 2)), "shutter")
        yb = top - 0.32 - h
        B(bm, (-w / 2 + 0.03, w / 2 - 0.03), (yb - 0.05, yb), (0.03, 0.08), "steel")         # the bottom bar
        for sx in (-0.3, 0.3):
            B(bm, (sx - 0.03, sx + 0.03), (yb - 0.12, yb - 0.05), (0.06, 0.09), "steel")    # its lift handles
    build.__doc__ = doc
    return build


# --------------------------------------------------------------------------- openings (each in its opening's frame)
def p_window_loft(bm, raised=0.0):
    """An upper storey's window in the iron front, 1.9 x 3.2 m: a pair of 1-over-1 sash under a fixed transom
    whose top follows the segmental arch."""
    w, h = BAY_W, UP_H
    sh = h - ARCH - 0.5
    zf = bl.WALL - 0.12
    for sx in (-1, 1):
        before = set(bm.verts)
        bl.sash(bm, w / 2 - 0.03, sh, (1, 1), "frame", "sash", "glass", reveal=0.12, raised=raised if sx < 0 else 0.0)
        for v in [v for v in bm.verts if v not in before]:
            v.co.x += sx * w / 4
    B(bm, (-0.03, 0.03), (0, sh), (zf - 0.11, zf), "frame")
    B(bm, (-w / 2, w / 2), (sh, sh + 0.08), (zf - 0.11, zf), "frame")
    (cx, cy), r, half = bl.segmental(w, ARCH)
    spring = h - ARCH
    pts = [(-w / 2, sh + 0.08), (w / 2, sh + 0.08)] + bl.arc(cx, spring + cy, r, 90 - half, 90 + half, 12)
    bl.prism(bm, pts, zf - 0.06, zf - 0.054, "glass")
    for x in (-w / 4, 0.0, w / 4):
        B(bm, (x - 0.02, x + 0.02), (sh + 0.08, spring + ARCH * (1 - (x / (w / 2)) ** 2) - 0.02), (zf - 0.08, zf - 0.03), "frame")
    outer = bl.arc(cx, spring + cy, r, 90 - half, 90 + half, 12)
    inner = bl.arc(cx, spring + cy, r - 0.07, 90 - half, 90 + half, 12)
    bl.band(bm, inner, outer, zf - 0.11, zf, "frame")
    for sx in (-1, 1):
        B(bm, (sx * w / 2 - (0.06 if sx > 0 else 0), sx * w / 2 + (0.06 if sx < 0 else 0)), (sh, spring + 0.02),
          (zf - 0.11, zf), "frame")


def p_window_loft_open(bm):
    """The same, its west sash pushed up."""
    p_window_loft(bm, raised=0.6)


def p_window_side(bm):
    """The side wall's windows on the side street, 1.5 x 2.325 m: 2-over-2 wood sash and a pair of hinged iron
    shutters swung open against the brick, their bars and pintles."""
    w, h = 1.5, 2.325
    bl.sash(bm, w, h, (2, 2), "frame", "sash", "glass")
    z = bl.WALL + 0.012
    for sx in (-1, 1):                     # each leaf half the opening, so open they stop at the bay's edges
        a, b = sx * (w / 2 + 0.02), sx * (w - 0.01)
        x0, x1 = sorted((a, b))
        B(bm, (x0, x1), (0.02, h - 0.02), (z, z + 0.012), "shutter")
        for y in (0.3, h / 2, h - 0.3):
            B(bm, (x0 + 0.02, x1 - 0.02), (y - 0.03, y + 0.03), (z + 0.012, z + 0.02), "shutter")
        for y in (0.3, h - 0.3):
            B(bm, (sx * w / 2 - 0.02, sx * w / 2 + 0.02), (y - 0.04, y + 0.04), (bl.WALL - 0.01, z + 0.02), "steel")


def p_window_steel(bm):
    """The back's steel sash, 1.5 x 2.325 m: a grid of small lights in rolled steel bars, the middle row pivoted
    open for air over the presses."""
    w, h = 1.5, 2.325
    zf = bl.WALL - 0.08
    bl.plate(bm, -w / 2, w / 2, 0.0, h * 0.42, zf, "steel", "glass", bar=0.04, depth=0.05, cols=4, rows=3, muntin=0.02)
    bl.plate(bm, -w / 2, w / 2, h * 0.70, h, zf, "steel", "glass", bar=0.04, depth=0.05, cols=4, rows=2, muntin=0.02)
    before = set(bm.verts)
    bl.plate(bm, -w / 2 + 0.04, w / 2 - 0.04, h * 0.42, h * 0.70, zf, "steel", "glass", bar=0.04, depth=0.05, cols=4,
             rows=2, muntin=0.02)
    yc = h * 0.56
    a = math.radians(25)
    for v in [v for v in bm.verts if v not in before]:     # tilted about its middle, its top inward
        y, z = v.co.z - yc, -v.co.y - zf
        v.co.z = yc + y * math.cos(a) - z * math.sin(a)
        v.co.y = -(zf + y * math.sin(a) + z * math.cos(a))
    B(bm, (-w / 2, w / 2), (-0.06, 0.0), (bl.WALL - 0.16, bl.WALL + 0.04), "concrete")


def p_door_freight(bm):
    """A freight door on an upper floor, 2.25 x 3.15 m: a pair of board doors hung inside, one swung in, a bar
    across the opening at waist height for the hoisting."""
    w, h = 2.25, 3.15
    z0, z1 = -bl.WALL + 0.02, -bl.WALL + 0.07
    bl.plank_door(bm, -w / 2 + 0.02, -0.01, 0.02, h - 0.03, z0, z1, "plank", "steel")
    bl.plank_door(bm, 0.01, w / 2 - 0.02, 0.02, h - 0.03, z0, z1, "plank", "steel", open_deg=70, hinge="right")
    B(bm, (-w / 2, w / 2), (0.95, 1.0), (bl.WALL - 0.08, bl.WALL - 0.03), "steel")


def p_door_dock(bm):
    """The ground floor's freight door on the yard, 2.25 x 3.15 m: the dock's concrete face up to the floor, the
    board doors above it shut, the dock platform outside at the floor's level with a steel edge and steps."""
    w, h = 2.25, 3.15
    B(bm, (-w / 2, w / 2), (0.0, FLOOR0 + 0.1), (-bl.WALL, bl.WALL), "concrete")
    z0, z1 = -bl.WALL + 0.02, -bl.WALL + 0.07
    bl.plank_door(bm, -w / 2 + 0.02, -0.01, FLOOR0 + 0.12, h - 0.03, z0, z1, "plank", "steel")
    bl.plank_door(bm, 0.01, w / 2 - 0.02, FLOOR0 + 0.12, h - 0.03, z0, z1, "plank", "steel")
    B(bm, (-1.6, 1.6), (-0.1, FLOOR0 + 0.1), (bl.WALL, bl.WALL + 2.0), "concrete")
    B(bm, (-1.6, 1.6), (FLOOR0 + 0.05, FLOOR0 + 0.1), (bl.WALL + 1.95, bl.WALL + 2.02), "steel")
    for i in range(3):                                                                 # steps at its east end
        y = (i + 1) * (FLOOR0 + 0.2) / 4 - 0.1
        B(bm, (1.6, 1.6 + 0.3 * (3 - i)), (-0.1, y), (bl.WALL + 0.6, bl.WALL + 1.6), "concrete")


# --------------------------------------------------------------------------- the street
def p_platform(bm):
    """The vault-light platform along the front at the ground floor's level: cast-iron plates set with glass
    lenses that light the vault under it, a steel nosing, and three steps down toward the corner."""
    B(bm, (0.0, STEPS_X), (0.0, FLOOR0 - 0.03), (0.0, PLAT), "granite")
    nx, nz = int(STEPS_X / 0.6), 2
    for i in range(nx):
        for k in range(nz):
            x0, x1 = i * STEPS_X / nx + 0.01, (i + 1) * STEPS_X / nx - 0.01
            z0, z1 = k * PLAT / nz + 0.01, (k + 1) * PLAT / nz - 0.01
            B(bm, (x0, x1), (FLOOR0 - 0.03, FLOOR0), (z0, z1), "rust")
            for a in range(4):
                for c in range(2):
                    lx = x0 + (x1 - x0) * (a + 0.5) / 4
                    lz = z0 + (z1 - z0) * (c + 0.5) / 2
                    B(bm, (lx - 0.035, lx + 0.035), (FLOOR0, FLOOR0 + 0.004), (lz - 0.035, lz + 0.035), "lens")
    B(bm, (0.0, STEPS_X), (FLOOR0 - 0.08, FLOOR0), (PLAT - 0.04, PLAT + 0.01), "steel")
    n = 4
    run_ = (7.5 - STEPS_X) / (n - 1)
    for i in range(n - 1):
        y = (i + 1) * FLOOR0 / n
        x0 = 7.5 - (i + 1) * run_
        B(bm, (x0, 7.5 - i * run_ + (0.02 if i else 0)), (0.0, y), (0.0, PLAT), "granite")


def p_fire_escape(bm):
    """The fire escape on the front: a balcony of iron grating at the sill of the middle and east bays on each
    upper floor, a steep stair between them, rails all round, and the drop ladder hung up under floor 2's balcony."""
    x0, x1 = BAYS[1][0] - 0.1, BAYS[2][1] + 0.1
    zi, zo = 0.18, 1.1
    for y in (F2 + UP_SILL, F3 + UP_SILL):
        B(bm, (x0, x1), (y - 0.05, y), (zi, zo), "shutter")
        for k in range(int((x1 - x0) / 0.06)):
            x = x0 + 0.03 + k * 0.06
            B(bm, (x - 0.008, x + 0.008), (y, y + 0.005), (zi + 0.02, zo - 0.02), "steel")
        for x in (x0, x1):                                     # brackets back to the front
            bl.prism(bm, [(zi - 0.18, y - 0.05), (zo, y - 0.05), (zi - 0.18, y - 0.75)], x - 0.03, x + 0.03, "shutter",
                     f=lambda u, v, w: (w, v, u))
        bl.rail(bm, (x0, y, zo - 0.03), (x1, y, zo - 0.03), 1.0, "shutter", baluster=0.15, r_top=0.02, r_bal=0.008)
        for x in (x0, x1):
            bl.rail(bm, (x, y, zi), (x, y, zo - 0.03), 1.0, "shutter", baluster=0.15, r_top=0.02, r_bal=0.008)
    # the stair from floor 2's balcony up to floor 3's, along the outer rail
    xa, xb = x1 - 0.2, x1 - 0.2 - 2.4
    ya, yb = F2 + UP_SILL, F3 + UP_SILL
    n = 16
    for i in range(n):
        y = ya + (yb - ya) * (i + 1) / n
        x = xa + (xb - xa) * (i + 0.5) / n
        B(bm, (x - 0.09, x + 0.09), (y - 0.025, y), (zo - 0.62, zo - 0.08), "shutter")
    for z in (zo - 0.62, zo - 0.08):
        R(bm, (xa + 0.05, ya, z), (xb - 0.05, yb, z), 0.025, "shutter", segs=6)
        R(bm, (xa + 0.05, ya + 0.9, z), (xb - 0.05, yb + 0.9, z), 0.016, "shutter", segs=6)
    # the drop ladder, hung up under floor 2's balcony, its foot well over the walk's head room
    lx0, lx1 = x0 + 0.3, x0 + 0.75
    lz = zo - 0.25
    for x in (lx0, lx1):
        R(bm, (x, F2 + UP_SILL - 0.05, lz), (x, 2.7, lz), 0.018, "shutter", segs=6)
    for k in range(int((F2 + UP_SILL - 0.05 - 2.75) / 0.3)):
        y = 2.8 + k * 0.3
        R(bm, (lx0, y, lz), (lx1, y, lz), 0.012, "shutter", segs=6)


# --------------------------------------------------------------------------- the frame inside
def p_floor_ground(bm):
    """The ground floor: a concrete slab four risers over the walk, under the presses."""
    B(bm, (T, W - T), (FLOOR0 - 0.25, FLOOR0), (-D + T, -T), "concrete")


def p_frame_ground(bm):
    """The ground storey's iron columns down the middle and the timber girder they carry under floor 2."""
    for z in COLS_Z:
        bl.column(bm, (GX, FLOOR0, z), F2 - FLOOR0 - 0.4, 0.1, "iron", cap=0.12, plinth=0.1)
    B(bm, (GX - 0.15, GX + 0.15), (F2 - 0.4, F2 - 0.26), (-D + T, -T), "joist")


def p_frame_upper(bm):
    """An upper storey's columns and girder (modelled from floor 2 to 3; set again for floor 3 to the roof)."""
    for z in COLS_Z:
        bl.column(bm, (GX, F2, z), STOREY - 0.4, 0.09, "iron", cap=0.11, plinth=0.08)
    B(bm, (GX - 0.15, GX + 0.15), (F3 - 0.4, F3 - 0.26), (-D + T, -T), "joist")


def p_floor_upper(bm):
    """An upper floor (modelled at floor 2; set again for floor 3): heavy planks on joists spanning from the side
    walls to the girder, the stair's well cut out."""
    bl.deck(bm, T, W - T, -D + T, -T, F2, "boards", "joist", holes=[WELL], along="x", joist=(0.075, 0.24))


def p_roof(bm):
    """The flat roof: tar on planks on joists, the stair's bulkhead with its door, a leader's outlet at the back."""
    bl.deck(bm, T, W - T, -D + T, -T, ROOF, "tar", "joist", holes=[WELL], along="x", boards=0.9, joist=(0.075, 0.24))
    x0, x1, z0, z1 = WELL
    B(bm, (x0 - 0.1, x1 + 0.1), (ROOF, ROOF + 2.5), (z0 - 0.1, z0), "rust")
    B(bm, (x0 - 0.1, x0), (ROOF, ROOF + 2.5), (z0, z1 + 0.1), "rust")
    B(bm, (x1, x1 + 0.1), (ROOF, ROOF + 2.5), (z0, z1 + 0.1), "rust")
    B(bm, (x0 - 0.1, x1 + 0.1), (ROOF + 2.0, ROOF + 2.5), (z1, z1 + 0.1), "rust")
    B(bm, (x0, x0 + 0.5), (ROOF, ROOF + 2.0), (z1, z1 + 0.1), "rust")
    B(bm, (x0 + 1.4, x1 + 0.1), (ROOF, ROOF + 2.0), (z1, z1 + 0.1), "rust")
    bl.plank_door(bm, x0 + 0.5, x0 + 1.4, ROOF + 0.02, ROOF + 2.0, z1 + 0.02, z1 + 0.07, "plank", "steel")
    B(bm, (x0 - 0.2, x1 + 0.2), (ROOF + 2.5, ROOF + 2.58), (z0 - 0.2, z1 + 0.2), "tar")


def p_stair(bm):
    """The stair in the back corner, up all three storeys and to the roof: two flights a storey round a half
    landing against the back wall, a pipe rail on the open side."""
    x0, x1, z0, z1 = WELL
    fa, fb = (0.3, 1.3), (1.45, 2.45)
    zs, ze = -19.2, -22.2
    for ya, yb in ((FLOOR0, F2), (F2, F3), (F3, ROOF)):
        ym = (ya + yb) / 2
        n = max(2, round((yb - ya) / 2 / 0.18))
        bl.stair(bm, fa[0], fa[1], ya, ym, zs, ze, n, "boards", None, "steel", open_risers=True)
        B(bm, (x0, x1), (ym - 0.05, ym), (z0, ze), "boards")
        B(bm, (x0, x1), (ym - 0.25, ym - 0.05), (ze - 0.08, ze), "joist")
        bl.stair(bm, fb[0], fb[1], ym, yb, ze, zs, n, "boards", None, "steel", open_risers=True)
        R(bm, (fa[1] + 0.05, ya + 0.9, zs), (fa[1] + 0.05, ym + 0.9, ze), 0.02, "steel", segs=6)
        R(bm, (fb[0] - 0.05, ym + 0.9, ze), (fb[0] - 0.05, yb + 0.9, zs), 0.02, "steel", segs=6)


def p_water_tank(bm):
    """The wooden water tank on the roof, on its steel stand: cedar staves in steel hoops under a conical roof
    with a hatch, its riser and overflow down to the roof (the house pump fills it)."""
    cx, cz = TANK
    r, h, stand = 1.5, 3.2, 3.0
    y0 = ROOF + stand
    for x in (cx - 1.1, cx + 1.1):
        for z in (cz - 1.1, cz + 1.1):
            B(bm, (x - 0.08, x + 0.08), (ROOF, y0), (z - 0.08, z + 0.08), "steel")
    for k in (-1, 1):                                                   # struts between the legs
        B(bm, (cx - 1.1, cx + 1.1), (ROOF + 1.2, ROOF + 1.28), (cz + k * 1.1 - 0.04, cz + k * 1.1 + 0.04), "steel")
        B(bm, (cx + k * 1.1 - 0.04, cx + k * 1.1 + 0.04), (ROOF + 1.2, ROOF + 1.28), (cz - 1.1, cz + 1.1), "steel")
    B(bm, (cx - 1.25, cx + 1.25), (y0 - 0.2, y0), (cz - 1.25, cz + 1.25), "steel")
    for k in range(-5, 6):                                              # the timber deck it stands on
        B(bm, (cx - 1.4, cx + 1.4), (y0, y0 + 0.06), (cz + k * 0.25 - 0.11, cz + k * 0.25 + 0.11), "tank")
    n = 32
    for k in range(n):                                                  # the staves
        a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
        p = [(cx + r * math.cos(a), cz + r * math.sin(a)) for a in (a0, a1)]
        q = [(cx + (r - 0.07) * math.cos(a), cz + (r - 0.07) * math.sin(a)) for a in (a0, a1)]
        bl.prism(bm, [p[0], p[1], q[1], q[0]], y0 + 0.06, y0 + h, "tank", f=lambda u, v, w: (u, w, v))
    for j in range(5):                                                  # the hoops, closer toward the bottom
        y = y0 + 0.25 + h * (j / 5) ** 1.3 * 0.9
        Lathe(bm, [(r + 0.012, -0.02), (r + 0.018, 0.0), (r + 0.012, 0.02)], (cx, y, cz), "steel", segs=n,
              cap_start=False, cap_end=False)
    Lathe(bm, [(r + 0.08, 0.0), (r + 0.05, 0.05), (0.08, 0.9), (0.0, 0.95)], (cx, y0 + h, cz), "tank", segs=n)
    R(bm, (cx + 0.6, ROOF, cz + 0.6), (cx + 0.6, y0 + 0.06, cz + 0.6), 0.05, "steel", segs=8)       # the riser
    R(bm, (cx - 0.6, ROOF, cz - 0.6), (cx - 0.6, y0 + 0.06, cz - 0.6), 0.05, "steel", segs=8)       # the down-feed
    R(bm, (cx - 0.6, y0 + h - 0.2, cz + r + 0.06), (cx - 0.6, ROOF + 0.05, cz + r + 0.06), 0.04, "steel", segs=8)  # overflow


def p_house_pump(bm):
    """The house pump that lifts the city's water to the roof tank: a motor and a centrifugal pump on one cast-iron
    base, the suction in at its end, the discharge up from its top, the motor's conduit box (origin at its bottom
    middle)."""
    B(bm, (-0.42, 0.42), (0.0, 0.08), (-0.2, 0.2), "iron")
    kitlib.cyl(bm, 0.14, 0.36, kitlib.V((-0.17, 0.25, 0.0)), "steel", axis="X", segs=16)
    for x in (-0.33, -0.01):
        B(bm, (x - 0.02, x + 0.02), (0.08, 0.2), (-0.12, 0.12), "iron")
    Cz(bm, 0.16, 0.12, (0.2, 0.25, 0.0), "iron", segs=16)
    kitlib.cyl(bm, 0.045, 0.2, kitlib.V((0.32, 0.25, 0.0)), "iron", axis="X", segs=10)
    Cy(bm, 0.04, 0.16, (0.2, 0.39, 0.0), "iron", segs=10)
    B(bm, (-0.24, -0.1), (0.3, 0.42), (0.1, 0.16), "steel")


def p_hoist_beam(bm):
    """The hoist beam over the back's stacked freight doors: a steel beam out from the parapet, its pulley block
    and a rope down to a hook (origin at the building's corner; it hangs over the doors' middle)."""
    xc = W - 0.75 - 2.25 / 2
    y = ROOF + 0.6
    zb = -D
    B(bm, (xc - 0.08, xc + 0.08), (y, y + 0.3), (zb - 1.3, zb + 1.0), "steel")
    B(bm, (xc - 0.06, xc + 0.06), (y - 0.25, y), (zb - 1.18, zb - 1.0), "steel")
    kitlib.cyl(bm, 0.13, 0.06, kitlib.V((xc, y - 0.38, zb - 1.1)), "steel", axis="X", segs=14)
    R(bm, (xc + 0.02, y - 0.4, zb - 1.0), (xc + 0.02, F2 + 1.4, zb - 1.0), 0.012, "rope", segs=6)
    R(bm, (xc - 0.02, y - 0.4, zb - 1.2), (xc - 0.02, F2 + 1.6, zb - 1.2), 0.012, "rope", segs=6)
    kitlib.ring(bm, 0.06, 0.012, kitlib.V((xc, F2 + 1.3, zb - 1.1)), "steel", axis="X", segs=12, tube_segs=6)


# =========================================================================== parts
BUILDING = {"recenter": True, "keep_origin": True, "bevel": 0}
OPENING = {"recenter": True, "keep_origin": True, "bevel": 0}
PARTS = [
    ("iron_ground", "Iron front, ground storey", "front", p_iron_ground, BUILDING),
    ("iron_upper", "Iron front, upper storey", "front", p_iron_upper, BUILDING),
    ("iron_cornice", "Iron cornice", "front", p_iron_cornice, BUILDING),
    ("shopfront", "Shop front and doors", "openings", p_shopfront, BUILDING),
    ("shutter_half", "Rolling shutter, half down", "openings",
     shutter(0.55, "A rolling iron shutter left half down over its bay."), OPENING),
    ("shutter_up", "Rolling shutter, up", "openings",
     shutter(0.0, "A rolling iron shutter rolled up into its box."), OPENING),
    ("window_loft", "Loft window, paired sash", "openings", p_window_loft, OPENING),
    ("window_loft_open", "Loft window, left open", "openings", p_window_loft_open, OPENING),
    ("window_side", "Side window, iron shutters", "openings", p_window_side, OPENING),
    ("window_steel", "Steel sash", "openings", p_window_steel, OPENING),
    ("door_freight", "Freight door", "openings", p_door_freight, OPENING),
    ("door_dock", "Freight door and dock", "openings", p_door_dock, OPENING),
    ("platform", "Vault-light platform", "street", p_platform, BUILDING),
    ("fire_escape", "Fire escape", "street", p_fire_escape, BUILDING),
    ("slab_ground", "Ground floor slab", "frame", p_floor_ground, BUILDING),
    ("frame_ground", "Columns and girder, ground", "frame", p_frame_ground, BUILDING),
    ("frame_upper", "Columns and girder, upper", "frame", p_frame_upper, BUILDING),
    ("floor_upper", "Upper floor", "frame", p_floor_upper, BUILDING),
    ("roof_bulkhead", "Roof and stair bulkhead", "frame", p_roof, BUILDING),
    ("stair_back", "Back stair", "frame", p_stair, BUILDING),
    ("water_tank", "Water tank", "frame", p_water_tank, dict(BUILDING, meta={"ports": {
        "inlet": [TANK[0] + 0.6, ROOF, TANK[1] + 0.6], "outlet": [TANK[0] - 0.6, ROOF, TANK[1] - 0.6]}})),
    ("house_pump", "House pump", "frame", p_house_pump, {"recenter": True, "bevel": 0, "meta": {"ports": {
        "inlet": [0.42, 0.25, 0.0], "outlet": [0.2, 0.55, 0.0], "power": [-0.17, 0.42, 0.16]}}}),
    ("hoist_beam", "Hoist beam", "frame", p_hoist_beam, BUILDING),
]

if __name__ == "__main__":
    run("loft", "Cast-iron loft", MATERIALS, PARTS, fmt="gltf", uv="cube", image_format="JPEG", crease=50,
        extra={"looks": LOOKS,
               "frames": {"building": "origin at the front's west end on the walk; x along the front toward the side "
                                      "street, z out of the front (the building runs to -z), y up; place at that "
                                      "corner (a storey's piece again 4.5 m up)",
                          "opening": "origin at the opening's bottom middle on the wall's centre line, +z out of the "
                                     "wall; a shutter at its bay's bottom middle on the platform",
                          "size": [round(W, 3), ROOF + 1.0, round(D, 3)]}})
