"""Build the rowhouse kit with Blender's Python module (pip install bpy).

Run:  python3 tools/build_rowhouse_kit.py      (--no-thumbs to skip renders, --only <part> ... for some)

A New York Italianate brownstone of the 1850s-60s (DESIGN.md §9, Functional placement: a dense intersection;
research in the project files' intersection/Intersection building types.md): a stoop rowhouse built against the
tavern's party wall, its front set back behind a sunken areaway. Brownstone ashlar on the street, the masonry kit's
brick bays on the side and back. This kit is everything that isn't brick:
  front      the brownstone front storey by storey (a rusticated garden storey, smooth ashlar above), every stone its
             own block, and its bracketed cornice
  openings   the parlour's round-headed double door, the 2-over-2 sash of each storey with inside folding shutters,
             the garden windows' iron grilles, stone hoods and sills on brackets, the back's own windows and door
  stoop      the brownstone stoop to the parlour floor, its cast-iron rails and newels, the gate under its landing
  areaway    the curb wall and retaining walls round the sunken areaway, its iron fence and gate, its steps
  frame      the floors (boards on joists, cut round the stairs), the roof with its scuttle, the side-hall stair,
             the partitions of each storey, the chimney breasts and stacks, the mantels
  yard       the garden's retaining walls, its board fence and alley gate, the steps up to the alley
Levels: the garden floor is 0.75 below the walk, the parlour 2.25 above it (thirteen risers up the stoop), the
bedroom floor 6.75, the roof 9.75.
Two frames:
  building   pieces of the whole house are modelled in its frame: origin at the front's west corner (against the
             tavern's wall) on the walk; x along the front, z out of the front (the house runs to -z), y up. Each
             keeps that origin (kit.json origin), so a place sets it at that corner.
  opening    a window or door is modelled at its opening: origin at the opening's bottom middle on the wall's centre
             line (faces 0.122 either side), +z out of the wall; a hood at the opening's top middle.
"""
import math
import tempfile

import bpy  # noqa: F401  (before bmesh)

import buildlib as bl
import kitlib
import textures as tx
from kitlib import B, Bc, Cy, Cz, Lathe, R, flat, mat, run

TEX = tempfile.mkdtemp(prefix="rowhouse_tex_")
MATERIALS = {
    "brownstone": mat((1, 1, 1), rough=1.0, tile=1.3, **flat(tx.make_concrete(TEX, "brownstone", tint=(0.36, 0.24, 0.18), seed=61))),
    "joint":      mat((0.19, 0.13, 0.10), rough=1.0),
    "cornice":    mat((1, 1, 1), metal=0.3, rough=1.0, tile=1.2, **flat(tx.make_paint(TEX, "cornice", (0.30, 0.21, 0.16), 63))),
    "iron":       mat((1, 1, 1), metal=0.3, rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "iron", (0.045, 0.045, 0.045), 65))),
    "frame":      mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "frame", (0.22, 0.14, 0.09), 67))),
    "sash":       mat((0.07, 0.05, 0.04), rough=0.5),
    "glass":      mat((1, 1, 1), rough=1.0, alpha=0.3, tile=1.7, **flat(tx.make_glass(TEX))),
    "oak":        mat((1, 1, 1), rough=1.0, tile=0.6, **tx.make_wood(TEX, "oak", seed=133, tint=(0.30, 0.16, 0.07))),
    "shutter":    mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_paint(TEX, "shutter", (0.84, 0.82, 0.74), 69))),
    "plaster":    mat((1, 1, 1), rough=1.0, tile=2.0, **flat(tx.make_plaster(TEX, "plaster", paint=(0.80, 0.77, 0.69)))),
    "boards":     mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_wood(TEX, "boards", seed=137, tint=(0.50, 0.36, 0.22)))),
    "joist":      mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_wood(TEX, "joist", seed=139, tint=(0.54, 0.42, 0.28)))),
    "tar":        mat((1, 1, 1), rough=1.0, tile=2.0, **flat(tx.make_asphalt(TEX, "tar"))),
    "marble":     mat((1, 1, 1), rough=1.0, tile=0.9, **flat(tx.make_marble(TEX))),
    "rubble":     mat((1, 1, 1), rough=1.0, tile=1.4, **tx.make_stone(TEX)),
    "concrete":   mat((1, 1, 1), rough=1.0, tile=2.0, **flat(tx.make_concrete(TEX, "concrete", seed=71))),
    "fence":      mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_wood(TEX, "fence", seed=141, tint=(0.46, 0.41, 0.34)))),
    "black":      mat((0.03, 0.03, 0.03), rough=0.6),
    "brass":      mat((0.78, 0.60, 0.30), metal=1.0, rough=0.3),
    "enamel":     mat((0.88, 0.88, 0.85), rough=0.25),
    "steel":      mat((0.30, 0.30, 0.31), metal=0.8, rough=0.4),
    "linen":      mat((0.82, 0.80, 0.74), rough=0.9),
    "quilt":      mat((1, 1, 1), rough=1.0, tile=0.6, **flat(tx.make_paint(TEX, "quilt", (0.42, 0.20, 0.16), 75))),
    "upholstery": mat((1, 1, 1), rough=1.0, tile=0.6, **flat(tx.make_paint(TEX, "upholstery", (0.22, 0.30, 0.22), 77))),
    "mirror":     mat((0.80, 0.82, 0.82), metal=1.0, rough=0.08),
}
LOOKS = [{"id": "as_built", "label": "As built", "materials": {}},
         # for tracing services: the shell and floors see-through, the fittings and furniture as they are
         {"id": "xray", "label": "X-ray", "materials": {f"rowhouse_{m}": {"opacity": 0.12} for m in (
             "boards", "brick", "brick_b", "mortar", "concrete", "plaster", "rubble", "joist", "tar", "brownstone",
             "cornice", "joint")}}]

# --------------------------------------------------------------------------- the house's numbers (its frame)
T = 0.244                      # a masonry bay's thickness, and the brownstone front's
W = 6.0                        # outside, from the tavern's wall to the side wall's face
D = 12.0 + 2 * T               # outside: the side wall's 12 m of bays between the front and the back
GARDEN, PARLOUR, BED, ROOF = -0.75, 2.25, 6.75, 9.75     # floor levels over the walk
TOP = 10.3                     # the front's top, behind the cornice's crown
STREET = 4.3                   # the street line, out from the front: the areaway and the stoop are inside it
STOOP = (0.1, 1.9)             # the stoop's width, in front of the entrance bay
CHEEK = 0.15                   # its side walls
LAND = 0.94                    # its landing, out from the front
RISERS = 13
RISE = (PARLOUR - 0.0) / RISERS
TREAD = (STREET - LAND) / (RISERS - 1)
HALL = 1.9                     # the side hall along the tavern's wall: its partition's face
STAIR = (0.05, 1.05)           # the stair's width in the hall, against the tavern's wall
FLIGHT_G = (-3.0, -7.2)        # garden to parlour, 17 risers, toward the back
FLIGHT_P = (-2.2, -8.2)        # parlour to bedroom floor, 25 risers, toward the back
SCUTTLE = (0.2, 1.0, -9.8, -9.0)
REAR = -D
YARD_END = -26.18              # the lot's back line on the alley
TAVERN_BACK = -16.944          # where the tavern's back wall ends along the west lot line
BAYS = (1.0, 3.0, 5.0)         # the front's three bays: the entrance bay, then two windows
WIN_W = 1.1
OPEN = {                       # the front's openings [x0, x1, y0, y1]
    "garden": [(0.55, 1.45, GARDEN, 1.35)] + [(x - WIN_W / 2, x + WIN_W / 2, 0.05, 1.55) for x in BAYS[1:]],
    "parlour": [(0.35, 1.65, PARLOUR, 5.5)] + [(x - WIN_W / 2, x + WIN_W / 2, 2.7, 5.5) for x in BAYS[1:]],
    "bed": [(x - WIN_W / 2, x + WIN_W / 2, 7.45, 9.25) for x in BAYS],
}


# --------------------------------------------------------------------------- the front
def p_front_garden(bm):
    """The garden storey's front: rusticated brownstone, each block its own stone with its edges set back, from
    the areaway's floor to the parlour floor; the service door under the stoop and two windows."""
    bl.ashlar(bm, 0.0, W, GARDEN, PARLOUR, 0.0, T, OPEN["garden"], "brownstone", "joint", course=0.375, block=1.2,
              seed=3, rustic=0.025)
    B(bm, (0.0, W), (PARLOUR - 0.12, PARLOUR + 0.02), (0.0, 0.06), "brownstone")       # the belt course over it


def p_front_parlour(bm):
    """The parlour storey's front: smooth brownstone ashlar, the round-headed doorway and two tall windows."""
    bl.ashlar(bm, 0.0, W, PARLOUR + 0.02, BED, 0.0, T, OPEN["parlour"], "brownstone", "joint", course=0.45, block=1.5,
              seed=5)


def p_front_bed(bm):
    """The bedroom storey's front and the wall behind the cornice: smooth ashlar, three windows."""
    bl.ashlar(bm, 0.0, W, BED, TOP, 0.0, T, OPEN["bed"], "brownstone", "joint", course=0.395, block=1.5, seed=7)


def p_cornice(bm):
    """The Italianate cornice along the front's top: a deep frieze, paired scroll brackets and modillions under a
    crown, in galvanized iron painted to match the stone."""
    y = 9.55
    bl.cornice(bm, 0.0, W - 0.02, y, 0.62, "cornice", "cornice", brackets=0.0, fascia=0.55, crown=0.2, ends=False)
    for x in (0.25, 2.0, 4.0, 5.72):                        # paired brackets at the bays' edges
        for dx in (-0.09, 0.09):
            pts = [(0, 0), (0.58, 0), (0.58, -0.1), (0.3, -0.2), (0.12, -0.5), (0.0, -0.52)]
            bl.prism(bm, pts, -0.045, 0.045, "cornice", f=lambda u, v, w, x=x + dx: (x + w, y + 0.55 + v, u))
    for k in range(25):                                     # small modillions between them
        x = 0.12 + (W - 0.26) * k / 24
        B(bm, (x - 0.025, x + 0.025), (y + 0.48, y + 0.55), (0.06, 0.4), "cornice")


# --------------------------------------------------------------------------- openings (each in its opening's frame)
def shutters(bm, w, h, y0=0.0, leaves=2):
    """Inside folding shutters, folded back into the window's inner reveal each side: `leaves` panels a side."""
    z = -bl.WALL
    lw = (w / 2) / leaves
    for sx in (-1, 1):
        for k in range(leaves):
            x = sx * (w / 2 + 0.01)
            za, zb = z - 0.025 - k * 0.026, z - 0.003 - k * 0.026
            B(bm, sorted((x, x + sx * lw * 0.98)), (y0 + 0.05, y0 + h * 0.5 - 0.02), (za, zb), "shutter")
            B(bm, sorted((x, x + sx * lw * 0.98)), (y0 + h * 0.5 + 0.02, y0 + h - 0.06), (za, zb), "shutter")


def p_window_parlour(bm):
    """The parlour windows, 1.1 x 2.8 m: tall 2-over-2 wood sash, folding shutters inside."""
    bl.sash(bm, WIN_W, 2.8, (2, 2), "frame", "sash", "glass", reveal=0.12)
    shutters(bm, WIN_W, 2.8, leaves=3)


def p_window_bed(bm):
    """The bedroom windows, 1.1 x 1.8 m: 2-over-2 sash, folding shutters inside."""
    bl.sash(bm, WIN_W, 1.8, (2, 2), "frame", "sash", "glass", reveal=0.12)
    shutters(bm, WIN_W, 1.8)


def p_window_bed_open(bm):
    """The same, its lower sash pushed up and one shutter left half open."""
    bl.sash(bm, WIN_W, 1.8, (2, 2), "frame", "sash", "glass", reveal=0.12, raised=0.5)
    shutters(bm, WIN_W, 1.8)


def p_window_garden(bm):
    """The garden windows on the areaway, 1.1 x 1.5 m: 2-over-2 sash behind a cast-iron grille of bars with a
    scrolled top, on the stone's face."""
    bl.sash(bm, WIN_W, 1.5, (2, 2), "frame", "sash", "glass", reveal=0.12)
    z = bl.WALL + 0.04
    for k in range(7):
        x = -WIN_W / 2 + 0.05 + (WIN_W - 0.1) * k / 6
        R(bm, (x, -0.05, z), (x, 1.58, z), 0.011, "iron", segs=6)
        Cy(bm, 0.022, 0.05, (x, 1.58, z), "iron", segs=6)
    for y in (0.15, 0.8, 1.45):
        B(bm, (-WIN_W / 2 - 0.04, WIN_W / 2 + 0.04), (y - 0.015, y + 0.015), (z - 0.012, z + 0.012), "iron")
    for sx in (-1, 1):
        B(bm, (sx * (WIN_W / 2 + 0.04) - 0.02, sx * (WIN_W / 2 + 0.04) + 0.02), (-0.05, 1.6), (z - 0.06, z + 0.015), "iron")


def p_hood(bm):
    """A stone window hood over a front window: a projecting cornice on two console brackets either side of the
    opening's head (origin at the head's middle)."""
    w = WIN_W
    B(bm, (-w / 2 - 0.16, w / 2 + 0.16), (0.0, 0.26), (bl.WALL, bl.WALL + 0.07), "brownstone")       # the frieze
    B(bm, (-w / 2 - 0.24, w / 2 + 0.24), (0.26, 0.36), (bl.WALL, bl.WALL + 0.22), "brownstone")      # the crown
    B(bm, (-w / 2 - 0.26, w / 2 + 0.26), (0.36, 0.40), (bl.WALL, bl.WALL + 0.24), "brownstone")
    for sx in (-1, 1):
        x = sx * (w / 2 + 0.08)
        pts = [(0, 0.26), (0.2, 0.26), (0.2, 0.18), (0.08, 0.02), (0.06, -0.3), (0.0, -0.32)]
        bl.prism(bm, pts, -0.05, 0.05, "brownstone", f=lambda u, v, ww, x=x: (x + ww, v, bl.WALL + u))


def p_sill(bm):
    """A stone sill under a front window, proud of the face on two small brackets."""
    w = WIN_W
    B(bm, (-w / 2 - 0.12, w / 2 + 0.12), (-0.09, 0.0), (bl.WALL - 0.12, bl.WALL + 0.12), "brownstone")
    for sx in (-1, 1):
        x = sx * (w / 2 - 0.02)
        pts = [(0, -0.09), (0.1, -0.09), (0.03, -0.24), (0.0, -0.25)]
        bl.prism(bm, pts, -0.04, 0.04, "brownstone", f=lambda u, v, ww, x=x: (x + ww, v, bl.WALL + u))


def p_door_parlour(bm):
    """The parlour doorway, 1.3 x 3.25 m: deeply recessed double doors of oak under a round-headed fanlight, the
    stone filling the opening's top corners round the arch."""
    w, h = 1.3, 3.25
    r = w / 2
    spring = h - r
    zf = bl.WALL - 0.2
    for sx in (-1, 1):                                       # the spandrels: stone round the arch
        pts = [(sx * r, h)] + [(sx * r * math.cos(math.radians(a)), spring + r * math.sin(math.radians(a)))
                               for a in range(0, 91, 10)]
        bl.prism(bm, pts if sx < 0 else list(reversed(pts)), -bl.WALL, bl.WALL, "brownstone")
    arch_in = bl.arc(0, spring, r - 0.07, 0, 180, 18)
    arch_out = bl.arc(0, spring, r, 0, 180, 18)
    bl.band(bm, arch_in, arch_out, zf - 0.12, zf, "oak")                              # the arched frame
    B(bm, (-r, -r + 0.07), (0, spring), (zf - 0.12, zf), "oak")
    B(bm, (r - 0.07, r), (0, spring), (zf - 0.12, zf), "oak")
    B(bm, (-r, r), (spring - 0.1, spring), (zf - 0.12, zf), "oak")                    # the transom bar
    fan = [(0, spring)] + bl.arc(0, spring, r - 0.07, 0, 180, 18)
    bl.prism(bm, fan, zf - 0.065, zf - 0.055, "glass")
    for a in (30, 60, 90, 120, 150):                                                  # the fanlight's bars
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        R(bm, (0, spring, zf - 0.06), (c * (r - 0.07), spring + s * (r - 0.07), zf - 0.06), 0.012, "oak", segs=6)
    half = (w - 0.14) / 2
    bl.door_leaf(bm, -r + 0.07, -r + 0.07 + half, 0.02, spring - 0.1, zf - 0.11, zf - 0.05, "oak", panels=4)
    bl.door_leaf(bm, r - 0.07 - half, r - 0.07, 0.02, spring - 0.1, zf - 0.11, zf - 0.05, "oak", panels=4)
    B(bm, (-r, r), (0.0, 0.03), (zf - 0.12, bl.WALL), "brownstone")                  # the stone threshold


def p_door_hood(bm):
    """The doorway's hood: a heavy cornice on two tall console brackets either side (origin at the opening's top
    middle)."""
    w = 1.3
    B(bm, (-w / 2 - 0.28, w / 2 + 0.28), (0.0, 0.32), (bl.WALL, bl.WALL + 0.1), "brownstone")
    B(bm, (-w / 2 - 0.4, w / 2 + 0.4), (0.32, 0.46), (bl.WALL, bl.WALL + 0.36), "brownstone")
    B(bm, (-w / 2 - 0.42, w / 2 + 0.42), (0.46, 0.51), (bl.WALL, bl.WALL + 0.38), "brownstone")
    for sx in (-1, 1):
        x = sx * (w / 2 + 0.17)
        pts = [(0, 0.32), (0.34, 0.32), (0.34, 0.2), (0.16, 0.05), (0.1, -0.7), (0.16, -0.85), (0.0, -0.9)]
        bl.prism(bm, pts, -0.08, 0.08, "brownstone", f=lambda u, v, ww, x=x: (x + ww, v, bl.WALL + u))


def p_door_garden(bm):
    """The service door under the stoop, 0.9 x 2.1 m: a four-panel door with a glass upper part, the way coal,
    ice and groceries came in (New York had no alleys)."""
    bl.door_frame(bm, 0.9, 2.1, "frame")
    zf = bl.WALL - 0.1
    bl.door_leaf(bm, -0.4, 0.4, 0.02, 2.05, zf - 0.07, zf - 0.025, "frame", "glass", panels=2, glass_top=0.35)


def window_back(w, h, lites, doc, grille=False, open_=0.0):
    def build(bm):
        bl.sash(bm, w, h, lites, "frame", "sash", "glass", raised=open_)
        shutters(bm, w, h)
        if grille:
            z = bl.WALL + 0.03
            for k in range(6):
                x = -w / 2 + 0.06 + (w - 0.12) * k / 5
                R(bm, (x, 0.0, z), (x, h, z), 0.01, "iron", segs=6)
            for y in (0.2, h - 0.2):
                B(bm, (-w / 2, w / 2), (y - 0.015, y + 0.015), (z - 0.01, z + 0.01), "iron")
    build.__doc__ = doc
    return build


def p_door_back(bm):
    """The kitchen's door to the garden, 1 x 2.25 m: glass in its upper half over two panels."""
    bl.door_frame(bm, 1.0, 2.25, "frame")
    zf = bl.WALL - 0.1
    bl.door_leaf(bm, -0.45, 0.45, 0.02, 2.2, zf - 0.07, zf - 0.025, "frame", "glass", panels=2, glass_top=0.45)


# --------------------------------------------------------------------------- the stoop and the areaway
def step_top(z):
    """The stoop's tread height at z (out from the front)."""
    if z <= LAND:
        return PARLOUR
    i = min(RISERS - 1, int((STREET - z) / TREAD))
    return (i + 1) * RISE


def p_stoop(bm):
    """The brownstone stoop: thirteen risers from the walk to the parlour door's landing, each step its own stone
    between sloped cheek walls, the landing on a pier and the west cheek, the space under it open to the areaway
    for the service door."""
    x0, x1 = STOOP
    for i in range(RISERS - 1):
        z1 = STREET - i * TREAD
        z0 = z1 - TREAD
        top = (i + 1) * RISE
        B(bm, (x0 + CHEEK, x1 - CHEEK), (GARDEN, top - 0.05), (z0, z1), "brownstone")
        B(bm, (x0 + CHEEK, x1 - CHEEK), (top - 0.05, top), (z0, z1 + 0.035), "brownstone")   # the tread's nosing
    B(bm, (x0, x1), (PARLOUR - 0.25, PARLOUR), (0.0, LAND + 0.035), "brownstone")            # the landing
    for xa, xb in ((x0, x0 + CHEEK), (x1 - CHEEK, x1)):                                      # the cheek walls
        pts = [(STREET, GARDEN), (STREET, 0.32), (LAND, PARLOUR + 0.1), (LAND, GARDEN)]
        bl.prism(bm, pts, xa, xb, "brownstone", f=lambda u, v, w: (w, v, u))
    B(bm, (x0, x0 + CHEEK), (GARDEN, PARLOUR - 0.25), (0.0, LAND), "brownstone")           # west, under the landing
    B(bm, (x1 - CHEEK, x1), (GARDEN, PARLOUR - 0.25), (0.0, 0.16), "brownstone")            # the pier at the front
    B(bm, (x1 - CHEEK, x1), (PARLOUR - 0.25, PARLOUR + 0.1), (0.0, LAND), "brownstone")      # the landing's edge


def p_stoop_rails(bm):
    """The stoop's cast iron: a rail up each cheek wall from a newel post at the foot, round the landing's edge to
    the front, and the gate under the landing into the service door's vestibule."""
    x0, x1 = STOOP
    for x in (x0 + CHEEK / 2, x1 - CHEEK / 2):
        bl.rail(bm, (x, 0.32, STREET - 0.12), (x, PARLOUR + 0.1, LAND + 0.05), 0.85, "iron", baluster=0.1,
                newel=0.07)
        Lathe(bm, [(0.08, 0), (0.06, 0.2), (0.05, 1.0), (0.09, 1.08), (0.06, 1.2), (0.0, 1.32)],
              (x, 0.32, STREET - 0.12), "iron", segs=10)                              # the newel's turned post
    x = x1 - CHEEK / 2
    bl.rail(bm, (x, PARLOUR + 0.1, LAND + 0.05), (x, PARLOUR + 0.1, 0.05), 0.85, "iron", baluster=0.1)
    # the gate under the landing, in the east cheek's opening, shut
    g0, g1 = 0.18, LAND - 0.02
    B(bm, (x1 - 0.05, x1 - 0.02), (GARDEN + 0.05, GARDEN + 0.09), (g0, g1), "iron")
    B(bm, (x1 - 0.05, x1 - 0.02), (1.6, 1.64), (g0, g1), "iron")
    for k in range(8):
        z = g0 + 0.04 + (g1 - g0 - 0.08) * k / 7
        R(bm, (x1 - 0.035, GARDEN + 0.05, z), (x1 - 0.035, 1.75, z), 0.01, "iron", segs=6)


def p_areaway_walls(bm):
    """The areaway's walls: a brownstone curb wall along the street line holding up the walk (cut down to the walk
    at the gate), and the retaining wall on the vacant lot's side."""
    x0 = STOOP[1]
    gate = (2.0, 2.9)
    B(bm, (x0, gate[0]), (GARDEN, 0.3), (STREET - 0.35, STREET), "brownstone")
    B(bm, (gate[0], gate[1]), (GARDEN, 0.0), (STREET - 0.35, STREET), "brownstone")
    B(bm, (gate[1], W), (GARDEN, 0.3), (STREET - 0.35, STREET), "brownstone")
    B(bm, (W - 0.3, W), (GARDEN, 0.15), (0.0, STREET - 0.35), "brownstone")


def p_areaway_steps(bm):
    """Four stone steps from the gate down to the areaway's floor, along the stoop's side."""
    gate = (2.0, 2.9)
    n = 4
    r_ = (0.0 - GARDEN) / n
    for i in range(n - 1):
        top = -(i + 1) * r_
        z1 = STREET - 0.35 - i * 0.28
        B(bm, gate, (GARDEN, top), (z1 - 0.28, z1), "brownstone")


def p_areaway_fence(bm):
    """The areaway's cast-iron fence: spear-topped pickets on the curb wall and the side wall, and its gate, left
    standing a little open."""
    gate = (2.0, 2.9)
    z = STREET - 0.17
    def pickets(a, b):
        bl.rail(bm, a, b, 0.95, "iron", baluster=0.12, r_top=0.018, r_bal=0.011, bottom=0.04)
    pickets((gate[1], 0.3, z), (W - 0.15, 0.3, z))
    pickets((W - 0.15, 0.15, z), (W - 0.15, 0.15, 0.05))
    pickets((STOOP[1], 0.3, z), (gate[0], 0.3, z))
    before = set(bm.verts)
    bl.rail(bm, (gate[0] + 0.03, 0.02, z), (gate[1] - 0.03, 0.02, z), 0.95, "iron", baluster=0.12, r_top=0.018,
            r_bal=0.011, bottom=0.06)
    ang = math.radians(-25)                                    # swung in about its hinge at the stoop's side
    hx = gate[0] + 0.03
    for v in [v for v in bm.verts if v not in before]:
        x, y, zz = v.co.x, v.co.z, -v.co.y
        dx, dz = x - hx, zz - z
        v.co = kitlib.V((hx + dx * math.cos(ang) - dz * math.sin(ang), y, z + dx * math.sin(ang) + dz * math.cos(ang)))


# --------------------------------------------------------------------------- the frame inside
def p_floor_garden(bm):
    """The garden floor: boards on sleepers over a concrete slab, at the areaway's level."""
    B(bm, (0.0, W - T), (GARDEN - 0.15, GARDEN - 0.05), (REAR + T, -T), "concrete")
    bl.deck(bm, 0.0, W - T, REAR + T, -T, GARDEN, "boards", None, along="x")


def p_floor_parlour(bm):
    """The parlour floor: boards on joists spanning from the tavern's wall to the side wall, the garden stair's
    well cut out."""
    bl.deck(bm, 0.0, W - T, REAR + T, -T, PARLOUR, "boards", "joist",
            holes=[(0.0, STAIR[1] + 0.05, FLIGHT_G[1] - 0.05, FLIGHT_G[0])], along="x")


def p_floor_bed(bm):
    """The bedroom floor: the well over the upper flight cut out."""
    bl.deck(bm, 0.0, W - T, REAR + T, -T, BED, "boards", "joist",
            holes=[(0.0, STAIR[1] + 0.05, FLIGHT_P[1] - 0.05, -4.5)], along="x")


def p_roof(bm):
    """The flat roof: tar on boards on joists falling to the back, the scuttle over the hall with its hatch
    propped shut, the leader's outlet at the back."""
    sc = SCUTTLE
    bl.deck(bm, 0.0, W - T, REAR + T, -T, ROOF, "tar", "joist", holes=[sc], along="x", boards=0.9)
    B(bm, (sc[0] - 0.08, sc[1] + 0.08), (ROOF, ROOF + 0.3), (sc[2] - 0.08, sc[3] + 0.08), "cornice")
    B(bm, (sc[0] - 0.12, sc[1] + 0.12), (ROOF + 0.3, ROOF + 0.36), (sc[2] - 0.12, sc[3] + 0.12), "cornice")


def p_stair(bm):
    """The side-hall stair against the tavern's wall: seventeen risers from the garden hall to the parlour floor,
    under the main flight of twenty-five to the bedrooms, a walnut rail on turned balusters and a newel at the
    foot, and the ladder up to the roof's scuttle."""
    x0, x1 = STAIR
    bl.stair(bm, x0, x1, GARDEN, PARLOUR, FLIGHT_G[0], FLIGHT_G[1], 17, "boards", "frame", "frame")
    bl.stair(bm, x0, x1, PARLOUR, BED, FLIGHT_P[0], FLIGHT_P[1], 25, "boards", "frame", "frame")
    bl.rail(bm, (x1, PARLOUR, FLIGHT_P[0]), (x1, BED, FLIGHT_P[1]), 0.9, "oak", baluster=0.1, newel=0.08)
    bl.rail(bm, (x1, GARDEN, FLIGHT_G[0]), (x1, PARLOUR, FLIGHT_G[1]), 0.9, "oak", baluster=0.25, newel=0.05)
    bl.rail(bm, (x1, BED, FLIGHT_P[1] - 0.05), (x1, BED, -4.5), 0.9, "oak", baluster=0.1)
    Lathe(bm, [(0.12, 0), (0.1, 0.15), (0.07, 0.25), (0.07, 0.95), (0.11, 1.05), (0.06, 1.15), (0.0, 1.2)],
          (x1, PARLOUR, FLIGHT_P[0] + 0.1), "oak", segs=12)                           # the newel at the foot
    sc = SCUTTLE
    zl = (sc[2] + sc[3]) / 2
    for x in (sc[0] + 0.15, sc[1] - 0.15):                                             # the ladder to the roof
        B(bm, (x - 0.025, x + 0.025), (BED, ROOF + 0.3), (zl + 0.3, zl + 0.36), "joist")
    for k in range(1, 11):
        R(bm, (sc[0] + 0.15, BED + k * 0.28, zl + 0.33), (sc[1] - 0.15, BED + k * 0.28, zl + 0.33), 0.016, "joist", segs=6)


def partitions(y0, y1, doors, divider, doc):
    """A storey's partitions, lath and plaster on studs: the hall's along x = HALL with door openings
    [(z0, z1)], and the divider between front and back rooms at z `divider[0]` with its opening."""
    def build(bm):
        h = y1 - y0
        top = y0 + h - 0.26
        z_a, z_b = REAR + T, -T
        cuts = sorted(doors)
        edges = [z_a] + [c for d in cuts for c in (d[0], d[1])] + [z_b]
        for k in range(0, len(edges), 2):
            if edges[k + 1] - edges[k] > 0.05:
                B(bm, (HALL, HALL + 0.1), (y0, top), (edges[k], edges[k + 1]), "plaster")
        for d in cuts:
            B(bm, (HALL, HALL + 0.1), (y0 + 2.3, top), d, "plaster")                      # over the doors
            for z, dz in ((d[0], 0.06), (d[1], -0.06)):                                  # the door's casings
                B(bm, (HALL - 0.02, HALL + 0.12), (y0, y0 + 2.3), sorted((z, z + dz)), "frame")
        zc, (o0, o1) = divider
        B(bm, (HALL + 0.1, o0), (y0, top), (zc - 0.06, zc + 0.06), "plaster")
        B(bm, (o1, W - T), (y0, top), (zc - 0.06, zc + 0.06), "plaster")
        B(bm, (o0, o1), (y0 + (2.9 if h > 4 else 2.2), top), (zc - 0.06, zc + 0.06), "plaster")
        B(bm, (HALL, W - T), (top - 0.12, top), (-T - 0.03, -T), "frame")                  # a picture rail's worth
    build.__doc__ = doc
    return build


def p_chimney(bm):
    """The chimney breasts on the side wall, front and back rooms of every storey, each with its firebox, and their
    stacks up through the roof with clay pots: a fireplace in every room."""
    xf = W - T
    for zc in (-3.0, -9.3):
        for y0, y1 in ((GARDEN, PARLOUR - 0.26), (PARLOUR, BED - 0.26), (BED, ROOF - 0.26)):
            B(bm, (xf - 0.4, xf), (y0, y1), (zc - 0.8, zc + 0.8), "plaster")
            big = y0 == GARDEN and zc < -6
            fw, fh = (1.0, 1.05) if big else (0.62, 0.72)
            B(bm, (xf - 0.405, xf - 0.1), (y0, y0 + fh), (zc - fw / 2, zc + fw / 2), "black")
        bl.brick_faces(bm, xf - 0.75, xf, ROOF, ROOF + 1.9, zc - 0.55, zc + 0.55, "brick", "mortar", seed=int(-zc * 7),
                       mats=["brick", "brick_b"])
        B(bm, (xf - 0.8, xf + 0.05), (ROOF + 1.9, ROOF + 1.98), (zc - 0.6, zc + 0.6), "brownstone")
        for k in range(3):
            Cy(bm, 0.09, 0.4, (xf - 0.38, ROOF + 1.98, zc - 0.32 + k * 0.32), "brick", segs=10, r2=0.075)


def p_mantel_parlour(bm):
    """A parlour's marble mantel round its firebox: arched opening, pilasters, a shelf (origin at the breast's face,
    on the floor, facing out into the room)."""
    w, h = 1.5, 1.2
    B(bm, (-w / 2, -w / 2 + 0.2), (0.0, h - 0.12), (0.0, 0.06), "marble")
    B(bm, (w / 2 - 0.2, w / 2), (0.0, h - 0.12), (0.0, 0.06), "marble")
    B(bm, (-w / 2 + 0.2, w / 2 - 0.2), (0.75, h - 0.12), (0.0, 0.06), "marble")
    B(bm, (-w / 2 - 0.05, w / 2 + 0.05), (h - 0.12, h), (0.0, 0.24), "marble")
    B(bm, (-0.42, 0.42), (0.0, 0.02), (0.0, 0.45), "marble")                         # the hearth


def p_mantel_bed(bm):
    """A bedroom's plain wooden mantel, painted."""
    w, h = 1.2, 1.15
    B(bm, (-w / 2, -w / 2 + 0.16), (0.0, h - 0.08), (0.0, 0.04), "shutter")
    B(bm, (w / 2 - 0.16, w / 2), (0.0, h - 0.08), (0.0, 0.04), "shutter")
    B(bm, (-w / 2 + 0.16, w / 2 - 0.16), (0.74, h - 0.08), (0.0, 0.04), "shutter")
    B(bm, (-w / 2 - 0.04, w / 2 + 0.04), (h - 0.08, h), (0.0, 0.18), "shutter")
    B(bm, (-0.36, 0.36), (0.0, 0.02), (0.0, 0.4), "brownstone")


# --------------------------------------------------------------------------- the garden
def p_yard_walls(bm):
    """The garden's retaining walls of rubble with a concrete coping, holding up the tavern's yard, the vacant lot
    and the alley round the garden sunk to the house's garden level; the steps up to the alley gate."""
    lo = GARDEN - 0.3
    B(bm, (0.0, 0.3), (lo, -0.05), (YARD_END, TAVERN_BACK), "rubble")
    B(bm, (-0.02, 0.32), (-0.05, 0.05), (YARD_END, TAVERN_BACK), "concrete")
    B(bm, (W - 0.3, W), (lo, 0.0), (YARD_END + 0.3, REAR), "rubble")
    B(bm, (W - 0.32, W), (0.0, 0.1), (YARD_END + 0.3, REAR), "concrete")
    gate = (2.4, 3.4)
    for xa, xb in ((0.3, gate[0]), (gate[1], W - 0.3)):
        B(bm, (xa, xb), (lo, 0.0), (YARD_END, YARD_END + 0.3), "rubble")
        B(bm, (xa, xb), (0.0, 0.1), (YARD_END - 0.02, YARD_END + 0.32), "concrete")
    B(bm, gate, (lo, 0.0), (YARD_END, YARD_END + 0.3), "rubble")
    n = 4
    r_ = (0.0 - GARDEN) / n
    for i in range(n - 1):
        top = -(i + 1) * r_
        za = YARD_END + 0.3 + i * 0.28
        B(bm, gate, (GARDEN, top), (za, za + 0.28), "concrete")


def p_yard_fence(bm):
    """The garden's board fence on its walls, 1.8 m over the higher ground: posts, rails and boards, and the gate
    to the alley on strap hinges."""
    gate = (2.4, 3.4)
    # (axis, fixed, a, b, base y)
    runs = [("z", 0.15, YARD_END + 0.15, TAVERN_BACK, 0.05), ("z", W - 0.15, YARD_END + 0.15, REAR, 0.1),
            ("x", YARD_END + 0.15, 0.15, gate[0], 0.1), ("x", YARD_END + 0.15, gate[1], W - 0.15, 0.1)]
    for axis, f, a, b, y in runs:
        L = abs(b - a)
        n = max(1, round(L / 2.4))
        for k in range(n + 1):
            p = a + (b - a) * k / n
            if axis == "z":
                B(bm, (f - 0.045, f + 0.045), (y, y + 1.85), (p - 0.045, p + 0.045), "fence")
            else:
                B(bm, (p - 0.045, p + 0.045), (y, y + 1.85), (f - 0.045, f + 0.045), "fence")
        lo_, hi_ = sorted((a, b))
        for ry in (y + 0.3, y + 1.5):
            if axis == "z":
                B(bm, (f + 0.045, f + 0.085), (ry - 0.045, ry + 0.045), (lo_, hi_), "fence")
            else:
                B(bm, (lo_, hi_), (ry - 0.045, ry + 0.045), (f + 0.045, f + 0.085), "fence")
        nb = max(1, round((hi_ - lo_) / 0.15))
        for k in range(nb):
            p0 = lo_ + (hi_ - lo_) * k / nb + 0.003
            p1 = lo_ + (hi_ - lo_) * (k + 1) / nb - 0.003
            if axis == "z":
                B(bm, (f + 0.085, f + 0.105), (y + 0.02, y + 1.8), (p0, p1), "fence")
            else:
                B(bm, (p0, p1), (y + 0.02, y + 1.8), (f + 0.085, f + 0.105), "fence")
    bl.plank_door(bm, gate[0] + 0.03, gate[1] - 0.03, 0.03, 1.8, YARD_END + 0.12, YARD_END + 0.15, "fence", "iron")


# --------------------------------------------------------------------------- the household's furniture (loose)
def p_bed(bm):
    """A double bed: a painted iron bedstead, head and foot rails of spindles, a mattress, a quilt hanging over its
    sides and two pillows (origin at its bottom middle; its head toward -z)."""
    w, ln = 1.37, 1.95
    x0, x1, z0, z1 = -w / 2, w / 2, -ln / 2, ln / 2
    for z, top in ((z0, 1.25), (z1, 0.95)):
        for x in (x0, x1):
            R(bm, (x, 0.0, z), (x, top, z), 0.02, "iron", segs=8)
        R(bm, (x0, top - 0.02, z), (x1, top - 0.02, z), 0.016, "iron", segs=8)
        R(bm, (x0, 0.4, z), (x1, 0.4, z), 0.012, "iron", segs=6)
        for k in range(1, 9):
            x = x0 + (x1 - x0) * k / 9
            R(bm, (x, 0.4, z), (x, top - 0.02, z), 0.008, "iron", segs=5)
    for x in (x0, x1):
        R(bm, (x, 0.32, z0), (x, 0.32, z1), 0.015, "iron", segs=6)
    B(bm, (x0 + 0.02, x1 - 0.02), (0.32, 0.55), (z0 + 0.03, z1 - 0.03), "linen")
    B(bm, (x0 - 0.01, x1 + 0.01), (0.55, 0.6), (z0 + 0.45, z1 - 0.01), "quilt")
    for x, s in ((x0 - 0.01, -1), (x1 + 0.01, 1)):
        B(bm, (x, x + s * 0.015), (0.36, 0.6), (z0 + 0.45, z1 - 0.01), "quilt")
    for x in (-0.33, 0.33):
        Bc(bm, (0.55, 0.12, 0.35), (x, 0.62, z0 + 0.25), "linen")


def p_dresser(bm):
    """A dresser of three drawers with brass knobs on short feet, a swing mirror on uprights at its back (origin at
    its bottom middle; its front to +z)."""
    w, d, h = 1.0, 0.48, 0.85
    B(bm, (-w / 2, w / 2), (0.06, h), (-d / 2, d / 2), "oak")
    B(bm, (-w / 2 - 0.02, w / 2 + 0.02), (h, h + 0.03), (-d / 2 - 0.01, d / 2 + 0.02), "oak")
    for x in (-w / 2 + 0.04, w / 2 - 0.04):
        for z in (-d / 2 + 0.04, d / 2 - 0.04):
            B(bm, (x - 0.03, x + 0.03), (0.0, 0.06), (z - 0.03, z + 0.03), "oak")
    for k in range(3):
        y0 = 0.1 + k * 0.245
        B(bm, (-w / 2 + 0.03, w / 2 - 0.03), (y0, y0 + 0.225), (d / 2, d / 2 + 0.012), "oak")
        for x in (-0.25, 0.25):
            Cz(bm, 0.018, 0.03, (x, y0 + 0.11, d / 2 + 0.027), "brass", segs=8)
    for x in (-0.4, 0.4):
        B(bm, (x - 0.025, x + 0.025), (h + 0.03, h + 0.75), (-d / 2 + 0.04, -d / 2 + 0.09), "oak")
    B(bm, (-0.36, 0.36), (h + 0.12, h + 0.72), (-d / 2 + 0.05, -d / 2 + 0.07), "oak")
    B(bm, (-0.32, 0.32), (h + 0.16, h + 0.68), (-d / 2 + 0.07, -d / 2 + 0.075), "mirror")


def p_armchair(bm):
    """An upholstered armchair on short turned legs (origin at its bottom middle; it faces +z)."""
    w, d = 0.8, 0.8
    for x in (-w / 2 + 0.06, w / 2 - 0.06):
        for z in (-d / 2 + 0.06, d / 2 - 0.06):
            Cy(bm, 0.025, 0.14, (x, 0.0, z), "oak", segs=8, r2=0.02)
    B(bm, (-w / 2, w / 2), (0.14, 0.42), (-d / 2, d / 2), "upholstery")
    B(bm, (-w / 2 + 0.14, w / 2 - 0.14), (0.42, 0.5), (-d / 2 + 0.16, d / 2 - 0.02), "upholstery")
    B(bm, (-w / 2, w / 2), (0.42, 0.98), (-d / 2, -d / 2 + 0.18), "upholstery")
    for x in (-w / 2, w / 2 - 0.14):
        B(bm, (x, x + 0.14), (0.42, 0.66), (-d / 2 + 0.18, d / 2), "upholstery")


SINK = {"cold": (0.22, 0.95, -0.255), "hot": (0.38, 0.95, -0.255), "drain": (0.3, 0.45, -0.255)}
BATH = (-10.2, (1.0, 1.7))     # the bathroom's partition across the hall's end on the bedroom floor (z) and its door


def p_sink_kitchen(bm):
    """A wall-hung kitchen sink in enamelled cast iron: a deep bowl and a ribbed drainboard in one piece, a high
    back with two faucets through it, two front legs, the trap from the bowl back into the wall (origin at its
    bottom middle; its back against the wall, -z)."""
    w, d, rim, deep = 1.2, 0.55, 0.9, 0.2
    x0, x1, z0, z1 = -w / 2, w / 2, -d / 2, d / 2
    zb = z0 + 0.06                                          # the back's face
    B(bm, (0.0, x1), (rim - deep - 0.03, rim - deep), (zb, z1), "enamel")             # the bowl
    for xa, xb in ((0.0, 0.03), (x1 - 0.03, x1)):
        B(bm, (xa, xb), (rim - deep - 0.03, rim), (zb, z1), "enamel")
    B(bm, (0.03, x1 - 0.03), (rim - deep - 0.03, rim), (z1 - 0.03, z1), "enamel")
    B(bm, (x0, 0.0), (rim - 0.05, rim - 0.03), (zb, z1), "enamel")                     # the drainboard
    B(bm, (x0, x0 + 0.03), (rim - 0.05, rim), (zb, z1), "enamel")
    B(bm, (x0 + 0.03, 0.0), (rim - 0.05, rim), (z1 - 0.03, z1), "enamel")
    for k in range(7):
        x = x0 + 0.08 + k * 0.07
        B(bm, (x - 0.008, x + 0.008), (rim - 0.03, rim - 0.022), (zb + 0.04, z1 - 0.06), "enamel")
    B(bm, (x0, x1), (rim - deep - 0.03, rim + 0.32), (z0, zb), "enamel")              # the high back
    for x in (SINK["cold"][0], SINK["hot"][0]):                                        # the faucets
        R(bm, (x, rim + 0.18, zb), (x, rim + 0.18, zb + 0.14), 0.012, "steel", segs=6)
        R(bm, (x, rim + 0.18, zb + 0.14), (x, rim + 0.1, zb + 0.16), 0.01, "steel", segs=6)
        B(bm, (x - 0.04, x + 0.04), (rim + 0.22, rim + 0.24), (zb + 0.01, zb + 0.03), "steel")
    for x in (x0 + 0.05, x1 - 0.05):                                                   # the legs
        Cy(bm, 0.018, rim - deep - 0.03, (x, 0.0, z1 - 0.06), "steel", segs=8)
    xd = SINK["drain"][0]
    R(bm, (xd, rim - deep - 0.03, 0.02), (xd, 0.5, 0.02), 0.02, "steel", segs=8)        # the trap, to the wall
    R(bm, (xd, 0.5, 0.02), (xd, 0.42, 0.02), 0.02, "steel", segs=8)
    R(bm, (xd, 0.42, 0.02), (xd, 0.42, -0.04), 0.02, "steel", segs=8)
    R(bm, (xd, 0.42, -0.04), (xd, 0.45, z0 + 0.02), 0.02, "steel", segs=8)


def p_bath_closet(bm):
    """The bathroom at the hall's end on the bedroom floor, under the hall's back window: its partition across the
    hall and the doorway in it (the water closet stands against the tavern's wall)."""
    zc, door = BATH
    bl.partition(bm, "x", zc, 0.0, HALL + 0.05, BED, ROOF - 0.26, doors=[door], m="plaster", m_trim="frame")


RANGE_GAS = (0.25, 0.2, -0.32)          # the range's gas inlet, low at its back


def p_kitchen_range(bm):
    """A four-burner gas range in white enamel on legs: oven door and broiler drawer, burners under cast-iron
    grates, the backguard with its clock and the knobs along the front (origin at its bottom middle; it faces +z,
    its gas inlet low at the back)."""
    w, d = 0.76, 0.64
    for x in (-w / 2 + 0.04, w / 2 - 0.04):
        for z in (-d / 2 + 0.04, d / 2 - 0.04):
            Cy(bm, 0.02, 0.12, (x, 0.0, z), "black", segs=6)
    B(bm, (-w / 2, w / 2), (0.12, 0.9), (-d / 2, d / 2), "enamel")
    B(bm, (-w / 2 + 0.04, w / 2 - 0.04), (0.2, 0.6), (d / 2, d / 2 + 0.02), "enamel")
    B(bm, (-w / 2 + 0.1, w / 2 - 0.1), (0.56, 0.58), (d / 2 + 0.02, d / 2 + 0.05), "steel")
    B(bm, (-w / 2 + 0.04, w / 2 - 0.04), (0.63, 0.73), (d / 2, d / 2 + 0.02), "enamel")
    for k in range(4):
        Cz(bm, 0.018, 0.03, (-0.27 + 0.18 * k, 0.8, d / 2 + 0.015), "black", segs=8)
    for x in (-0.19, 0.19):
        for z in (-0.15, 0.15):
            Cy(bm, 0.08, 0.02, (x, 0.9, z), "black", segs=12)
            R(bm, (x - 0.11, 0.935, z), (x + 0.11, 0.935, z), 0.008, "black", segs=4)
            R(bm, (x, 0.935, z - 0.11), (x, 0.935, z + 0.11), 0.008, "black", segs=4)
    B(bm, (-w / 2, w / 2), (0.9, 1.15), (-d / 2, -d / 2 + 0.06), "enamel")
    B(bm, (-0.08, 0.08), (0.96, 1.1), (-d / 2 + 0.06, -d / 2 + 0.065), "black")
    R(bm, (RANGE_GAS[0], RANGE_GAS[1], RANGE_GAS[2]), (RANGE_GAS[0], RANGE_GAS[1], RANGE_GAS[2] + 0.06), 0.012, "steel", segs=6)


# =========================================================================== parts
BUILDING = {"recenter": True, "keep_origin": True, "bevel": 0}
OPENING = {"recenter": True, "keep_origin": True, "bevel": 0}
PARTS = [
    ("front_garden", "Front, garden storey", "front", p_front_garden, BUILDING),
    ("front_parlour", "Front, parlour storey", "front", p_front_parlour, BUILDING),
    ("front_bed", "Front, bedroom storey", "front", p_front_bed, BUILDING),
    ("cornice", "Cornice", "front", p_cornice, BUILDING),
    ("door_parlour", "Parlour doorway", "openings", p_door_parlour, OPENING),
    ("door_hood", "Doorway hood", "openings", p_door_hood, OPENING),
    ("door_garden", "Service door", "openings", p_door_garden, OPENING),
    ("window_parlour", "Parlour window, 2-over-2", "openings", p_window_parlour, OPENING),
    ("window_bed", "Bedroom window, 2-over-2", "openings", p_window_bed, OPENING),
    ("window_bed_open", "Bedroom window, left open", "openings", p_window_bed_open, OPENING),
    ("window_garden", "Garden window and grille", "openings", p_window_garden, OPENING),
    ("hood", "Window hood", "openings", p_hood, OPENING),
    ("sill", "Window sill", "openings", p_sill, OPENING),
    ("window_back_garden", "Back window, garden", "openings",
     window_back(1.0, 1.575, (2, 2), "The kitchen's back windows on the garden, 2-over-2 behind iron bars.", grille=True),
     OPENING),
    ("window_back_parlour", "Back window, parlour", "openings",
     window_back(1.5, 2.325, (6, 6), "The back parlour's wide windows on the garden, 6-over-6.", open_=0.0), OPENING),
    ("window_back_bed", "Back window, bedroom", "openings",
     window_back(1.0, 1.725, (2, 2), "The back bedrooms' 2-over-2 sash."), OPENING),
    ("door_kitchen", "Kitchen door", "openings", p_door_back, OPENING),
    ("stoop", "Stoop", "stoop", p_stoop, BUILDING),
    ("stoop_rails", "Stoop rails and gate", "stoop", p_stoop_rails, BUILDING),
    ("areaway_walls", "Areaway walls", "areaway", p_areaway_walls, BUILDING),
    ("areaway_steps", "Areaway steps", "areaway", p_areaway_steps, BUILDING),
    ("areaway_fence", "Areaway fence and gate", "areaway", p_areaway_fence, BUILDING),
    ("floor_garden", "Garden floor", "frame", p_floor_garden, BUILDING),
    ("floor_parlour", "Parlour floor", "frame", p_floor_parlour, BUILDING),
    ("floor_bed", "Bedroom floor", "frame", p_floor_bed, BUILDING),
    ("roof_deck", "Roof", "frame", p_roof, BUILDING),
    ("stair", "Hall stair", "frame", p_stair, BUILDING),
    ("partitions_garden", "Partitions, garden", "frame",
     partitions(GARDEN, PARLOUR, [(-2.6, -1.7), (-11.0, -10.1)], (-6.244, (3.2, 4.2)),
                "The garden storey's partitions: the hall, the dining room at the front, the kitchen at the back."),
     BUILDING),
    ("partitions_parlour", "Partitions, parlour", "frame",
     partitions(PARLOUR, BED, [(-1.6, -0.6)], (-6.244, (2.5, 5.2)),
                "The parlour floor's: the hall, and the wide opening between the front and back parlours."),
     BUILDING),
    ("partitions_bed", "Partitions, bedrooms", "frame",
     partitions(BED, ROOF, [(-3.4, -2.5), (-9.6, -8.7)], (-6.244, (2.4, 3.3)),
                "The bedroom floor's: the hall, a front and a back bedroom."),
     BUILDING),
    ("chimney", "Chimney breasts and stacks", "frame", p_chimney, BUILDING),
    ("mantel_parlour", "Parlour mantel", "frame", p_mantel_parlour, {"recenter": True, "keep_origin": True, "bevel": 0}),
    ("mantel_bed", "Bedroom mantel", "frame", p_mantel_bed, {"recenter": True, "keep_origin": True, "bevel": 0}),
    ("yard_walls", "Garden walls and steps", "yard", p_yard_walls, BUILDING),
    ("yard_fence", "Garden fence and gate", "yard", p_yard_fence, BUILDING),
    ("bed", "Double bed", "furniture", p_bed, {"recenter": True, "bevel": 0}),
    ("dresser", "Dresser", "furniture", p_dresser, {"recenter": True, "bevel": 0}),
    ("armchair", "Armchair", "furniture", p_armchair, {"recenter": True, "bevel": 0}),
    ("sink_kitchen", "Kitchen sink", "furniture", p_sink_kitchen,
     {"recenter": True, "bevel": 0, "meta": {"ports": {k: list(v) for k, v in SINK.items()}}}),
    ("bath_closet", "Bathroom partition", "frame", p_bath_closet, BUILDING),
    ("kitchen_range", "Gas range", "furniture", p_kitchen_range,
     {"recenter": True, "bevel": 0, "meta": {"ports": {"gas": list(RANGE_GAS)}}}),
]

if __name__ == "__main__":
    MATERIALS["brick"] = mat((1, 1, 1), rough=1.0, tile=0.5, **tx.make_brick(TEX, "brick", [(0.50, 0.22, 0.15)])[0])
    MATERIALS["brick_b"] = mat((1, 1, 1), rough=1.0, tile=0.5, **tx.make_brick(TEX, "brick_b", [(0.44, 0.19, 0.12)], seed=47)[0])
    MATERIALS["mortar"] = mat((1, 1, 1), rough=1.0, tile=0.5, **flat(tx.make_mortar(TEX)))
    run("rowhouse", "Rowhouse", MATERIALS, PARTS, fmt="gltf", uv="cube", image_format="JPEG", crease=50,
        extra={"looks": LOOKS,
               "frames": {"building": "origin at the front's west corner (against the tavern's wall) on the walk; x "
                                      "along the front, z out of the front (the house runs to -z), y up; place at "
                                      "that corner",
                          "opening": "origin at the opening's bottom middle on the wall's centre line, +z out of the "
                                     "wall (a hood: at its top middle); place at the opening",
                          "mantel": "origin on the floor at the chimney breast's face, +z out into the room",
                          "size": [W, TOP, round(D, 3)]}})
