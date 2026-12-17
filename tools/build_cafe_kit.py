"""Build the café kit with Blender's Python module (pip install bpy).

Run:  python3 tools/build_cafe_kit.py            (--no-thumbs to skip renders, --only <part> ... for some)
Writes site/kit/cafe/: <part>.gltf + .bin per part, the shared tiling textures in textures/, thumbs/ and kit.json.

A pre-war corner café in an abandoned downtown: the ground floor of a five-storey brick building (25 x 70 ft),
cut away like a dollhouse, with the cellar below. Everything in it is there for a job (DESIGN.md §9, "Functional
placement"): tools/data/cafe_corner.json places it and tools/place.py lays it out, so this script only
makes the parts. Parts carry what the layout needs to know about them in kit.json:
  - ports [x, y, z]: where a service connects (a sink's cold, hot and drain; an espresso machine's water, drain
    and power), in the part's own frame (metres, Y up, front +Z);
  - surfaces [x0, x1, z0, z1, y]: tops and shelves that things stand on;
  - mount: the height above the floor a wall-hung part's pivot sits at once installed (sinks, signs, grab bars).
Room shells (floor, walls, storefront, partitions, ceiling, cellar, doors) are modelled in the place's own frame and
carry pivot_at, the spot they sit at. Frame: x east along the avenue from the side wall's inner face, y up from the
road, z south: the storefront glass is at z = 0 and the room runs to z = -21.34.

Looks: Lit (as built), Power off (every lamp, sign and screen dark), and X-ray (the shell turns to glass, so the
cellar, the pipes in the walls and the runs under the floor show), with and without power.
"""
import math
import random
import tempfile

import textures as tx
from kitlib import Matrix, Vector, box, cyl, lathe, loft, lump, mat, path_tube, ring, ring_pts, rod, run, rz

TEX = tempfile.mkdtemp(prefix="cafe_tex_")

# --------------------------------------------------------------------------- the plan (metres, three.js axes)
W, D = 7.62, 21.34                  # inner faces: side wall x = 0, party wall x = W; storefront z = 0, rear z = -D
FL, CEIL, TOP = 0.165, 4.125, 4.42   # café floor, tin ceiling, where the cutaway stops
CELLAR = -2.55                       # cellar floor
SIDE_T = PARTY_T = REAR_T = 0.33     # 13 in brick walls
WIN_Z, WIN_W, SILL, HEAD = (-2.5, -5.5, -8.5), 1.4, 1.015, 3.4   # side-street windows
DOOR_X = (4.5, 5.4)                  # front door opening
FRONT_Z = (-12.68, -12.8)            # toilet block front wall and the back-of-house partition (faces)
TA_X = (2.94, 3.06)                  # toilet A's west wall
CHASE_X = (5.18, 5.48)               # wet wall between the toilets: building stack and the riser to the flats
BACK_Z = (-15.24, -15.36)            # toilet block back wall
DOOR_A, DOOR_B, DOOR_STAFF = (4.15, 5.06), (5.62, 6.53), (1.0, 1.91)
STAIR_X, STAIR_Z = (2.4, 3.3), (-18.0, -D)
JOIST_TOP, JOIST_BOT = FL - 0.05, FL - 0.05 - 0.254
GIRDER_X, GIRDER_BOT = 3.81, JOIST_BOT - 0.2
COLUMN_Z = (-4.0, -8.5, -13.0, -17.0)
CHUTE_Z = (-16.2, -17.4)             # sidewalk cellar doors on the side street, and the opening below them

# --------------------------------------------------------------------------- materials
def flat(tex):
    """Drops a texture set's normal map where the relief is too faint to see on a phone (saves kit size)."""
    return {k: v for k, v in tex.items() if k != "normal_tex"}


def _plaster(name, paint, stain=0.0, mould=0.0, seed=101):
    return flat(tx.make_plaster(TEX, name, seed=seed, paint=paint, stain=stain, mould=mould))


PLASTER_WHITE = _plaster("plaster_white", (0.86, 0.86, 0.83), seed=103)


MATERIALS = {
    # tiling, at their real sizes (tile = metres per texture repeat)
    "hex":          mat((1, 1, 1), rough=1.0, tile=0.176, **tx.make_hex_mosaic(TEX)),
    "tin":          mat((1, 1, 1), metal=0.55, rough=1.0, tile=0.61, cull=True, **tx.make_tin_ceiling(TEX)),
    "ceiling":      mat((1, 1, 1), rough=1.0, tile=2.0, cull=True, **PLASTER_WHITE),   # same images, one-sided
    "subway":       mat((1, 1, 1), rough=1.0, tile=0.3048, **tx.make_subway(TEX)),
    "brick":        mat((1, 1, 1), rough=1.0, tile=0.4064, **tx.make_brick_wall(TEX)),
    "plaster":      mat((1, 1, 1), rough=1.0, tile=2.0, **_plaster("plaster", (0.78, 0.72, 0.60))),
    "plaster_white": mat((1, 1, 1), rough=1.0, tile=2.0, **PLASTER_WHITE),
    "plaster_stained": mat((1, 1, 1), rough=1.0, tile=2.0, **_plaster("plaster_stained", (0.74, 0.70, 0.60), stain=0.7, mould=0.25, seed=105)),
    "plaster_ruined": mat((1, 1, 1), rough=1.0, tile=2.0, **_plaster("plaster_ruined", (0.62, 0.58, 0.50), stain=1.0, mould=0.9, seed=109)),
    "wood":         mat((1, 1, 1), rough=1.0, tile=0.8, **tx.make_wood(TEX, "wood", tint=(0.30, 0.16, 0.08))),
    "wood_light":   mat((1, 1, 1), rough=1.0, tile=0.8, **tx.make_wood(TEX, "wood_light", seed=113, tint=(0.62, 0.44, 0.26))),
    "subfloor":     mat((1, 1, 1), rough=1.0, tile=1.2, **flat(tx.make_wood(TEX, "subfloor", seed=117, tint=(0.42, 0.33, 0.22)))),
    "marble":       mat((1, 1, 1), rough=1.0, tile=0.9, **flat(tx.make_marble(TEX))),
    "stainless":    mat((1, 1, 1), metal=0.9, rough=1.0, tile=0.6, **tx.make_metal(TEX, "stainless")),
    "concrete":     mat((1, 1, 1), rough=1.0, tile=2.0, **tx.make_concrete(TEX, "concrete")),
    "boh_floor":    mat((1, 1, 1), rough=1.0, tile=1.5, **flat(tx.make_paint(TEX, "boh_floor", (0.36, 0.17, 0.12), 67))),
    "rubble":       mat((1, 1, 1), rough=1.0, tile=1.4, **tx.make_stone(TEX)),
    "chalk":        mat((1, 1, 1), rough=1.0, tile=1.0, **flat(tx.make_chalk(TEX))),
    "paint_green":  mat((1, 1, 1), metal=0.2, rough=1.0, tile=1.0, **tx.make_paint(TEX, "paint_green", (0.06, 0.19, 0.13), 61)),
    "rust":         mat((1, 1, 1), metal=0.6, rough=1.0, tile=0.8, **tx.make_rust(TEX)),
    # plain
    "castiron":     mat((0.03, 0.03, 0.03), metal=0.6, rough=0.55),
    "chrome":       mat((0.90, 0.90, 0.90), metal=1.0, rough=0.12),
    "brass":        mat((0.78, 0.60, 0.30), metal=1.0, rough=0.3),
    "copper":       mat((0.72, 0.42, 0.28), metal=1.0, rough=0.35),
    "gold":         mat((0.85, 0.64, 0.25), metal=1.0, rough=0.3),
    "porcelain":    mat((0.92, 0.92, 0.90), rough=0.08),
    "rubber":       mat((0.03, 0.03, 0.035), rough=0.7),
    "black":        mat((0.035, 0.035, 0.04), rough=0.35),
    "plastic_grey": mat((0.42, 0.43, 0.44), rough=0.5),
    "plastic_white": mat((0.85, 0.85, 0.83), rough=0.4),
    "plastic_red":  mat((0.62, 0.05, 0.04), rough=0.35),
    "plastic_yellow": mat((0.86, 0.66, 0.06), rough=0.45),
    "plastic_blue": mat((0.07, 0.24, 0.58), rough=0.45),
    "plastic_green": mat((0.10, 0.42, 0.20), rough=0.45),
    "paper":        mat((0.90, 0.88, 0.84), rough=0.9),
    "kraft":        mat((0.45, 0.32, 0.20), rough=0.92),
    "radiator":     mat((0.58, 0.58, 0.55), metal=0.6, rough=0.5),
    "primer":       mat((0.36, 0.11, 0.06), rough=0.75),
    "jacket":       mat((0.26, 0.31, 0.34), metal=0.4, rough=0.5),
    "enamel_green": mat((0.10, 0.27, 0.20), metal=0.1, rough=0.25),
    "glass":        mat((0.05, 0.07, 0.07), rough=0.03, alpha=0.25),
    "glass_prism":  mat((0.55, 0.62, 0.58), rough=0.25, alpha=0.6),
    "glass_bottle": mat((0.35, 0.15, 0.02), rough=0.1, alpha=0.7),
    "mirror":       mat((0.90, 0.92, 0.92), metal=1.0, rough=0.02),
    "water":        mat((0.03, 0.04, 0.03), rough=0.02, alpha=0.85),
    "pastry":       mat((0.74, 0.46, 0.18), rough=0.7),
    "coffee":       mat((0.11, 0.05, 0.02), rough=0.25),
    "beans":        mat((0.16, 0.08, 0.04), rough=0.5),
    "canvas_green": mat((0.06, 0.19, 0.12), rough=0.9),
    "canvas_cream": mat((0.80, 0.76, 0.64), rough=0.9),
    "terracotta":   mat((0.60, 0.30, 0.18), rough=0.85),
    "soil":         mat((0.11, 0.08, 0.05), rough=0.97),
    "leaf":         mat((0.10, 0.30, 0.07), rough=0.6),
    "leaf_dry":     mat((0.42, 0.30, 0.12), rough=0.85),
    "moss":         mat((0.16, 0.30, 0.06), rough=0.95),
    "bark":         mat((0.30, 0.27, 0.22), rough=0.9),
    "grime":        mat((0.16, 0.13, 0.09), rough=0.95),
    "chunk_plaster": mat((0.80, 0.78, 0.72), rough=0.95),
    "chunk_brick":  mat((0.45, 0.20, 0.13), rough=0.9),
    "droppings":    mat((0.84, 0.83, 0.78), rough=0.9),
    "art_a":        mat((0.70, 0.30, 0.12), rough=0.6),
    "art_b":        mat((0.12, 0.30, 0.45), rough=0.6),
    "art_c":        mat((0.85, 0.72, 0.30), rough=0.6),
    # powered: these go dark with the "Power off" look
    "glow_warm":    mat((1.0, 0.80, 0.55), rough=0.3, emit=(1.0, 0.62, 0.30), strength=2.0),
    "glow_cool":    mat((0.92, 0.95, 1.0), rough=0.3, emit=(0.85, 0.92, 1.0), strength=1.6),
    "glow_red":     mat((1.0, 0.10, 0.05), rough=0.3, emit=(1.0, 0.06, 0.02), strength=1.8),
    "glow_screen":  mat((0.10, 0.20, 0.30), rough=0.2, emit=(0.30, 0.55, 0.85), strength=1.0),
}

SHELL = ["hex", "boh_floor", "subfloor", "concrete", "rubble", "brick", "subway", "tin", "ceiling", "plaster",
         "plaster_white", "plaster_stained", "plaster_ruined"]
_dark = {"cafe_glow_*": {"emissiveIntensity": 0}}
_xray = {f"cafe_{m}": {"opacity": 0.12} for m in SHELL}
LOOKS = [
    {"id": "lit", "label": "Lit"},
    {"id": "dark", "label": "Power off", "materials": _dark},
    {"id": "xray", "label": "X-ray", "materials": _xray},
    {"id": "xray_dark", "label": "X-ray, power off", "materials": {**_xray, **_dark}},
]


# --------------------------------------------------------------------------- helpers in three.js axes
# Everything below is written in three.js axes (x right, y up, z toward the viewer = the part's front), so ports
# and surfaces read the same as the layout data. V() turns a point into Blender's Z-up axes.
def V(p):
    return Vector((p[0], -p[2], p[1]))


def B(bm, xs, ys, zs, m, rot=None):
    """Axis-aligned box spanning the given ranges (any order)."""
    (x0, x1), (y0, y1), (z0, z1) = sorted(xs), sorted(ys), sorted(zs)
    return box(bm, (x1 - x0, z1 - z0, y1 - y0), V(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)), m, rot)


def Bc(bm, size, c, m, yaw=0.0, tilt=0.0):
    """Box of size (w, h, d) centred at c, turned yaw degrees about Y, then tilted about its own X."""
    rot = rz(yaw) @ Matrix.Rotation(math.radians(tilt), 3, "X")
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


def quad_down(bm, xs, zs, y, m):
    """A one-sided rectangle facing down (ceilings): seen from below, gone from above with a culled material."""
    from kitlib import _M
    x0, x1 = sorted(xs)
    z0, z1 = sorted(zs)
    vs = [bm.verts.new(V(p)) for p in ((x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1))]
    f = bm.faces.new(vs)
    f.normal_update()
    if f.normal.z > 0:
        f.normal_flip()
    f.material_index = _M[m]
    return f


def glyphs(bm, count, origin, cell, m, seed, depth=0.006, vertical=False):
    """Made-up characters (no real text or brands): strokes on a 3 x 5 grid, facing +z.
    origin = (left x, bottom y, face z)."""
    rng = random.Random(seed)
    strokes = [((0, 4), (2, 4)), ((0, 2), (2, 2)), ((0, 0), (2, 0)), ((0, 0), (0, 4)), ((2, 0), (2, 4)),
               ((1, 0), (1, 4)), ((0, 2), (0, 4)), ((2, 0), (2, 2)), ((0, 0), (0, 2)), ((2, 2), (2, 4)),
               ((0, 4), (2, 2)), ((0, 0), (2, 2)), ((1, 2), (2, 4))]
    t = cell * 0.35
    for g in range(count):
        ox = origin[0] + (0 if vertical else g * cell * 3)
        oy = origin[1] - (g * cell * 5.5 if vertical else 0)
        picks = rng.sample(strokes, rng.randint(3, 5))
        if not any(a[0] == b[0] for a, b in picks):
            picks.append(((1, 0), (1, 4)))
        for (x0, y0), (x1, y1) in picks:
            a = (ox + x0 * cell, oy + y0 * cell)
            b = (ox + x1 * cell, oy + y1 * cell)
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            box(bm, (length + t, depth, t), V(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, origin[2])), m,
                rot=Matrix.Rotation(-math.radians(ang), 3, "Y"))


def text_lines(bm, lines, x0, y_top, z, cell, m, seed, line_gap=1.8, word=4):
    """Rows of hand-written 'words' (menu boards, notices): one stroke per word, too small to need letters."""
    rng = random.Random(seed)
    for i, width in enumerate(lines):
        x = x0
        y = y_top - (i + 1) * cell * 5 * line_gap / 1.8
        while x < x0 + width - cell * 3:
            n = min(rng.randint(2, word), max(1, int((x0 + width - x) / (cell * 3))))
            w = n * cell * 3
            B(bm, (x, x + w), (y, y + cell * 2.2), (z, z + 0.002), m)
            x += w + cell * 3


def wall(bm, along, a0, a1, t0, t1, y0, y1, m, holes=()):
    """A wall running along 'x' or 'z' from a0 to a1, t0..t1 thick, y0..y1 high, with holes (h0, h1, hy0, hy1)."""
    def piece(b0, b1, c0, c1):
        if abs(b1 - b0) < 1e-4 or c1 - c0 < 1e-4:
            return
        if along == "x":
            B(bm, (b0, b1), (c0, c1), (t0, t1), m)
        else:
            B(bm, (t0, t1), (c0, c1), (b0, b1), m)
    lo, hi = sorted((a0, a1))
    cur = lo
    for h0, h1, hy0, hy1 in sorted((min(h[:2]), max(h[:2]), h[2], h[3]) for h in holes):
        piece(cur, h0, y0, y1)
        piece(h0, h1, y0, max(y0, hy0))
        piece(h0, h1, min(y1, hy1), y1)
        cur = h1
    piece(cur, hi, y0, y1)


def faucet(bm, base, reach=0.12, height=0.12, m="chrome", handles=True, yaw_out=0):
    """Deck or splash faucet: a riser and a gooseneck spout reaching toward +z."""
    x, y, z = base
    Cy(bm, 0.018, 0.03, (x, y, z), m, segs=12)
    Tube(bm, [(x, y + 0.02, z), (x, y + height, z), (x, y + height + 0.04, z + reach * 0.4),
              (x, y + height, z + reach), (x, y + height - 0.05, z + reach)], 0.009, m, segs=8)
    if handles:
        for dx in (-0.06, 0.06):
            Cy(bm, 0.014, 0.025, (x + dx, y, z), m, segs=10)
            R(bm, (x + dx, y + 0.022, z), (x + dx * 1.3, y + 0.03, z + 0.05), 0.006, m)


def angle_stop(bm, wall_pt, to_pt, m="chrome", r=0.005):
    """Angle stop valve at the wall and a flexible riser up to the fixture tail."""
    x, y, z = wall_pt
    Cz(bm, 0.018, 0.02, (x, y, z + 0.01), m, segs=10)              # escutcheon
    Bc(bm, (0.03, 0.03, 0.05), (x, y, z + 0.04), m)                    # valve body
    Bc(bm, (0.045, 0.012, 0.02), (x, y - 0.03, z + 0.05), m)           # oval handle
    Tube(bm, [(x, y + 0.01, z + 0.06), (to_pt[0], y + 0.06, z + 0.07), to_pt], r, m, segs=6)


def p_trap(bm, outlet, wall_z, r=0.018, m="chrome"):
    """Tailpiece down from an outlet, a P-trap, and the trap arm into the wall at wall_z."""
    x, y, z = outlet
    Tube(bm, [(x, y, z), (x, y - 0.12, z), (x, y - 0.2, z - 0.02), (x, y - 0.17, z - 0.07),
              (x, y - 0.12, z - 0.08), (x, y - 0.12, wall_z)], r, m, segs=10)
    Cz(bm, r * 2.2, 0.012, (x, y - 0.12, wall_z + 0.006), m, segs=12)   # escutcheon


def legs4(bm, xs, zs, h, r, m, feet=True):
    for x in xs:
        for z in zs:
            Cy(bm, r, h, (x, 0, z), m, segs=10)
            if feet:
                Cy(bm, r * 1.4, 0.03, (x, 0, z), m, segs=10, r2=r)


# =========================================================================== shell (modelled in the place's frame)
SKIN = {"as_left": ("plaster", "plaster_white"), "damaged": ("plaster_stained", "plaster_stained"),
        "ruined": ("plaster_ruined", "plaster_ruined")}
TILE_TOP = FL + 1.22                 # toilet wainscot height


def p_floor(bm):
    """Hex mosaic in the dining room and toilets, painted concrete behind; plank subfloor on 3x10 joists at 16 in."""
    fin = (FL - 0.012, FL)
    B(bm, (0, W), fin, (0, -12.74), "hex")
    B(bm, (3.0, W), fin, (-12.74, -15.3), "hex")
    B(bm, (0, 3.0), fin, (-12.74, -15.3), "boh_floor")
    B(bm, (0, W), fin, (-15.3, STAIR_Z[0]), "boh_floor")
    B(bm, (0, STAIR_X[0]), fin, (STAIR_Z[0], -D), "boh_floor")
    B(bm, (STAIR_X[1], W), fin, (STAIR_Z[0], -D), "boh_floor")
    for xs, zs in (((0, W), (0, STAIR_Z[0])), ((0, STAIR_X[0]), (STAIR_Z[0], -D)), ((STAIR_X[1], W), (STAIR_Z[0], -D))):
        B(bm, xs, (JOIST_TOP, FL - 0.012), zs, "subfloor")
    jz = (JOIST_BOT, JOIST_TOP)
    z = -0.2
    while z > -D + 0.1:
        if z < STAIR_Z[0] - 0.05:   # joists cut by the stair opening land on trimmers
            B(bm, (0, STAIR_X[0] - 0.08), jz, (z - 0.038, z + 0.038), "subfloor")
            B(bm, (STAIR_X[1] + 0.08, W), jz, (z - 0.038, z + 0.038), "subfloor")
        else:
            B(bm, (0, W), jz, (z - 0.038, z + 0.038), "subfloor")
        z -= 0.406
    for x in (STAIR_X[0] - 0.08, STAIR_X[1]):
        B(bm, (x, x + 0.08), jz, (STAIR_Z[0], -D), "subfloor")
    B(bm, (STAIR_X[0] - 0.08, STAIR_X[1] + 0.08), jz, (STAIR_Z[0], STAIR_Z[0] - 0.08), "subfloor")


def window_frame(bm, z):
    """Double-hung sash window in the side wall: stone sill and lintel outside, painted frame, wood stool inside."""
    z0, z1 = z - WIN_W / 2, z + WIN_W / 2
    mid = (SILL + HEAD) / 2
    B(bm, (-0.42, -0.14), (SILL - 0.08, SILL), (z0 - 0.06, z1 + 0.06), "concrete")
    B(bm, (-0.37, -0.12), (HEAD, HEAD + 0.22), (z0 - 0.12, z1 + 0.12), "concrete")
    g = "paint_green"
    B(bm, (-0.22, -0.1), (SILL, HEAD), (z0, z0 - 0.07), g)
    B(bm, (-0.22, -0.1), (SILL, HEAD), (z1, z1 + 0.07), g)
    B(bm, (-0.22, -0.1), (HEAD - 0.08, HEAD), (z0, z1), g)
    B(bm, (-0.22, -0.1), (SILL, SILL + 0.08), (z0, z1), g)
    B(bm, (-0.2, -0.12), (mid - 0.035, mid + 0.035), (z0, z1), g)          # meeting rail
    B(bm, (-0.02, 0.07), (SILL - 0.03, SILL + 0.012), (z0 - 0.06, z1 + 0.06), "wood")   # stool
    for zz in (z0 - 0.09, z1):
        B(bm, (0.012, 0.03), (SILL - 0.15, HEAD + 0.09), (zz, zz + 0.09), "wood")      # casing
    B(bm, (0.012, 0.03), (HEAD, HEAD + 0.09), (z0 - 0.09, z1 + 0.09), "wood")
    B(bm, (0.012, 0.03), (SILL - 0.15, SILL - 0.03), (z0, z1), "wood")                  # apron


def p_walls(bm, state="as_left"):
    """Side, party and rear walls: brick through; plaster inside the dining room and back of house, the party wall's
    brick left bare in the dining room, subway tile in toilet B, tile behind the back-of-house sinks."""
    foh, boh = SKIN[state]
    holes = [(z - WIN_W / 2, z + WIN_W / 2, SILL, HEAD) for z in WIN_Z]
    wall(bm, "z", 0, -D - REAR_T, -SIDE_T, 0, 0, TOP, "brick", holes)
    wall(bm, "z", 0, -12.74, 0, 0.012, FL, CEIL, foh, holes)
    wall(bm, "z", -12.74, -D, 0, 0.012, FL, CEIL, boh)
    for z in WIN_Z:
        window_frame(bm, z)
    wall(bm, "z", 0, -D - REAR_T, W, W + PARTY_T, 0, TOP, "brick")
    B(bm, (W - 0.01, W), (FL, TILE_TOP), (-12.8, -15.24), "subway")
    B(bm, (W - 0.006, W), (TILE_TOP, CEIL), (-12.8, -15.24), boh)
    B(bm, (W - 0.012, W), (FL, CEIL), (-15.36, -D), boh)
    wall(bm, "x", -SIDE_T, W + PARTY_T, -D - REAR_T, -D, 0, TOP, "brick")
    B(bm, (0, W), (FL, CEIL), (-D + 0.012, -D), boh)
    B(bm, (STAIR_X[1], W), (FL, FL + 1.8), (-D + 0.02, -D), "subway")
    B(bm, (0, W), (3.55, CEIL), (0, -0.012), foh)                     # inside of the sign band
    for x0, x1 in ((0, 0.35), (W - 0.35, W)):                          # pier returns inside
        B(bm, (x0, x1), (FL, CEIL), (0, -0.012), foh)


def storefront_lites():
    """(x0, x1, y0, y1) of the display lites, then of the prism-glass transom lites."""
    disp = []
    for x0, x1 in ((0.35, DOOR_X[0]), (DOOR_X[1], 7.27)):
        k = max(1, round((x1 - x0) / 1.4))
        w = (x1 - x0) / k
        for i in range(k):
            disp.append((x0 + i * w + 0.03, x0 + (i + 1) * w - 0.03, 0.66, 2.75))
    tr = []
    w = (7.27 - 0.35) / 8
    for i in range(8):
        tr.append((0.35 + i * w + 0.025, 0.35 + (i + 1) * w - 0.025, 2.85, 3.45))
    return disp, tr


def p_storefront(bm, state="as_left"):
    """Cast-iron piers, panelled bulkhead, mullions, prism-glass transom frame, sign band with made-up letters."""
    g = "paint_green" if state != "ruined" else "rust"
    B(bm, (-SIDE_T, 0.35), (0, TOP), (0, 0.1), "paint_green")
    B(bm, (7.27, W + PARTY_T), (0, TOP), (0, 0.1), "paint_green")
    for x0, x1 in ((-SIDE_T - 0.03, 0.38), (7.24, W + PARTY_T + 0.03)):
        B(bm, (x0, x1), (0, 0.18), (-0.01, 0.13), "concrete")
        B(bm, (x0 + 0.02, x1 - 0.02), (3.3, 3.55), (-0.01, 0.13), "paint_green")      # pier capitals
    for x0, x1 in ((0.35, DOOR_X[0]), (DOOR_X[1], 7.27)):
        B(bm, (x0, x1), (0, 0.6), (0.0, 0.08), "paint_green")
        n = max(1, round((x1 - x0) / 0.9))
        w = (x1 - x0) / n
        for i in range(n):
            B(bm, (x0 + i * w + 0.07, x0 + (i + 1) * w - 0.07), (0.12, 0.5), (0.08, 0.095), g)
        B(bm, (x0, x1), (0.6, 0.66), (-0.05, 0.12), "wood")
        k = max(1, round((x1 - x0) / 1.4))
        w2 = (x1 - x0) / k
        for i in range(k + 1):
            xm = x0 + i * w2
            B(bm, (xm - 0.03, xm + 0.03), (0.66, 2.75), (0.0, 0.08), "paint_green")
    for xj in DOOR_X:
        B(bm, (xj - 0.04, xj + 0.04), (0, 2.75), (-0.02, 0.1), "paint_green")
    B(bm, (DOOR_X[0], DOOR_X[1]), (0, 0.02), (-0.05, 0.12), "brass")                   # threshold
    B(bm, (0.35, 7.27), (2.75, 2.85), (-0.02, 0.1), "paint_green")
    w = (7.27 - 0.35) / 8
    for i in range(9):
        xm = 0.35 + i * w
        B(bm, (xm - 0.025, xm + 0.025), (2.85, 3.45), (0.0, 0.08), "paint_green")
    B(bm, (0.35, 7.27), (3.45, 3.55), (-0.02, 0.1), "paint_green")
    B(bm, (-SIDE_T, W + PARTY_T), (3.55, 4.12), (0.0, 0.16), "paint_green")
    B(bm, (-SIDE_T - 0.05, W + PARTY_T + 0.05), (4.12, 4.2), (0.0, 0.3), g)
    B(bm, (-SIDE_T - 0.08, W + PARTY_T + 0.08), (4.2, 4.3), (0.0, 0.36), g)
    for x in (0.0, 7.6):
        Bc(bm, (0.12, 0.3, 0.16), (x, 3.97, 0.24), g)                                     # cornice brackets
    B(bm, (-SIDE_T, W + PARTY_T), (4.3, TOP), (-0.23, 0.1), "brick")
    rng = random.Random(9)
    for i in range(9):                                                                   # sign letters
        if state == "ruined" and rng.random() < 0.45:
            continue
        glyphs(bm, 1, (1.55 + i * 0.5, 3.66, 0.163), 0.07, "gold", seed=70 + i, depth=0.012)
    # the same band round the corner on the side street (one storey of storefront return)
    B(bm, (-SIDE_T - 0.16, -SIDE_T), (3.55, 4.12), (0.1, -1.6), "paint_green")
    for i in range(3):
        if state == "ruined" and rng.random() < 0.45:
            continue
        # letters on the side-street face (-x): build facing +z then they read from the corner; kept simple
        Bc(bm, (0.012, 0.3, 0.2), (-SIDE_T - 0.165, 3.84, -0.2 - i * 0.45), "gold")


def shards(bm, x0, x1, y0, y1, z, rng, keep=0.35, m="glass"):
    """Broken pane: jagged triangles still held by the frame, round the edges of a lite in the plane z."""
    per = []
    L = 2 * (x1 - x0) + 2 * (y1 - y0)
    n = max(8, int(L / 0.18))
    for i in range(n):
        t = (i + rng.random() * 0.6) / n * L
        if t < x1 - x0:
            per.append(((x0 + t, y0), (0, 1)))
        elif t < (x1 - x0) + (y1 - y0):
            per.append(((x1, y0 + t - (x1 - x0)), (-1, 0)))
        elif t < 2 * (x1 - x0) + (y1 - y0):
            per.append(((x1 - (t - (x1 - x0) - (y1 - y0)), y1), (0, -1)))
        else:
            per.append(((x0, y1 - (t - 2 * (x1 - x0) - (y1 - y0))), (1, 0)))
    from kitlib import _M
    for (a, na), (b, _) in zip(per, per[1:] + per[:1]):
        if rng.random() > keep:
            continue
        depth = rng.uniform(0.04, 0.45) * min(x1 - x0, y1 - y0)
        mx, my = (a[0] + b[0]) / 2 + na[0] * depth, (a[1] + b[1]) / 2 + na[1] * depth
        vs = [bm.verts.new(V((p[0], p[1], z))) for p in (a, b, (mx, my))]
        try:
            bm.faces.new(vs).material_index = _M[m]
        except ValueError:
            pass


def p_storefront_glass(bm, state="as_left"):
    disp, tr = storefront_lites()
    rng = random.Random(11)
    for x0, x1, y0, y1 in disp:
        if state == "as_left":
            B(bm, (x0, x1), (y0, y1), (0.035, 0.045), "glass")
        else:
            shards(bm, x0, x1, y0, y1, 0.04, rng, keep=0.45 if state == "damaged" else 0.12)
    for x0, x1, y0, y1 in tr:
        if state == "as_left" or (state == "damaged" and rng.random() < 0.7) or rng.random() < 0.3:
            B(bm, (x0, x1), (y0, y1), (0.035, 0.045), "glass_prism")
        else:
            shards(bm, x0, x1, y0, y1, 0.04, rng, keep=0.4, m="glass_prism")


def p_side_glass(bm, state="as_left"):
    rng = random.Random(13)
    mid = (SILL + HEAD) / 2
    for z in WIN_Z:
        z0, z1 = z - WIN_W / 2 + 0.07, z + WIN_W / 2 - 0.07
        for y0, y1 in ((SILL + 0.08, mid - 0.035), (mid + 0.035, HEAD - 0.08)):
            if state == "as_left" or (state == "damaged" and rng.random() < 0.5):
                B(bm, (-0.165, -0.155), (y0, y1), (z0, z1), "glass")
            else:
                # the pane's plane is x = -0.16: build in a z-x swapped frame by hand
                from kitlib import _M
                lo = random.Random(rng.random())
                for k in range(lo.randint(2, 5)):
                    zc = lo.uniform(z0, z1)
                    yc = lo.choice((y0, y1))
                    s = lo.uniform(0.08, 0.25)
                    sgn = 1 if yc == y0 else -1
                    vs = [bm.verts.new(V((-0.16, yc, zc - s))), bm.verts.new(V((-0.16, yc, zc + s))),
                          bm.verts.new(V((-0.16, yc + sgn * lo.uniform(0.1, 0.5), zc + lo.uniform(-s, s))))]
                    bm.faces.new(vs).material_index = _M["glass"]


def room_skin(bm, along, a0, a1, plane, toward, holes, upper):
    """A toilet room's wall finish: subway tile to 4 ft with a bullnose cap, plaster above, on the face at
    `plane`, standing proud toward +1 or -1 along the wall's thin axis."""
    t0, t1 = plane, plane + toward * 0.008
    wall(bm, along, a0, a1, t0, t1, FL, TILE_TOP, "subway", holes)
    wall(bm, along, a0, a1, t0, plane + toward * 0.005, TILE_TOP, CEIL, upper, holes)
    wall(bm, along, a0, a1, t1, t1 + toward * 0.008, TILE_TOP - 0.02, TILE_TOP + 0.01, "subway", holes)


def casing(bm, along, x0, x1, plane, toward, top=FL + 2.13):
    """Wood door casing round an opening on one face of a wall."""
    t0, t1 = plane, plane + toward * 0.02
    for x in (x0 - 0.08, x1):
        if along == "x":
            B(bm, (x, x + 0.08), (FL, top + 0.08), (t0, t1), "wood")
        else:
            B(bm, (t0, t1), (FL, top + 0.08), (x, x + 0.08), "wood")
    if along == "x":
        B(bm, (x0 - 0.08, x1 + 0.08), (top, top + 0.1), (t0, t1), "wood")
    else:
        B(bm, (t0, t1), (top, top + 0.1), (x0 - 0.08, x1 + 0.08), "wood")


def p_partitions(bm, state="as_left"):
    """The toilet block (two single-user rooms either side of a wet-wall chase) and the back-of-house partition."""
    foh, boh = SKIN[state]
    dh = FL + 2.13
    holes = [(DOOR_STAFF[0], DOOR_STAFF[1], FL, dh), (DOOR_A[0], DOOR_A[1], FL, dh), (DOOR_B[0], DOOR_B[1], FL, dh)]
    wall(bm, "x", 0, W, FRONT_Z[0], FRONT_Z[1], FL, CEIL, foh, holes)
    B(bm, (0, TA_X[0]), (FL, CEIL), (FRONT_Z[1], FRONT_Z[1] - 0.006), boh)               # BOH side of the partition
    wall(bm, "x", 0, TA_X[0], FRONT_Z[1], FRONT_Z[1] - 0.006, FL, CEIL, boh, [holes[0]])
    room_skin(bm, "x", TA_X[1], CHASE_X[0], FRONT_Z[1], -1, [holes[1]], SKIN[state][1])
    room_skin(bm, "x", CHASE_X[1], W, FRONT_Z[1], -1, [holes[2]], SKIN[state][1])
    wall(bm, "z", FRONT_Z[1], BACK_Z[1], TA_X[0], TA_X[1], FL, CEIL, boh)               # toilet A west wall
    room_skin(bm, "z", FRONT_Z[1], BACK_Z[0], TA_X[1], 1, [], SKIN[state][1])
    B(bm, CHASE_X, (FL, CEIL), (FRONT_Z[1], BACK_Z[0]), "plaster_white")                  # the chase
    room_skin(bm, "z", FRONT_Z[1], BACK_Z[0], CHASE_X[0], -1, [], SKIN[state][1])
    room_skin(bm, "z", FRONT_Z[1], BACK_Z[0], CHASE_X[1], 1, [], SKIN[state][1])
    wall(bm, "x", TA_X[0], W, BACK_Z[0], BACK_Z[1], FL, CEIL, boh)                       # back wall
    room_skin(bm, "x", TA_X[1], CHASE_X[0], BACK_Z[0], 1, [], SKIN[state][1])
    room_skin(bm, "x", CHASE_X[1], W, BACK_Z[0], 1, [], SKIN[state][1])
    for x0, x1 in (DOOR_STAFF, DOOR_A, DOOR_B):
        casing(bm, "x", x0, x1, FRONT_Z[0], 1)
        casing(bm, "x", x0, x1, FRONT_Z[1] - 0.008, -1)
    for xs in ((0, TA_X[0]), (TA_X[0], W)):                                               # base boards (FOH side)
        B(bm, xs, (FL, FL + 0.12), (FRONT_Z[0], FRONT_Z[0] + 0.015), "wood")


def p_ceiling(bm, state="as_left"):
    """Pressed tin over the dining room, plaster over the toilets and the back of house. Faces point down only and
    the materials are one-sided, so the ceiling hides itself from above and the room shows from any angle."""
    rng = random.Random(17)
    if state == "as_left":
        quad_down(bm, (0, W), (0, FRONT_Z[0]), CEIL, "tin")
    else:
        keep = 0.86 if state == "damaged" else 0.3
        x = 0.0
        while x < W - 1e-6:
            z = 0.0
            while z > FRONT_Z[0] + 1e-6:
                x1, z1 = min(W, x + 0.61), max(FRONT_Z[0], z - 0.61)
                if rng.random() < keep:
                    drop = rng.uniform(0.0, 0.25) if rng.random() < (0.08 if state == "damaged" else 0.35) else 0
                    f = quad_down(bm, (x, x1), (z, z1), CEIL, "tin")
                    if drop:   # a plate hanging by one edge
                        for v in f.verts[:2]:
                            v.co.z -= drop
                z = z1
            x = x1
    plaster = [((TA_X[1], W), (FRONT_Z[1], BACK_Z[0])), ((0, TA_X[0]), (FRONT_Z[1], BACK_Z[1])),
               ((0, W), (BACK_Z[1], -D))]
    for xs, zs in plaster:
        if state == "as_left":
            quad_down(bm, xs, zs, CEIL, "ceiling")
            continue
        x = xs[0]
        while x < xs[1] - 1e-6:
            z = zs[0]
            while z > zs[1] + 1e-6:
                x1, z1 = min(xs[1], x + 0.6), max(zs[1], z - 0.6)
                if rng.random() < (0.9 if state == "damaged" else 0.45):
                    quad_down(bm, (x, x1), (z, z1), CEIL, "ceiling")
                z = z1
            x = x1
    if state == "ruined":   # the floor above shows where the ceiling came down: its joists and lath
        z = -0.2
        while z > -D + 0.1:
            B(bm, (0, W), (CEIL + 0.03, CEIL + 0.28), (z - 0.035, z + 0.035), "subfloor")
            z -= 0.406
        for i in range(60):
            x0 = rng.uniform(0, W - 1.2)
            zz = rng.uniform(-D + 0.5, -0.5)
            B(bm, (x0, x0 + rng.uniform(0.4, 1.2)), (CEIL + 0.012, CEIL + 0.022), (zz, zz - 0.035), "subfloor")


def p_cellar(bm):
    """Rubble-stone foundation walls, concrete slab, the steel girder on lally columns, the chimney thimble, and the
    delivery vault under the side-street sidewalk with its steep steel stair."""
    T = 0.45
    wall(bm, "z", 0.45, -D - T, -T, 0, CELLAR, JOIST_TOP, "rubble",
         [(CHUTE_Z[0], CHUTE_Z[1], CELLAR, CELLAR + 2.1)])
    wall(bm, "z", 0.45, -D - T, W, W + T, CELLAR, JOIST_TOP, "rubble")
    wall(bm, "x", -T, W + T, 0, 0.45, CELLAR, JOIST_TOP, "rubble")
    wall(bm, "x", -T, W + T, -D - T, -D, CELLAR, JOIST_TOP, "rubble")
    B(bm, (0, W), (CELLAR - 0.1, CELLAR), (0, -D), "concrete")
    gx = GIRDER_X
    B(bm, (gx - 0.065, gx + 0.065), (JOIST_BOT - 0.012, JOIST_BOT), (0, -D), "primer")
    B(bm, (gx - 0.005, gx + 0.005), (GIRDER_BOT + 0.012, JOIST_BOT - 0.012), (0, -D), "primer")
    B(bm, (gx - 0.065, gx + 0.065), (GIRDER_BOT, GIRDER_BOT + 0.012), (0, -D), "primer")
    for z in COLUMN_Z:
        Cy(bm, 0.05, GIRDER_BOT - CELLAR, (gx, CELLAR, z), "primer", segs=12)
        B(bm, (gx - 0.1, gx + 0.1), (GIRDER_BOT - 0.012, GIRDER_BOT), (z - 0.1, z + 0.1), "primer")
        B(bm, (gx - 0.12, gx + 0.12), (CELLAR, CELLAR + 0.012), (z - 0.12, z + 0.12), "primer")
    Cx(bm, 0.11, 0.04, (0.0, CELLAR + 1.8, -9.25), "black", segs=16)                      # chimney thimble
    # vault under the side-street sidewalk (its roof is the sidewalk and the cellar doors, in the street kit)
    vz0, vz1 = CHUTE_Z[0] + 0.1, CHUTE_Z[1] - 0.1
    B(bm, (-1.75, -1.6), (CELLAR, 0.0), (vz0, vz1), "concrete")
    for zz in (vz0, vz1 - 0.15):
        B(bm, (-1.75, -T), (CELLAR, 0.0), (zz, zz + 0.15), "concrete")
    B(bm, (-1.75, -T), (CELLAR - 0.1, CELLAR), (vz0, vz1), "concrete")
    n = 10
    for i in range(n):                                                                    # steep steel stair
        y = 0.02 - (i + 1) * (0.02 - CELLAR) / (n + 1)
        x = -1.55 + i * 0.14
        B(bm, (x, x + 0.2), (y - 0.025, y), (vz0 + 0.18, vz1 - 0.03), "castiron")
    for zz in (vz0 + 0.17, vz1 - 0.02):
        R(bm, (-1.6, 0.05, zz), (-0.05, CELLAR, zz), 0.025, "castiron")


def p_cellar_stair(bm):
    """Wood stair from the back of house to the cellar, with guards round the floor opening (42 in)."""
    n = 15
    rise = (FL - CELLAR) / n
    run_ = (abs(STAIR_Z[1] - STAIR_Z[0]) - 0.25) / (n - 1)
    x0, x1 = STAIR_X[0] + 0.05, STAIR_X[1] - 0.05
    for i in range(n - 1):
        y = FL - (i + 1) * rise
        zf = STAIR_Z[0] - 0.03 - i * run_
        B(bm, (x0, x1), (y - 0.035, y), (zf, zf - run_ - 0.03), "subfloor")
    top = (FL - 0.04, STAIR_Z[0] - 0.02)
    bot = (CELLAR, STAIR_Z[0] - 0.03 - (n - 1) * run_)
    for x in (x0 - 0.03, x1 + 0.03):
        R(bm, (x, top[0], top[1]), (x, bot[0] + 0.08, bot[1]), 0.04, "subfloor")
    gy = FL + 1.07
    for x in STAIR_X:
        for z in (STAIR_Z[0] - 0.02, (STAIR_Z[0] + STAIR_Z[1]) / 2, STAIR_Z[1] + 0.05):
            Cy(bm, 0.022, 1.07, (x, FL, z), "castiron", segs=8)
        R(bm, (x, gy, STAIR_Z[0] - 0.02), (x, gy, STAIR_Z[1] + 0.05), 0.022, "castiron")
        z = STAIR_Z[0] - 0.1
        while z > STAIR_Z[1] + 0.1:
            R(bm, (x, FL, z), (x, gy, z), 0.007, "castiron", segs=6)
            z -= 0.1
    R(bm, (x1 + 0.02, FL + 0.9, STAIR_Z[0] - 0.05), (x1 + 0.02, CELLAR + 0.9, bot[1] + 0.1), 0.02, "wood")


def door_leaf(bm, x0, x1, zc, hinge, open_deg, kind, state="as_left"):
    """A door leaf in an opening x0..x1 of a wall along x centred at zc, hinged at 'l' (x0) or 'r' (x1), swung
    open_deg toward -z. kind: front (glazed storefront door), toilet, staff."""
    w = x1 - x0 - 0.01
    h = (2.56 if kind == "front" else 2.12)
    hx = x0 + 0.005 if hinge == "l" else x1 - 0.005
    sgn = 1 if hinge == "l" else -1
    yaw = open_deg * sgn

    def at(u, y, v):   # leaf coords: u along the leaf from the hinge, v through it (+ toward +z when shut)
        a = math.radians(yaw)
        du, dv = u * sgn, v
        return (hx + du * math.cos(a) + dv * math.sin(a), y, zc - du * math.sin(a) + dv * math.cos(a))

    def piece(u0, u1, y0, y1, v0, v1, m):
        c = at((u0 + u1) / 2, (y0 + y1) / 2, (v0 + v1) / 2)
        Bc(bm, (u1 - u0, y1 - y0, v1 - v0), c, m, yaw=yaw)

    t = 0.045
    y0 = FL + 0.01
    if kind == "front":
        g = "paint_green" if state != "ruined" else "rust"
        piece(0, 0.13, y0, y0 + h, -t / 2, t / 2, g)
        piece(w - 0.13, w, y0, y0 + h, -t / 2, t / 2, g)
        piece(0.13, w - 0.13, y0, y0 + 0.3, -t / 2, t / 2, g)
        piece(0.13, w - 0.13, y0 + h - 0.15, y0 + h, -t / 2, t / 2, g)
        if state == "as_left":
            piece(0.13, w - 0.13, y0 + 0.3, y0 + h - 0.15, -0.004, 0.004, "glass")
        elif state == "damaged":
            for k in range(5):
                u = 0.13 + k * (w - 0.26) / 5
                piece(u, u + 0.05, y0 + h - 0.15 - (0.25 + 0.15 * (k % 3)), y0 + h - 0.15, -0.004, 0.004, "glass")
        for v in (-t / 2 - 0.03, t / 2 + 0.03):                                       # pull handles
            c = at(w - 0.07, y0 + 1.05, v)
            Bc(bm, (0.025, 0.35, 0.025), c, "brass", yaw=yaw)
        piece(0.13, w - 0.13, y0 + 0.02, y0 + 0.25, t / 2, t / 2 + 0.002, "brass")     # kick plate
    else:
        m = "wood"
        piece(0, w, y0, y0 + h, -t / 2, t / 2, m)
        for v in (-1, 1):                                                                # raised panels
            for (yy0, yy1) in ((y0 + 0.15, y0 + 0.95), (y0 + 1.1, y0 + h - 0.15)):
                piece(0.12, w - 0.12, yy0, yy1, v * t / 2, v * (t / 2 + 0.008), m)
            c = at(w - 0.065, y0 + 1.0, v * 0.06)
            Bc(bm, (0.12, 0.02, 0.02), (c[0], c[1], c[2]), "chrome", yaw=yaw)          # lever
            piece(w - 0.08, w - 0.05, y0 + 0.98, y0 + 1.02, v * t / 2, v * 0.06, "chrome")
        piece(0.05, w - 0.05, y0 + 0.02, y0 + 0.27, t / 2, t / 2 + 0.002, "stainless")   # kick plate
        piece(0.1, 0.55, y0 + h - 0.1, y0 + h - 0.04, -t / 2 - 0.05, -t / 2, "black")   # closer
        if kind == "toilet":
            piece(w - 0.11, w - 0.05, y0 + 1.12, y0 + 1.16, t / 2, t / 2 + 0.01, "plastic_green")   # vacancy
        if kind == "staff":
            piece(0.25, w - 0.25, y0 + 1.5, y0 + 1.62, t / 2, t / 2 + 0.003, "plastic_white")
            if open_deg == 0:
                glyphs(bm, 5, (x0 + 0.3, y0 + 1.53, zc + t / 2 + 0.004), 0.012, "black", seed=31)


def make_door(x0, x1, zc, hinge, open_deg, kind, state="as_left"):
    return lambda bm: door_leaf(bm, x0, x1, zc, hinge, open_deg, kind, state)


def p_cellar_water(bm):
    """Ground water in the cellar once the pumps stopped: 0.55 m deep."""
    B(bm, (0.01, W - 0.01), (CELLAR + 0.53, CELLAR + 0.55), (-0.01, -D + 0.01), "water")


# =========================================================================== dining room
META = {}   # part id -> kit.json extras: ports, surfaces (in the builder's frame; kitlib moves them to the pivot)


def p_window_bar(bm):
    """42 in window bar on iron brackets, with a brass foot rail, purse hooks and a charging raceway."""
    L, H, d = 4.0, 1.07, 0.40
    B(bm, (-L / 2, L / 2), (H - 0.045, H), (-d / 2, d / 2), "wood_light")
    for x in (-1.8, -0.6, 0.6, 1.8):
        B(bm, (x - 0.02, x + 0.02), (H - 0.32, H - 0.045), (-d / 2, -d / 2 + 0.03), "castiron")
        R(bm, (x, H - 0.3, -d / 2 + 0.03), (x, H - 0.05, d / 2 - 0.08), 0.012, "castiron")
    R(bm, (-L / 2 + 0.05, 0.22, -d / 2 + 0.09), (L / 2 - 0.05, 0.22, -d / 2 + 0.09), 0.025, "brass", segs=12)
    for x in (-1.9, -0.65, 0.65, 1.9):
        R(bm, (x, 0.22, -d / 2), (x, 0.22, -d / 2 + 0.09), 0.012, "brass")
        Cy(bm, 0.03, 0.22, (x, 0, -d / 2 + 0.09), "brass", segs=10)
    for x in (-1.5, -0.3, 0.9):
        Tube(bm, [(x, H - 0.045, d / 2 - 0.05), (x, H - 0.1, d / 2 - 0.05), (x, H - 0.12, d / 2 - 0.02),
                  (x, H - 0.1, d / 2 - 0.0)], 0.004, "brass", segs=6)
    B(bm, (-1.2, 1.2), (H - 0.13, H - 0.05), (-d / 2, -d / 2 + 0.04), "plastic_white")
    for x in (-0.8, 0.0, 0.8):
        B(bm, (x - 0.035, x + 0.035), (H - 0.125, H - 0.055), (-d / 2 + 0.04, -d / 2 + 0.046), "plastic_grey")


META["window_bar"] = {"surfaces": {"top": [-1.98, 1.98, -0.18, 0.18, 1.07]},
                      "ports": {"power": [-1.2, 0.99, -0.2]}}


def p_stool(bm):
    """Bar stool, 30 in seat for a 42 in bar."""
    Cy(bm, 0.18, 0.05, (0, 0.71, 0), "wood", segs=20)
    for sx in (-1, 1):
        for sz in (-1, 1):
            R(bm, (sx * 0.12, 0.72, sz * 0.12), (sx * 0.19, 0, sz * 0.19), 0.014, "castiron")
    Ring(bm, 0.16, 0.012, (0, 0.28, 0), "castiron")


def p_table_two(bm):
    """24 in square marble two-top on a cast-iron pedestal."""
    B(bm, (-0.305, 0.305), (0.72, 0.75), (-0.305, 0.305), "marble")
    B(bm, (-0.12, 0.12), (0.69, 0.72), (-0.12, 0.12), "castiron")
    Cy(bm, 0.035, 0.64, (0, 0.05, 0), "castiron", segs=12)
    Lathe(bm, [(0.08, 0.05), (0.05, 0.14), (0.035, 0.2)], (0, 0, 0), "castiron", segs=12)
    for yaw in (45, 135):
        Bc(bm, (0.55, 0.05, 0.06), (0, 0.025, 0), "castiron", yaw=yaw)
    for a in range(4):
        ang = math.radians(45 + a * 90)
        Cy(bm, 0.025, 0.012, (math.cos(ang) * 0.26, 0, math.sin(ang) * 0.26), "rubber", segs=8)


META["table_two"] = {"surfaces": {"top": [-0.29, 0.29, -0.29, 0.29, 0.75]}}


def p_chair(bm):
    """Bentwood bistro chair (seat 18 in)."""
    Cy(bm, 0.205, 0.025, (0, 0.43, 0), "wood", segs=20)
    Ring(bm, 0.2, 0.014, (0, 0.425, 0), "wood")
    for sx in (-1, 1):
        R(bm, (sx * 0.15, 0.43, 0.11), (sx * 0.19, 0, 0.17), 0.015, "wood")
        Tube(bm, [(sx * 0.15, 0, -0.2), (sx * 0.14, 0.43, -0.14), (sx * 0.145, 0.62, -0.19), (sx * 0.12, 0.82, -0.23)],
             0.015, "wood")
    Tube(bm, [(-0.12, 0.82, -0.23), (-0.07, 0.87, -0.245), (0.0, 0.88, -0.25), (0.07, 0.87, -0.245), (0.12, 0.82, -0.23)],
         0.015, "wood")
    Tube(bm, [(-0.1, 0.45, -0.16), (-0.09, 0.62, -0.2), (0.0, 0.7, -0.22), (0.09, 0.62, -0.2), (0.1, 0.45, -0.16)],
         0.011, "wood")
    Ring(bm, 0.165, 0.009, (0, 0.2, -0.015), "wood")


def p_chair_broken(bm):
    """The same chair after years of damp: back hoop snapped off, one leg gone."""
    Cy(bm, 0.205, 0.025, (0, 0.43, 0), "wood", segs=20)
    Ring(bm, 0.2, 0.014, (0, 0.425, 0), "wood")
    R(bm, (-0.15, 0.43, 0.11), (-0.19, 0, 0.17), 0.015, "wood")
    for sx in (-1, 1):
        Tube(bm, [(sx * 0.15, 0, -0.2), (sx * 0.14, 0.43, -0.14), (sx * 0.145, 0.55, -0.18)], 0.015, "wood")
    R(bm, (0.15, 0.43, 0.11), (0.165, 0.2, 0.14), 0.015, "wood")


def p_table_communal(bm):
    """8 ft butcher-block communal table on steel trestles."""
    B(bm, (-1.2, 1.2), (0.7, 0.75), (-0.45, 0.45), "wood_light")
    for x in (-0.95, 0.95):
        for z in (-0.33, 0.33):
            B(bm, (x - 0.025, x + 0.025), (0, 0.7), (z - 0.025, z + 0.025), "castiron")
        B(bm, (x - 0.025, x + 0.025), (0.62, 0.67), (-0.38, 0.38), "castiron")
        B(bm, (x - 0.02, x + 0.02), (0.06, 0.1), (-0.38, 0.38), "castiron")
    B(bm, (-0.95, 0.95), (0.08, 0.11), (-0.015, 0.015), "castiron")


META["table_communal"] = {"surfaces": {"top": [-1.18, 1.18, -0.43, 0.43, 0.75]}}

CTR_L, CTR_H, CTR_D = 7.31, 0.97, 0.77


def p_front_counter(bm):
    """Front counter, 38 in: marble top, panelled walnut face to the customers (+z), open stainless back for the
    barista, an undershelf at the till end."""
    L, H, d = CTR_L, CTR_H, CTR_D
    B(bm, (-L / 2, L / 2), (H - 0.035, H), (-d / 2, d / 2 + 0.03), "marble")
    B(bm, (-L / 2, L / 2), (0.1, H - 0.035), (d / 2 - 0.04, d / 2), "wood")
    B(bm, (-L / 2, L / 2), (0, 0.1), (d / 2 - 0.1, d / 2 - 0.06), "black")
    n = 8
    w = L / n
    for i in range(n):
        x0 = -L / 2 + i * w
        B(bm, (x0 + 0.08, x0 + w - 0.08), (0.2, H - 0.13), (d / 2, d / 2 + 0.012), "wood")
        B(bm, (x0 - 0.02, x0 + 0.02), (0.1, H - 0.035), (d / 2, d / 2 + 0.02), "wood")
    B(bm, (-L / 2, L / 2), (0.1, 0.15), (d / 2, d / 2 + 0.03), "wood")
    for x in (-L / 2, L / 2 - 0.04):
        B(bm, (x, x + 0.04), (0, H - 0.035), (-d / 2, d / 2), "wood")
    B(bm, (-L / 2, L / 2), (H - 0.1, H - 0.035), (-d / 2, -d / 2 + 0.03), "stainless")
    for x in [-L / 2 + 0.05 + i * (L - 0.1) / 6 for i in range(7)]:
        B(bm, (x - 0.02, x + 0.02), (0, H - 0.1), (-d / 2 + 0.02, -d / 2 + 0.06), "stainless")
    B(bm, (1.32, L / 2 - 0.04), (0.2, 0.23), (-d / 2 + 0.02, d / 2 - 0.05), "stainless")


META["front_counter"] = {"surfaces": {"top": [-3.63, 3.63, -0.36, 0.36, CTR_H],
                                      "top_back": [-3.63, 3.63, -0.36, -0.1, CTR_H],
                                      "shelf": [1.34, 3.6, -0.35, 0.3, 0.23]}}


def p_back_bar(bm):
    """Back bar against the party wall: stainless top and undershelf, a gap for the milk fridge."""
    L, H, d = 5.8, 0.91, 0.62
    B(bm, (-L / 2, L / 2), (H - 0.04, H), (-d / 2, d / 2), "stainless")
    B(bm, (-L / 2, L / 2), (H, H + 0.1), (-d / 2, -d / 2 + 0.015), "stainless")
    for x in (-L / 2 + 0.03, -1.25, 0.1, L / 2 - 0.03):
        for z in (-d / 2 + 0.04, d / 2 - 0.04):
            Cy(bm, 0.02, H - 0.04, (x, 0, z), "stainless", segs=10)
    B(bm, (0.12, L / 2 - 0.02), (0.18, 0.2), (-d / 2 + 0.02, d / 2 - 0.02), "stainless")
    B(bm, (-L / 2 + 0.02, -1.27), (0.18, 0.2), (-d / 2 + 0.02, d / 2 - 0.02), "stainless")


META["back_bar"] = {"surfaces": {"top": [-2.88, 2.88, -0.28, 0.29, 0.91],
                                 "shelf_a": [0.14, 2.86, -0.28, 0.28, 0.2],
                                 "shelf_b": [-2.86, -1.29, -0.28, 0.28, 0.2]}}


def p_wall_shelf(bm):
    """1.8 m open shelf on iron brackets (pivot at the bracket feet)."""
    B(bm, (-0.9, 0.9), (0.2, 0.235), (-0.125, 0.125), "wood_light")
    for x in (-0.65, 0.65):
        B(bm, (x - 0.012, x + 0.012), (0, 0.2), (-0.125, -0.11), "castiron")
        B(bm, (x - 0.012, x + 0.012), (0.185, 0.2), (-0.125, 0.1), "castiron")
        R(bm, (x, 0.03, -0.115), (x, 0.19, 0.08), 0.008, "castiron")


META["wall_shelf"] = {"surfaces": {"board": [-0.88, 0.88, -0.11, 0.115, 0.235]}}


def p_menu_board(bm):
    """Chalk menu board in a wood frame, made-up lettering."""
    B(bm, (-1.0, 1.0), (0, 0.9), (-0.02, 0.0), "wood")
    B(bm, (-0.95, 0.95), (0.05, 0.85), (0.0, 0.004), "chalk")
    for x0 in (-0.9, 0.05):
        text_lines(bm, [0.8, 0.6, 0.75, 0.5, 0.7, 0.65, 0.55], x0, 0.8, 0.006, 0.012, "paper", seed=int(x0 * 10) + 50)
    glyphs(bm, 5, (-0.3, 0.76, 0.006), 0.02, "paper", seed=48)


def p_pastry_case(bm):
    """Countertop refrigerated pastry case, glass toward the customers (+z), sliding doors for staff (-z)."""
    B(bm, (-0.45, 0.45), (0, 0.09), (-0.3, 0.3), "stainless")
    B(bm, (-0.45, 0.45), (0.53, 0.56), (-0.3, 0.12), "stainless")
    Bc(bm, (0.88, 0.5, 0.008), (0, 0.32, 0.22), "glass", tilt=-20)
    for x in (-0.445, 0.445):
        B(bm, (x - 0.004, x + 0.004), (0.09, 0.53), (-0.3, 0.3), "glass")
    B(bm, (-0.44, 0.44), (0.09, 0.53), (-0.3, -0.29), "glass")
    B(bm, (-0.44, 0.44), (0.255, 0.265), (-0.28, 0.1), "glass")
    B(bm, (-0.42, 0.42), (0.51, 0.525), (-0.25, 0.05), "glow_cool")
    B(bm, (-0.45, 0.45), (0.0, 0.07), (0.25, 0.3), "black")


META["pastry_case"] = {"surfaces": {"deck": [-0.42, 0.42, -0.26, 0.18, 0.09], "shelf": [-0.42, 0.42, -0.27, 0.08, 0.265]},
                       "ports": {"power": [0.38, 0.03, -0.3]}}


def p_espresso(bm):
    """Two-group espresso machine (28 x 23 x 21 in): group heads toward the barista (+z), cup warmer on top."""
    B(bm, (-0.355, 0.355), (0.09, 0.46), (-0.29, 0.18), "stainless")
    B(bm, (-0.355, 0.355), (0, 0.09), (-0.29, 0.29), "stainless")
    B(bm, (-0.33, 0.33), (0.085, 0.1), (0.04, 0.28), "black")
    for x in (-0.16, 0.16):
        B(bm, (x - 0.06, x + 0.06), (0.33, 0.43), (0.18, 0.25), "chrome")
        Cy(bm, 0.045, 0.06, (x, 0.27, 0.22), "chrome", segs=16)
        R(bm, (x, 0.29, 0.25), (x, 0.27, 0.4), 0.012, "black")                       # portafilter handle
        B(bm, (x - 0.07, x + 0.07), (0.15, 0.17), (0.18, 0.2), "black")
    for x in (-0.31, 0.31):
        R(bm, (x, 0.4, 0.2), (x * 1.05, 0.18, 0.28), 0.006, "chrome")                  # steam wands
        Cy(bm, 0.012, 0.03, (x, 0.4, 0.19), "black", segs=8)
    R(bm, (0.0, 0.36, 0.19), (0.0, 0.25, 0.24), 0.005, "chrome")
    for x in (-0.06, 0.06):
        Cz(bm, 0.028, 0.012, (x, 0.41, 0.186), "chrome", segs=16)
        Cz(bm, 0.022, 0.004, (x, 0.41, 0.193), "paper", segs=16)
    B(bm, (-0.34, 0.34), (0.46, 0.475), (-0.27, 0.17), "stainless")
    for x in (-0.34, 0.34):
        R(bm, (x, 0.5, -0.27), (x, 0.5, 0.17), 0.006, "chrome")
    R(bm, (-0.34, 0.5, 0.17), (0.34, 0.5, 0.17), 0.006, "chrome")
    B(bm, (-0.2, 0.2), (0.2, 0.3), (0.181, 0.19), "glow_screen")
    for x in (-0.3, 0.3):
        for z in (-0.25, 0.25):
            Cy(bm, 0.02, 0.02, (x, -0.0, z), "black", segs=8)


META["espresso_machine"] = {"surfaces": {"warmer": [-0.32, 0.32, -0.25, 0.15, 0.475]},
                            "ports": {"water": [0.1, 0.0, -0.27], "drain": [0.25, 0.0, -0.25], "power": [-0.25, 0.0, -0.27]}}


def p_grinder(bm):
    """Espresso grinder: bean hopper on top, portafilter fork toward the barista (+z)."""
    B(bm, (-0.1, 0.1), (0.04, 0.42), (-0.17, 0.1), "black")
    B(bm, (-0.11, 0.11), (0, 0.04), (-0.17, 0.17), "black")
    Lathe(bm, [(0.05, 0.42), (0.07, 0.45), (0.1, 0.6), (0.095, 0.62)], (0, 0, -0.04), "glass", segs=16)
    Lathe(bm, [(0.065, 0.45), (0.088, 0.55)], (0, 0, -0.04), "beans", segs=16, cap_start=False)
    Cy(bm, 0.1, 0.01, (0, 0.62, -0.04), "black", segs=16)
    B(bm, (-0.06, 0.06), (0.2, 0.22), (0.1, 0.16), "chrome")
    Cy(bm, 0.03, 0.06, (0, 0.24, 0.13), "chrome", segs=12)
    B(bm, (-0.08, 0.08), (0.43, 0.48), (0.08, 0.1), "glow_screen")


META["grinder"] = {"ports": {"power": [0.06, 0.0, -0.17]}}


def p_knock_box(bm):
    B(bm, (-0.1, 0.1), (0, 0.15), (-0.085, 0.085), "rubber")
    B(bm, (-0.085, 0.085), (0.15, 0.155), (-0.07, 0.07), "coffee")
    R(bm, (-0.095, 0.13, 0), (0.095, 0.13, 0), 0.01, "rubber")


def p_dipper_well(bm):
    """Dipper well: a running-water spoon basin, set on the counter; water in and drain out through the top."""
    Lathe(bm, [(0.06, 0.0), (0.09, 0.02), (0.095, 0.16), (0.1, 0.165)], (0, 0, 0), "stainless", segs=18)
    Lathe(bm, [(0.085, 0.165), (0.07, 0.04)], (0, 0, 0), "stainless", segs=18, cap_start=False)
    Tube(bm, [(0, 0.12, -0.09), (0, 0.24, -0.09), (0, 0.26, -0.06), (0, 0.22, -0.03)], 0.006, "chrome")
    for i in range(4):
        a = i * 1.3
        R(bm, (math.cos(a) * 0.03, 0.04, math.sin(a) * 0.03), (math.cos(a) * 0.07, 0.24, math.sin(a) * 0.05), 0.004, "chrome")
    B(bm, (-0.06, 0.06), (0, 0.01), (-0.11, -0.07), "stainless")


META["dipper_well"] = {"ports": {"water": [0, 0, -0.09], "drain": [0, 0, 0]}}


def p_pitcher(bm):
    Lathe(bm, [(0.04, 0), (0.045, 0.06), (0.038, 0.12)], (0, 0, 0), "stainless", segs=14, cap_end=False)
    Tube(bm, [(0.0, 0.1, -0.04), (0.0, 0.09, -0.07), (0.0, 0.03, -0.065), (0.0, 0.02, -0.04)], 0.006, "stainless")


def p_tamp_station(bm):
    B(bm, (-0.1, 0.1), (0, 0.015), (-0.08, 0.08), "rubber")
    Cy(bm, 0.029, 0.02, (-0.04, 0.015, 0), "chrome", segs=14)
    Cy(bm, 0.016, 0.06, (-0.04, 0.035, 0), "wood", segs=10)
    Cy(bm, 0.045, 0.025, (0.05, 0.015, 0.0), "chrome", segs=14)
    R(bm, (0.05, 0.03, 0.04), (0.05, 0.03, 0.16), 0.011, "black")


def p_ice_maker(bm):
    """Undercounter ice machine (15 in): front door toward the staff aisle (+z); water, drain and power at the back."""
    B(bm, (-0.19, 0.19), (0.08, 0.8), (-0.3, 0.3), "stainless")
    B(bm, (-0.17, 0.17), (0.35, 0.72), (0.3, 0.32), "stainless")
    B(bm, (-0.12, 0.12), (0.69, 0.71), (0.32, 0.345), "chrome")
    for i in range(5):
        B(bm, (-0.16, 0.16), (0.1 + i * 0.04, 0.115 + i * 0.04), (0.3, 0.31), "black")
    legs4(bm, (-0.16, 0.16), (-0.27, 0.27), 0.08, 0.015, "stainless", feet=False)


META["ice_maker"] = {"ports": {"water": [-0.12, 0.12, -0.3], "drain": [0.0, 0.1, -0.3], "power": [0.12, 0.2, -0.3]}}


def p_pos(bm):
    """Till: cash drawer, staff screen toward +z, customer screen and card reader toward -z, receipt printer."""
    B(bm, (-0.21, 0.21), (0, 0.1), (-0.2, 0.2), "black")
    Cy(bm, 0.02, 0.18, (0.0, 0.1, 0.0), "black", segs=10)
    Bc(bm, (0.3, 0.2, 0.012), (0, 0.33, 0.03), "black", tilt=-20)
    Bc(bm, (0.27, 0.17, 0.004), (0, 0.332, 0.039), "glow_screen", tilt=-20)
    Bc(bm, (0.12, 0.09, 0.01), (0.12, 0.2, -0.13), "black", tilt=20)
    Bc(bm, (0.1, 0.07, 0.004), (0.12, 0.2, -0.138), "glow_screen", tilt=20)
    B(bm, (-0.2, -0.07), (0.1, 0.2), (-0.18, -0.05), "plastic_white")
    B(bm, (-0.17, -0.1), (0.2, 0.21), (-0.16, -0.08), "paper")


META["pos"] = {"ports": {"power": [0.15, 0.0, -0.2]}}


def p_tip_jar(bm):
    Lathe(bm, [(0.05, 0), (0.06, 0.02), (0.06, 0.14), (0.045, 0.16)], (0, 0, 0), "glass", segs=14, cap_end=False)
    for i in range(4):
        Lump(bm, 0.025, (0.01 * i - 0.015, 0.03 + 0.01 * i, 0.0), "plastic_green", squash=(1, 0.3, 0.7), seed=i)


def cup_stack(bm, x, z, n, r_top, h, m="paper"):
    Lathe(bm, [(r_top * 0.72, 0), (r_top, h), (r_top, h + 0.004 * n)], (x, 0, z), m, segs=14)


def p_cup_tower(bm):
    """Paper cups (8, 12, 16 oz) and lids, staged at the bar."""
    cup_stack(bm, -0.1, 0, 20, 0.04, 0.1)
    cup_stack(bm, 0.0, 0, 20, 0.045, 0.12)
    cup_stack(bm, 0.1, 0, 20, 0.047, 0.14)
    Cy(bm, 0.048, 0.08, (0.0, 0, 0.11), "black", segs=14)


def p_batch_brewer(bm):
    """Batch brewer with a thermal server under the brew basket; water and power at the back."""
    B(bm, (-0.22, 0.22), (0, 0.06), (-0.24, 0.22), "stainless")
    B(bm, (-0.22, 0.22), (0.06, 0.84), (-0.24, -0.08), "stainless")
    B(bm, (-0.22, 0.22), (0.62, 0.84), (-0.08, 0.2), "stainless")
    B(bm, (-0.15, 0.15), (0.53, 0.62), (-0.06, 0.18), "black")
    R(bm, (0.0, 0.58, 0.18), (0.0, 0.58, 0.28), 0.012, "black")
    Lathe(bm, [(0.09, 0.06), (0.1, 0.12), (0.1, 0.44), (0.06, 0.5)], (0, 0, 0.06), "stainless", segs=16)
    B(bm, (-0.1, 0.1), (0.7, 0.8), (0.2, 0.205), "glow_screen")


META["batch_brewer"] = {"ports": {"water": [-0.15, 0.0, -0.22], "power": [0.15, 0.0, -0.22]}}


def p_airpot(bm):
    Lathe(bm, [(0.08, 0), (0.085, 0.3), (0.06, 0.34)], (0, 0, 0), "stainless", segs=14)
    Cy(bm, 0.06, 0.08, (0, 0.34, 0), "black", segs=14)
    R(bm, (0, 0.38, 0.06), (0, 0.33, 0.12), 0.01, "black")


def p_blender(bm):
    B(bm, (-0.1, 0.1), (0, 0.17), (-0.11, 0.11), "black")
    Lathe(bm, [(0.06, 0.17), (0.09, 0.42)], (0, 0, 0), "glass", segs=4)
    Cy(bm, 0.09, 0.03, (0, 0.42, 0), "black", segs=4)


def p_syrup_rack(bm):
    """Six syrup bottles with pumps in a wire rack."""
    B(bm, (-0.25, 0.25), (0, 0.01), (-0.07, 0.07), "chrome")
    for i in range(6):
        x = -0.21 + i * 0.084
        Lathe(bm, [(0.035, 0.0), (0.036, 0.22), (0.015, 0.27)], (x, 0.01, 0), "glass_bottle", segs=12)
        R(bm, (x, 0.28, 0), (x, 0.34, 0), 0.008, "black")
        B(bm, (x - 0.01, x + 0.01), (0.33, 0.345), (0, 0.04), "black")
    R(bm, (-0.25, 0.1, 0.07), (0.25, 0.1, 0.07), 0.004, "chrome")


def p_coffee_bag(bm):
    """Retail coffee bag, kraft with a coloured band."""
    B(bm, (-0.06, 0.06), (0, 0.2), (-0.035, 0.035), "kraft")
    B(bm, (-0.061, 0.061), (0.08, 0.12), (-0.036, 0.036), "plastic_red")
    Bc(bm, (0.12, 0.04, 0.02), (0, 0.215, 0), "kraft", tilt=10)


def p_milk_fridge(bm):
    """Undercounter two-door fridge for milk, under the back bar beside the espresso machine."""
    B(bm, (-0.6, 0.6), (0.08, 0.84), (-0.35, 0.33), "stainless")
    for x in (-0.3, 0.3):
        B(bm, (x - 0.29, x + 0.29), (0.15, 0.82), (0.33, 0.35), "stainless")
        B(bm, (x - 0.22, x + 0.22), (0.76, 0.785), (0.35, 0.37), "chrome")
    B(bm, (-0.58, 0.58), (0.09, 0.14), (0.33, 0.34), "black")
    for x in (-0.55, 0.55):
        for z in (-0.3, 0.28):
            Cy(bm, 0.035, 0.08, (x, 0, z), "rubber", segs=10)


META["milk_fridge"] = {"ports": {"power": [0.5, 0.2, -0.35]}}


def p_hand_sink(bm):
    """Wall-hung hand sink with splash, gooseneck and wrist handles, trap and stops (heights above the floor)."""
    B(bm, (-0.215, 0.215), (0.72, 0.86), (-0.2, 0.18), "stainless")
    B(bm, (-0.215, 0.215), (0.86, 1.06), (-0.2, -0.18), "stainless")
    B(bm, (-0.17, 0.17), (0.855, 0.862), (-0.15, 0.14), "black")
    Lathe(bm, [(0.03, 0.855), (0.03, 0.862)], (0, 0, 0.0), "chrome", segs=12)
    faucet(bm, (0, 0.92, -0.17), reach=0.16, height=0.12)
    p_trap(bm, (0, 0.72, 0.0), -0.2, r=0.017)
    for x, side in ((0.08, "cold"), (-0.08, "hot")):
        angle_stop(bm, (x, 0.5, -0.2), (x * 0.6, 0.72, -0.12))


META["hand_sink"] = {"ports": {"cold": [0.08, 0.5, -0.2], "hot": [-0.08, 0.5, -0.2], "drain": [0.0, 0.6, -0.2]}}


def p_pou_heater(bm):
    """Point-of-use water heater (2.5 gal) for a hand sink far from the main heater; 240 V."""
    Cy(bm, 0.14, 0.38, (0, 0.06, 0.0), "plastic_white", segs=18)
    B(bm, (-0.1, 0.1), (0.0, 0.06), (-0.14, -0.1), "castiron")
    Tube(bm, [(-0.06, 0.44, 0.0), (-0.06, 0.5, 0.0), (-0.06, 0.5, -0.15)], 0.008, "copper")
    Tube(bm, [(0.06, 0.44, 0.0), (0.06, 0.52, 0.0), (0.06, 0.52, -0.15)], 0.008, "copper")
    B(bm, (0.13, 0.17), (0.25, 0.32), (-0.03, 0.03), "plastic_grey")


META["pou_heater"] = {"ports": {"cold_in": [-0.06, 0.5, -0.15], "hot_out": [0.06, 0.52, -0.15], "power": [0.17, 0.28, 0.0]}}


def p_soap(bm):
    B(bm, (-0.055, 0.055), (1.0, 1.2), (0, 0.1), "plastic_white")
    B(bm, (-0.03, 0.03), (1.0, 1.03), (0.06, 0.1), "plastic_grey")


def p_towel(bm):
    B(bm, (-0.15, 0.15), (1.05, 1.43), (0, 0.22), "plastic_white")
    B(bm, (-0.1, 0.1), (1.04, 1.07), (0.18, 0.2), "paper")


def p_sign_wash(bm):
    """'Employees must wash hands' style plate: made-up glyphs."""
    B(bm, (-0.1, 0.1), (1.45, 1.6), (0, 0.003), "plastic_white")
    glyphs(bm, 5, (-0.085, 1.535, 0.004), 0.009, "plastic_blue", seed=61)
    glyphs(bm, 6, (-0.085, 1.47, 0.004), 0.007, "black", seed=62)


def p_trash_slim(bm, m="plastic_grey"):
    B(bm, (-0.14, 0.14), (0, 0.76), (-0.25, 0.25), m)
    B(bm, (-0.145, 0.145), (0.74, 0.77), (-0.255, 0.255), "black")


def p_floor_sink(bm):
    """Floor sink: 12 in square receptor flush with the floor (heights from the floor: the body is below it).
    Indirect waste lines end above its rim, the air gap."""
    B(bm, (-0.15, 0.15), (-0.002, 0.006), (-0.15, 0.15), "stainless")
    for i in range(6):
        x = -0.12 + i * 0.048
        B(bm, (x - 0.012, x + 0.012), (0.0, 0.007), (-0.13, 0.0), "chrome")
    B(bm, (-0.13, 0.13), (-0.2, -0.003), (-0.13, 0.13), "porcelain")
    Cy(bm, 0.045, 0.1, (0, -0.3, 0), "castiron", segs=12)


META["floor_sink"] = {"ports": {"rim": [0, 0.0, 0.05], "drain": [0, -0.3, 0]}}


def p_floor_mat(bm):
    B(bm, (-0.45, 0.45), (0, 0.012), (-0.75, 0.75), "rubber")
    for i in range(9):
        z = -0.68 + i * 0.17
        B(bm, (-0.42, 0.42), (0.012, 0.016), (z - 0.02, z + 0.02), "rubber")


def p_condiment(bm):
    """Condiment station: cabinet with trash and recycling openings, a raised back shelf for lids and straws."""
    B(bm, (-0.45, 0.45), (0, 0.9), (-0.3, 0.3), "wood")
    B(bm, (-0.46, 0.46), (0.9, 0.93), (-0.31, 0.31), "marble")
    B(bm, (-0.44, 0.44), (0.93, 1.12), (-0.3, -0.12), "wood")
    for x in (-0.22, 0.22):
        B(bm, (x - 0.16, x + 0.16), (0.55, 0.75), (0.3, 0.31), "black")
        B(bm, (x - 0.18, x + 0.18), (0.08, 0.82), (0.3, 0.305), "wood")
    glyphs(bm, 3, (-0.32, 0.77, 0.312), 0.008, "paper", seed=71)
    glyphs(bm, 3, (0.12, 0.77, 0.312), 0.008, "plastic_green", seed=72)


META["condiment_station"] = {"surfaces": {"top": [-0.44, 0.44, -0.1, 0.29, 0.93], "riser": [-0.43, 0.43, -0.29, -0.13, 1.12]}}


def p_carafe(bm):
    Lathe(bm, [(0.055, 0), (0.06, 0.2), (0.04, 0.24)], (0, 0, 0), "stainless", segs=14)
    Cy(bm, 0.04, 0.03, (0, 0.24, 0), "black", segs=12)
    R(bm, (0, 0.18, -0.06), (0, 0.06, -0.065), 0.01, "black")


def p_sugar_caddy(bm):
    B(bm, (-0.08, 0.08), (0, 0.07), (-0.05, 0.05), "black")
    for i, m in enumerate(("paper", "plastic_yellow", "plastic_blue", "kraft")):
        B(bm, (-0.075 + i * 0.038, -0.04 + i * 0.038), (0.05, 0.09), (-0.04, 0.04), m)


def p_napkins(bm):
    B(bm, (-0.08, 0.08), (0, 0.18), (-0.06, 0.06), "stainless")
    B(bm, (-0.07, 0.07), (0.05, 0.17), (0.06, 0.065), "paper")


def p_stirrers(bm):
    Lathe(bm, [(0.03, 0), (0.035, 0.12)], (0, 0, 0), "stainless", segs=12, cap_end=False)
    rng = random.Random(3)
    for i in range(8):
        a = rng.uniform(0, 6.28)
        R(bm, (math.cos(a) * 0.01, 0.01, math.sin(a) * 0.01), (math.cos(a) * 0.03, 0.18, math.sin(a) * 0.03), 0.003, "wood_light", segs=4)


def pendant(bm, bottom):
    """Enamel dome pendant on a cord from a canopy at the ceiling; heights above the floor."""
    top = CEIL - FL
    Cy(bm, 0.06, 0.03, (0, top - 0.03, 0), "black", segs=14)
    R(bm, (0, top - 0.03, 0), (0, bottom + 0.2, 0), 0.004, "black", segs=6)
    Lathe(bm, [(0.02, bottom + 0.2), (0.05, bottom + 0.18), (0.14, bottom + 0.08), (0.18, bottom + 0.005)],
          (0, 0, 0), "enamel_green", segs=20, cap_start=False)
    Lathe(bm, [(0.175, bottom + 0.0), (0.135, bottom + 0.075), (0.045, bottom + 0.17)], (0, 0, 0), "plastic_white",
          segs=20, cap_start=False, cap_end=False)
    Lump(bm, 0.045, (0, bottom + 0.07, 0), "glow_warm", rough=0.0, subdiv=2)


def p_pendant_table(bm):
    pendant(bm, 1.6)


def p_pendant_counter(bm):
    pendant(bm, 2.05)


def p_exit_sign(bm):
    """Illuminated exit sign hung from the ceiling in front of the door (pictogram strokes, no text)."""
    top = CEIL - FL
    R(bm, (0, 2.62, 0), (0, top, 0), 0.008, "chrome", segs=6)
    B(bm, (-0.17, 0.17), (2.4, 2.62), (-0.03, 0.03), "plastic_white")
    for z in (-0.031, 0.031):
        B(bm, (-0.15, 0.15), (2.43, 2.59), (z, z + (0.002 if z > 0 else -0.002)), "glow_red")
    for z in (0.034,):
        glyphs(bm, 1, (-0.12, 2.46, z), 0.02, "plastic_white", seed=91, depth=0.003)
        R(bm, (0.0, 2.51, z), (0.11, 2.51, z), 0.008, "plastic_white", segs=4)
        R(bm, (0.08, 2.53, z), (0.11, 2.51, z), 0.006, "plastic_white", segs=4)
        R(bm, (0.08, 2.49, z), (0.11, 2.51, z), 0.006, "plastic_white", segs=4)


def p_fire_ext(bm):
    """Fire extinguisher (2-A:10-B:C) on its wall bracket, top under 5 ft (heights above the floor)."""
    B(bm, (-0.05, 0.05), (1.05, 1.3), (0, 0.02), "black")
    Cy(bm, 0.065, 0.4, (0, 0.95, 0.085), "plastic_red", segs=16)
    Lathe(bm, [(0.065, 1.35), (0.03, 1.39), (0.02, 1.41)], (0, 0, 0.085), "plastic_red", segs=16, cap_start=False)
    B(bm, (-0.02, 0.06), (1.41, 1.46), (0.06, 0.11), "black")
    Tube(bm, [(0.02, 1.43, 0.12), (0.07, 1.4, 0.14), (0.08, 1.2, 0.15), (0.06, 1.05, 0.15)], 0.008, "black")


def p_grade_card(bm):
    """Sanitary inspection grade card, taped inside the window facing the street (heights above the floor)."""
    B(bm, (-0.11, 0.11), (1.35, 1.65), (0, 0.003), "paper")
    glyphs(bm, 1, (-0.06, 1.44, 0.004), 0.04, "plastic_blue", seed=81, depth=0.002)
    glyphs(bm, 6, (-0.09, 1.38, 0.004), 0.006, "black", seed=82, depth=0.002)


def art(bm, seed):
    B(bm, (-0.3, 0.3), (1.2, 2.0), (0, 0.03), "wood")
    B(bm, (-0.26, 0.26), (1.24, 1.96), (0.03, 0.033), "paper")
    rng = random.Random(seed)
    for i in range(4):
        x0 = rng.uniform(-0.22, 0.05)
        y0 = rng.uniform(1.3, 1.7)
        B(bm, (x0, x0 + rng.uniform(0.1, 0.2)), (y0, y0 + rng.uniform(0.1, 0.25)), (0.033, 0.036),
          rng.choice(["art_a", "art_b", "art_c", "black"]))


def p_art_a(bm):
    art(bm, 1)


def p_art_b(bm):
    art(bm, 2)


def p_plant_floor(bm, dead=False):
    """Fiddle-leaf fig in a terracotta pot, by the window for the light."""
    Lathe(bm, [(0.13, 0), (0.18, 0.34), (0.19, 0.36)], (0, 0, 0), "terracotta", segs=18)
    Cy(bm, 0.17, 0.02, (0, 0.32, 0), "soil", segs=18)
    rng = random.Random(4)
    R(bm, (0, 0.33, 0), (0.02, 1.2, 0.01), 0.02, "bark")
    for i in range(22 if not dead else 0):
        y = rng.uniform(0.6, 1.4)
        a = rng.uniform(0, 6.28)
        c = (math.cos(a) * rng.uniform(0.08, 0.3), y, math.sin(a) * rng.uniform(0.08, 0.3))
        Bc(bm, (0.16, 0.01, 0.22), c, "leaf", yaw=math.degrees(-a) + 90, tilt=rng.uniform(-40, 20))
    if dead:
        for i in range(5):
            a = rng.uniform(0, 6.28)
            R(bm, (0.01, rng.uniform(0.6, 1.0), 0), (math.cos(a) * 0.25, rng.uniform(0.9, 1.25), math.sin(a) * 0.25),
              0.007, "bark", segs=5)
        for i in range(8):
            a = rng.uniform(0, 6.28)
            Bc(bm, (0.12, 0.005, 0.16), (math.cos(a) * rng.uniform(0.2, 0.5), 0.005, math.sin(a) * rng.uniform(0.2, 0.5)),
               "leaf_dry", yaw=rng.uniform(0, 180))


def p_plant_dead(bm):
    p_plant_floor(bm, dead=True)


def p_herb_pot(bm):
    Lathe(bm, [(0.055, 0), (0.07, 0.11), (0.075, 0.12)], (0, 0, 0), "terracotta", segs=14)
    rng = random.Random(8)
    for i in range(10):
        a = rng.uniform(0, 6.28)
        Lump(bm, 0.03, (math.cos(a) * 0.035, 0.15 + rng.uniform(0, 0.06), math.sin(a) * 0.035), "leaf",
             squash=(1, 0.6, 1), seed=i, subdiv=1)


def p_radiator(bm):
    """Cast-iron column radiator for one-pipe steam: inlet valve at the left, air vent at the right."""
    n = 12
    for i in range(n):
        x = -0.44 + i * 0.08
        for z in (-0.05, 0.05):
            Cy(bm, 0.022, 0.5, (x, 0.08, z), "radiator", segs=8)
        B(bm, (x - 0.035, x + 0.035), (0.05, 0.12), (-0.08, 0.08), "radiator")
        B(bm, (x - 0.035, x + 0.035), (0.56, 0.64), (-0.08, 0.08), "radiator")
    for x in (-0.42, 0.42):
        B(bm, (x - 0.03, x + 0.03), (0, 0.06), (-0.08, 0.08), "radiator")
    Tube(bm, [(-0.48, 0.12, 0.0), (-0.56, 0.12, 0.0), (-0.56, 0.0, 0.0)], 0.02, "castiron")
    Bc(bm, (0.07, 0.06, 0.06), (-0.53, 0.12, 0), "brass")
    Cy(bm, 0.04, 0.01, (-0.53, 0.16, 0), "black", segs=12)
    Cy(bm, 0.014, 0.08, (0.48, 0.46, 0.0), "chrome", segs=10)
    R(bm, (0.44, 0.45, 0.0), (0.48, 0.45, 0.0), 0.008, "chrome")


META["radiator"] = {"ports": {"steam": [-0.56, 0.0, 0.0]}}


def p_receptacle(bm):
    """Duplex receptacle on a wall plate (pivot at the plate's bottom)."""
    B(bm, (-0.035, 0.035), (0, 0.115), (0, 0.006), "plastic_white")
    for y in (0.03, 0.08):
        B(bm, (-0.017, 0.017), (y - 0.012, y + 0.012), (0.006, 0.011), "plastic_white")


META["receptacle"] = {"ports": {"power": [0, 0.057, 0]}}


def p_receptacle_30a(bm):
    """Surface box with a 30 A 240 V receptacle (6-30R) for the espresso machine."""
    B(bm, (-0.06, 0.06), (0, 0.12), (0, 0.05), "stainless")
    Cz(bm, 0.025, 0.008, (0, 0.06, 0.054), "black", segs=14)


META["receptacle_30a"] = {"ports": {"power": [0, 0.06, 0]}}


def p_coat_hooks(bm):
    B(bm, (-0.3, 0.3), (1.55, 1.64), (0, 0.02), "wood")
    for x in (-0.22, -0.07, 0.07, 0.22):
        Tube(bm, [(x, 1.6, 0.02), (x, 1.6, 0.06), (x, 1.63, 0.08)], 0.006, "brass", segs=6)


def p_awning(bm, state="as_left"):
    """Retractable storefront awning, 6.9 m wide, 1.5 m projection, striped canvas, scalloped valance. Every state
    keeps the steel frame and the end valance strips, so the variants share one bounding box and swap in place."""
    w = 6.9
    n = 14
    sw = w / n
    rng = random.Random(21)
    frame = "rust" if state == "ruined" else "castiron"
    B(bm, (-w / 2, w / 2), (0.0, 0.12), (-0.08, 0.04), frame)                          # roller box (at the wall)
    for i in range(n):
        x0 = -w / 2 + i * sw
        cloth = "canvas_green" if i % 2 else "canvas_cream"
        end = i in (0, n - 1)
        torn = (state == "damaged" and rng.random() < 0.25) or (state == "ruined" and rng.random() < 0.85)
        if not torn and state != "ruined":
            Bc(bm, (sw, 0.008, 1.55), (x0 + sw / 2, -0.35, 0.7), cloth, tilt=25)
        if end or not torn:
            Bc(bm, (sw, 0.22, 0.008), (x0 + sw / 2, -0.82, 1.43), cloth)
    R(bm, (-w / 2, -0.7, 1.43), (w / 2, -0.7, 1.43), 0.02, frame)
    for x in (-w / 2 + 0.2, w / 2 - 0.2):
        R(bm, (x, 0.05, -0.02), (x, -0.68, 1.4), 0.02, frame)


def p_awning_damaged(bm):
    p_awning(bm, "damaged")


def p_awning_ruined(bm):
    p_awning(bm, "ruined")


def p_aframe(bm):
    """Chalk A-frame specials board, set out by the door."""
    for s in (-1, 1):
        Bc(bm, (0.6, 0.95, 0.03), (0, 0.47, s * 0.13), "wood", tilt=s * 8)
        Bc(bm, (0.52, 0.75, 0.005), (0, 0.5, s * 0.148), "chalk", tilt=s * 8)
    text_lines(bm, [0.4, 0.3, 0.42, 0.25], -0.22, 0.86, 0.155, 0.01, "paper", seed=95)


def p_table_outdoor(bm):
    """Sidewalk café table: 24 in round steel top on a cross base."""
    Cy(bm, 0.3, 0.02, (0, 0.72, 0), "castiron", segs=24)
    Cy(bm, 0.025, 0.7, (0, 0.02, 0), "castiron", segs=10)
    for yaw in (0, 90):
        Bc(bm, (0.55, 0.03, 0.05), (0, 0.015, 0), "castiron", yaw=yaw)


META["table_outdoor"] = {"surfaces": {"top": [-0.2, 0.2, -0.2, 0.2, 0.74]}}


def p_chair_outdoor(bm):
    """Folding steel café chair."""
    B(bm, (-0.2, 0.2), (0.44, 0.46), (-0.2, 0.18), "castiron")
    for sx in (-1, 1):
        R(bm, (sx * 0.19, 0, 0.2), (sx * 0.19, 0.85, -0.24), 0.012, "castiron")
        R(bm, (sx * 0.19, 0, -0.22), (sx * 0.19, 0.45, 0.12), 0.012, "castiron")
    for y in (0.62, 0.72, 0.82):
        B(bm, (-0.19, 0.19), (y, y + 0.05), (-0.24 + (0.85 - y) * 0.0, -0.21), "castiron")


# =========================================================================== toilet rooms
def p_wc(bm):
    """Floor-mounted tank toilet, elongated bowl, seat at 17-19 in; stop valve on the wall to its left, and the
    floor flange 12 in out from the wall (the drain port)."""
    wz = -0.37
    Lathe(bm, [(0.11, 0.0), (0.1, 0.1), (0.13, 0.25), (0.185, 0.38), (0.19, 0.41)], (0, 0, 0.06), "porcelain",
          segs=24, squash=(1, 1.25))
    Lathe(bm, [(0.165, 0.411), (0.09, 0.33)], (0, 0, 0.06), "porcelain", segs=24, squash=(1, 1.25), cap_start=False)
    Lathe(bm, [(0.19, 0.415), (0.19, 0.44), (0.125, 0.44), (0.125, 0.415)], (0, 0, 0.06), "plastic_white",
          segs=24, squash=(1, 1.25), cap_start=False, cap_end=False)
    B(bm, (-0.2, 0.2), (0.38, 0.76), (wz + 0.005, -0.19), "porcelain")
    B(bm, (-0.21, 0.21), (0.76, 0.79), (wz, -0.18), "porcelain")
    B(bm, (-0.09, 0.09), (0.3, 0.4), (-0.22, -0.1), "porcelain")
    B(bm, (0.2, 0.215), (0.68, 0.7), (-0.25, -0.2), "chrome")                          # lever, open side
    angle_stop(bm, (-0.15, 0.18, wz), (-0.13, 0.38, -0.3))


META["wc"] = {"ports": {"water": [-0.15, 0.18, -0.37], "drain": [0.0, 0.0, -0.065]}}


def p_lav(bm):
    """Wall-hung lavatory (rim 34 in, knee space under it, trap and supplies insulated) with a single-lever tap."""
    rings = [ring_pts(0.19, 0.15, 0.7, 24, 2.6), ring_pts(0.255, 0.215, 0.8, 24, 3.2), ring_pts(0.255, 0.215, 0.84, 24, 3.2),
             ring_pts(0.215, 0.17, 0.846, 24, 3.2), ring_pts(0.13, 0.09, 0.76, 24, 2.6)]
    loft(bm, rings, "porcelain")
    Cy(bm, 0.02, 0.1, (0, 0.846, -0.17), "chrome", segs=12)
    Tube(bm, [(0, 0.93, -0.17), (0, 0.95, -0.12), (0, 0.92, -0.06)], 0.01, "chrome")
    R(bm, (0, 0.95, -0.17), (0, 0.97, -0.24), 0.008, "chrome")
    p_trap(bm, (0, 0.76, -0.02), -0.215, r=0.022, m="plastic_white")
    for x in (0.08, -0.08):
        angle_stop(bm, (x, 0.55, -0.215), (x * 0.4, 0.76, -0.14))


META["lav"] = {"ports": {"cold": [0.08, 0.55, -0.215], "hot": [-0.08, 0.55, -0.215], "drain": [0.0, 0.64, -0.215]}}


def grab_bar(bm, L):
    y = 0.86
    R(bm, (-L / 2 + 0.05, y, 0.045), (L / 2 - 0.05, y, 0.045), 0.019, "chrome", segs=12)
    for x in (-L / 2 + 0.05, L / 2 - 0.05):
        R(bm, (x, y, 0.045), (x, y, 0.004), 0.019, "chrome", segs=12)
        Cz(bm, 0.038, 0.006, (x, y, 0.003), "chrome", segs=14)


def p_grab_42(bm):
    grab_bar(bm, 1.07)


def p_grab_36(bm):
    grab_bar(bm, 0.91)


def p_tp(bm):
    B(bm, (-0.14, 0.14), (0.6, 0.76), (0, 0.11), "stainless")
    for x in (-0.07, 0.07):
        Cz(bm, 0.055, 0.1, (x, 0.65, 0.06), "paper", segs=14)


def p_mirror(bm):
    B(bm, (-0.3, 0.3), (1.0, 1.9), (0, 0.012), "chrome")
    B(bm, (-0.285, 0.285), (1.015, 1.885), (0.012, 0.016), "mirror")


def p_trash_pedal(bm):
    Lathe(bm, [(0.13, 0), (0.14, 0.4), (0.13, 0.42)], (0, 0, 0), "stainless", segs=18)
    B(bm, (-0.05, 0.05), (0.0, 0.03), (0.13, 0.19), "black")


def p_changing(bm):
    B(bm, (-0.45, 0.45), (0.85, 1.35), (0, 0.1), "plastic_grey")
    B(bm, (-0.4, 0.4), (0.9, 1.3), (0.1, 0.105), "plastic_white")
    glyphs(bm, 2, (-0.04, 1.18, 0.106), 0.015, "plastic_blue", seed=101)


def p_restroom_sign(bm):
    """Restroom sign on the latch side, centred 60 in up: pictogram strokes and a row of tactile dots."""
    B(bm, (-0.075, 0.075), (1.42, 1.62), (0, 0.004), "black")
    Cz(bm, 0.018, 0.003, (0, 1.565, 0.006), "plastic_white", segs=12)
    R(bm, (0, 1.545, 0.006), (0, 1.48, 0.006), 0.01, "plastic_white", segs=4)
    R(bm, (-0.03, 1.52, 0.006), (0.03, 1.52, 0.006), 0.007, "plastic_white", segs=4)
    for i in range(5):
        Cz(bm, 0.003, 0.004, (-0.03 + i * 0.015, 1.44, 0.006), "plastic_white", segs=6)


def p_exhaust_fan(bm):
    """Ceiling exhaust fan grille (toilet rooms need mechanical exhaust)."""
    y = CEIL - FL
    B(bm, (-0.15, 0.15), (y - 0.025, y), (-0.15, 0.15), "plastic_white")
    for i in range(6):
        z = -0.11 + i * 0.045
        B(bm, (-0.12, 0.12), (y - 0.03, y - 0.025), (z - 0.01, z + 0.01), "plastic_grey")


# =========================================================================== back of house
def bowl(bm, x0, x1, z0, z1, y0, y1, m="stainless", t=0.012):
    B(bm, (x0, x1), (y0, y0 + t), (z0, z1), m)
    B(bm, (x0, x1), (y0, y1), (z0, z0 + t), m)
    B(bm, (x0, x1), (y0, y1), (z1 - t, z1), m)
    B(bm, (x0, x0 + t), (y0, y1), (z0, z1), m)
    B(bm, (x1 - t, x1), (y0, y1), (z0, z1), m)


def splash_faucet(bm, x, y, z, reach=0.3):
    B(bm, (x - 0.1, x + 0.1), (y - 0.03, y + 0.03), (z, z + 0.05), "chrome")
    for dx in (-0.08, 0.08):
        Cz(bm, 0.02, 0.04, (x + dx, y + 0.05, z + 0.04), "chrome", segs=10)
        R(bm, (x + dx, y + 0.05, z + 0.06), (x + dx, y + 0.12, z + 0.06), 0.006, "chrome")
    Tube(bm, [(x, y, z + 0.05), (x, y + 0.02, z + 0.1), (x, y + 0.02, z + 0.1 + reach), (x, y - 0.05, z + 0.12 + reach)],
         0.011, "chrome")


def p_sink_3comp(bm):
    """Three-compartment sink (90 in): wash, rinse, sanitise, a drainboard each side, splash faucets; the bowls'
    lever wastes join under them and drop at the left end, toward the grease interceptor."""
    L, H = 2.29, 0.9
    for x in (-0.46, 0.0, 0.46):
        bowl(bm, x - 0.22, x + 0.22, -0.27, 0.27, H - 0.33, H - 0.01)
        Cy(bm, 0.03, 0.12, (x, H - 0.45, 0.0), "chrome", segs=12)
    for x0, x1 in ((-L / 2, -0.69), (0.69, L / 2)):
        B(bm, (x0, x1), (H - 0.03, H), (-0.3, 0.3), "stainless")
    B(bm, (-L / 2, L / 2), (H - 0.06, H + 0.01), (0.27, 0.33), "stainless")
    B(bm, (-L / 2, L / 2), (H - 0.03, H), (-0.33, -0.27), "stainless")
    for x in (-0.69, -0.23, 0.23, 0.69):
        B(bm, (x - 0.01, x + 0.01), (H - 0.03, H), (-0.27, 0.27), "stainless")
    B(bm, (-L / 2, L / 2), (H, H + 0.25), (-0.33, -0.31), "stainless")
    B(bm, (-L / 2, L / 2), (H + 0.24, H + 0.26), (-0.33, -0.28), "stainless")
    splash_faucet(bm, -0.23, H + 0.15, -0.31)
    splash_faucet(bm, 0.23, H + 0.15, -0.31)
    for x in (-1.1, -0.46, 0.46, 1.1):
        for z in (-0.27, 0.27):
            Cy(bm, 0.02, H - 0.33 if abs(x) < 1 else H - 0.03, (x, 0, z), "stainless", segs=10)
            Cy(bm, 0.03, 0.03, (x, 0, z), "stainless", segs=10)
    R(bm, (-1.1, 0.2, 0.27), (1.1, 0.2, 0.27), 0.012, "stainless")
    R(bm, (-1.1, 0.2, -0.27), (1.1, 0.2, -0.27), 0.012, "stainless")
    Tube(bm, [(0.46, H - 0.45, 0.0), (0.46, 0.42, 0.0), (-0.95, 0.42, 0.0), (-0.95, 0.35, 0.0)], 0.024, "chrome", segs=10)
    for x in (-0.46, 0.0):
        R(bm, (x, H - 0.45, 0.0), (x, 0.42, 0.0), 0.024, "chrome", segs=10)


META["sink_3comp"] = {"ports": {"cold": [0.15, 1.05, -0.33], "hot": [-0.15, 1.05, -0.33], "drain": [-0.95, 0.35, 0.0]},
                      "surfaces": {"board_l": [-1.13, -0.71, -0.26, 0.26, 0.9], "board_r": [0.71, 1.13, -0.26, 0.26, 0.9],
                                   "bowl_1": [-0.66, -0.26, -0.25, 0.25, 0.58], "bowl_2": [-0.2, 0.2, -0.25, 0.25, 0.58],
                                   "bowl_3": [0.26, 0.66, -0.25, 0.25, 0.58]}}


def p_prep_sink(bm):
    """Single-bowl food prep sink with a drainboard; its waste ends over the floor sink (indirect, air gap)."""
    H = 0.9
    bowl(bm, -0.39, 0.07, -0.27, 0.27, H - 0.33, H - 0.01)
    B(bm, (0.07, 0.4), (H - 0.03, H), (-0.3, 0.3), "stainless")
    B(bm, (-0.4, 0.4), (H - 0.06, H + 0.01), (0.27, 0.33), "stainless")
    B(bm, (-0.4, 0.4), (H, H + 0.25), (-0.33, -0.31), "stainless")
    splash_faucet(bm, -0.16, H + 0.15, -0.31, reach=0.25)
    for x in (-0.37, 0.37):
        for z in (-0.27, 0.27):
            Cy(bm, 0.02, H - 0.03, (x, 0, z), "stainless", segs=10)
    R(bm, (-0.16, H - 0.33, 0.0), (-0.16, 0.3, 0.0), 0.02, "chrome", segs=10)


META["prep_sink"] = {"ports": {"cold": [-0.08, 1.05, -0.33], "hot": [-0.24, 1.05, -0.33], "drain": [-0.16, 0.3, 0.0]},
                     "surfaces": {"board": [0.09, 0.38, -0.26, 0.26, 0.9]}}


def p_interceptor(bm):
    """Grease interceptor on the floor under the pot sink: flow control and vent on the inlet, bolted lid."""
    B(bm, (-0.23, 0.23), (0, 0.32), (-0.18, 0.18), "castiron")
    B(bm, (-0.24, 0.24), (0.32, 0.35), (-0.19, 0.19), "castiron")
    for x in (-0.2, 0.2):
        for z in (-0.16, 0.16):
            Cy(bm, 0.012, 0.015, (x, 0.35, z), "chrome", segs=6)
    Cx(bm, 0.03, 0.08, (-0.27, 0.3, 0.0), "castiron")
    Cx(bm, 0.03, 0.08, (0.27, 0.22, 0.0), "castiron")
    Cy(bm, 0.025, 0.2, (-0.31, 0.3, 0.0), "castiron", segs=10)


META["interceptor"] = {"ports": {"inlet": [-0.31, 0.3, 0.0], "outlet": [0.31, 0.22, 0.0]}}


def p_mop_sink(bm):
    """Floor-mounted mop basin (24 in) with a wall faucet: vacuum breaker, hose thread, bucket hook."""
    bowl(bm, -0.305, 0.305, -0.305, 0.305, 0, 0.25, m="plastic_white", t=0.05)
    Cy(bm, 0.05, 0.005, (0, 0.05, 0), "chrome", segs=12)
    B(bm, (-0.12, 0.12), (0.95, 1.03), (-0.305, -0.26), "chrome")
    Cy(bm, 0.025, 0.2, (0, 1.03, -0.27), "chrome", segs=10)
    Tube(bm, [(0, 0.99, -0.26), (0, 0.99, -0.18), (0, 0.9, -0.17)], 0.014, "chrome")
    for x in (-0.1, 0.1):
        Cz(bm, 0.022, 0.05, (x, 1.0, -0.24), "chrome", segs=10)
    Tube(bm, [(0, 0.88, -0.17), (0.05, 0.6, -0.12), (0.12, 0.3, -0.05), (0.15, 0.1, 0.05), (0.05, 0.06, 0.12)],
         0.012, "plastic_green")


META["mop_sink"] = {"ports": {"cold": [0.1, 1.0, -0.305], "hot": [-0.1, 1.0, -0.305], "drain": [0, 0.0, 0]}}


def p_mop_bucket(bm):
    bowl(bm, -0.22, 0.22, -0.17, 0.17, 0.08, 0.42, m="plastic_yellow", t=0.02)
    B(bm, (-0.2, 0.2), (0.08, 0.25), (-0.15, 0.15), "water")
    B(bm, (-0.12, 0.12), (0.42, 0.6), (-0.17, -0.05), "plastic_yellow")
    for x in (-0.18, 0.18):
        for z in (-0.13, 0.13):
            Cy(bm, 0.03, 0.06, (x, 0.02, z), "black", segs=8)
    R(bm, (0.0, 0.1, 0.05), (0.06, 1.35, -0.1), 0.014, "plastic_blue")
    Lump(bm, 0.1, (0.0, 0.15, 0.05), "paper", squash=(1, 0.6, 1), seed=2)


def p_mop_rack(bm):
    """Wall rack holding a mop, broom and squeegee, heads down to drip into the mop sink."""
    B(bm, (-0.35, 0.35), (1.45, 1.53), (0, 0.04), "plastic_grey")
    for x, head in ((-0.22, "mop"), (0.0, "broom"), (0.22, "squeegee")):
        R(bm, (x, 0.22, 0.06), (x, 1.62, 0.06), 0.013, "plastic_blue" if head != "broom" else "wood_light")
        if head == "mop":
            Lump(bm, 0.09, (x, 0.18, 0.06), "paper", squash=(0.8, 1.4, 0.8), seed=5)
        elif head == "broom":
            B(bm, (x - 0.15, x + 0.15), (0.12, 0.2), (0.03, 0.09), "black")
            B(bm, (x - 0.15, x + 0.15), (0.0, 0.12), (0.04, 0.08), "plastic_red")
        else:
            B(bm, (x - 0.2, x + 0.2), (0.15, 0.22), (0.05, 0.07), "rubber")


def p_wet_sign(bm):
    for s in (-1, 1):
        Bc(bm, (0.3, 0.62, 0.012), (0, 0.31, s * 0.09), "plastic_yellow", tilt=s * 12)
    glyphs(bm, 1, (-0.04, 0.38, 0.16), 0.025, "black", seed=111, depth=0.004)


def p_chem_shelf(bm):
    """Low wall shelf for cleaning chemicals, below and away from food and clean dishes."""
    B(bm, (-0.3, 0.3), (0.5, 0.52), (0, 0.22), "stainless")
    for x in (-0.25, 0.25):
        B(bm, (x - 0.01, x + 0.01), (0.4, 0.52), (0, 0.02), "stainless")
    for i, m in enumerate(("plastic_blue", "plastic_red", "plastic_yellow", "plastic_green")):
        x = -0.22 + i * 0.12
        Lathe(bm, [(0.035, 0.52), (0.04, 0.7), (0.012, 0.74)], (x, 0, 0.1), m, segs=10)
        B(bm, (x - 0.012, x + 0.012), (0.74, 0.79), (0.09, 0.14), "plastic_white")
    B(bm, (0.2, 0.29), (0.52, 0.8), (0.04, 0.18), "plastic_white")


def p_wire_shelf(bm):
    """Chrome wire shelving, 48 x 18 x 74 in, four decks (dry goods off the floor)."""
    for x in (-0.6, 0.6):
        for z in (-0.22, 0.22):
            Cy(bm, 0.013, 1.88, (x, 0, z), "chrome", segs=8)
    for y in (0.15, 0.62, 1.1, 1.58):
        for z in (-0.22, 0.22):
            R(bm, (-0.6, y, z), (0.6, y, z), 0.008, "chrome", segs=6)
        for x in (-0.6, 0.6):
            R(bm, (x, y, -0.22), (x, y, 0.22), 0.008, "chrome", segs=6)
        for i in range(10):
            x = -0.55 + i * 0.122
            R(bm, (x, y, -0.22), (x, y, 0.22), 0.004, "chrome", segs=4)


META["wire_shelf"] = {"surfaces": {"l1": [-0.58, 0.58, -0.21, 0.21, 0.16], "l2": [-0.58, 0.58, -0.21, 0.21, 0.63],
                                   "l3": [-0.58, 0.58, -0.21, 0.21, 1.11], "l4": [-0.58, 0.58, -0.21, 0.21, 1.59]}}


def p_work_table(bm):
    """Stainless work table (60 x 30 in) with a splash and an undershelf."""
    B(bm, (-0.76, 0.76), (0.87, 0.91), (-0.38, 0.38), "stainless")
    B(bm, (-0.76, 0.76), (0.91, 1.01), (-0.38, -0.365), "stainless")
    for x in (-0.7, 0.7):
        for z in (-0.32, 0.32):
            Cy(bm, 0.02, 0.87, (x, 0, z), "stainless", segs=10)
    B(bm, (-0.72, 0.72), (0.24, 0.27), (-0.34, 0.34), "stainless")


META["work_table"] = {"surfaces": {"top": [-0.74, 0.74, -0.36, 0.37, 0.91], "under": [-0.7, 0.7, -0.33, 0.33, 0.27]}}


def p_oven(bm):
    """Countertop convection oven for pastries (240 V)."""
    B(bm, (-0.3, 0.3), (0.04, 0.58), (-0.27, 0.27), "stainless")
    B(bm, (-0.24, 0.16), (0.1, 0.5), (0.27, 0.285), "black")
    B(bm, (-0.2, 0.12), (0.15, 0.45), (0.285, 0.29), "glass")
    for y in (0.45, 0.35, 0.25):
        Cz(bm, 0.018, 0.02, (0.23, y, 0.28), "black", segs=10)
    for x in (-0.25, 0.25):
        for z in (-0.22, 0.22):
            Cy(bm, 0.02, 0.04, (x, 0, z), "black", segs=8)


META["oven"] = {"ports": {"power": [0.22, 0.1, -0.27]}}


def p_reach_in(bm):
    """One-door reach-in refrigerator."""
    B(bm, (-0.35, 0.35), (0.1, 2.05), (-0.4, 0.38), "stainless")
    B(bm, (-0.34, 0.34), (0.15, 1.8), (0.38, 0.41), "stainless")
    B(bm, (0.27, 0.3), (0.8, 1.3), (0.41, 0.45), "chrome")
    B(bm, (-0.34, 0.34), (1.82, 2.0), (0.38, 0.39), "black")
    for x in (-0.3, 0.3):
        for z in (-0.35, 0.33):
            Cy(bm, 0.04, 0.1, (x, 0, z), "rubber", segs=10)


META["reach_in"] = {"ports": {"power": [0.25, 0.3, -0.4]}}


def p_panel(bm):
    """Café electrical panel (heights above the floor; top breaker under 6 ft 7 in)."""
    B(bm, (-0.25, 0.25), (1.1, 2.0), (0, 0.1), "plastic_grey")
    B(bm, (-0.23, 0.23), (1.12, 1.98), (0.1, 0.105), "plastic_grey")
    B(bm, (0.17, 0.2), (1.5, 1.6), (0.105, 0.12), "black")
    B(bm, (-0.15, 0.1), (1.6, 1.9), (0.105, 0.107), "paper")
    glyphs(bm, 6, (-0.14, 1.85, 0.108), 0.006, "black", seed=121, depth=0.001)
    for x in (-0.15, -0.05, 0.05, 0.15):
        Cy(bm, 0.012, 0.12, (x, 0.98, 0.05), "stainless", segs=8)


META["panel"] = {"ports": {"bus_top": [0, 1.95, 0.0], "bus_bottom": [0, 1.15, 0.0]}}


def p_first_aid(bm):
    B(bm, (-0.15, 0.15), (1.3, 1.65), (0, 0.1), "plastic_white")
    B(bm, (-0.06, 0.06), (1.455, 1.495), (0.1, 0.103), "plastic_green")
    B(bm, (-0.02, 0.02), (1.415, 1.535), (0.1, 0.103), "plastic_green")


def p_corkboard(bm):
    """Staff notice board: schedule, certificates, notices (made-up glyphs)."""
    B(bm, (-0.45, 0.45), (1.3, 1.9), (0, 0.015), "kraft")
    rng = random.Random(131)
    for i in range(6):
        x = -0.4 + (i % 3) * 0.28
        y = 1.62 if i < 3 else 1.35
        B(bm, (x, x + 0.21), (y, y + 0.27), (0.015, 0.017), "paper")
        text_lines(bm, [0.18, 0.15, 0.17, 0.12], x + 0.01, y + 0.26, 0.018, 0.005, "black", seed=rng.randint(0, 999))
        Cz(bm, 0.006, 0.01, (x + 0.1, y + 0.25, 0.02), "plastic_red", segs=6)


def p_dish_shelf(bm):
    """Wall-mounted drying shelf over the pot sink."""
    B(bm, (-0.6, 0.6), (1.45, 1.47), (0, 0.3), "stainless")
    for i in range(10):
        x = -0.54 + i * 0.12
        B(bm, (x - 0.03, x + 0.03), (1.448, 1.472), (0.05, 0.27), "black")
    for x in (-0.5, 0.5):
        B(bm, (x - 0.01, x + 0.01), (1.25, 1.47), (0, 0.02), "stainless")
        R(bm, (x, 1.27, 0.01), (x, 1.45, 0.25), 0.008, "stainless")


META["dish_shelf"] = {"surfaces": {"shelf": [-0.58, 0.58, 0.02, 0.28, 1.47]}}


def p_bus_tub(bm):
    """Bus tub with dirty cups and saucers, left on the bus station."""
    bowl(bm, -0.26, 0.26, -0.19, 0.19, 0, 0.18, m="plastic_grey", t=0.01)
    for i in range(4):
        Lathe(bm, [(0.03, 0.01), (0.04, 0.08)], (-0.15 + i * 0.1, 0, 0.05 * (i % 2)), "porcelain", segs=12, cap_end=False)
    B(bm, (-0.2, 0.2), (0.01, 0.025), (-0.15, -0.05), "porcelain")


def p_sheet_pans(bm):
    for i in range(4):
        y = i * 0.026
        B(bm, (-0.23, 0.23), (y, y + 0.004), (-0.165, 0.165), "stainless")
        for zz in (-0.165, 0.161):
            B(bm, (-0.23, 0.23), (y, y + 0.025), (zz, zz + 0.004), "stainless")


def p_step_stool(bm):
    B(bm, (-0.2, 0.2), (0.22, 0.25), (-0.05, 0.2), "plastic_grey")
    B(bm, (-0.2, 0.2), (0.45, 0.48), (-0.2, 0.05), "plastic_grey")
    for x in (-0.18, 0.18):
        B(bm, (x - 0.02, x + 0.02), (0, 0.48), (-0.2, 0.2), "plastic_grey")


def p_milk_crate(bm, m="plastic_blue"):
    bowl(bm, -0.165, 0.165, -0.165, 0.165, 0, 0.28, m=m, t=0.015)
    for i in range(3):
        y = 0.07 + i * 0.07
        for s in (-1, 1):
            B(bm, (-0.12, 0.12), (y, y + 0.03), (s * 0.165 - 0.009, s * 0.165 + 0.009), "black")


def p_milk_crate_red(bm):
    p_milk_crate(bm, "plastic_red")


def case(bm, w, h, d, seed):
    B(bm, (-w / 2, w / 2), (0, h), (-d / 2, d / 2), "kraft")
    B(bm, (-w / 2 - 0.001, w / 2 + 0.001), (h - 0.002, h + 0.001), (-0.025, 0.025), "plastic_grey")
    glyphs(bm, 3, (-w / 2 + 0.03, h * 0.6, d / 2 + 0.001), 0.012, "black", seed=seed, depth=0.001)


def p_case_cups(bm):
    case(bm, 0.5, 0.38, 0.36, 141)


def p_case_small(bm):
    case(bm, 0.34, 0.24, 0.28, 142)


def p_case_coffee(bm):
    """Case of 5 lb coffee bags."""
    case(bm, 0.42, 0.3, 0.3, 143)


def p_paper_pack(bm):
    """12-pack of toilet rolls for the restrooms."""
    for i in range(4):
        for j in range(3):
            Cy(bm, 0.055, 0.11, (-0.165 + i * 0.11, 0, -0.11 + j * 0.11), "plastic_white", segs=12)
            Cy(bm, 0.055, 0.11, (-0.165 + i * 0.11, 0.11, -0.11 + j * 0.11), "plastic_white", segs=12)


def p_fluorescent(bm):
    """Two-tube fluorescent strip on the ceiling (back of house, cellar)."""
    y = CEIL - FL
    B(bm, (-0.61, 0.61), (y - 0.05, y), (-0.08, 0.08), "plastic_white")
    for z in (-0.04, 0.04):
        Cx(bm, 0.013, 1.2, (0, y - 0.065, z), "glow_cool", segs=8)


# =========================================================================== cellar
def p_gate_valve(bm):
    """Main house valve (gate valve): pipe axis along x at 0.06 m."""
    B(bm, (-0.06, 0.06), (0.0, 0.12), (-0.05, 0.05), "brass")
    Cx(bm, 0.035, 0.16, (0, 0.06, 0), "brass", segs=12)
    Cy(bm, 0.012, 0.14, (0, 0.12, 0), "brass", segs=8)
    Ring(bm, 0.05, 0.008, (0, 0.27, 0), "plastic_red")


META["gate_valve"] = {"ports": {"axis": [0, 0.06, 0]}}


def p_water_meter(bm):
    """Water meter (1.5 in) on the service: axis along x at 0.07 m, register on top."""
    B(bm, (-0.13, 0.13), (0.0, 0.13), (-0.07, 0.07), "brass")
    for x in (-0.15, 0.15):
        Cx(bm, 0.05, 0.03, (x, 0.07, 0), "brass", segs=12)
    Cy(bm, 0.07, 0.06, (0, 0.13, 0), "brass", segs=16)
    Cy(bm, 0.06, 0.01, (0, 0.19, 0), "glass", segs=16)
    Cy(bm, 0.055, 0.004, (0, 0.186, 0), "paper", segs=16)


META["water_meter"] = {"ports": {"axis": [0, 0.07, 0]}}


def p_rpz(bm):
    """Reduced-pressure-zone backflow preventer: two checks between shutoffs, test cocks, and the relief valve
    discharging through an air-gap funnel to the floor drain below. Axis along x at 0.45 m."""
    a = 0.45
    for x in (-0.12, 0.12):
        B(bm, (x - 0.09, x + 0.09), (a - 0.08, a + 0.1), (-0.07, 0.07), "brass")
    for x in (-0.3, 0.3):
        Cx(bm, 0.04, 0.12, (x, a, 0), "brass", segs=12)
        B(bm, (x - 0.015, x + 0.015), (a + 0.04, a + 0.07), (-0.01, 0.12), "plastic_yellow")
    for x in (-0.2, 0.0, 0.2):
        Cy(bm, 0.008, 0.05, (x, a + 0.1, 0.03), "brass", segs=6)
    B(bm, (-0.06, 0.06), (a - 0.2, a - 0.08), (-0.06, 0.06), "brass")
    Lathe(bm, [(0.02, a - 0.35), (0.06, a - 0.25), (0.06, a - 0.22)], (0, 0, 0), "brass", segs=12, cap_end=False)
    R(bm, (0, a - 0.35, 0), (0, 0.0, 0), 0.02, "castiron")


META["rpz"] = {"ports": {"axis": [0, 0.45, 0], "relief": [0, 0.0, 0]}}


def p_sump(bm):
    """Sump pit in the cellar slab under the backflow preventer: a basin liner with a submersible pump, its float,
    and the discharge riser with a check valve. The RPZ's relief water lands on the grate; groundwater seeps in."""
    Lathe(bm, [(0.0, -0.6), (0.23, -0.6), (0.23, 0.0), (0.27, 0.0), (0.27, 0.012)], (0, 0, 0), "black", segs=20,
          cap_start=False, cap_end=False)
    Cy(bm, 0.225, 0.004, (0, -0.42, 0), "water", segs=20)
    Cy(bm, 0.1, 0.26, (-0.05, -0.6, 0), "castiron", segs=14)                          # pump
    Cy(bm, 0.07, 0.06, (-0.05, -0.34, 0), "castiron", segs=14)
    R(bm, (-0.05, -0.36, 0.09), (-0.05, -0.3, 0.16), 0.006, "black", segs=6)             # float tether
    Lump(bm, 0.03, (-0.05, -0.3, 0.17), "plastic_white", subdiv=1)
    R(bm, (0.04, -0.4, 0), (0.12, -0.4, 0), 0.025, "plastic_white", segs=10)
    R(bm, (0.12, -0.4, 0), (0.12, 0.5, 0), 0.025, "plastic_white", segs=10)               # discharge riser
    Cy(bm, 0.04, 0.12, (0.12, 0.2, 0), "plastic_grey", segs=10)                          # check valve
    R(bm, (-0.05, -0.31, 0), (-0.15, 0.05, 0), 0.006, "black", segs=6)                    # pump cord
    for i in range(7):                                                                    # grate
        z = -0.21 + i * 0.07
        hw = math.sqrt(max(0.0, 0.25 ** 2 - z * z))
        B(bm, (-hw, hw), (0.012, 0.022), (z - 0.006, z + 0.006), "castiron")


META["sump"] = {"ports": {"discharge": [0.12, 0.5, 0.0], "power": [-0.15, 0.05, 0.0], "rim": [0.0, 0.02, 0.0]}}


def p_water_heater(bm):
    """Electric 50 gal water heater in a drain pan: cold in and hot out on top, T&P relief piped down to 6 in."""
    Cy(bm, 0.3, 0.06, (0, 0, 0), "stainless", segs=20)
    Cy(bm, 0.28, 1.4, (0, 0.03, 0), "plastic_white", segs=20)
    Lathe(bm, [(0.28, 1.43), (0.2, 1.5), (0.06, 1.52)], (0, 0, 0), "plastic_white", segs=20, cap_start=False)
    for x in (-0.12, 0.12):
        Cy(bm, 0.02, 0.08, (x, 1.48, 0), "brass", segs=10)
    Bc(bm, (0.06, 0.06, 0.06), (0.29, 1.3, 0), "brass")
    Tube(bm, [(0.32, 1.3, 0), (0.36, 1.3, 0), (0.36, 0.15, 0)], 0.012, "copper")
    B(bm, (-0.1, 0.1), (1.1, 1.25), (0.27, 0.3), "plastic_grey")
    Cz(bm, 0.02, 0.06, (0, 0.2, 0.3), "brass", segs=8)
    glyphs(bm, 4, (-0.08, 0.9, 0.282), 0.01, "black", seed=151, depth=0.002)


META["water_heater"] = {"ports": {"cold_in": [-0.12, 1.56, 0], "hot_out": [0.12, 1.56, 0], "power": [0.0, 1.18, 0.3]}}


def p_boiler(bm):
    """Sectional cast-iron steam boiler (the building's, for every radiator above): gas burner in front, gauge
    glass, safety valve, header on top, flue to the chimney (local -x)."""
    B(bm, (-0.6, 0.6), (0, 0.12), (-0.5, 0.5), "concrete")
    B(bm, (-0.55, 0.55), (0.12, 1.45), (-0.45, 0.45), "jacket")
    B(bm, (-0.3, 0.3), (0.2, 0.55), (0.45, 0.6), "black")
    B(bm, (-0.25, 0.25), (0.25, 0.5), (0.6, 0.62), "plastic_red")
    Tube(bm, [(0.65, 0.45, 0.3), (0.45, 0.45, 0.55), (0.25, 0.4, 0.6)], 0.02, "castiron")
    Bc(bm, (0.07, 0.07, 0.07), (0.55, 0.45, 0.42), "brass")
    R(bm, (0.5, 0.9, 0.46), (0.5, 1.15, 0.46), 0.01, "glass", segs=8)
    for y in (0.88, 1.17):
        Bc(bm, (0.04, 0.03, 0.04), (0.5, y, 0.46), "chrome")
    Cy(bm, 0.03, 0.1, (-0.3, 1.45, 0.2), "brass", segs=10)
    Cy(bm, 0.045, 0.06, (0.0, 1.45, 0.3), "chrome", segs=12)
    for x in (-0.25, 0.25):
        R(bm, (x, 1.45, -0.25), (x, 2.0, -0.25), 0.045, "castiron", segs=12)
    R(bm, (-0.3, 2.0, -0.25), (0.4, 2.0, -0.25), 0.05, "castiron", segs=12)
    R(bm, (0.35, 2.0, -0.25), (0.35, 2.06, -0.25), 0.05, "castiron", segs=12)
    Tube(bm, [(0.0, 1.45, 0.05), (0.0, 1.75, 0.05), (-0.2, 1.8, 0.05), (-1.4, 1.8, 0.05)], 0.1, "jacket", segs=14)


META["boiler"] = {"ports": {"steam": [0.35, 2.06, -0.25], "gas": [0.65, 0.45, 0.3]}}


def p_gas_meter(bm):
    """Diaphragm gas meter hung on the service: inlet and outlet swivels on top."""
    B(bm, (-0.18, 0.18), (0.0, 0.36), (-0.12, 0.12), "plastic_grey")
    for x in (-0.1, 0.1):
        Cy(bm, 0.03, 0.08, (x, 0.36, 0), "castiron", segs=10)
    B(bm, (-0.08, 0.08), (0.15, 0.25), (0.12, 0.125), "glass")


META["gas_meter"] = {"ports": {"inlet": [-0.1, 0.44, 0], "outlet": [0.1, 0.44, 0]}}


def p_elec_service(bm):
    """Service equipment on a plywood backboard: meter socket and meter, then the main disconnect feeding the café
    panel upstairs (heights above the cellar floor)."""
    B(bm, (-0.6, 0.6), (1.0, 2.2), (0, 0.02), "subfloor")
    B(bm, (-0.45, -0.15), (1.4, 1.85), (0.02, 0.14), "plastic_grey")
    Cz(bm, 0.09, 0.12, (-0.3, 1.62, 0.2), "glass", segs=18)
    Cz(bm, 0.075, 0.01, (-0.3, 1.62, 0.15), "paper", segs=18)
    B(bm, (0.05, 0.45), (1.3, 1.95), (0.02, 0.2), "plastic_grey")
    B(bm, (0.4, 0.43), (1.5, 1.7), (0.2, 0.26), "black")
    R(bm, (-0.15, 1.62, 0.08), (0.05, 1.62, 0.08), 0.025, "stainless")
    Cy(bm, 0.025, 0.25, (0.25, 1.95, 0.1), "stainless", segs=10)


META["elec_service"] = {"ports": {"service": [-0.3, 1.62, 0.0], "feeder": [0.25, 2.2, 0.1]}}


def p_cellar_light(bm):
    """Porcelain lampholder and bare bulb with a pull chain, screwed to a joist (heights above the cellar floor)."""
    top = JOIST_BOT - CELLAR
    Cy(bm, 0.05, 0.04, (0, top - 0.04, 0), "plastic_white", segs=14)
    Lump(bm, 0.035, (0, top - 0.09, 0), "glow_warm", rough=0.0, subdiv=2)
    R(bm, (0.03, top - 0.05, 0), (0.03, top - 0.45, 0), 0.002, "chrome", segs=4)


def p_cellar_shelf(bm):
    """Steel-angle shelving with plank shelves for stock delivered down the sidewalk chute."""
    for x in (-0.88, 0.88):
        for z in (-0.28, 0.28):
            B(bm, (x - 0.02, x + 0.02), (0, 1.8), (z - 0.02, z + 0.02), "castiron")
    for y in (0.1, 0.6, 1.1, 1.6):
        B(bm, (-0.9, 0.9), (y, y + 0.025), (-0.3, 0.3), "subfloor")


META["cellar_shelf"] = {"surfaces": {"l1": [-0.86, 0.86, -0.28, 0.28, 0.125], "l2": [-0.86, 0.86, -0.28, 0.28, 0.625],
                                     "l3": [-0.86, 0.86, -0.28, 0.28, 1.125], "l4": [-0.86, 0.86, -0.28, 0.28, 1.625]}}


def p_hand_truck(bm):
    for x in (-0.18, 0.18):
        R(bm, (x, 0.12, -0.05), (x, 1.2, -0.12), 0.014, "plastic_red")
        Cx(bm, 0.12, 0.06, (x * 1.3, 0.12, -0.12), "rubber", segs=14)
    B(bm, (-0.2, 0.2), (0.0, 0.01), (-0.05, 0.2), "castiron")
    R(bm, (-0.18, 1.2, -0.12), (0.18, 1.2, -0.12), 0.014, "plastic_red")


# =========================================================================== small things people left
def p_cup_ceramic(bm):
    Cy(bm, 0.07, 0.008, (0, 0, 0), "porcelain", segs=18)
    Lathe(bm, [(0.03, 0.008), (0.042, 0.03), (0.044, 0.08)], (0, 0, 0), "porcelain", segs=14, cap_end=False)
    Cy(bm, 0.04, 0.002, (0, 0.06, 0), "coffee", segs=14)
    Tube(bm, [(0.042, 0.07, 0), (0.065, 0.065, 0), (0.065, 0.035, 0), (0.042, 0.03, 0)], 0.006, "porcelain", segs=6)


def p_cup_paper(bm):
    Lathe(bm, [(0.031, 0), (0.044, 0.13)], (0, 0, 0), "paper", segs=14)
    Lathe(bm, [(0.039, 0.04), (0.043, 0.1)], (0, 0, 0), "kraft", segs=14, cap_start=False, cap_end=False)
    Cy(bm, 0.046, 0.012, (0, 0.13, 0), "black", segs=14)


def p_glass_water(bm):
    Lathe(bm, [(0.03, 0), (0.035, 0.11)], (0, 0, 0), "glass", segs=14, cap_end=False)


def p_plate(bm):
    Lathe(bm, [(0.06, 0), (0.1, 0.01), (0.105, 0.018)], (0, 0, 0), "porcelain", segs=20)
    for i in range(5):
        Lump(bm, 0.008, (0.02 * math.cos(i * 2), 0.014, 0.02 * math.sin(i * 2)), "pastry", seed=i, subdiv=1)


def p_croissant(bm):
    Lump(bm, 0.045, (0, 0.025, 0), "pastry", squash=(1.6, 0.6, 0.8), rough=0.25, seed=3)


def p_muffin(bm):
    Lathe(bm, [(0.028, 0), (0.035, 0.04)], (0, 0, 0), "paper", segs=12)
    Lump(bm, 0.042, (0, 0.05, 0), "pastry", squash=(1, 0.6, 1), seed=4)


def p_laptop(bm):
    B(bm, (-0.16, 0.16), (0, 0.016), (-0.11, 0.11), "plastic_grey")
    Bc(bm, (0.32, 0.22, 0.008), (0, 0.11, -0.135), "plastic_grey", tilt=-15)
    Bc(bm, (0.29, 0.18, 0.002), (0, 0.11, -0.129), "glow_screen", tilt=-15)


def p_newspaper(bm):
    B(bm, (-0.15, 0.15), (0, 0.012), (-0.2, 0.2), "paper")
    for i in range(6):
        B(bm, (-0.13, 0.13), (0.012, 0.013), (-0.17 + i * 0.06, -0.15 + i * 0.06), "grime")


def p_napkin(bm):
    Lump(bm, 0.035, (0, 0.02, 0), "paper", squash=(1.2, 0.5, 1), rough=0.4, seed=7)


# =========================================================================== years later
def p_debris_plaster(bm):
    rng = random.Random(171)
    for i in range(18):
        Lump(bm, rng.uniform(0.02, 0.08), (rng.uniform(-0.3, 0.3), 0.02, rng.uniform(-0.25, 0.25)),
             rng.choice(["chunk_plaster", "chunk_plaster", "chunk_brick"]),
             squash=(1, 0.4, 1), rough=0.35, seed=i, subdiv=1)
    B(bm, (-0.35, 0.35), (0, 0.006), (-0.3, 0.3), "grime")


def p_tin_plate(bm):
    """A pressed-tin ceiling plate that came down, bent."""
    Bc(bm, (0.61, 0.006, 0.4), (0, 0.06, -0.1), "rust", tilt=12)
    Bc(bm, (0.61, 0.006, 0.25), (0, 0.02, 0.2), "rust", tilt=-4)


def p_glass_shards(bm):
    from kitlib import _M
    rng = random.Random(181)
    for i in range(40):
        c = (rng.uniform(-0.5, 0.5), 0.003, rng.uniform(-0.35, 0.35))
        s = rng.uniform(0.02, 0.09)
        vs = [bm.verts.new(V((c[0] + s * math.cos(a), 0.003 + rng.uniform(0, 0.004), c[2] + s * math.sin(a))))
              for a in sorted(rng.uniform(0, 6.28) for _ in range(3))]
        bm.faces.new(vs).material_index = _M["glass"]
    B(bm, (-0.5, 0.5), (0, 0.001), (-0.35, 0.35), "grime")


def p_leaves(bm):
    """Dry leaves blown in through the broken storefront and piled against things."""
    rng = random.Random(191)
    for i in range(70):
        r = rng.uniform(0, 0.5) ** 1.5 * 1.4
        a = rng.uniform(0, 6.28)
        Bc(bm, (0.06, 0.004, 0.08), (math.cos(a) * r, 0.004 + (0.5 - r) * 0.06 * rng.random(), math.sin(a) * r * 0.7),
           rng.choice(["leaf_dry", "leaf_dry", "grime", "kraft"]), yaw=rng.uniform(0, 180), tilt=rng.uniform(-20, 20))


def p_litter(bm):
    rng = random.Random(201)
    for i in range(10):
        Lump(bm, rng.uniform(0.03, 0.06), (rng.uniform(-0.4, 0.4), 0.02, rng.uniform(-0.3, 0.3)),
             rng.choice(["paper", "kraft", "grime"]), squash=(1.2, 0.5, 1), rough=0.4, seed=i, subdiv=1)
    for i in range(3):
        Bc(bm, (0.04, 0.13, 0.04), (rng.uniform(-0.4, 0.4), 0.02, rng.uniform(-0.3, 0.3)), "paper", yaw=rng.uniform(0, 180), tilt=90)


def p_droppings(bm):
    """Pigeon droppings under where they roost (sign band, awning frame, ledges)."""
    rng = random.Random(211)
    for i in range(30):
        Cy(bm, rng.uniform(0.008, 0.02), 0.003, (rng.uniform(-0.3, 0.3), 0, rng.uniform(-0.15, 0.15)), "droppings", segs=6)


def p_nest(bm):
    rng = random.Random(221)
    for i in range(30):
        a = rng.uniform(0, 6.28)
        R(bm, (math.cos(a) * 0.1, rng.uniform(0, 0.06), math.sin(a) * 0.1),
          (math.cos(a + 1.5) * 0.12, rng.uniform(0, 0.07), math.sin(a + 1.5) * 0.12), 0.003, "leaf_dry", segs=4)


def p_weeds(bm):
    """A clump of weeds where light and wet dirt collect."""
    rng = random.Random(231)
    for i in range(14):
        a = rng.uniform(0, 6.28)
        h = rng.uniform(0.15, 0.4)
        Tube(bm, [(0, 0, 0), (math.cos(a) * 0.05, h * 0.6, math.sin(a) * 0.05), (math.cos(a) * 0.14, h, math.sin(a) * 0.14)],
             0.006, "leaf", segs=4)
        Bc(bm, (0.04, 0.005, 0.09), (math.cos(a) * 0.1, h * 0.8, math.sin(a) * 0.1), "leaf", yaw=math.degrees(-a), tilt=30)


def p_fern(bm):
    rng = random.Random(241)
    for i in range(9):
        a = i * 0.7
        pts = [(0, 0, 0), (math.cos(a) * 0.15, 0.25, math.sin(a) * 0.15), (math.cos(a) * 0.35, 0.3, math.sin(a) * 0.35)]
        Tube(bm, pts, 0.005, "leaf", segs=4)
        for t in range(5):
            p = (math.cos(a) * (0.1 + t * 0.05), 0.2 + 0.02 * t, math.sin(a) * (0.1 + t * 0.05))
            Bc(bm, (0.12, 0.004, 0.03), p, "leaf", yaw=math.degrees(-a) + 90, tilt=rng.uniform(-10, 10))


def p_moss(bm):
    rng = random.Random(251)
    for i in range(12):
        Lump(bm, rng.uniform(0.05, 0.15), (rng.uniform(-0.3, 0.3), 0.0, rng.uniform(-0.3, 0.3)), "moss",
             squash=(1, 0.12, 1), seed=i, subdiv=1)


def p_sapling(bm, h=1.3, seed=261):
    """Tree-of-heaven sapling (the first tree into an abandoned city): pinnate leaves on a thin stem."""
    rng = random.Random(seed)
    R(bm, (0, 0, 0), (0.03, h, 0.0), 0.015 * h, "bark", segs=6)
    for i in range(int(6 * h)):
        y = rng.uniform(h * 0.4, h)
        a = rng.uniform(0, 6.28)
        L = rng.uniform(0.25, 0.45) * min(1.5, h)
        tip = (math.cos(a) * L, y + 0.1, math.sin(a) * L)
        R(bm, (0.02, y, 0), tip, 0.004, "leaf", segs=4)
        for t in range(5):
            f = (t + 1) / 6
            p = (tip[0] * f, y + 0.1 * f, tip[2] * f)
            Bc(bm, (0.14, 0.004, 0.04), p, "leaf", yaw=math.degrees(-a) + 90, tilt=rng.uniform(-20, 20))


def p_ailanthus(bm):
    p_sapling(bm, h=3.2, seed=271)


def p_fai(bm):
    """Fresh-air inlet grille on the storefront base: the house trap in the cellar breathes through it."""
    Cz(bm, 0.085, 0.025, (0, 0.085, 0.012), "castiron", segs=18)
    for i in range(5):
        x = -0.06 + i * 0.03
        B(bm, (x - 0.007, x + 0.007), (0.03, 0.14), (0.024, 0.027), "black")


META["fai_grille"] = {"ports": {"pipe": [0, 0.085, 0.0]}}


# =========================================================================== the kit
SHELL_OPTS = {"place_frame": True, "recenter": True, "bevel": 0}
WALL_HUNG = ["hand_sink", "soap", "towel", "sign_wash", "pendant_table", "pendant_counter", "exit_sign", "fire_ext",
             "grade_card", "art_a", "art_b", "lav", "grab_42", "grab_36", "tp", "mirror", "changing", "restroom_sign",
             "exhaust_fan", "mop_rack", "chem_shelf", "panel", "first_aid", "corkboard", "dish_shelf", "fluorescent",
             "coat_hooks", "elec_service", "cellar_light", "floor_sink", "sump"]
SMALL = ["knock_box", "pitcher", "tamp_station", "tip_jar", "cup_tower", "airpot", "blender", "syrup_rack", "coffee_bag",
         "carafe", "sugar_caddy", "napkins", "stirrers", "cup_ceramic", "cup_paper", "glass_water", "plate", "croissant",
         "muffin", "laptop", "newspaper", "napkin", "debris_plaster", "tin_plate", "glass_shards", "leaves", "litter",
         "droppings", "nest", "weeds", "fern", "moss", "sapling", "ailanthus", "herb_pot", "receptacle", "grade_card",
         "sign_wash", "restroom_sign", "case_cups", "case_small", "case_coffee", "paper_pack", "sheet_pans"]


BOXY = ["front_counter", "back_bar", "window_bar", "table_communal", "condiment_station", "milk_fridge", "ice_maker",
        "reach_in", "work_table", "oven", "pastry_case", "espresso_machine", "grinder", "batch_brewer", "panel",
        "cellar_shelf", "boiler", "prep_sink", "interceptor", "table_two", "case_cups",
        "case_small", "case_coffee", "pos", "wall_shelf"]


def shell(fn, *a):
    return lambda bm: fn(bm, *a)


PARTS = [
    # room shell, in the place's frame
    ("floor", "Floor & joists", "shell", p_floor),
    ("walls", "Walls", "shell", shell(p_walls, "as_left")),
    ("walls_damaged", "Walls, 10 yr", "shell", shell(p_walls, "damaged")),
    ("walls_ruined", "Walls, 30 yr", "shell", shell(p_walls, "ruined")),
    ("storefront", "Storefront", "shell", shell(p_storefront, "as_left")),
    ("storefront_ruined", "Storefront, 30 yr", "shell", shell(p_storefront, "ruined")),
    ("storefront_glass", "Storefront glass", "shell", shell(p_storefront_glass, "as_left")),
    ("storefront_glass_broken", "Storefront glass, broken", "shell", shell(p_storefront_glass, "damaged")),
    ("storefront_glass_gone", "Storefront glass, gone", "shell", shell(p_storefront_glass, "ruined")),
    ("side_glass", "Side windows", "shell", shell(p_side_glass, "as_left")),
    ("side_glass_broken", "Side windows, broken", "shell", shell(p_side_glass, "damaged")),
    ("side_glass_gone", "Side windows, gone", "shell", shell(p_side_glass, "ruined")),
    ("partitions", "Toilets & BOH walls", "shell", shell(p_partitions, "as_left")),
    ("partitions_damaged", "Toilets & BOH walls, 10 yr", "shell", shell(p_partitions, "damaged")),
    ("partitions_ruined", "Toilets & BOH walls, 30 yr", "shell", shell(p_partitions, "ruined")),
    ("ceiling", "Tin ceiling", "shell", shell(p_ceiling, "as_left")),
    ("ceiling_damaged", "Tin ceiling, 10 yr", "shell", shell(p_ceiling, "damaged")),
    ("ceiling_ruined", "Tin ceiling, 30 yr", "shell", shell(p_ceiling, "ruined")),
    ("cellar", "Cellar", "shell", p_cellar),
    ("cellar_stair", "Cellar stair", "shell", p_cellar_stair),
    ("cellar_water", "Cellar flood", "shell", p_cellar_water),
    ("door_front", "Front door", "doors", make_door(*DOOR_X, 0.04, "l", 0, "front")),
    ("door_front_broken", "Front door, glass broken", "doors", make_door(*DOOR_X, 0.04, "l", 0, "front", "damaged")),
    ("door_front_ruined", "Front door, hanging open", "doors", make_door(*DOOR_X, 0.04, "l", 65, "front", "ruined")),
    ("door_a", "Toilet A door", "doors", make_door(*DOOR_A, -12.74, "r", 0, "toilet")),
    ("door_a_open", "Toilet A door, open", "doors", make_door(*DOOR_A, -12.74, "r", 80, "toilet")),
    ("door_b", "Toilet B door", "doors", make_door(*DOOR_B, -12.74, "l", 0, "toilet")),
    ("door_b_open", "Toilet B door, open", "doors", make_door(*DOOR_B, -12.74, "l", 80, "toilet")),
    ("door_staff", "Staff door", "doors", make_door(*DOOR_STAFF, -12.74, "l", 0, "staff")),
    ("door_staff_open", "Staff door, open", "doors", make_door(*DOOR_STAFF, -12.74, "l", 85, "staff")),
    # dining room and street front
    ("window_bar", "Window bar", "dining", p_window_bar),
    ("stool", "Bar stool", "dining", p_stool),
    ("table_two", "Two-top table", "dining", p_table_two),
    ("chair", "Bentwood chair", "dining", p_chair),
    ("chair_broken", "Bentwood chair, broken", "dining", p_chair_broken),
    ("table_communal", "Communal table", "dining", p_table_communal),
    ("condiment_station", "Condiment station", "dining", p_condiment),
    ("pendant_table", "Pendant (tables)", "dining", p_pendant_table),
    ("pendant_counter", "Pendant (counter)", "dining", p_pendant_counter),
    ("exit_sign", "Exit sign", "dining", p_exit_sign),
    ("fire_ext", "Fire extinguisher", "dining", p_fire_ext),
    ("grade_card", "Inspection grade card", "dining", p_grade_card),
    ("art_a", "Framed print A", "dining", p_art_a),
    ("art_b", "Framed print B", "dining", p_art_b),
    ("plant_floor", "Fig tree in pot", "dining", p_plant_floor),
    ("plant_dead", "Fig tree, dead", "dining", p_plant_dead),
    ("herb_pot", "Herb pot", "dining", p_herb_pot),
    ("radiator", "Steam radiator", "dining", p_radiator),
    ("receptacle", "Receptacle", "dining", p_receptacle),
    ("coat_hooks", "Coat hooks", "dining", p_coat_hooks),
    ("awning", "Awning", "dining", shell(p_awning, "as_left")),
    ("awning_damaged", "Awning, torn", "dining", p_awning_damaged),
    ("awning_ruined", "Awning, frame only", "dining", p_awning_ruined),
    ("aframe", "A-frame board", "dining", p_aframe),
    ("table_outdoor", "Sidewalk table", "dining", p_table_outdoor),
    ("chair_outdoor", "Sidewalk chair", "dining", p_chair_outdoor),
    ("fai_grille", "Fresh-air inlet grille", "dining", p_fai),
    # the bar
    ("front_counter", "Front counter", "bar", p_front_counter),
    ("back_bar", "Back bar", "bar", p_back_bar),
    ("wall_shelf", "Wall shelf", "bar", p_wall_shelf),
    ("menu_board", "Menu board", "bar", p_menu_board),
    ("pastry_case", "Pastry case", "bar", p_pastry_case),
    ("espresso_machine", "Espresso machine", "bar", p_espresso),
    ("grinder", "Grinder", "bar", p_grinder),
    ("knock_box", "Knock box", "bar", p_knock_box),
    ("dipper_well", "Dipper well", "bar", p_dipper_well),
    ("pitcher", "Milk pitcher", "bar", p_pitcher),
    ("tamp_station", "Tamping mat", "bar", p_tamp_station),
    ("ice_maker", "Ice maker", "bar", p_ice_maker),
    ("pos", "Till", "bar", p_pos),
    ("tip_jar", "Tip jar", "bar", p_tip_jar),
    ("cup_tower", "Cups & lids", "bar", p_cup_tower),
    ("batch_brewer", "Batch brewer", "bar", p_batch_brewer),
    ("airpot", "Airpot", "bar", p_airpot),
    ("blender", "Blender", "bar", p_blender),
    ("syrup_rack", "Syrup rack", "bar", p_syrup_rack),
    ("coffee_bag", "Coffee bag", "bar", p_coffee_bag),
    ("milk_fridge", "Milk fridge", "bar", p_milk_fridge),
    ("hand_sink", "Hand sink", "bar", p_hand_sink),
    ("pou_heater", "Point-of-use heater", "bar", p_pou_heater),
    ("soap", "Soap dispenser", "bar", p_soap),
    ("towel", "Towel dispenser", "bar", p_towel),
    ("sign_wash", "Hand-wash sign", "bar", p_sign_wash),
    ("trash_slim", "Slim bin", "bar", p_trash_slim),
    ("recycle_slim", "Slim recycling bin", "bar", lambda bm: p_trash_slim(bm, "plastic_blue")),
    ("floor_sink", "Floor sink", "bar", p_floor_sink),
    ("floor_mat", "Floor mat", "bar", p_floor_mat),
    ("carafe", "Milk carafe", "bar", p_carafe),
    ("sugar_caddy", "Sugar caddy", "bar", p_sugar_caddy),
    ("napkins", "Napkin dispenser", "bar", p_napkins),
    ("stirrers", "Stirrers", "bar", p_stirrers),
    ("receptacle_30a", "30 A receptacle", "bar", p_receptacle_30a),
    # restrooms
    ("wc", "Toilet", "restrooms", p_wc),
    ("lav", "Lavatory", "restrooms", p_lav),
    ("grab_42", "Grab bar 42 in", "restrooms", p_grab_42),
    ("grab_36", "Grab bar 36 in", "restrooms", p_grab_36),
    ("tp", "Toilet paper dispenser", "restrooms", p_tp),
    ("mirror", "Mirror", "restrooms", p_mirror),
    ("trash_pedal", "Pedal bin", "restrooms", p_trash_pedal),
    ("changing", "Baby changing station", "restrooms", p_changing),
    ("restroom_sign", "Restroom sign", "restrooms", p_restroom_sign),
    ("exhaust_fan", "Exhaust fan", "restrooms", p_exhaust_fan),
    # back of house
    ("sink_3comp", "Three-compartment sink", "kitchen", p_sink_3comp),
    ("prep_sink", "Prep sink", "kitchen", p_prep_sink),
    ("interceptor", "Grease interceptor", "kitchen", p_interceptor),
    ("mop_sink", "Mop sink", "kitchen", p_mop_sink),
    ("mop_bucket", "Mop bucket", "kitchen", p_mop_bucket),
    ("mop_rack", "Mop & broom rack", "kitchen", p_mop_rack),
    ("wet_sign", "Wet floor sign", "kitchen", p_wet_sign),
    ("chem_shelf", "Chemicals shelf", "kitchen", p_chem_shelf),
    ("wire_shelf", "Wire shelving", "kitchen", p_wire_shelf),
    ("work_table", "Work table", "kitchen", p_work_table),
    ("oven", "Convection oven", "kitchen", p_oven),
    ("reach_in", "Reach-in fridge", "kitchen", p_reach_in),
    ("panel", "Electrical panel", "kitchen", p_panel),
    ("first_aid", "First aid kit", "kitchen", p_first_aid),
    ("corkboard", "Staff notice board", "kitchen", p_corkboard),
    ("dish_shelf", "Drying shelf", "kitchen", p_dish_shelf),
    ("bus_tub", "Bus tub", "kitchen", p_bus_tub),
    ("sheet_pans", "Sheet pans", "kitchen", p_sheet_pans),
    ("step_stool", "Step stool", "kitchen", p_step_stool),
    ("milk_crate", "Milk crate", "kitchen", p_milk_crate),
    ("milk_crate_red", "Milk crate, red", "kitchen", p_milk_crate_red),
    ("case_cups", "Case of cups", "kitchen", p_case_cups),
    ("case_small", "Small case", "kitchen", p_case_small),
    ("case_coffee", "Case of coffee", "kitchen", p_case_coffee),
    ("paper_pack", "Toilet roll pack", "kitchen", p_paper_pack),
    ("fluorescent", "Fluorescent strip", "kitchen", p_fluorescent),
    # cellar
    ("gate_valve", "Main water valve", "cellar", p_gate_valve),
    ("water_meter", "Water meter", "cellar", p_water_meter),
    ("rpz", "Backflow preventer", "cellar", p_rpz),
    ("sump", "Sump pit & pump", "cellar", p_sump),
    ("water_heater", "Water heater", "cellar", p_water_heater),
    ("boiler", "Steam boiler", "cellar", p_boiler),
    ("gas_meter", "Gas meter", "cellar", p_gas_meter),
    ("elec_service", "Electric meter & main", "cellar", p_elec_service),
    ("cellar_light", "Cellar lamp", "cellar", p_cellar_light),
    ("cellar_shelf", "Cellar shelving", "cellar", p_cellar_shelf),
    ("hand_truck", "Hand truck", "cellar", p_hand_truck),
    # what people left
    ("cup_ceramic", "Cup & saucer", "left", p_cup_ceramic),
    ("cup_paper", "Paper cup", "left", p_cup_paper),
    ("glass_water", "Water glass", "left", p_glass_water),
    ("plate", "Plate", "left", p_plate),
    ("croissant", "Croissant", "left", p_croissant),
    ("muffin", "Muffin", "left", p_muffin),
    ("laptop", "Laptop", "left", p_laptop),
    ("newspaper", "Newspaper", "left", p_newspaper),
    ("napkin", "Napkin", "left", p_napkin),
    # years later
    ("debris_plaster", "Fallen plaster", "decay", p_debris_plaster),
    ("tin_plate", "Fallen tin plate", "decay", p_tin_plate),
    ("glass_shards", "Glass shards", "decay", p_glass_shards),
    ("leaves", "Dead leaves", "decay", p_leaves),
    ("litter", "Litter", "decay", p_litter),
    ("droppings", "Pigeon droppings", "decay", p_droppings),
    ("nest", "Pigeon nest", "decay", p_nest),
    ("weeds", "Weeds", "decay", p_weeds),
    ("fern", "Fern", "decay", p_fern),
    ("moss", "Moss", "decay", p_moss),
    ("sapling", "Tree-of-heaven sapling", "decay", p_sapling),
    ("ailanthus", "Tree-of-heaven", "decay", p_ailanthus),
]


def opts_for(pid, cat):
    if cat in ("shell", "doors"):
        return dict(SHELL_OPTS, bevel=0.003 if cat == "doors" else 0)
    o = {"recenter": True, "bevel": 0.004 if pid in BOXY else 0, "meta": dict(META.get(pid, {}))}
    if pid in WALL_HUNG:
        o["mount_auto"] = True
    return o


SCENES = [{"id": f"cafe_corner_{s}", "label": label, "file": f"scenes/cafe_corner_{s}.json", "note": note}
          for s, label, note in (("as_left", "Café corner, as left", "The day the city emptied"),
                                 ("damaged", "Café corner, 10 years", "Looted, power off, glass broken"),
                                 ("ruined", "Café corner, 30 years", "Ceiling down, cellar flooded, trees"))]
# the layout as left again, for reviewing the services: shell and paving see-through, each run lit in its service's colour
SCENES.insert(1, {"id": "cafe_corner_services", "label": "Café corner, services traced",
                  "file": "scenes/cafe_corner_as_left.json", "note": "See-through walls; every pipe, drain and circuit in its colour",
                  "looks": {"cafe": "xray", "street": "xray", "cafe_runs": "traced"}})

if __name__ == "__main__":
    run("cafe", "Café corner", MATERIALS, [(*p[:4], opts_for(p[0], p[2])) for p in PARTS], fmt="gltf", uv="cube",
        image_format="JPEG",
        extra={"looks": LOOKS, "scenes": SCENES,
               "place": {"frame": "x east along the avenue from the side wall's inner face, y up from the road, "
                                  "z south: storefront glass at z = 0, rear wall at z = -21.34",
                         "floor": FL, "ceiling": CEIL, "cellar": CELLAR}})
