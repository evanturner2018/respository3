"""Build the tavern kit with Blender's Python module (pip install bpy).

Run:  python3 tools/build_tavern_kit.py      (--no-thumbs to skip renders, --only <part> ... for some)

A Chicago brewery tied house (DESIGN.md §9, Functional placement: a dense intersection; research in the project
files' intersection/Intersection building types.md): a corner saloon with two flats above, load-bearing brick
(the masonry kit's bays) on a wood frame inside. This kit is everything that isn't brick:
  corner     the cast-iron column the open corner stands on, the recessed entry's doors on the diagonal, the
             saloon's storefront and the turret that rises from the corner over two floors to a conical roof
  openings   the flats' 1-over-1 sash, the saloon's plate and leaded windows, the kitchen's 2-over-2, the doors
  trim       the pressed-metal cornices, the false gable with its made-up brewery emblem
  frame      the floors (boards on joists, cut round the stairs), the roof, the cellar, the stairs, the back porch
  saloon     the bar and back bar, the cellar's keg racks and the chute under the sidewalk doors
Two frames:
  building   pieces of the whole building are modelled in its frame: origin at the street corner's outer corner, on
             the walk; x along the front, z out of the front (the building runs to -z), y up. Each keeps that origin
             (kit.json origin), so a place sets it at the building's corner.
  opening    a window or door is modelled at its opening: origin at the opening's bottom middle on the wall's centre
             line (the masonry bays' faces are 0.122 either side), +z out of the wall.
"""
import math
import os
import tempfile

import bpy  # noqa: F401  (before bmesh)

import buildlib as bl
import kitlib
import textures as tx
from kitlib import B, Bc, Cy, Lathe, R, flat, glyphs, mat, run

TEX = tempfile.mkdtemp(prefix="tavern_tex_")
MATERIALS = {
    "frame":     mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "frame", (0.07, 0.17, 0.11), 13))),
    "sash":      mat((0.05, 0.08, 0.06), rough=0.5),
    "glass":     mat((1, 1, 1), rough=1.0, alpha=0.3, tile=1.7, **flat(tx.make_glass(TEX))),
    "leaded":    mat((0.55, 0.46, 0.22), rough=0.25, alpha=0.65),
    "iron":      mat((1, 1, 1), metal=0.3, rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "iron", (0.10, 0.10, 0.09), 17))),
    "tin":       mat((1, 1, 1), metal=0.5, rough=1.0, tile=1.2, **flat(tx.make_paint(TEX, "tin", (0.42, 0.40, 0.34), 19))),
    "roof_tin":  mat((1, 1, 1), metal=0.4, rough=1.0, tile=1.2, **flat(tx.make_paint(TEX, "roof_tin", (0.18, 0.26, 0.22), 23))),
    "wood":      mat((1, 1, 1), rough=1.0, tile=0.8, **tx.make_wood(TEX, "wood", tint=(0.30, 0.16, 0.08))),
    "boards":    mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_wood(TEX, "boards", seed=117, tint=(0.46, 0.34, 0.21)))),
    "joist":     mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_wood(TEX, "joist", seed=119, tint=(0.52, 0.40, 0.26)))),
    "porch":     mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "porch", (0.48, 0.45, 0.38), 29))),
    "mosaic":    mat((1, 1, 1), rough=1.0, tile=0.176, **tx.make_hex_mosaic(TEX)),
    "limestone": mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_concrete(TEX, "limestone", tint=(0.70, 0.66, 0.56), seed=33))),
    "tar":       mat((1, 1, 1), rough=1.0, tile=2.0, **flat(tx.make_asphalt(TEX, "tar"))),
    "rubble":    mat((1, 1, 1), rough=1.0, tile=1.4, **tx.make_stone(TEX)),
    "concrete":  mat((1, 1, 1), rough=1.0, tile=2.0, **flat(tx.make_concrete(TEX, "concrete", seed=37))),
    "marble":    mat((1, 1, 1), rough=1.0, tile=0.9, **flat(tx.make_marble(TEX))),
    "mirror":    mat((0.80, 0.82, 0.82), metal=1.0, rough=0.08),
    "brass":     mat((0.78, 0.60, 0.30), metal=1.0, rough=0.3),
    "bottle":    mat((0.12, 0.25, 0.10), rough=0.15, alpha=0.8),
    "amber":     mat((0.45, 0.22, 0.05), rough=0.15, alpha=0.85),
    "oak":       mat((1, 1, 1), rough=1.0, tile=0.6, **tx.make_wood(TEX, "oak", seed=131, tint=(0.40, 0.24, 0.11))),
    "steel":     mat((0.32, 0.33, 0.34), metal=0.8, rough=0.45),
    "black":     mat((0.035, 0.035, 0.04), rough=0.4),
    "plaster":   mat((1, 1, 1), rough=1.0, tile=2.0, **flat(tx.make_plaster(TEX, "plaster", paint=(0.74, 0.69, 0.55)))),
}
LOOKS = [{"id": "as_built", "label": "As built", "materials": {}},
         # for tracing services: the shell and floors see-through, the fittings and furniture as they are
         {"id": "xray", "label": "X-ray", "materials": {f"tavern_{m}": {"opacity": 0.12} for m in (
             "boards", "brick", "brick_b", "mortar", "concrete", "plaster", "rubble", "joist", "roof_tin", "tar",
             "tin", "limestone", "porch", "mosaic")}}]

# --------------------------------------------------------------------------- the building's numbers (its frame)
T = 0.244                       # a masonry bay's thickness
W, D = 7.5 + T, 21.0 + T        # outside: the front wall's 7.5 m of bays and the east wall's 21 m, each one wall more
G, F = 4.5, 3.0                 # the saloon storey, the flats' storeys
Y2, Y3, YR = G, G + F, G + 2 * F     # floor 2, floor 3, the roof deck
CELLAR = -2.6                   # the cellar floor
OPEN_F, OPEN_S, OPEN_H = 4.875, 1.5, 3.15     # the corner opening: along the front, along the side, its height
DOOR_X = (5.625, 6.625)         # the flats' door in the front
HALL_X = 5.5                    # the stair hall's partition (the flats' stair climbs the east wall beyond it)
TURRET_C, TURRET_R = (0.4, -0.4), 1.4          # the turret's middle in plan and its outside radius
DIAG = ((1.6, -0.2), (0.2, -1.6))              # the corner entry's doors, on the diagonal behind the column
STAIR_X = (6.4, 7.4)            # the flats' stair, along the east wall
FLIGHT1 = (-0.6, -6.84)         # ground to floor 2: 25 risers, from just inside the door north
FLIGHT2 = (-8.0, -12.16)        # floor 2 to 3: 17 risers, past a landing
BAR = (3.2, 3.8, -7.2, -2.0)    # the bar's oak front (x0, x1) and length; the aisle behind it to the back bar at 5.0
CELLAR_STAIR = (6.5, 7.4, -7.9, -11.26)        # down from behind the bar, along the east wall
REAR = -D                       # the back wall's outside face
PORCH_D = 2.4
STACK = (7.23, -16.0)           # the soil stack and the flats' risers beside it, in the kitchens' east corner
KITCHEN_Z = -15.6               # the ground floor's kitchen partition
FLAT_HALL = 6.3                 # the upper floors' stair hall partition (x)
HALL_END = -13.3                # ... and its back end (z)
ROOMS = (-5.5, -10.0, -14.5)    # the flats' cross partitions: front room, bedroom, middle room, kitchen
ROOM_DOOR = (2.9, 3.75)         # their doorways, in line (a railroad flat's)
CLOSET = -16.2                  # the water closet's back partition, in the kitchen's east corner


# --------------------------------------------------------------------------- the corner
COLUMN_C = 0.19                 # the corner column's middle, in from both building lines: its plinth stops at them


def p_corner_column(bm):
    """The cast-iron column the open corner stands on: under the lintels where the front and side openings meet,
    carrying them and the turret above. Its plinth stands inside the building lines, off the walk."""
    bl.column(bm, (COLUMN_C, 0, -COLUMN_C), OPEN_H, 0.12, "iron", cap=0.12)


def p_corner_entry(bm):
    """The saloon's door, recessed on the diagonal behind the column: two glazed doors under a transom, a post at
    each end where the storefront glazing returns, the mosaic floor of the vestibule and its pressed-tin soffit."""
    (ax, az), (bx, bz) = DIAG
    L = math.hypot(ax - bx, az - bz)
    mx, mz = (ax + bx) / 2, (az + bz) / 2
    yaw = math.degrees(math.atan2(ax - bx, az - bz)) - 90      # the doors face out across the corner
    # the vestibule floor: a triangle of hex mosaic from the column to the doors, on the walk's level
    bl.prism(bm, [(T, -T), (ax + 0.05, az + 0.0), (bx - 0.0, bz - 0.05)], 0.0, 0.012, "mosaic",
             f=lambda u, v, w: (u, w, v))
    bl.prism(bm, [(0.02, -0.02), (ax + 0.05, -0.02), (ax + 0.05, az), (bx, bz - 0.05), (0.02, bz - 0.05)],
             OPEN_H - 0.03, OPEN_H, "tin", f=lambda u, v, w: (u, w, v))
    # the door wall: posts, transom bar and transom lights, two doors with glass upper halves
    def piece(fn):
        before = set(bm.verts)
        fn()
        new = [v for v in bm.verts if v not in before]
        c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        for v in new:          # built facing +z at the origin: turn to face the corner and move onto the diagonal
            x, y, z = v.co.x, v.co.z, -v.co.y
            v.co = kitlib.V((mx + x * c + z * s, y, mz - x * s + z * c))
    def wall():
        B(bm, (-L / 2, -L / 2 + 0.09), (0, OPEN_H), (-0.06, 0.06), "frame")
        B(bm, (L / 2 - 0.09, L / 2), (0, OPEN_H), (-0.06, 0.06), "frame")
        B(bm, (-L / 2, L / 2), (2.35, 2.47), (-0.06, 0.06), "frame")
        bl.plate(bm, -L / 2 + 0.09, L / 2 - 0.09, 2.47, OPEN_H - 0.03, 0.04, "frame", "leaded", cols=6, rows=2, muntin=0.015)
        w = (L - 0.18) / 2
        bl.door_leaf(bm, -L / 2 + 0.09, -L / 2 + 0.09 + w, 0.0, 2.35, -0.025, 0.025, "oak", "glass", panels=2, glass_top=0.55)
        bl.door_leaf(bm, L / 2 - 0.09 - w, L / 2 - 0.09, 0.0, 2.35, -0.025, 0.025, "oak", "glass", panels=2, glass_top=0.55)
    piece(wall)


def p_saloon_front(bm):
    """The saloon's storefront in the front opening, from the corner entry's post to the brick pier: a panelled
    bulkhead, three plate-glass lights and a band of leaded transom lights, set back in the opening."""
    zf = -0.16
    x0, x1 = DIAG[0][0], OPEN_F
    B(bm, (x0, x1), (0, 0.62), (zf - 0.1, zf), "oak")
    n = 3
    for i in range(n):
        a = x0 + (x1 - x0) * i / n
        b = x0 + (x1 - x0) * (i + 1) / n
        B(bm, (a + 0.06, b - 0.06), (0.1, 0.52), (zf, zf + 0.015), "oak")            # bulkhead panels
        bl.plate(bm, a, b, 0.62, 2.47, zf, "frame", "glass", bar=0.07, depth=0.08)
    B(bm, (x0, x1), (2.47, 2.57), (zf - 0.08, zf), "frame")
    bl.plate(bm, x0, x1, 2.57, OPEN_H - 0.02, zf, "frame", "leaded", bar=0.05, depth=0.06, cols=9, rows=2, muntin=0.015)
    # the return: a narrow panel from the side opening's end to the entry's post, in line with the post
    bx, bz = DIAG[1]
    B(bm, (bx - 0.1, bx), (0, OPEN_H), (bz - 0.144, bz), "frame")


def p_storefront_cornice(bm):
    """The pressed-metal storefront cornice over the lintels, on the wall's face: along the front opening and round
    the corner over the column to the side opening's end (a part of its own: it hangs over the walk, the storefront
    doesn't)."""
    y0 = OPEN_H
    B(bm, (-0.02, OPEN_F + 0.1), (y0, y0 + 0.22), (0.0, 0.05), "tin")
    B(bm, (-0.2, OPEN_F + 0.18), (y0 + 0.22, y0 + 0.36), (0.0, 0.22), "tin")
    B(bm, (-0.05, 0.0), (y0, y0 + 0.22), (-OPEN_S - T - 0.1, 0.02), "tin")
    B(bm, (-0.22, 0.0), (y0 + 0.22, y0 + 0.36), (-OPEN_S - T - 0.18, 0.2), "tin")


def p_turret(bm):
    """The corner turret over the column: a corbelled base under floor 2, two floors of pressed-metal walls with
    three 1-over-1 windows each (west, south-west, south), floor discs at floors 2 and 3, moulded bands at the floor
    lines, and a conical roof with a finial above the parapet."""
    cx, cz = TURRET_C
    r = TURRET_R
    Lathe(bm, [(0.25, 0), (0.35, 0.15), (r * 0.8, 0.6), (r, 0.95), (r + 0.05, 1.0)], (cx, Y2 - 1.0, cz), "tin", segs=24)
    n = 24
    wins = {8, 9, 11, 12, 14, 15}         # segments that hold windows (pairs), from +x counter-clockwise seen above
    top = YR + 0.95
    for k in range(n):
        a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
        p0 = (cx + r * math.cos(a0), cz - r * math.sin(a0))
        p1 = (cx + r * math.cos(a1), cz - r * math.sin(a1))
        q0 = (cx + (r - 0.12) * math.cos(a0), cz - (r - 0.12) * math.sin(a0))
        q1 = (cx + (r - 0.12) * math.cos(a1), cz - (r - 0.12) * math.sin(a1))
        def panel(y0, y1, m="tin"):
            bl.prism(bm, [(p0[0], p0[1]), (p1[0], p1[1]), (q1[0], q1[1]), (q0[0], q0[1])], y0, y1, m,
                     f=lambda u, v, w: (u, w, v))
        if k in wins:
            for fy in (Y2, Y3):
                panel(fy, fy + 0.85)
                panel(fy + 2.55, fy + F)
                panel(fy + 0.85, fy + 0.9, "frame")
                panel(fy + 2.5, fy + 2.55, "frame")
            panel(YR, top)
        else:
            panel(Y2, top)
    for k in sorted(wins)[::2]:            # the windows: frame, two sashes, glass, across each pair of segments
        a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 2) / n
        am = (a0 + a1) / 2
        ox, oz = cx + (r - 0.06) * math.cos(am), cz - (r - 0.06) * math.sin(am)
        yaw = math.degrees(math.atan2(math.cos(am), -math.sin(am)))
        w = 2 * (r - 0.06) * math.sin((a1 - a0) / 2)
        for fy in (Y2, Y3):
            before = set(bm.verts)
            bl.sash(bm, w - 0.02, 1.6, (1, 1), "frame", "sash", "glass", face=0.06, reveal=0.0, subsill=False)
            new = [v for v in bm.verts if v not in before]
            c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
            for v in new:
                x, y, z = v.co.x, v.co.z, -v.co.y
                v.co = kitlib.V((ox + x * c + z * s, fy + 0.9 + y, oz - x * s + z * c))
    for y in (Y2, Y3, YR):                 # moulded bands at the floor lines
        Lathe(bm, [(r + 0.02, -0.06), (r + 0.08, -0.02), (r + 0.08, 0.04), (r + 0.02, 0.08)], (cx, y, cz), "tin",
              segs=n, cap_start=False, cap_end=False)
    for y in (Y2, Y3):                     # the turret's floors, beyond the walls
        Cy(bm, r - 0.12, 0.03, (cx, y - 0.03, cz), "boards", segs=n)
    Cy(bm, r - 0.12, 0.02, (cx, YR - 0.02, cz), "tin", segs=n)
    Lathe(bm, [(r + 0.18, 0), (r + 0.12, 0.08), (0.05, 2.7), (0.0, 2.75)], (cx, top, cz), "roof_tin", segs=n)
    Lathe(bm, [(0.06, 0), (0.03, 0.3), (0.08, 0.38), (0.08, 0.46), (0.02, 0.55), (0.012, 1.1), (0.0, 1.12)],
          (cx, top + 2.7, cz), "iron", segs=10)


# --------------------------------------------------------------------------- openings (each in its opening's frame)
def p_window_flat(bm):
    """The flats' window, 1-over-1 wood sash in a 1 x 1.725 m opening, dark green frame (the brick bay's limestone
    sill and lintel are the bay's own)."""
    bl.sash(bm, 1.0, 1.725, (1, 1), "frame", "sash", "glass")


def p_window_flat_open(bm):
    """The same window with its lower sash pushed up, as someone left it."""
    bl.sash(bm, 1.0, 1.725, (1, 1), "frame", "sash", "glass", raised=0.45)


def p_window_saloon(bm):
    """The saloon's side window, high in the 1.5 x 2.325 m opening: a plate-glass light under a band of leaded
    lights, fixed, so the street sees in at the top only past the half-curtain rod."""
    w, h = 1.5, 2.325
    zf = bl.WALL - 0.1
    bl.plate(bm, -w / 2, w / 2, 0.0, h - 0.55, zf, "frame", "glass", bar=0.07, depth=0.09)
    bl.plate(bm, -w / 2, w / 2, h - 0.55, h, zf, "frame", "leaded", bar=0.05, depth=0.07, cols=5, rows=2, muntin=0.015)
    R(bm, (-w / 2, h * 0.45, zf - 0.14), (w / 2, h * 0.45, zf - 0.14), 0.008, "brass")
    B(bm, (-w / 2 + 0.02, w / 2 - 0.02), (h * 0.45 - 0.62, h * 0.45 - 0.01), (zf - 0.15, zf - 0.145), "leaded")


def p_window_kitchen(bm):
    """The back's 2-over-2 sash in the 1 x 1.725 m openings of the ground storey's back and side bays."""
    bl.sash(bm, 1.0, 1.725, (2, 2), "frame", "sash", "glass")


def p_door_flats(bm):
    """The flats' own street door, 1 x 3 m: a door with a glass upper half under a transom light, its made-up
    house number on the glass."""
    bl.door_frame(bm, 1.0, 3.0, "frame")
    zf = bl.WALL - 0.1
    B(bm, (-0.45, 0.45), (2.3, 2.38), (zf - 0.12, zf), "frame")
    bl.plate(bm, -0.45, 0.45, 2.38, 2.95, zf, "frame", "glass", bar=0.04, depth=0.05)
    glyphs(bm, 3, (-0.12, 2.55, zf - 0.02), 0.035, "brass", 77, depth=0.004)
    bl.door_leaf(bm, -0.45, 0.45, 0.02, 2.3, zf - 0.07, zf - 0.025, "oak", "glass", panels=2, glass_top=0.45)


def p_door_back(bm):
    """A back door, 1 x 2.4 m (the kitchen's to the yard and to the side street): four panels, painted."""
    bl.door_frame(bm, 1.0, 2.4, "frame")
    zf = bl.WALL - 0.1
    bl.door_leaf(bm, -0.45, 0.45, 0.02, 2.35, zf - 0.07, zf - 0.025, "frame", panels=4)


def p_door_porch(bm):
    """A flat's back door onto the porch, 1 x 2.325 m: glass in its upper half for the kitchen's light."""
    bl.door_frame(bm, 1.0, 2.325, "frame")
    zf = bl.WALL - 0.1
    bl.door_leaf(bm, -0.45, 0.45, 0.02, 2.28, zf - 0.07, zf - 0.025, "frame", "glass", panels=2, glass_top=0.4)


# --------------------------------------------------------------------------- trim
def p_cornice_front(bm):
    """The pressed-metal cornice at the roof line along the front, from the turret to the party wall: frieze,
    brackets every 0.9 m, a crown proud of the parapet's foot."""
    x0 = TURRET_C[0] + math.sqrt(TURRET_R ** 2 - TURRET_C[1] ** 2) - 0.05
    bl.cornice(bm, x0, W, YR - 0.55, 0.36, "tin", "tin", brackets=0.9, fascia=0.42, crown=0.14, z=0.0, ends=False)


def p_cornice_side(bm):
    """The same cornice along the side street, from the turret back to the rear corner."""
    z0 = TURRET_C[1] - math.sqrt(TURRET_R ** 2 - TURRET_C[0] ** 2) + 0.05
    before = set(bm.verts)
    bl.cornice(bm, 0.0, -REAR + z0, YR - 0.55, 0.36, "tin", "tin", brackets=0.9, fascia=0.42, crown=0.14, z=0.0, ends=False)
    for v in [v for v in bm.verts if v not in before]:     # built along +x facing +z: turn to run along -z facing -x
        x, y, z = v.co.x, v.co.z, -v.co.y
        v.co = kitlib.V((-z, y, z0 - x))


def p_gable(bm):
    """The false gable over the front's middle: brick laid on the parapet, stepped up to a limestone-capped
    peak, with the brewery's emblem (made up: a roundel and a star) set in a limestone disc."""
    xc, w = 4.8, 4.2
    y0 = YR + 0.75
    steps = [(w / 2, 0.45), (w / 2 - 0.5, 0.9), (w / 2 - 1.0, 1.35)]
    for half, h in steps:
        bl.brick_faces(bm, xc - half, xc + half, y0 + h - 0.45, y0 + h, -T, 0.0, "brick", "mortar", faces=("z1", "z0"),
                       seed=int(h * 10), mats=["brick", "brick_b"])
        B(bm, (xc - half - 0.05, xc + half + 0.05), (y0 + h, y0 + h + 0.08), (-T - 0.04, 0.04), "limestone")
    kitlib.cyl(bm, 0.36, 0.06, kitlib.V((xc, y0 + 0.78, 0.03)), "limestone", axis="Y", segs=28)
    kitlib.ring(bm, 0.3, 0.02, kitlib.V((xc, y0 + 0.78, 0.065)), "limestone", axis="Y", segs=28, tube_segs=6)
    for k in range(5):                                    # a five-pointed star in relief
        a = math.radians(90 + 72 * k)
        kitlib.box(bm, (0.05, 0.02, 0.24), kitlib.V((xc + 0.1 * math.cos(a), y0 + 0.78 + 0.1 * math.sin(a), 0.07)),
                   "limestone", rot=kitlib.Matrix.Rotation(-(a - math.pi / 2), 3, "Y"))


# --------------------------------------------------------------------------- the frame inside
def p_floor_ground(bm):
    """The saloon's floor over the cellar: maple boards on 2 x 10 joists across the building, the cellar stair's
    well cut out behind the bar, a girder down the middle on the cellar's posts."""
    x0, x1, z0, z1 = T, W - T, REAR + T, -T
    cs = CELLAR_STAIR
    bl.deck(bm, x0, x1, z0, z1, 0.0, "boards", "joist", holes=[(cs[0] - 0.1, x1, cs[3], cs[2])], along="x")


def p_floor_2(bm):
    """Floor 2: boards on joists, the stair hall's well over the first flight cut out."""
    bl.deck(bm, T, W - T, REAR + T, -T, Y2, "boards", "joist", holes=[(STAIR_X[0] - 0.05, W - T, FLIGHT1[1] - 0.05, -T)],
            along="x")


def p_floor_3(bm):
    """Floor 3: the well over the second flight."""
    bl.deck(bm, T, W - T, REAR + T, -T, Y3, "boards", "joist", holes=[(STAIR_X[0] - 0.05, W - T, FLIGHT2[1] - 0.05, FLIGHT2[0])],
            along="x")


def p_roof(bm):
    """The flat roof: tar on boards on joists falling to the back, a skylight over the stair hall, the soil
    stack's vent and the kitchens' chimney through it."""
    x0, x1, z0, z1 = T, W - T, REAR + T, -T
    sky = (STAIR_X[0], W - T - 0.1, FLIGHT2[1] - 0.2, FLIGHT2[0] + 0.4)
    bl.deck(bm, x0, x1, z0, z1, YR, "tar", "joist", holes=[sky], along="x", boards=0.9)
    B(bm, (sky[0] - 0.1, sky[1] + 0.1), (YR, YR + 0.35), (sky[2] - 0.1, sky[3] + 0.1), "tin")   # the curb
    for z in (sky[2], (sky[2] + sky[3]) / 2, sky[3]):
        B(bm, (sky[0] - 0.05, sky[1] + 0.05), (YR + 0.35, YR + 0.75), (z - 0.03, z + 0.03), "iron")
    for zz in ((sky[2], (sky[2] + sky[3]) / 2), ((sky[2] + sky[3]) / 2, sky[3])):
        B(bm, (sky[0], sky[1]), (YR + 0.5, YR + 0.53), zz, "glass")
    Cy(bm, 0.06, 0.6, (STACK[0], YR, STACK[1]), "iron", segs=10)            # the stack's vent
    bl.brick_faces(bm, 0.5, 1.3, YR, YR + 1.6, REAR + 0.3, REAR + 0.9, "brick", "mortar", seed=5,
                   mats=["brick", "brick_b"])                                # the kitchen ranges' chimney
    B(bm, (0.45, 1.35), (YR + 1.6, YR + 1.68), (REAR + 0.25, REAR + 0.95), "limestone")


def p_cellar(bm):
    """The cellar: rubble foundation walls under the brick, a concrete floor, a steel girder down the middle on
    pipe columns, the opening to the vault under the sidewalk doors."""
    th = 0.45
    y0, y1 = CELLAR - 0.1, -0.26
    vault = (-3.0, -1.6)                     # z of the opening to the sidewalk vault in the west wall
    B(bm, (0, W), (y0, y1), (-th, 0), "rubble")
    B(bm, (0, W), (y0, y1), (REAR, REAR + th), "rubble")
    B(bm, (W - th, W), (y0, y1), (REAR + th, -th), "rubble")
    for p, q in ((REAR + th, vault[0]), (vault[1], -th)):
        B(bm, (0, th), (y0, y1), (p, q), "rubble")
    B(bm, (0, th), (CELLAR + 2.0, y1), vault, "rubble")
    B(bm, (th, W - th), (CELLAR - 0.1, CELLAR), (REAR + th, -th), "concrete")
    gx = W / 2
    B(bm, (gx - 0.08, gx + 0.08), (-0.26 - 0.3, -0.26), (REAR + th, -th), "steel")
    for k in range(1, 5):
        z = REAR + th + (D - 2 * th) * k / 5
        Cy(bm, 0.07, -0.56 - CELLAR, (gx, CELLAR, z), "steel", segs=10)


def p_vault(bm):
    """The vault under the side street's cellar doors: a brick-lined pit outside the west wall, stone steps down
    to the cellar's opening, and the wooden skid the kegs slide down beside them."""
    x0, x1 = -1.3, 0.0
    z0, z1 = -3.0, -1.6
    B(bm, (x0 - 0.25, x0), (CELLAR - 0.1, -0.26), (z0 - 0.25, z1 + 0.25), "rubble")
    B(bm, (x0, x1), (CELLAR - 0.1, -0.26), (z0 - 0.25, z0), "rubble")
    B(bm, (x0, x1), (CELLAR - 0.1, -0.26), (z1, z1 + 0.25), "rubble")
    B(bm, (x0, x1), (CELLAR - 0.1, CELLAR), (z0, z1), "concrete")
    n = 13
    for i in range(n):
        y = CELLAR + (-0.12 - CELLAR) * (i + 1) / n
        xa = x1 - (x1 - x0) * (i + 1) / n
        B(bm, (xa - 0.03, xa + (x1 - x0) / n + 0.03), (CELLAR, y), (z0 + 0.02, z0 + 0.72), "limestone")
    L = math.hypot(x1 - x0, -0.12 - CELLAR)
    ang = math.degrees(math.atan2(-0.12 - CELLAR, x1 - x0))
    kitlib.box(bm, (L, 0.55, 0.06), kitlib.V(((x0 + x1) / 2, (CELLAR - 0.12) / 2 + 0.05, z1 - 0.35)), "oak",
               rot=kitlib.Matrix.Rotation(math.radians(-ang), 3, "Y"))


def p_stair_flats(bm):
    """The flats' stair along the east wall: 25 risers from inside their door to floor 2, a landing, 17 more to
    floor 3, a handrail on the open side, the partition that closes the hall off from the saloon."""
    x0, x1 = STAIR_X
    bl.stair(bm, x0, x1, 0.0, Y2, FLIGHT1[0], FLIGHT1[1], 25, "boards", "frame", "frame")
    B(bm, (x0, x1), (Y2 - 0.03, Y2), (FLIGHT2[0], FLIGHT1[1]), "boards")
    bl.stair(bm, x0, x1, Y2, Y3, FLIGHT2[0], FLIGHT2[1], 17, "boards", "frame", "frame")
    bl.rail(bm, (x0, 0.0, FLIGHT1[0]), (x0, Y2, FLIGHT1[1]), 0.9, "oak", baluster=0.12, newel=0.06)
    bl.rail(bm, (x0, Y2, FLIGHT2[0]), (x0, Y3, FLIGHT2[1]), 0.9, "oak", baluster=0.12, newel=0.05)
    bl.rail(bm, (x0, Y3, FLIGHT2[1] - 0.05), (x0, Y3, FLIGHT2[0] - 0.1), 0.9, "oak", baluster=0.12)
    # the hall's partition on the ground floor (lath and plaster on studs), door width left at the front
    B(bm, (HALL_X - 0.06, HALL_X + 0.06), (0.0, Y2 - 0.26), (FLIGHT1[1] - 0.4, -T), "porch")


def p_stair_cellar(bm):
    """The cellar stair behind the bar: 15 steep risers down along the east wall, a rail on its open side and
    round the well on the ground floor."""
    x0, x1, z0, z1 = CELLAR_STAIR
    bl.stair(bm, x0, x1, CELLAR, 0.0, z1, z0, 15, "joist", None, "joist", open_risers=True)
    bl.rail(bm, (x0, CELLAR, z1), (x0, 0.0, z0), 0.85, "joist", baluster=1.5, posts=True)
    xr = x0 - 0.08                                          # a rail round the well on the ground floor, open at its head
    bl.rail(bm, (xr, 0.0, z0 - 0.4), (xr, 0.0, z1 - 0.05), 0.9, "joist", baluster=0.45)
    bl.rail(bm, (xr, 0.0, z1 - 0.05), (W - T, 0.0, z1 - 0.05), 0.9, "joist", baluster=0.45)


def p_partitions_ground(bm):
    """The ground floor's partitions, lath and plaster on studs: the kitchen's across the back with its door from
    the back room, and the flats' hall closed off behind its stair."""
    top = Y2 - 0.26
    bl.partition(bm, "x", KITCHEN_Z, T, W - T, 0.0, top, doors=[(4.45, 5.3)])
    bl.partition(bm, "x", FLIGHT1[1] - 0.4, HALL_X + 0.06, W - T, 0.0, top)


def flat_partitions(y0, y1, floor):
    """A flat's partitions: the stair hall closed off with the flat's door off its landing, the rooms in a line
    from the front room to the kitchen (a railroad flat's doorways in line), the water closet in the kitchen's
    east corner by the stack."""
    def build(bm):
        top = y1 - 0.26
        if floor == 2:      # the hall from the first flight to its end, the flat's door off the landing
            bl.partition(bm, "z", FLAT_HALL, -T, HALL_END, y0, top, doors=[(-7.9, -7.05)])
        else:               # the hall round the top flight's landing only; the front of it is the flat's
            bl.partition(bm, "z", FLAT_HALL, FLIGHT2[0] + 0.1, HALL_END, y0, top, doors=[(-13.2, -12.4)])
            bl.partition(bm, "x", FLIGHT2[0] + 0.1, FLAT_HALL + 0.06, W - T, y0, top)
        bl.partition(bm, "x", HALL_END, FLAT_HALL + 0.06, W - T, y0, top)
        for k, z in enumerate(ROOMS):
            east = W - T if (k == 2 or (k == 0 and floor == 3)) else FLAT_HALL - 0.06
            bl.partition(bm, "x", z, T, east, y0, top, doors=[ROOM_DOOR])
        bl.partition(bm, "z", FLAT_HALL, ROOMS[2] - 0.06, CLOSET, y0, top, doors=[(-15.4, -14.7)])
        bl.partition(bm, "x", CLOSET, FLAT_HALL - 0.06, W - T, y0, top)
    build.__doc__ = flat_partitions.__doc__
    return build


def p_porch(bm):
    """The back porch, a frame of painted posts and decks across the back: a deck at each flat's back door, and a
    U-shaped stair at the west end from the yard to floor 2 and on to floor 3, rails all round, a roof over it."""
    z_in, z_out = REAR, REAR - PORCH_D
    zm = (z_in + z_out) / 2
    xs = 4.5                               # the stair bay runs from the west end to here; decks beyond it
    land = 1.45                            # the half landings at the west end
    yard = -0.1                            # the yard's ground: 0.1 below the walk the building's origin is on
    for y in (Y2, Y3):
        B(bm, (xs, W), (y - 0.04, y), (z_out, z_in), "boards")
        B(bm, (xs, W), (y - 0.24, y - 0.04), (z_out, z_out + 0.06), "porch")
    def u(ya, yb):
        n = max(2, round((yb - ya) / 0.18))
        n1 = n // 2
        ym = ya + (yb - ya) * n1 / n
        _flight_x(bm, z_in - 1.15, z_in - 0.05, ya, ym, xs, land, n1)
        B(bm, (T, land), (ym - 0.04, ym), (z_out, z_in), "boards")
        _flight_x(bm, z_out + 0.05, z_out + 1.15, ym, yb, land, xs, n - n1)
        return ym
    for ya, yb in ((yard, Y2), (Y2, Y3)):
        ym = u(ya, yb)
        bl.rail(bm, (T, ym, z_out + 0.03), (land, ym, z_out + 0.03), 0.95, "porch", baluster=0.12)
    for x in (T + 0.05, land, xs, (xs + W) / 2, W - 0.05):
        B(bm, (x - 0.06, x + 0.06), (yard, YR + 0.2), (z_out, z_out + 0.12), "porch")
    for y in (Y2, Y3):
        bl.rail(bm, (xs, y, z_out + 0.03), (W - 0.05, y, z_out + 0.03), 0.95, "porch", baluster=0.12)
        bl.rail(bm, (W - 0.05, y, z_out + 0.03), (W - 0.05, y, z_in - 0.05), 0.95, "porch", baluster=0.12)
    B(bm, (0.1, W + 0.1), (YR + 0.2, YR + 0.28), (z_out - 0.2, z_in), "roof_tin")
    B(bm, (T, W), (YR + 0.05, YR + 0.2), (z_out, z_out + 0.12), "porch")


def _flight_x(bm, za, zb, ya, yb, xa, xb, n):
    """A flight along x from (ya at xa) to (yb at xb), between za and zb, with a rail on its outer side."""
    before = set(bm.verts)
    bl.stair(bm, -zb, -za, ya, yb, xa, xb, n, "boards", None, "porch", open_risers=True)
    for v in [v for v in bm.verts if v not in before]:     # the helper climbs along z with x across: turn it a
        x, y, z = v.co.x, v.co.z, -v.co.y                  # quarter (a turn, not a mirror, so faces stay outward)
        v.co = kitlib.V((z, y, -x))
    zr = za if abs(za - REAR) > abs(zb - REAR) else zb
    bl.rail(bm, (xa, ya, zr), (xb, yb, zr), 0.9, "porch", baluster=0.13)


# --------------------------------------------------------------------------- the saloon
def p_bar(bm):
    """The bar along the saloon's east side, a bartender's aisle between it and the back bar: an oak front with
    panels, a marble top, a brass foot rail on posts, the drainboard and sink well behind it."""
    x0, x1, z0, z1 = BAR
    B(bm, (x0, x1), (0.0, 1.02), (z0, z1), "oak")
    for k in range(7):
        a = z0 + (z1 - z0) * k / 7 + 0.06
        b = z0 + (z1 - z0) * (k + 1) / 7 - 0.06
        B(bm, (x0 - 0.015, x0), (0.2, 0.92), (a, b), "oak")
    B(bm, (x0 - 0.08, x1 + 0.02), (1.02, 1.08), (z0 - 0.04, z1 + 0.04), "marble")
    R(bm, (x0 - 0.22, 0.18, z0 + 0.1), (x0 - 0.22, 0.18, z1 - 0.1), 0.025, "brass")
    for k in range(6):
        z = z0 + 0.1 + (z1 - z0 - 0.2) * k / 5
        R(bm, (x0, 0.18, z), (x0 - 0.22, 0.18, z), 0.015, "brass")
    B(bm, (x1 - 0.02, x1 + 0.35), (0.0, 0.88), (z0 + 0.5, z0 + 1.6), "steel")      # the sink and drainboard


def p_back_bar(bm):
    """The back bar against the hall's partition: a counter of drawers and doors, columns carrying a mirrored
    upper case with shelves of bottles, and a cash register."""
    x0, x1, z0, z1 = 5.0, 5.44, -7.0, -2.2
    B(bm, (x0, x1), (0.0, 0.95), (z0, z1), "oak")
    B(bm, (x0 - 0.04, x1), (0.95, 1.0), (z0 - 0.04, z1 + 0.04), "marble")
    for k in range(5):
        z = z0 + (z1 - z0) * k / 4
        bl.column(bm, (x0 + 0.08, 1.0, z), 1.6, 0.04, "oak", cap=0.06, plinth=0.04)
    B(bm, (x1 - 0.04, x1), (1.0, 2.6), (z0, z1), "mirror")
    B(bm, (x0 - 0.06, x1), (2.6, 2.95), (z0 - 0.1, z1 + 0.1), "oak")
    for y in (1.35, 1.85):
        B(bm, (x0 + 0.14, x1 - 0.04), (y - 0.02, y), (z0 + 0.1, z1 - 0.1), "oak")
        n = 18
        for k in range(n):
            z = z0 + 0.2 + (z1 - z0 - 0.4) * k / (n - 1)
            m = ("bottle", "amber")[k % 2 if y < 1.5 else (k // 2) % 2]
            Cy(bm, 0.035, 0.22, (x0 + 0.3, y, z), m, segs=8)
            Cy(bm, 0.012, 0.08, (x0 + 0.3, y + 0.22, z), m, segs=6)
    B(bm, (x0 + 0.02, x0 + 0.4), (1.0, 1.35), (-4.9, -4.5), "brass")               # the cash register
    B(bm, (x0 + 0.05, x0 + 0.38), (1.35, 1.5), (-4.85, -4.55), "brass")


def p_keg_rack(bm):
    """A cellar rack of beer kegs on their sides, two high, along the cellar's west wall by the vault."""
    for row in range(2):
        y = 0.08 + row * 0.62
        B(bm, (-0.45, 0.45), (y - 0.08, y), (-1.5, 1.5), "joist")
        for k in range(5):
            z = -1.2 + k * 0.6
            kitlib.cyl(bm, 0.28, 0.75, kitlib.V((0.0, y + 0.29, z)), "oak", axis="X", segs=14)
            for dx in (-0.25, 0.0, 0.25):
                kitlib.cyl(bm, 0.29, 0.03, kitlib.V((dx, y + 0.29, z)), "steel", axis="X", segs=14)


# =========================================================================== parts
BUILDING = {"recenter": True, "keep_origin": True, "bevel": 0}
OPENING = {"recenter": True, "keep_origin": True, "bevel": 0}
PARTS = [
    ("corner_column", "Corner column", "corner", p_corner_column, BUILDING),
    ("corner_entry", "Corner entry", "corner", p_corner_entry, BUILDING),
    ("saloon_front", "Saloon storefront", "corner", p_saloon_front, BUILDING),
    ("storefront_cornice", "Storefront cornice", "corner", p_storefront_cornice, BUILDING),
    ("turret", "Corner turret", "corner", p_turret, BUILDING),
    ("window_flat", "Flat's window, 1-over-1", "openings", p_window_flat, OPENING),
    ("window_flat_open", "Flat's window, left open", "openings", p_window_flat_open, OPENING),
    ("window_saloon", "Saloon window", "openings", p_window_saloon, OPENING),
    ("window_kitchen", "Kitchen window, 2-over-2", "openings", p_window_kitchen, OPENING),
    ("door_flats", "Flats' street door", "openings", p_door_flats, OPENING),
    ("door_back", "Back door", "openings", p_door_back, OPENING),
    ("door_porch", "Porch door", "openings", p_door_porch, OPENING),
    ("cornice_front", "Front cornice", "trim", p_cornice_front, BUILDING),
    ("cornice_side", "Side cornice", "trim", p_cornice_side, BUILDING),
    ("gable", "False gable and emblem", "trim", p_gable, BUILDING),
    ("floor_ground", "Saloon floor", "frame", p_floor_ground, BUILDING),
    ("floor_2", "Floor 2", "frame", p_floor_2, BUILDING),
    ("floor_3", "Floor 3", "frame", p_floor_3, BUILDING),
    ("roof", "Roof", "frame", p_roof, BUILDING),
    ("cellar", "Cellar", "frame", p_cellar, BUILDING),
    ("vault", "Sidewalk vault", "frame", p_vault, BUILDING),
    ("stair_flats", "Flats' stair", "frame", p_stair_flats, BUILDING),
    ("stair_cellar", "Cellar stair", "frame", p_stair_cellar, BUILDING),
    ("porch", "Back porch", "frame", p_porch, BUILDING),
    ("partitions_ground", "Ground floor partitions", "frame", p_partitions_ground, BUILDING),
    ("partitions_2", "Floor 2 flat's partitions", "frame", flat_partitions(Y2, Y3, 2), BUILDING),
    ("partitions_3", "Floor 3 flat's partitions", "frame", flat_partitions(Y3, YR, 3), BUILDING),
    ("bar", "Bar", "saloon", p_bar, dict(BUILDING, meta={"ports": {   # under its sink well, inside the bar
        "cold": [4.0, 0.3, -6.0], "drain": [4.08, 0.2, -6.35]}})),
    ("back_bar", "Back bar", "saloon", p_back_bar, BUILDING),
    ("keg_rack", "Keg rack", "saloon", p_keg_rack, {"recenter": True, "bevel": 0}),
]

if __name__ == "__main__":
    MATERIALS["brick"] = mat((1, 1, 1), rough=1.0, tile=0.5, **tx.make_brick(TEX, "brick", [(0.55, 0.24, 0.16)])[0])
    MATERIALS["brick_b"] = mat((1, 1, 1), rough=1.0, tile=0.5, **tx.make_brick(TEX, "brick_b", [(0.48, 0.20, 0.13)], seed=43)[0])
    MATERIALS["mortar"] = mat((1, 1, 1), rough=1.0, tile=0.5, **flat(tx.make_mortar(TEX)))
    run("tavern", "Tavern", MATERIALS, PARTS, fmt="gltf", uv="cube", image_format="JPEG", crease=50,
        extra={"looks": LOOKS,
               "frames": {"building": "origin at the street corner's outer corner on the walk; x along the front, z "
                                      "out of the front (the building runs to -z), y up; place at the building's corner",
                          "opening": "origin at the opening's bottom middle on the wall's centre line, +z out of the "
                                     "wall; place at the opening",
                          "size": [round(W, 3), round(YR + 0.75, 3), round(D, 3)]}})
