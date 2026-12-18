"""Build the salvage kit with Blender's Python module (pip install bpy).

Run:  python3 tools/build_salvage_kit.py      (--no-thumbs to skip renders, --only <part> ... for some)

A salvage yard watched from a small hut (DESIGN.md §9, Functional placement: a dense intersection; research in the
project files' intersection/Intersection building types.md): a corrugated sheet fence 8 ft high on steel posts round
the yard, set back behind a planted strip along both streets as zoning asks, a rolling gate on the side street, the
watchman's hut just inside it (a wood-frame shanty on skids with a stove, its windows on the gate and the yard), and
the salvage itself, piece by piece, sorted into piles by kind. Every piece is its own part:
  fence     a post, a bay of sheets on its rails (set between every two posts), a gate post, the rolling gate
  hut       skids and floor, walls, roof, door, window, shutter (propped open or shut), stove and its pipe, the
            meter with its conduit and the light it feeds, the desk shelf, a chair
  yard      a platform scale, a hand truck
  salvage   radiators, bathtubs, doors, sash, a pallet of brick, a pallet, lumber on stickers, a cast-iron column,
            drums, tires, a door rack, a scrap hopper
Frames:
  bay       a fence bay or the gate: origin at its bottom middle on the posts' line, x along the fence, +z toward the
            street (the gate opens toward +x)
  hut       the hut's pieces: origin at its front's right-hand corner (outside its boards), on the ground; x along
            the front, z out of the front (the hut runs to -z), y up. Each keeps that origin (kit.json origin).
  opening   a window, shutter or door: origin at the opening's bottom middle on the wall's outer face, +z out
Loose pieces (posts, salvage, furniture) have their pivot at their bottom middle.
"""
import math
import random
import tempfile

import bpy  # noqa: F401  (before bmesh)

import buildlib as bl
import kitlib
import textures as tx
from kitlib import B, Cy, Cz, Lathe, R, V, flat, mat, run

TEX = tempfile.mkdtemp(prefix="salvage_tex_")
MATERIALS = {
    "fence":    mat((1, 1, 1), metal=0.2, rough=1.0, tile=1.5, **flat(tx.make_paint(TEX, "fence", (0.28, 0.36, 0.29), 401))),
    "galv":     mat((1, 1, 1), metal=0.7, rough=1.0, tile=1.2, **flat(tx.make_metal(TEX, "galv", seed=403))),
    "steel":    mat((0.25, 0.26, 0.27), metal=0.8, rough=0.5),
    "concrete": mat((1, 1, 1), rough=1.0, tile=2.0, **flat(tx.make_concrete(TEX, "concrete", seed=405))),
    "timber":   mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_wood(TEX, "timber", seed=407, tint=(0.42, 0.33, 0.22)))),
    "siding":   mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_paint(TEX, "siding", (0.33, 0.13, 0.08), 409))),
    "trim":     mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "trim", (0.70, 0.68, 0.60), 411))),
    "tarpaper": mat((0.05, 0.05, 0.05), rough=0.95),
    "glass":    mat((1, 1, 1), rough=1.0, alpha=0.3, tile=1.7, **flat(tx.make_glass(TEX))),
    "iron":     mat((0.06, 0.06, 0.06), metal=0.6, rough=0.6),
    "brass":    mat((0.78, 0.60, 0.30), metal=1.0, rough=0.3),
    "radiator": mat((0.60, 0.60, 0.57), metal=0.6, rough=0.55),
    "enamel":   mat((0.88, 0.88, 0.85), rough=0.2),
    "tub":      mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "tub", (0.70, 0.66, 0.55), 413))),
    "door":     mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "door", (0.72, 0.68, 0.56), 415))),
    "varnish":  mat((1, 1, 1), rough=1.0, tile=0.8, **flat(tx.make_wood(TEX, "varnish", seed=417, tint=(0.30, 0.17, 0.08)))),
    "brick":    mat((1, 1, 1), rough=1.0, tile=0.5, **flat(tx.make_paint(TEX, "brick", (0.44, 0.19, 0.12), 419))),
    "gap":      mat((0.07, 0.06, 0.05), rough=1.0),
    "drum":     mat((1, 1, 1), metal=0.4, rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "drum", (0.09, 0.18, 0.36), 421))),
    "rubber":   mat((0.035, 0.035, 0.035), rough=0.9),
    "hopper":   mat((1, 1, 1), metal=0.4, rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "hopper", (0.60, 0.46, 0.08), 423))),
    "red":      mat((1, 1, 1), metal=0.3, rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "red", (0.42, 0.08, 0.05), 425))),
    "paper":    mat((0.80, 0.77, 0.68), rough=0.9),
    "cover":    mat((0.16, 0.10, 0.07), rough=0.7),
}
LOOKS = [{"id": "as_built", "label": "As built", "materials": {}},
         # for tracing services: the shell and floors see-through, the fittings and furniture as they are
         {"id": "xray", "label": "X-ray", "materials": {f"salvage_{m}": {"opacity": 0.12} for m in (
             "siding", "tarpaper")}}]

FT = 0.3048

# --------------------------------------------------------------------------- the fence's numbers
PITCH = 2.4                     # post to post (the place lays bays and posts at this pitch)
POST_R, POST_H = 0.030, 2.62    # 2-3/8 in galvanized pipe, set in concrete
SHEET = (0.05, 2.49)            # the sheets' bottom and top: 8 ft sheets standing on end
RAILS = (0.30, 1.27, 2.30)      # the 2x4 rails' middles
RAIL_D, RAIL_H = 0.038, 0.089   # a rail's depth (z) and height, laid flat on the posts' street side
Z_SHEET = POST_R + RAIL_D + 0.003   # the sheets' troughs, on the rails (kept off their faces: no flicker)
GATE_W = 2 * PITCH              # the gate's opening, two bays
LEAF_L = GATE_W + 0.2           # the leaf overlaps the far post into its guide rollers
GATE_OPEN = 2.6                 # how far it was left rolled back
LEAF_Z = -0.14                  # the leaf runs inside the posts


# --------------------------------------------------------------------------- the fence
def p_fence_post(bm):
    """A line post: galvanized pipe in a concrete footing, its domed cap."""
    Cy(bm, 0.12, 0.03, (0.0, 0.0, 0.0), "concrete", segs=12, r2=0.09)
    Cy(bm, POST_R, POST_H, (0.0, 0.0, 0.0), "galv", segs=10)
    Lathe(bm, [(POST_R + 0.004, 0.0), (POST_R + 0.004, 0.03), (0.02, 0.045), (0.0, 0.05)], (0.0, POST_H - 0.02, 0.0),
          "galv", segs=10)


def p_gate_post(bm):
    """A gate post: heavier pipe in a bigger footing."""
    Cy(bm, 0.18, 0.03, (0.0, 0.0, 0.0), "concrete", segs=12, r2=0.14)
    Cy(bm, 0.057, 2.75, (0.0, 0.0, 0.0), "galv", segs=12)
    Lathe(bm, [(0.061, 0.0), (0.061, 0.03), (0.035, 0.05), (0.0, 0.06)], (0.0, 2.73, 0.0), "galv", segs=12)


def p_fence_bay(bm):
    """One bay between two posts: three 2x4 rails across the posts' street side and four corrugated sheets on end
    screwed to them, troughs on the rails, the painted face to the street."""
    h = PITCH / 2
    for y in RAILS:
        B(bm, (-h, h), (y - RAIL_H / 2, y + RAIL_H / 2), (POST_R, POST_R + RAIL_D), "timber")
    for k in range(4):
        x0 = -h + PITCH * k / 4
        bl.corrugated(bm, x0, x0 + PITCH / 4, SHEET[0], SHEET[1], Z_SHEET, "fence", pitch=0.0677, amp=0.013)


def p_gate(bm):
    """The rolling gate across two bays, left rolled back part way: a frame of square tube clad with the fence's
    sheets, on two V-groove wheels that run on an angle-iron track across the drive and on behind the fence, held
    upright by guide rollers on the far post; its hasp and open padlock on the leading end, the catch on the
    near post."""
    xa = -GATE_W / 2 + 0.05 + GATE_OPEN          # the leaf's leading end
    xb = xa + LEAF_L
    z0, z1 = LEAF_Z - 0.025, LEAF_Z + 0.025
    for y0 in (0.14, 2.40):                      # bottom and top rails
        B(bm, (xa, xb), (y0, y0 + 0.05), (z0, z1), "fence")
    for x in (xa, xa + LEAF_L / 2 - 0.025, xb - 0.05):
        B(bm, (x, x + 0.05), (0.19, 2.40), (z0, z1), "fence")
    for xs, xe in ((xa + 0.05, xa + LEAF_L / 2 - 0.025), (xa + LEAF_L / 2 + 0.025, xb - 0.05)):
        R(bm, (xs, 0.19, LEAF_Z), (xe, 2.40, LEAF_Z), 0.02, "fence", segs=4)
    n = 8
    for k in range(n):
        x = xa + LEAF_L * k / n
        bl.corrugated(bm, x, x + LEAF_L / n, 0.16, 2.44, z1 + 0.003, "fence", pitch=0.0677, amp=0.013)
    for x in (xa + 0.45, xb - 0.45):             # wheels in their hangers
        Cz(bm, 0.065, 0.035, (x, 0.10, LEAF_Z), "steel", segs=14)
        for dz in (-0.03, 0.03):
            B(bm, (x - 0.04, x + 0.04), (0.08, 0.15), (LEAF_Z + dz - 0.004, LEAF_Z + dz + 0.004), "steel")
    x0t, x1t = -GATE_W / 2 - 0.1, GATE_W / 2 + LEAF_L + 0.1
    bl.prism(bm, [(LEAF_Z - 0.03, 0.0), (LEAF_Z + 0.03, 0.0), (LEAF_Z, 0.035)], x0t, x1t, "galv",
             f=lambda u, v, w: (w, v, u))
    xp = GATE_W / 2                               # the guide rollers' bracket on the far post
    B(bm, (xp - 0.04, xp + 0.04), (2.33, 2.36), (LEAF_Z - 0.08, -0.05), "steel")
    for dz in (-0.055, 0.055):
        Cy(bm, 0.028, 0.09, (xp, 2.36, LEAF_Z + dz), "steel", segs=10)
    xn = -GATE_W / 2                              # the catch on the near post, the leaf's hasp and padlock
    B(bm, (xn - 0.03, xn + 0.03), (1.05, 1.15), (LEAF_Z - 0.06, -0.05), "steel")
    B(bm, (xa - 0.01, xa + 0.06), (1.05, 1.17), (z0 - 0.008, z0), "steel")
    B(bm, (xa - 0.035, xa + 0.015), (0.93, 0.99), (z0 - 0.03, z0 - 0.012), "brass")
    R(bm, (xa - 0.025, 0.99, z0 - 0.021), (xa - 0.025, 1.05, z0 - 0.021), 0.005, "steel", segs=4)
    R(bm, (xa + 0.005, 0.99, z0 - 0.021), (xa + 0.005, 1.09, z0 - 0.021), 0.005, "steel", segs=4)


# --------------------------------------------------------------------------- the hut's numbers (its frame)
L, D = 8 * FT, 6 * FT                   # along the front, front to back
FLOOR = 0.30                            # its floor's top over the ground
FRONT_TOP, BACK_TOP = FLOOR + 2.2, FLOOR + 1.9    # the walls' tops (a shed roof falling to the back)
BOARD, STUD = 0.019, 0.089              # siding boards' thickness; studs' depth (2x4)
WALL_T = BOARD + STUD
DOOR = (1.50, 2.26, 1.98)               # x0, x1, height over the floor
WIN = (0.70, 0.75, 0.90)                # a window's width, height, sill over the floor
WIN_FRONT = 0.85                        # the front window's middle (x)
WIN_SIDE = -0.90                        # the side window's middle (z), in the west wall (x = L)
METER_X = 0.25
PIPE = (0.50, -1.45)                    # the stovepipe through the roof (x, z)
RAFTERS = (0.019, 0.85, 1.65, L - 0.019)
OVER_F, OVER_B, OVER_S = 0.30, 0.25, 0.15   # roof overhangs: front, back, sides


def wall_top(z):
    """The walls' top over the ground at z (0 at the front, -D at the back)."""
    return FRONT_TOP + (BACK_TOP - FRONT_TOP) * (-z / D)


WALLS = {   # each wall in its own frame (u along it, v up, w out of it): to the hut's frame, its length, its top
    "front": (lambda u, v, w: (u, v, w), L, lambda u: FRONT_TOP),
    "back": (lambda u, v, w: (u, v, -D - w), L, lambda u: BACK_TOP),
    "east": (lambda u, v, w: (-w, v, -u), D, lambda u: wall_top(-u)),
    "west": (lambda u, v, w: (L + w, v, -u), D, lambda u: wall_top(-u)),
}
OPENINGS = {
    "front": [(DOOR[0], DOOR[1], FLOOR, FLOOR + DOOR[2]),
              (WIN_FRONT - WIN[0] / 2, WIN_FRONT + WIN[0] / 2, FLOOR + WIN[2], FLOOR + WIN[2] + WIN[1])],
    "back": [], "east": [],
    "west": [(-WIN_SIDE - WIN[0] / 2, -WIN_SIDE + WIN[0] / 2, FLOOR + WIN[2], FLOOR + WIN[2] + WIN[1])],
}


TO_TOP = 99.0                           # a strip that runs up to the wall's top


def _wbox(bm, f, us, vs, ws, m, top=None):
    """A box in a wall's frame (u, v, w ranges). With top, it runs from v0 up to the wall's top (top(u), a raked
    wall's top follows the roof); the top plate is the 76 mm under that."""
    (u0, u1), (v0, v1) = us, vs
    if top is None:
        pts = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    elif v1 == v0:
        pts = [(u0, top(u0) - 0.076), (u1, top(u1) - 0.076), (u1, top(u1)), (u0, top(u0))]
    else:
        pts = [(u0, v0), (u1, v0), (u1, top(u1)), (u0, top(u0))]
    bl.prism(bm, pts, ws[0], ws[1], m, f=f)


def p_hut_floor(bm):
    """Two timber skids on the ground (the hut can be dragged off on them), joists across them, a plank floor, and a
    block step at the door."""
    for z in (-0.2, -D + 0.2):
        B(bm, (-0.06, L + 0.06), (0.0, 0.14), (z - 0.045, z + 0.045), "timber")
    n = 7
    for k in range(n):
        x = 0.019 + (L - 0.038) * k / (n - 1)
        B(bm, (x - 0.019, x + 0.019), (0.14, FLOOR - 0.022), (-D, 0.0), "timber")
    bl.deck(bm, 0.0, L, -D, 0.0, FLOOR, "timber", along="z")
    B(bm, (DOOR[0] - 0.05, DOOR[1] + 0.05), (0.0, 0.15), (0.0, 0.3), "timber")


def p_hut_walls(bm):
    """Studs on a sill plate under a raked top plate, board-and-batten siding outside cut round the door and the
    two windows (headers over them, sills under the windows), corner boards; bare studs inside."""
    for name, (f, length, top) in WALLS.items():
        ops = OPENINGS[name]
        side = name in ("east", "west")
        a, b = (BOARD, length - BOARD) if side else (0.0, length)       # side walls stop inside the front and back
        lo, hi = (a + STUD, b - STUD) if side else (a, b)
        ws = (-WALL_T, -BOARD)
        for p, q in bl._cuts(lo, hi, [(o[0], o[1]) for o in ops if o[2] < FLOOR + 0.01]):
            _wbox(bm, f, (p, q), (FLOOR, FLOOR + 0.038), ws, "timber")          # the sill plate, stopped at the door
        _wbox(bm, f, (lo, hi), (0.0, 0.0), ws, "timber", top=top)               # the top plate, raked on the sides
        jambs = {lo + 0.019, hi - 0.019} | {u for o in ops for u in (o[0] - 0.019, o[1] + 0.019)}
        studs = set(jambs)
        u = lo + 0.4
        while u < hi - 0.1:
            if all(abs(u - j) > 0.08 for j in jambs):
                studs.add(u)
            u += 0.4
        for u in sorted(studs):
            holes = [(o[2] - 0.038, o[3] + 0.14) for o in ops if o[0] < u < o[1]]
            for v0, v1 in bl._cuts(FLOOR + 0.038, top(u) - 0.076, holes):
                _wbox(bm, f, (u - 0.019, u + 0.019), (v0, v1), ws, "timber")
        for o in ops:                                          # a header over each opening, a sill under a window
            _wbox(bm, f, (o[0] - 0.038, o[1] + 0.038), (o[3], o[3] + 0.14), ws, "timber")
            if o[2] > FLOOR + 0.01:
                _wbox(bm, f, (o[0], o[1]), (o[2] - 0.038, o[2]), ws, "timber")
        n = max(1, round((b - a) / 0.25))                      # boards about 10 in wide, battens over the joints
        edges = [a + (b - a) * k / n for k in range(n + 1)]
        for k in range(n):
            cuts = sorted({edges[k], edges[k + 1]} | {e for o in ops for e in (o[0], o[1]) if edges[k] < e < edges[k + 1]})
            for p, q in zip(cuts, cuts[1:]):
                holes = [(o[2], o[3]) for o in ops if o[0] < (p + q) / 2 < o[1]]
                for v0, v1 in bl._cuts(0.14, TO_TOP, holes):
                    _wbox(bm, f, (p + 0.002, q - 0.002), (v0, v1), (-BOARD, 0.0), "siding",
                          top=top if v1 >= TO_TOP else None)
        for u in edges[1:-1]:
            holes = [(o[2] - 0.1, o[3] + 0.12) for o in ops if o[0] - 0.12 < u < o[1] + 0.12]
            for v0, v1 in bl._cuts(0.14, TO_TOP, holes):
                _wbox(bm, f, (u - 0.025, u + 0.025), (v0, v1), (0.0, 0.016), "siding", top=top if v1 >= TO_TOP else None)
    for x, z, sx, sz in ((0.0, 0.0, 1, 1), (L, 0.0, -1, 1), (0.0, -D, 1, -1), (L, -D, -1, -1)):   # corner boards
        y1 = wall_top(z)
        B(bm, (x, x + sx * 0.09), (0.14, y1), (z, z + sz * 0.02), "trim")
        B(bm, (x, x - sx * 0.02), (0.14, y1), (z, z - sz * 0.09), "trim")


def _slab(bm, x0, x1, z0, z1, d0, d1, m, holes=()):
    """A layer of the roof between x0..x1 and z0..z1, from d0 to d1 over the walls' slope, cut round holes
    [x0, x1, z0, z1]."""
    def piece(a, b, p, q):
        pts = [(p, wall_top(p) + d0), (q, wall_top(q) + d0), (q, wall_top(q) + d1), (p, wall_top(p) + d1)]
        bl.prism(bm, pts, a, b, m, f=lambda u, v, w: (w, v, u))
    zs = sorted({z0, z1} | {e for h in holes for e in (h[2], h[3]) if z0 < e < z1})
    for p, q in zip(zs, zs[1:]):
        mid = (p + q) / 2
        for a, b in bl._cuts(x0, x1, [(h[0], h[1]) for h in holes if h[2] < mid < h[3]]):
            piece(a, b, p, q)


def p_hut_roof(bm):
    """A shed roof falling to the back: 2x4 rafters on the top plates, boards, tar paper held by lath strips along
    its laps, fascia and barge boards; a hole for the stovepipe."""
    zf, zb = OVER_F, -D - OVER_B
    x0, x1 = -OVER_S, L + OVER_S
    for x in RAFTERS:
        _slab(bm, x - 0.019, x + 0.019, zb, zf, 0.0, 0.089, "timber")
    hole = [(PIPE[0] - 0.1, PIPE[0] + 0.1, PIPE[1] - 0.1, PIPE[1] + 0.1)]
    _slab(bm, x0, x1, zb, zf, 0.089, 0.108, "timber", hole)
    _slab(bm, x0 - 0.01, x1 + 0.01, zb - 0.01, zf + 0.01, 0.108, 0.112, "tarpaper", hole)
    for z in (zf - 0.02, -0.55, -1.25, zb + 0.02):
        lath = [h for h in hole if h[2] < z < h[3]]
        _slab(bm, x0, x1, z - 0.02, z + 0.02, 0.112, 0.124, "timber", lath)
    for x in (x0, x1 - 0.022):                                  # barge boards along the sloped sides
        _slab(bm, x, x + 0.022, zb, zf, -0.05, 0.11, "trim")
    for z, d in ((zf, 1), (zb, -1)):                            # fascia boards front and back
        y = wall_top(z)
        B(bm, (x0, x1), (y - 0.05, y + 0.11), (z, z + d * 0.022), "trim")


def p_hut_door(bm):
    """A ledged and braced board door in its frame, left ajar outward: casing round the opening, a thumb latch."""
    w, h = DOOR[1] - DOOR[0], DOOR[2]
    for x in (-w / 2 - 0.09, w / 2):                            # casing
        B(bm, (x, x + 0.09), (0.0, h + 0.09), (0.0, 0.019), "trim")
    B(bm, (-w / 2 - 0.09, w / 2 + 0.09), (h, h + 0.11), (0.0, 0.019), "trim")
    B(bm, (-w / 2 - 0.1, w / 2 + 0.1), (h + 0.11, h + 0.125), (-0.005, 0.04), "trim")     # drip cap
    for x in (-w / 2, w / 2 - 0.03):                            # jambs
        B(bm, (x, x + 0.03), (0.0, h), (-WALL_T, 0.0), "trim")
    B(bm, (-w / 2, w / 2), (h - 0.03, h), (-WALL_T, 0.0), "trim")
    B(bm, (-w / 2, w / 2), (-0.01, 0.01), (-WALL_T, 0.02), "timber")                       # threshold
    before = set(bm.verts)
    bl.plank_door(bm, -w / 2 + 0.03, w / 2 - 0.03, 0.01, h - 0.035, -0.035, 0.0, "siding", "iron", planks=5)
    R(bm, (-w / 2 + 0.06, 0.25, -0.045), (w / 2 - 0.06, h - 0.4, -0.045), 0.018, "siding", segs=4)  # the brace inside
    B(bm, (w / 2 - 0.12, w / 2 - 0.09), (0.95, 1.1), (0.0, 0.012), "iron")                   # thumb latch
    ang = math.radians(28)
    hx, hz = -w / 2 + 0.03, 0.0                                 # hinged on its left jamb, swung out
    for v in [v for v in bm.verts if v not in before]:
        x, y, z = v.co.x, v.co.z, -v.co.y
        dx, dz = x - hx, z - hz
        v.co = V((hx + dx * math.cos(ang) - dz * math.sin(ang), y, hz + dx * math.sin(ang) + dz * math.cos(ang)))
    for y in (0.25, h - 0.3):                                   # hinge pins on the jamb
        Cy(bm, 0.012, 0.08, (hx - 0.01, y - 0.04, 0.012), "iron", segs=6)


def p_hut_window(bm):
    """A fixed four-pane sash in a plain casing, a plank sill under it and a drip cap over it."""
    w, h = WIN[0], WIN[1]
    for x in (-w / 2 - 0.08, w / 2):
        B(bm, (x, x + 0.08), (-0.02, h + 0.08), (0.0, 0.019), "trim")
    B(bm, (-w / 2 - 0.08, w / 2 + 0.08), (h, h + 0.1), (0.0, 0.019), "trim")
    B(bm, (-w / 2 - 0.09, w / 2 + 0.09), (h + 0.1, h + 0.115), (-0.005, 0.04), "trim")
    B(bm, (-w / 2 - 0.1, w / 2 + 0.1), (-0.035, 0.0), (-WALL_T, 0.07), "trim")              # the sill
    for x in (-w / 2, w / 2 - 0.02):
        B(bm, (x, x + 0.02), (0.0, h), (-WALL_T, 0.0), "trim")
    B(bm, (-w / 2, w / 2), (h - 0.02, h), (-WALL_T, 0.0), "trim")
    bl.plate(bm, -w / 2 + 0.02, w / 2 - 0.02, 0.0, h - 0.02, -0.03, "trim", "glass", bar=0.05, depth=0.045, cols=2,
             rows=2, muntin=0.02)


def shutter(open_deg):
    def build(bm):
        """A board shutter hung from the top of the window's casing: three boards on two battens with a brace,
        propped open on a stick (or hanging shut on its hook)."""
        w, h = WIN[0] + 0.16, WIN[1] + 0.14
        y_h, z_h = WIN[1] + 0.1, 0.03                           # the hinge line, over the casing's head
        before = set(bm.verts)
        for k in range(3):
            x0 = -w / 2 + w * k / 3
            B(bm, (x0 + 0.002, x0 + w / 3 - 0.002), (y_h - h, y_h), (z_h, z_h + 0.022), "siding")
        for y in (y_h - h + 0.12, y_h - 0.12):
            B(bm, (-w / 2 + 0.05, w / 2 - 0.05), (y - 0.04, y + 0.04), (z_h + 0.022, z_h + 0.042), "siding")
        R(bm, (-w / 2 + 0.08, y_h - h + 0.16, z_h + 0.032), (w / 2 - 0.08, y_h - 0.16, z_h + 0.032), 0.016, "siding",
          segs=4)
        for x in (-w / 2 + 0.12, w / 2 - 0.12):
            B(bm, (x - 0.015, x + 0.015), (y_h - 0.25, y_h), (z_h - 0.004, z_h), "iron")    # strap hinges
        a = math.radians(open_deg)
        for v in [v for v in bm.verts if v not in before]:
            x, y, z = v.co.x, v.co.z, -v.co.y
            s, t = y_h - y, z - z_h                             # down the shutter, out from its back
            v.co = V((x, y_h - s * math.cos(a) + t * math.sin(a), z_h + s * math.sin(a) + t * math.cos(a)))
        if open_deg:                                            # the prop, from the sill's end to the shutter's foot
            s = h
            foot = (y_h - s * math.cos(a), z_h + s * math.sin(a))
            R(bm, (w / 2 - 0.1, -0.03, 0.05), (w / 2 - 0.1, foot[0] + 0.02, foot[1] - 0.02), 0.012, "timber", segs=5)
        else:
            R(bm, (w / 2 + 0.02, 0.1, 0.03), (w / 2 + 0.02, 0.2, 0.03), 0.004, "iron", segs=4)  # its hook
    return build


def p_hut_stove(bm):
    """A small box stove on a sheet-metal pad in the back corner, sheet-metal shields on the walls behind it, its
    pipe up through a thimble in the roof to a rain cap, and a box of split wood beside it."""
    x, z = PIPE[0], PIPE[1] + 0.13
    B(bm, (x - 0.35, x + 0.35), (FLOOR, FLOOR + 0.004), (z - 0.4, z + 0.45), "galv")
    for lx in (x - 0.14, x + 0.14):
        for lz in (z - 0.21, z + 0.21):
            B(bm, (lx - 0.02, lx + 0.02), (FLOOR, FLOOR + 0.14), (lz - 0.02, lz + 0.02), "iron")
    B(bm, (x - 0.17, x + 0.17), (FLOOR + 0.14, FLOOR + 0.52), (z - 0.25, z + 0.25), "iron")
    B(bm, (x - 0.19, x + 0.19), (FLOOR + 0.52, FLOOR + 0.55), (z - 0.27, z + 0.27), "iron")
    B(bm, (x - 0.11, x + 0.11), (FLOOR + 0.22, FLOOR + 0.42), (z + 0.25, z + 0.265), "iron")   # feed door
    Cy(bm, 0.012, 0.05, (x + 0.08, FLOOR + 0.32, z + 0.28), "brass", segs=6)
    top = wall_top(PIPE[1]) + 0.124
    Cy(bm, 0.0635, top + 0.6 - (FLOOR + 0.55), (PIPE[0], FLOOR + 0.55, PIPE[1]), "iron", segs=12)
    Cy(bm, 0.11, 0.04, (PIPE[0], wall_top(PIPE[1]) - 0.01, PIPE[1]), "galv", segs=12)          # thimble
    B(bm, (PIPE[0] - 0.2, PIPE[0] + 0.2), (top - 0.004, top + 0.002), (PIPE[1] - 0.2, PIPE[1] + 0.2), "galv")  # flashing
    Lathe(bm, [(0.075, 0.0), (0.09, 0.03), (0.0, 0.03)], (PIPE[0], top + 0.08, PIPE[1]), "galv", segs=12)   # collar
    Lathe(bm, [(0.16, 0.0), (0.0, 0.1)], (PIPE[0], top + 0.68, PIPE[1]), "galv", segs=12)              # rain cap
    for k in range(3):
        a = math.radians(120 * k)
        R(bm, (PIPE[0] + 0.06 * math.cos(a), top + 0.58, PIPE[1] + 0.06 * math.sin(a)),
          (PIPE[0] + 0.12 * math.cos(a), top + 0.68, PIPE[1] + 0.12 * math.sin(a)), 0.006, "galv", segs=4)
    B(bm, (WALL_T + 0.03, x + 0.5), (FLOOR + 0.05, FLOOR + 1.3), (-D + WALL_T + 0.025, -D + WALL_T + 0.028), "galv")  # shields
    B(bm, (WALL_T + 0.025, WALL_T + 0.028), (FLOOR + 0.05, FLOOR + 1.3), (-D + WALL_T, z + 0.6), "galv")
    bx, bz = x + 0.62, z + 0.05                                                              # the wood box
    for xs, zs in (((bx - 0.2, bx + 0.2), (bz - 0.16, bz - 0.14)), ((bx - 0.2, bx + 0.2), (bz + 0.14, bz + 0.16)),
                   ((bx - 0.2, bx - 0.18), (bz - 0.14, bz + 0.14)), ((bx + 0.18, bx + 0.2), (bz - 0.14, bz + 0.14))):
        B(bm, xs, (FLOOR, FLOOR + 0.32), zs, "timber")
    B(bm, (bx - 0.18, bx + 0.18), (FLOOR, FLOOR + 0.02), (bz - 0.14, bz + 0.14), "timber")
    rng = random.Random(7)
    for k in range(7):
        y = FLOOR + 0.07 + 0.07 * (k // 3)
        zz = bz - 0.09 + 0.09 * (k % 3) + rng.uniform(-0.01, 0.01)
        R(bm, (bx - 0.19, y, zz), (bx + 0.19, y + rng.uniform(-0.01, 0.01), zz), 0.035, "timber", segs=5)


def p_hut_meter(bm):
    """The hut's power: a meter on a board by the front window, its conduit down the wall and into the ground
    (the service comes in underground), and inside a fuse box and the cable up the studs and along a rafter to a
    pull-chain lamp over the desk."""
    x = METER_X
    B(bm, (x - 0.13, x + 0.13), (1.25, 1.75), (0.016, 0.035), "timber")
    B(bm, (x - 0.09, x + 0.09), (1.35, 1.7), (0.035, 0.12), "galv")
    Cz(bm, 0.075, 0.08, (x, 1.55, 0.16), "glass", segs=14)
    Cz(bm, 0.08, 0.02, (x, 1.55, 0.125), "galv", segs=14)
    R(bm, (x, 1.35, 0.06), (x, 0.08, 0.06), 0.016, "galv", segs=8)
    R(bm, (x, 0.08, 0.06), (x, -0.05, 0.06), 0.016, "galv", segs=8)
    B(bm, (x - 0.03, x + 0.03), (0.4, 0.43), (0.035, 0.08), "galv")                        # strap
    zi = -WALL_T
    B(bm, (x - 0.1, x + 0.1), (1.35, 1.65), (zi - 0.08, zi), "iron")                       # fuse box inside
    lamp = (1.05, -0.55)
    pts = [(x, 1.65, zi - 0.04), (x, FRONT_TOP - 0.1, zi - 0.04), (RAFTERS[1] - 0.03, FRONT_TOP - 0.1, zi - 0.04)]
    pts += [(RAFTERS[1] - 0.03, wall_top(z) - 0.02, z) for z in (-0.2, lamp[1])]
    kitlib.path_tube(bm, [V(p) for p in pts], 0.006, "iron", segs=5)
    yl = wall_top(lamp[1]) - 0.02
    R(bm, (RAFTERS[1] - 0.03, yl, lamp[1]), (lamp[0], yl, lamp[1]), 0.006, "iron", segs=5)
    R(bm, (lamp[0], yl, lamp[1]), (lamp[0], yl - 0.3, lamp[1]), 0.004, "iron", segs=4)
    Cy(bm, 0.022, 0.06, (lamp[0], yl - 0.36, lamp[1]), "brass", segs=8)
    Lathe(bm, [(0.0, 0.0), (0.028, 0.02), (0.033, 0.05), (0.018, 0.09), (0.0, 0.09)], (lamp[0], yl - 0.45, lamp[1]),
          "glass", segs=10)
    R(bm, (lamp[0] + 0.02, yl - 0.36, lamp[1]), (lamp[0] + 0.02, yl - 0.55, lamp[1]), 0.002, "brass", segs=4)


def p_hut_desk(bm):
    """A plank desk under the front window on two brackets, the yard's ledger and a tin cup on it."""
    zi = -WALL_T
    y = FLOOR + 0.76
    x0, x1 = WIN_FRONT - 0.45, WIN_FRONT + 0.45
    B(bm, (x0, x1), (y - 0.03, y), (zi - 0.45, zi), "timber")
    for x in (x0 + 0.08, x1 - 0.08):
        bl.prism(bm, [(zi, y - 0.03), (zi - 0.38, y - 0.03), (zi, y - 0.4)], x - 0.019, x + 0.019, "timber",
                 f=lambda u, v, w: (w, v, u))
    B(bm, (WIN_FRONT - 0.2, WIN_FRONT + 0.1), (y, y + 0.035), (zi - 0.33, zi - 0.11), "cover")
    B(bm, (WIN_FRONT - 0.195, WIN_FRONT + 0.095), (y + 0.004, y + 0.031), (zi - 0.325, zi - 0.112), "paper")
    Cy(bm, 0.04, 0.09, (WIN_FRONT + 0.3, y, zi - 0.2), "galv", segs=10, r2=0.036)


def p_chair(bm):
    """A plain wooden kitchen chair."""
    s = 0.21
    B(bm, (-s, s), (0.42, 0.45), (-s, s), "varnish")
    for x in (-s + 0.03, s - 0.03):
        for z in (-s + 0.03, s - 0.03):
            top = 0.92 if z < 0 else 0.42
            R(bm, (x, 0.0, z), (x, top, z), 0.016, "varnish", segs=6)
    for y in (0.62, 0.84):
        B(bm, (-s + 0.03, s - 0.03), (y - 0.04, y + 0.04), (-s + 0.015, -s + 0.04), "varnish")
    for y in (0.16,):
        R(bm, (-s + 0.03, y, -s + 0.03), (-s + 0.03, y, s - 0.03), 0.011, "varnish", segs=5)
        R(bm, (s - 0.03, y, -s + 0.03), (s - 0.03, y, s - 0.03), 0.011, "varnish", segs=5)


# --------------------------------------------------------------------------- the yard's tools
def p_scale(bm):
    """A platform beam scale: an iron base on small wheels, a checker-plate platform, the pillar with its beam,
    sliding poise and handles."""
    B(bm, (-0.47, 0.47), (0.06, 0.16), (-0.32, 0.32), "red")
    B(bm, (-0.45, 0.45), (0.16, 0.19), (-0.30, 0.30), "steel")
    for z in (-0.25, 0.25):
        Cz(bm, 0.05, 0.03, (-0.42, 0.05, z), "iron", segs=10)
        B(bm, (0.38, 0.45), (0.0, 0.06), (z - 0.03, z + 0.03), "red")
    B(bm, (-0.47, -0.37), (0.16, 1.12), (-0.07, 0.07), "red")
    B(bm, (-0.49, -0.35), (1.12, 1.16), (-0.09, 0.09), "red")
    B(bm, (-0.44, -0.40), (1.16, 1.2), (-0.32, 0.32), "steel")                              # the beam
    B(bm, (-0.45, -0.39), (1.14, 1.22), (0.05, 0.1), "brass")                               # its poise
    R(bm, (-0.42, 1.2, -0.32), (-0.42, 0.95, -0.32), 0.006, "steel", segs=4)                 # counterpoise hanger
    Cy(bm, 0.05, 0.02, (-0.42, 0.93, -0.32), "iron", segs=10)
    for z in (-0.12, 0.12):
        R(bm, (-0.47, 0.95, z), (-0.62, 1.0, z), 0.014, "steel", segs=6)


def p_hand_truck(bm):
    """A two-wheel hand truck standing on its nose plate and wheels."""
    for x in (-0.18, 0.18):
        R(bm, (x, 0.04, -0.04), (x, 1.2, -0.12), 0.016, "steel", segs=6)
    R(bm, (-0.18, 1.2, -0.12), (0.18, 1.2, -0.12), 0.016, "steel", segs=6)
    for y in (0.35, 0.7, 1.0):
        R(bm, (-0.18, y, -0.04 - 0.08 * y / 1.2), (0.18, y, -0.04 - 0.08 * y / 1.2), 0.01, "steel", segs=5)
    B(bm, (-0.19, 0.19), (0.0, 0.012), (-0.05, 0.17), "steel")
    R(bm, (-0.27, 0.13, -0.16), (0.27, 0.13, -0.16), 0.012, "steel", segs=6)
    for x in (-0.24, 0.24):
        kitlib.cyl(bm, 0.13, 0.07, V((x, 0.13, -0.16)), "rubber", axis="X", segs=16)
        kitlib.cyl(bm, 0.07, 0.075, V((x, 0.13, -0.16)), "steel", axis="X", segs=10)
        R(bm, (x * 0.75, 0.13, -0.16), (x * 0.75, 0.3, -0.06), 0.012, "steel", segs=5)


# --------------------------------------------------------------------------- the salvage
def radiator(n, h, depth, cols):
    def build(bm):
        """A cast-iron column radiator out of a building: `n` sections bolted together on their hubs, painted
        silver, on legs at each end."""
        w = 0.0635
        x0 = -n * w / 2
        for k in range(n):
            xa = x0 + k * w
            xc = xa + w / 2
            for y0, y1 in ((0.1, 0.18), (h - 0.08, h)):
                B(bm, (xa + 0.002, xa + w - 0.002), (y0, y1), (-depth / 2 + 0.02, depth / 2 - 0.02), "radiator")
            for j in range(cols):
                z = -depth / 2 + 0.035 + (depth - 0.07) * j / max(1, cols - 1)
                Cy(bm, 0.021, h - 0.26, (xc, 0.18, z), "radiator", segs=6)
        for x in (x0 + w / 2, -x0 - w / 2):
            B(bm, (x - 0.025, x + 0.025), (0.0, 0.1), (-depth / 2 + 0.03, depth / 2 - 0.03), "radiator")
        kitlib.cyl(bm, 0.03, 0.04, V((x0 - 0.02, 0.14, 0.0)), "radiator", axis="X", segs=8)
    return build


def _super(rx, rz, y, n=28, p=3.0):
    """A rounded rectangle (superellipse) of half-sizes rx, rz at height y."""
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        c, s = math.cos(a), math.sin(a)
        pts.append((rx * math.copysign(abs(c) ** (2 / p), c), y, rz * math.copysign(abs(s) ** (2 / p), s)))
    return pts


def _loft(bm, rings, mats, cap0=True, cap1=True):
    """Faces between rings of points (each the same count), ring i to i+1 in mats[i]; caps at the ends."""
    vs = [[bm.verts.new(V(p)) for p in ring] for ring in rings]
    faces = []
    for i in range(len(vs) - 1):
        a, b = vs[i], vs[i + 1]
        n = len(a)
        for k in range(n):
            f = bm.faces.new((a[k], a[(k + 1) % n], b[(k + 1) % n], b[k]))
            f.material_index = kitlib._M[mats[i]]
            faces.append(f)
    for ring, cap, m in ((vs[0], cap0, mats[0]), (vs[-1], cap1, mats[-1])):
        if cap:
            f = bm.faces.new(ring)
            f.material_index = kitlib._M[m]
            faces.append(f)
    kitlib.bmesh.ops.recalc_face_normals(bm, faces=faces)


def p_bathtub(bm):
    """A cast-iron roll-rim tub on four feet, enamel inside, painted outside."""
    rings = [_super(0.56, 0.24, 0.15), _super(0.66, 0.31, 0.22), _super(0.73, 0.36, 0.38), _super(0.76, 0.38, 0.55),
             _super(0.765, 0.385, 0.6), _super(0.73, 0.35, 0.61), _super(0.70, 0.32, 0.58), _super(0.68, 0.30, 0.42),
             _super(0.62, 0.26, 0.28), _super(0.50, 0.19, 0.22)]
    _loft(bm, rings, ["tub", "tub", "tub", "enamel", "enamel", "enamel", "enamel", "enamel", "enamel"])
    for x in (-0.5, 0.5):
        for z in (-0.2, 0.2):
            Lathe(bm, [(0.05, 0.0), (0.055, 0.03), (0.035, 0.07), (0.03, 0.13), (0.045, 0.2), (0.0, 0.2)], (x, 0.0, z),
                  "tub", segs=8)


def p_salvage_door(bm):
    """A four-panel door off its hinges, painted, its knobs still on."""
    bl.door_leaf(bm, -0.405, 0.405, 0.0, 2.03, -0.022, 0.022, "door", panels=4)


def p_salvage_door_glazed(bm):
    """A varnished door with a glass upper half, off its hinges."""
    bl.door_leaf(bm, -0.405, 0.405, 0.0, 2.03, -0.022, 0.022, "varnish", m_glass="glass", panels=1, glass_top=0.42)


def p_salvage_sash(bm):
    """A two-light sash out of a double-hung window, its glass still in."""
    bl._sash_leaf(bm, -0.42, 0.42, 0.0, 0.78, -0.022, 0.022, 2, "trim", "glass", 0.055, 0.02)


def _pallet(bm, y=0.0):
    """A wood pallet 1.0 x 1.2 m: bottom boards, three stringers, deck boards."""
    for z in (-0.55, 0.0, 0.55):
        B(bm, (-0.5, 0.5), (y, y + 0.019), (z - 0.05, z + 0.05), "timber")
    for x in (-0.46, 0.0, 0.46):
        B(bm, (x - 0.04, x + 0.04), (y + 0.019, y + 0.11), (-0.6, 0.6), "timber")
    for k in range(7):
        z = -0.6 + 0.05 + 1.1 * k / 6
        B(bm, (-0.5, 0.5), (y + 0.11, y + 0.13), (z - 0.048, z + 0.048), "timber")
    return y + 0.13


def p_pallet(bm):
    """An empty wood pallet."""
    _pallet(bm)


def p_brick_pallet(bm):
    """Salvaged common brick, cleaned of mortar and stacked dry on a pallet, banded with steel strap."""
    y0 = _pallet(bm)
    y1 = y0 + 0.62
    bl.brick_faces(bm, -0.45, 0.45, y0, y1, -0.55, 0.55, "brick", "gap", faces=("x0", "x1", "z0", "z1"), seed=5,
                   course=0.069, brick=0.21)
    for i in range(4):
        for j in range(11):
            x0 = -0.45 + 0.9 * i / 4
            z0 = -0.55 + 1.1 * j / 11
            B(bm, (x0 + 0.004, x0 + 0.9 / 4 - 0.004), (y1, y1 + 0.058), (z0 + 0.004, z0 + 0.1 - 0.004), "brick")
    for z in (-0.3, 0.3):
        B(bm, (-0.462, -0.456), (y0, y1), (z - 0.012, z + 0.012), "steel")
        B(bm, (0.456, 0.462), (y0, y1), (z - 0.012, z + 0.012), "steel")
        B(bm, (-0.462, 0.462), (y1 + 0.058, y1 + 0.062), (z - 0.012, z + 0.012), "steel")


def p_lumber_stack(bm):
    """Old joists pulled from a building, 3x10s 13 ft long, stacked flat on stickers to dry."""
    L_, y = 4.0, 0.0
    for layer in range(4):
        for x in (-1.6, 0.0, 1.6):
            B(bm, (x - 0.02, x + 0.02), (y, y + 0.04), (-0.55, 0.55), "timber")
        y += 0.04
        for k in range(4):
            z = -0.39 + 0.26 * k
            B(bm, (-L_ / 2, L_ / 2), (y, y + 0.075), (z - 0.117, z + 0.117), "varnish" if (layer + k) % 3 == 0 else "timber")
        y += 0.075


def p_iron_column(bm):
    """A cast-iron column pulled from a storefront, lying on two timber blocks."""
    h, r = 3.6, 0.11
    for x in (-h / 2 + 0.06, h / 2 - 0.06):                    # under its base and its capital, the widest parts
        B(bm, (x - 0.075, x + 0.075), (0.0, 0.15), (-0.25, 0.25), "timber")
    before = set(bm.verts)
    bl.column(bm, (0.0, 0.0, 0.0), h, r, "iron", cap=0.12)
    yc = 0.15 + r * 1.5
    for v in [v for v in bm.verts if v not in before]:
        x, y, z = v.co.x, v.co.z, -v.co.y
        v.co = V((y - h / 2, yc - x, z))


def p_drum(bm):
    """A 55 gallon steel drum, painted, lid on: rolling hoops and the chimes at each end, two bungs."""
    r, h = 0.286, 0.88
    Cy(bm, r, h, (0.0, 0.0, 0.0), "drum", segs=18)
    for y in (0.0, h - 0.02):
        Cy(bm, r + 0.006, 0.02, (0.0, y, 0.0), "drum", segs=18)
    for y in (0.29, 0.58):
        Cy(bm, r + 0.01, 0.025, (0.0, y, 0.0), "drum", segs=18)
    for x, rr in ((-0.17, 0.035), (0.17, 0.022)):
        Cy(bm, rr, 0.012, (x, h, 0.0), "steel", segs=8)


def p_tire(bm):
    """A truck tire off its rim, lying flat."""
    kitlib.Ring(bm, 0.36, 0.11, (0.0, 0.11, 0.0), "rubber", axis="y", segs=24)


def p_door_rack(bm):
    """An A-frame rack of 2x6s that salvaged doors lean against, a rail along each foot to stop them sliding."""
    for x in (-1.1, 1.1):
        for sg in (-1, 1):
            R(bm, (x, 0.0, sg * 0.62), (x, 1.82, sg * 0.06), 0.035, "timber", segs=4)
        B(bm, (x - 0.02, x + 0.02), (0.6, 0.74), (-0.46, 0.46), "timber")
    B(bm, (-1.2, 1.2), (1.76, 1.9), (-0.04, 0.04), "timber")
    for sg in (-1, 1):
        B(bm, (-1.2, 1.2), (0.03, 0.12), (sg * 0.62 - 0.02, sg * 0.62 + 0.02), "timber")


def p_scrap_hopper(bm):
    """A self-dumping steel hopper on skids with fork pockets, half full of pipe and angle cut from buildings."""
    t = 0.006
    xa, xb, zb, zf, y0, y1 = -0.6, 0.6, -0.45, 0.45, 0.14, 0.95
    B(bm, (xa, xb), (y0, y0 + t), (zb, zf), "hopper")
    B(bm, (xa, xb), (y0, y1), (zb, zb + t), "hopper")
    bl.prism(bm, [(zf, y0), (zf + 0.3, y1), (zf + 0.3 - t, y1), (zf - t, y0)], xa, xb, "hopper",
             f=lambda u, v, w: (w, v, u))
    for x in (xa, xb - t):
        bl.prism(bm, [(zb, y0), (zf, y0), (zf + 0.3, y1), (zb, y1)], x, x + t, "hopper", f=lambda u, v, w: (w, v, u))
    for z in (zb + 0.12, zf - 0.12):
        B(bm, (xa - 0.05, xb + 0.05), (0.0, 0.14), (z - 0.05, z + 0.05), "hopper")
    for x in (-0.35, 0.35):
        B(bm, (x - 0.1, x + 0.1), (0.02, 0.12), (zb, zf), "steel")
    rng = random.Random(11)
    for k in range(9):
        x0, x1 = rng.uniform(-0.55, -0.1), rng.uniform(0.1, 0.55)
        z0, z1 = rng.uniform(-0.38, 0.38), rng.uniform(-0.38, 0.5)
        ya, yb = rng.uniform(0.2, 0.55), rng.uniform(0.45, 1.05)
        if k % 3 == 2:
            R(bm, (x0, ya, z0), (x1, yb, z1), 0.006, "steel", segs=4)
            R(bm, (x0, ya + 0.02, z0 + 0.02), (x1, yb + 0.02, z1 + 0.02), 0.006, "steel", segs=4)
        else:
            R(bm, (x0, ya, z0), (x1, yb, z1), rng.choice((0.02, 0.03, 0.045)), "galv" if k % 2 else "steel", segs=8)


# =========================================================================== parts
BAY = {"recenter": True, "keep_origin": True, "bevel": 0}
HUT = {"recenter": True, "keep_origin": True, "bevel": 0}
OPENING = {"recenter": True, "keep_origin": True, "bevel": 0}
LOOSE = {"recenter": True, "bevel": 0}
PARTS = [
    ("fence_post", "Fence post", "fence", p_fence_post, LOOSE),
    ("fence_bay", "Fence bay, corrugated", "fence", p_fence_bay, BAY),
    ("gate_post", "Gate post", "fence", p_gate_post, LOOSE),
    ("gate_rolling", "Rolling gate", "fence", p_gate, BAY),
    ("hut_floor", "Hut skids and floor", "hut", p_hut_floor, HUT),
    ("hut_walls", "Hut walls", "hut", p_hut_walls, HUT),
    ("hut_roof", "Hut roof", "hut", p_hut_roof, HUT),
    ("hut_door", "Hut door", "hut", p_hut_door, OPENING),
    ("hut_window", "Hut window", "hut", p_hut_window, OPENING),
    ("hut_shutter", "Hut shutter, propped open", "hut", shutter(62), OPENING),
    ("hut_shutter_shut", "Hut shutter, shut", "hut", shutter(0), OPENING),
    ("hut_stove", "Hut stove and pipe", "hut", p_hut_stove, HUT),
    ("hut_meter", "Hut meter and light", "hut", p_hut_meter,
     dict(HUT, meta={"ports": {"power": [METER_X, -0.6, 0.06]}})),
    ("hut_desk", "Hut desk", "hut", p_hut_desk, HUT),
    ("chair", "Kitchen chair", "hut", p_chair, LOOSE),
    ("scale", "Platform scale", "yard", p_scale, LOOSE),
    ("hand_truck", "Hand truck", "yard", p_hand_truck, LOOSE),
    ("salvage_radiator", "Radiator, 2-column", "salvage", radiator(10, 0.64, 0.17, 2), LOOSE),
    ("salvage_radiator_tall", "Radiator, 3-column", "salvage", radiator(7, 0.97, 0.22, 3), LOOSE),
    ("bathtub", "Clawfoot bathtub", "salvage", p_bathtub, LOOSE),
    ("salvage_door", "Door, four panels", "salvage", p_salvage_door, LOOSE),
    ("salvage_door_glazed", "Door, half glass", "salvage", p_salvage_door_glazed, LOOSE),
    ("salvage_sash", "Window sash", "salvage", p_salvage_sash, LOOSE),
    ("brick_pallet", "Pallet of brick", "salvage", p_brick_pallet, LOOSE),
    ("pallet", "Pallet", "salvage", p_pallet, LOOSE),
    ("lumber_stack", "Lumber on stickers", "salvage", p_lumber_stack, LOOSE),
    ("iron_column", "Cast-iron column", "salvage", p_iron_column, LOOSE),
    ("drum", "Steel drum", "salvage", p_drum, LOOSE),
    ("tire", "Truck tire", "salvage", p_tire, LOOSE),
    ("door_rack", "Door rack", "salvage", p_door_rack, LOOSE),
    ("scrap_hopper", "Scrap hopper", "salvage", p_scrap_hopper, LOOSE),
]

if __name__ == "__main__":
    run("salvage", "Salvage yard", MATERIALS, PARTS, fmt="gltf", uv="cube", image_format="JPEG", crease=50,
        extra={"looks": LOOKS,
               "frames": {"bay": "origin at the bay's (or the gate's opening's) bottom middle on the posts' line, x "
                                 "along the fence, +z toward the street; place it at that spot",
                          "hut": "origin at the hut's front right-hand corner outside its boards, on the ground; x "
                                 "along the front, z out of it (the hut runs to -z), y up",
                          "opening": "origin at the opening's bottom middle on the wall's outer face, +z out",
                          "pitch": PITCH, "gate": [GATE_W, GATE_OPEN],
                          "hut_size": [round(L, 4), round(D, 4), FLOOR]}})
