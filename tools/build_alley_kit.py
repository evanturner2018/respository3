"""Build the "used futuristic" alley kit with Blender's Python module (pip install bpy).

Run:  python3 tools/build_alley_kit.py            (--no-thumbs to skip renders, --only <part> ... for some)
Writes site/kit/alley/: <part>.gltf + .bin per part, the shared tiling grime textures in textures/,
thumbs/<part>.png and kit.json.

Look: lived-in back alley of a future city. Worn paint over steel, stained concrete, rust, cables
everywhere, and functional clutter (vents, AC units, junction boxes, vending, a food stall), lit by
neon. kit.json also carries "looks" (style presets) the viewer applies to the shared materials:
Grimy (as built), Rain-slick neon, and Chrome & glass.
"""
import math
import random
import tempfile

import textures as tx
from kitlib import Vector, box, cyl, lump, mat, path_tube, ring, rod, run, rx, ry, rz, sag_points

TEX = tempfile.mkdtemp(prefix="alley_tex_")
MATERIALS = {
    "concrete":    mat((1, 1, 1), rough=1.0, **tx.make_concrete(TEX)),
    "ground":      mat((1, 1, 1), rough=1.0, **tx.make_ground(TEX)),
    "paint_teal":  mat((1, 1, 1), metal=0.35, rough=1.0, **tx.make_paint(TEX, "paint_teal", (0.12, 0.36, 0.36), 41)),
    "paint_ochre": mat((1, 1, 1), metal=0.35, rough=1.0, **tx.make_paint(TEX, "paint_ochre", (0.70, 0.48, 0.12), 51)),
    "rust":        mat((1, 1, 1), metal=0.6, rough=1.0, **tx.make_rust(TEX)),
    "metal":       mat((1, 1, 1), metal=0.9, rough=1.0, **tx.make_metal(TEX)),
    "dark":        mat((0.035, 0.035, 0.04), rough=0.6),                  # rubber, plastic, cable
    "trash":       mat((0.02, 0.022, 0.025), rough=0.32),                 # bin bags
    "cardboard":   mat((0.42, 0.30, 0.18), rough=0.92),
    "glass":       mat((0.03, 0.05, 0.06), rough=0.04, alpha=0.35),
    "window":      mat((1.0, 0.7, 0.4), rough=0.4, emit=(1.0, 0.6, 0.3), strength=1.1),
    "neon_pink":   mat((1.0, 0.2, 0.6), rough=0.3, emit=(1.0, 0.08, 0.5), strength=1.3),
    "neon_cyan":   mat((0.2, 0.9, 1.0), rough=0.3, emit=(0.05, 0.8, 1.0), strength=1.3),
    "neon_amber":  mat((1.0, 0.6, 0.15), rough=0.3, emit=(1.0, 0.42, 0.04), strength=1.3),
    "screen":      mat((0.1, 0.3, 0.8), rough=0.2, emit=(0.15, 0.4, 1.0), strength=1.2),
    "wet":         mat((0.01, 0.012, 0.015), rough=0.02),                 # puddles: a mirror in the dark
}

# Looks: overrides on the shared materials, applied live by the viewer ("*" matches any ending).
# Texture-driven roughness is multiplied by these values, so the grime pattern survives. Emission stays
# modest: the viewer has no bloom, so strong values clip to white instead of glowing.
LOOKS = [
    {"id": "grimy", "label": "Grimy"},
    {"id": "rain", "label": "Rain-slick neon", "materials": {
        "alley_*": {"envMapIntensity": 2.2},
        "alley_concrete": {"roughness": 0.3}, "alley_ground": {"roughness": 0.12},
        "alley_paint_*": {"roughness": 0.25}, "alley_metal": {"roughness": 0.18}, "alley_rust": {"roughness": 0.5},
        "alley_trash": {"roughness": 0.08}, "alley_dark": {"roughness": 0.2},
        "alley_glass": {"opacity": 0.22, "roughness": 0.0}, "alley_wet": {"roughness": 0.0},
        "alley_neon_*": {"emissiveIntensity": 2}, "alley_window": {"emissiveIntensity": 1.5},
        "alley_screen": {"emissiveIntensity": 1.8}}},
    {"id": "chrome", "label": "Chrome & glass", "materials": {
        "alley_*": {"envMapIntensity": 3},
        "alley_concrete": {"roughness": 0.12, "metalness": 0.5}, "alley_ground": {"roughness": 0.06, "metalness": 0.4},
        "alley_paint_*": {"roughness": 0.08, "metalness": 0.85}, "alley_metal": {"roughness": 0.04, "metalness": 1},
        "alley_rust": {"roughness": 0.2, "metalness": 0.9}, "alley_dark": {"roughness": 0.1, "metalness": 0.8},
        "alley_trash": {"roughness": 0.05, "metalness": 0.6}, "alley_cardboard": {"roughness": 0.3, "metalness": 0.4},
        "alley_glass": {"opacity": 0.15, "roughness": 0.0}, "alley_wet": {"roughness": 0.0},
        "alley_neon_*": {"emissiveIntensity": 2.6}, "alley_window": {"emissiveIntensity": 1.8},
        "alley_screen": {"emissiveIntensity": 2.2}}},
]

WALL_T = 0.3          # wall thickness; front face at y = -0.15
FRONT = -WALL_T / 2


# --------------------------------------------------------------------------- shared bits
def glyphs(bm, count, origin, cell, m, seed, vertical=False, depth=0.03):
    """Made-up signage characters (no real text or brands): strokes on a 3 x 5 grid, like neon tubing."""
    rng = random.Random(seed)
    strokes = [((0, 4), (2, 4)), ((0, 2), (2, 2)), ((0, 0), (2, 0)), ((0, 0), (0, 4)), ((2, 0), (2, 4)),
               ((1, 0), (1, 4)), ((0, 2), (0, 4)), ((2, 0), (2, 2)), ((0, 0), (0, 2)), ((2, 2), (2, 4)),
               ((0, 4), (2, 2)), ((0, 0), (2, 2)), ((1, 2), (2, 4))]
    t = cell * 0.35
    for g in range(count):
        ox = origin[0] + (0 if vertical else g * cell * 3)
        oz = origin[2] - (g * cell * 5.5 if vertical else 0)
        picks = rng.sample(strokes, rng.randint(3, 5))
        if not any(a[0] == b[0] for a, b in picks):
            picks.append(((1, 0), (1, 4)))
        for (x0, z0), (x1, z1) in picks:
            p0 = Vector((ox + x0 * cell, origin[1], oz + z0 * cell))
            p1 = Vector((ox + x1 * cell, origin[1], oz + z1 * cell))
            mid, d = (p0 + p1) / 2, p1 - p0
            ang = math.degrees(math.atan2(d.z, d.x))
            box(bm, (d.length + t, depth, t), mid, m, rot=ry(-ang))


def wall_base(bm, width=2.0, height=3.0):
    box(bm, (width, WALL_T, height), (0, 0, height / 2), "concrete")
    box(bm, (width, WALL_T + 0.06, 0.15), (0, 0, 0.075), "ground")            # kerb
    for z in (1.0, 2.0):                                                     # panel seams
        box(bm, (width, WALL_T + 0.006, 0.025), (0, 0, z), "dark")
    box(bm, (0.025, WALL_T + 0.006, height - 0.15), (0, 0, height / 2 + 0.075), "dark")


def conduit(bm, x0, x1, z, y=FRONT - 0.04, r=0.022):
    rod(bm, (x0, y, z), (x1, y, z), r, "metal", segs=10)
    for x in (x0 + 0.15, (x0 + x1) / 2, x1 - 0.15):
        box(bm, (0.04, 0.06, 0.07), (x, y + 0.01, z), "dark")


# --------------------------------------------------------------------------- walls
def p_wall_concrete(bm):
    wall_base(bm)
    conduit(bm, -1.0, 1.0, 2.62)
    box(bm, (0.28, 0.12, 0.36), (0.55, FRONT - 0.06, 1.45), "paint_teal")    # small service box
    box(bm, (0.06, 0.125, 0.04), (0.55, FRONT - 0.06, 1.55), "neon_amber")
    rod(bm, (0.55, FRONT - 0.06, 1.63), (0.55, FRONT - 0.06, 2.62), 0.018, "metal")
    for x in (-0.6, -0.45):                                                  # drill holes / old bolts
        cyl(bm, 0.02, 0.02, (x, FRONT - 0.005, 2.15), "rust", axis="Y", segs=8)


def p_wall_shutter(bm):
    for x in (-0.85, 0.85):
        box(bm, (0.3, WALL_T, 3), (x, 0, 1.5), "concrete")
    box(bm, (2.0, WALL_T, 0.55), (0, 0, 2.725), "concrete")
    box(bm, (1.4, 0.08, 2.3), (0, 0.02, 1.15), "dark")                      # opening behind the shutter
    z = 0.04
    while z < 2.2:                                                           # corrugated roll-up shutter
        box(bm, (1.42, 0.05, 0.075), (0, FRONT + 0.06, z + 0.0375), "paint_teal")
        z += 0.085
    box(bm, (1.55, 0.3, 0.3), (0, FRONT - 0.08, 2.3), "metal")              # shutter drum housing
    box(bm, (0.3, 0.02, 0.1), (0, FRONT + 0.03, 0.2), "metal")               # handle plate
    box(bm, (1.6, 0.06, 0.05), (0, FRONT - 0.04, 2.55), "neon_cyan")         # strip light
    box(bm, (0.9, 0.04, 0.25), (0, FRONT - 0.04, 2.8), "dark")               # shop sign plate
    glyphs(bm, 4, (-0.32, FRONT - 0.065, 2.86), 0.03, "neon_pink", seed=3)
    box(bm, (2.06, WALL_T + 0.06, 0.15), (0, 0, 0.075), "ground")


def p_wall_window(bm):
    for x in (-0.75, 0.75):
        box(bm, (0.5, WALL_T, 3), (x, 0, 1.5), "concrete")
    box(bm, (1.0, WALL_T, 1.1), (0, 0, 0.55), "concrete")
    box(bm, (1.0, WALL_T, 0.7), (0, 0, 2.65), "concrete")
    box(bm, (1.0, 0.04, 1.2), (0, 0.06, 1.7), "window")                      # lit room behind
    for i in range(9):                                                       # half-open blinds
        box(bm, (0.98, 0.012, 0.04), (0, 0.0, 2.25 - i * 0.07), "dark", rot=rx(25))
    box(bm, (1.0, 0.02, 1.2), (0, -0.04, 1.7), "glass")
    for x in (-0.5, 0.5):
        box(bm, (0.05, 0.12, 1.25), (x, -0.06, 1.7), "metal")
    box(bm, (1.1, 0.14, 0.05), (0, -0.07, 2.325), "metal")
    box(bm, (1.15, 0.26, 0.06), (0, -0.1, 1.07), "metal")                    # sill
    box(bm, (2.06, WALL_T + 0.06, 0.15), (0, 0, 0.075), "ground")
    for z in (1.0, 2.0):
        for x in (-0.75, 0.75):
            box(bm, (0.5, WALL_T + 0.006, 0.025), (x, 0, z), "dark")


def p_wall_door(bm):
    for x in (-0.7, 0.7):
        box(bm, (0.6, WALL_T, 3), (x, 0, 1.5), "concrete")
    box(bm, (0.8, WALL_T, 0.75), (0, 0, 2.625), "concrete")
    box(bm, (0.8, 0.06, 2.25), (0, 0.05, 1.125), "paint_ochre")             # recessed door
    for z in (0.6, 1.6):
        box(bm, (0.66, 0.02, 0.5), (0, 0.01, z), "paint_ochre")
    box(bm, (0.05, 0.04, 0.2), (0.3, 0.0, 1.05), "metal")                    # handle
    for x in (-0.42, 0.42):
        box(bm, (0.06, 0.2, 2.3), (x, -0.06, 1.15), "metal")                 # frame
    box(bm, (0.9, 0.2, 0.06), (0, -0.06, 2.28), "metal")
    box(bm, (0.12, 0.04, 0.18), (0.6, FRONT - 0.02, 1.3), "dark")            # keypad
    box(bm, (0.08, 0.045, 0.06), (0.6, FRONT - 0.025, 1.34), "screen")
    box(bm, (1.0, 0.45, 0.15), (0, FRONT - 0.2, 0.075), "concrete")          # step
    cyl(bm, 0.09, 0.1, (0, FRONT - 0.08, 2.5), "metal", axis="Y", segs=16)   # caged lamp over the door
    cyl(bm, 0.06, 0.06, (0, FRONT - 0.15, 2.5), "window", axis="Y", segs=16)
    for a in range(0, 180, 45):
        box(bm, (0.15, 0.012, 0.012), (0, FRONT - 0.17, 2.5), "metal", rot=ry(a))
    box(bm, (2.0, WALL_T + 0.06, 0.15), (0, 0, 0.075), "ground")


def p_wall_vent(bm):
    wall_base(bm)
    box(bm, (1.0, 0.1, 0.8), (0, FRONT - 0.03, 1.6), "metal")                # grille frame
    for i in range(9):
        box(bm, (0.92, 0.08, 0.03), (0, FRONT - 0.06, 1.25 + i * 0.085), "dark", rot=rx(35))
    ring(bm, 0.26, 0.02, (0, FRONT - 0.09, 1.6), "rust", axis="Y")
    for a in range(0, 360, 60):                                              # fan blades behind
        box(bm, (0.22, 0.01, 0.07), (0.11 * math.cos(math.radians(a)), FRONT + 0.0, 1.6 + 0.11 * math.sin(math.radians(a))), "dark", rot=ry(-a))
    path_tube(bm, [(0.5, FRONT - 0.05, 1.25), (0.62, FRONT - 0.1, 1.0), (0.62, FRONT - 0.1, 0.2)], 0.015, "dark")


def p_pillar(bm):
    box(bm, (0.5, 0.5, 3), (0, 0, 1.5), "concrete")
    box(bm, (0.56, 0.56, 0.2), (0, 0, 0.1), "ground")
    for i, z in enumerate((0.35, 0.55, 0.75)):                               # hazard bands
        box(bm, (0.505, 0.505, 0.1), (0, 0, z), "paint_ochre" if i % 2 == 0 else "dark")
    rod(bm, (0.27, -0.2, 0.3), (0.27, -0.2, 3.0), 0.02, "metal")              # conduit up the corner


# --------------------------------------------------------------------------- ground
def p_floor_ground(bm):
    box(bm, (2, 2, 0.1), (0, 0, 0.05), "ground")
    rng = random.Random(7)
    for _ in range(5):                                                       # cracks and patches
        a = rng.uniform(0, 180)
        box(bm, (rng.uniform(0.4, 1.1), 0.02, 0.004), (rng.uniform(-0.6, 0.6), rng.uniform(-0.6, 0.6), 0.1), "dark", rot=rz(a))
    box(bm, (0.5, 0.35, 0.01), (0.45, -0.5, 0.1), "metal", rot=rz(12))
    for dx, dy in ((-0.2, -0.13), (0.2, -0.13), (-0.2, 0.13), (0.2, 0.13)):
        cyl(bm, 0.015, 0.02, (0.45 + dx, -0.5 + dy, 0.105), "rust", segs=8)


def p_floor_drain(bm):
    box(bm, (2, 2, 0.1), (0, 0, 0.05), "ground")
    box(bm, (0.6, 0.4, 0.012), (0, 0, 0.1), "metal")
    for i in range(7):
        box(bm, (0.04, 0.36, 0.016), (-0.24 + i * 0.08, 0, 0.1), "dark")
    lump(bm, 0.55, (0.15, 0.1, 0.1), "wet", squash=(1.3, 1.0, 0.01), rough=0.1, seed=4, subdiv=3)


def p_puddle(bm):
    lump(bm, 0.5, (0, 0, 0.004), "wet", squash=(1.4, 0.9, 0.008), rough=0.12, seed=9, subdiv=3)


def p_manhole(bm):
    cyl(bm, 0.42, 0.03, (0, 0, 0.015), "rust", segs=32)
    for r in (0.12, 0.24, 0.34):
        ring(bm, r, 0.008, (0, 0, 0.032), "metal", axis="Z", segs=32, tube_segs=6)
    for a in range(0, 180, 45):
        box(bm, (0.66, 0.015, 0.012), (0, 0, 0.032), "metal", rot=rz(a))


# --------------------------------------------------------------------------- cables, pipes, ducts
def p_cables_hanging(bm):
    """A 4 m span of sagging cables between two wall brackets (raise it with Up)."""
    for x in (-2.0, 2.0):
        box(bm, (0.06, 0.25, 0.25), (x, 0, 0.9), "metal")
    cables = [(-0.08, 0.95, 0.55, 0.02), (0.0, 0.9, 0.8, 0.012), (0.07, 0.98, 0.35, 0.016), (0.03, 0.86, 0.65, 0.01)]
    for i, (y, z, sag, r) in enumerate(cables):
        path_tube(bm, sag_points((-2.0, y, z), (2.0, y + 0.02 * i, z - 0.03 * i), sag, 20), r, "dark", segs=8)
    for t, color in ((0.3, "neon_pink"), (0.55, "neon_cyan"), (0.75, "neon_amber")):  # little tags and lights
        p = sag_points((-2.0, 0.0, 0.9), (2.0, 0.02, 0.87), 0.8, 20)[int(t * 20)]
        cyl(bm, 0.03, 0.08, (p.x, p.y, p.z - 0.05), color, segs=10)


def p_cables_wall(bm):
    """Cables clipped along a wall face (back at y = 0)."""
    for x in (-1.0, -0.33, 0.33, 1.0):
        box(bm, (0.05, 0.05, 0.12), (x, 0, 0.3), "metal")
    for i, (z, r) in enumerate(((0.33, 0.02), (0.29, 0.014), (0.25, 0.017))):
        pts = []
        for seg in range(3):
            x0 = -1.0 + seg * 0.667
            pts += sag_points((x0, -0.04 - i * 0.012, z), (x0 + 0.667, -0.04 - i * 0.012, z), 0.06 + 0.03 * i, 6)[:-1]
        pts.append(Vector((1.0, -0.04 - i * 0.012, z)))
        path_tube(bm, pts, r, "dark", segs=8)


def p_pipe_run(bm):
    for i, (z, r, m) in enumerate(((0.1, 0.08, "rust"), (0.3, 0.06, "metal"), (0.46, 0.045, "paint_teal"))):
        cyl(bm, r, 2.0, (0, 0, z + r - 0.05), m, axis="X", segs=16)
        for x in (-0.95, 0.95):
            cyl(bm, r + 0.025, 0.05, (x, 0, z + r - 0.05), "metal", axis="X", segs=16)
    for x in (-0.6, 0.6):                                                    # brackets
        box(bm, (0.06, 0.24, 0.6), (x, 0.08, 0.3), "dark")
    cyl(bm, 0.05, 0.05, (0.2, -0.1, 0.35), "neon_amber", axis="Y", segs=12)   # gauge light
    cyl(bm, 0.07, 0.03, (0.2, -0.065, 0.35), "metal", axis="Y", segs=16)


def p_drainpipe(bm):
    cyl(bm, 0.06, 2.8, (0, 0, 1.6), "metal", segs=16)
    path_tube(bm, [(0, 0, 0.2), (0, -0.05, 0.08), (0, -0.25, 0.04)], 0.06, "metal", segs=16)
    for z in (0.7, 1.6, 2.5):
        cyl(bm, 0.075, 0.05, (0, 0, z), "rust", segs=16)
        box(bm, (0.04, 0.12, 0.04), (0, 0.1, z), "rust")
    cyl(bm, 0.09, 0.2, (0, 0, 3.0), "metal", segs=16, r2=0.06)


def p_duct(bm):
    box(bm, (2.0, 0.5, 0.4), (0, 0, 0.25), "metal")
    for x in (-0.98, -0.32, 0.33, 0.98):
        box(bm, (0.04, 0.56, 0.46), (x, 0, 0.25), "metal")
    box(bm, (0.3, 0.02, 0.2), (0.6, -0.26, 0.25), "dark")
    for i in range(4):
        box(bm, (0.26, 0.02, 0.02), (0.6, -0.27, 0.18 + i * 0.045), "metal")
    for x in (-0.6, 0.6):                                                    # hangers
        box(bm, (0.04, 0.6, 0.04), (x, 0, 0.03), "dark")


def p_ac_unit(bm):
    box(bm, (0.85, 0.4, 0.6), (0, 0, 0.3), "paint_teal")
    ring(bm, 0.2, 0.015, (0.18, -0.205, 0.3), "metal", axis="Y")
    for i in range(5):
        box(bm, (0.4, 0.01, 0.012), (0.18, -0.21, 0.15 + i * 0.075), "metal")
    for a in range(0, 360, 72):
        box(bm, (0.17, 0.008, 0.05), (0.18 + 0.08 * math.cos(math.radians(a)), -0.19, 0.3 + 0.08 * math.sin(math.radians(a))), "dark", rot=ry(-a))
    for i in range(6):
        box(bm, (0.22, 0.01, 0.02), (-0.24, -0.205, 0.12 + i * 0.07), "dark")
    path_tube(bm, [(-0.38, -0.1, 0.02), (-0.4, -0.12, -0.0), (-0.4, -0.15, 0.0)], 0.012, "dark")
    box(bm, (0.7, 0.3, 0.04), (0, 0.1, -0.0 + 0.02), "metal")                 # mounting rail


def p_junction_box(bm):
    box(bm, (0.5, 0.22, 0.7), (0, 0, 0.35), "paint_ochre")
    box(bm, (0.44, 0.02, 0.62), (0, -0.12, 0.35), "paint_ochre")
    box(bm, (0.16, 0.025, 0.1), (0.1, -0.13, 0.52), "screen")
    cyl(bm, 0.025, 0.03, (-0.15, -0.135, 0.55), "neon_amber", axis="Y", segs=10)
    cyl(bm, 0.025, 0.03, (-0.08, -0.135, 0.55), "neon_cyan", axis="Y", segs=10)
    box(bm, (0.2, 0.026, 0.06), (0, -0.13, 0.2), "dark")                     # warning label
    for x in (-0.15, 0, 0.15):                                               # conduits up
        rod(bm, (x, 0, 0.7), (x, 0, 1.2), 0.02, "metal")


# --------------------------------------------------------------------------- fire escape
def p_fire_escape(bm):
    """2 m balcony grating with railing (raise it to a floor's height with Up)."""
    for x in (-1, 1):
        box(bm, (0.05, 1.0, 0.08), (x * 0.975, 0, 0.04), "rust")
    for y in (-0.475, 0.475):
        box(bm, (2.0, 0.05, 0.08), (0, y, 0.04), "rust")
    for i in range(20):
        box(bm, (0.02, 0.9, 0.05), (-0.95 + i * 0.1, 0, 0.05), "rust")
    for x in (-0.975, -0.325, 0.325, 0.975):                                 # railing
        rod(bm, (x, -0.475, 0.08), (x, -0.475, 1.0), 0.018, "rust")
    for z in (0.5, 1.0):
        rod(bm, (-0.975, -0.475, z), (0.975, -0.475, z), 0.018, "rust")
    for x in (-0.975, 0.975):
        rod(bm, (x, -0.475, 1.0), (x, 0.475, 1.0), 0.018, "rust")
        rod(bm, (x, 0.475, 0.08), (x, 0.475, 1.0), 0.018, "rust")
        rod(bm, (x, 0.475, 0.0), (x, 0.3, -0.5), 0.025, "rust")              # wall braces
    box(bm, (0.5, 0.4, 0.3), (0.55, 0.1, 0.23), "paint_teal")                # someone's storage box
    lump(bm, 0.18, (-0.5, 0.15, 0.22), "trash", squash=(1.2, 1, 0.9), seed=2)


def p_ladder(bm):
    for x in (-0.22, 0.22):
        rod(bm, (x, 0, 0), (x, 0, 3.0), 0.022, "rust")
    for i in range(10):
        rod(bm, (-0.22, 0, 0.25 + i * 0.28), (0.22, 0, 0.25 + i * 0.28), 0.014, "rust")
    for z in (0.6, 2.4):
        rod(bm, (-0.22, 0, z), (-0.22, 0.15, z), 0.015, "rust")
        rod(bm, (0.22, 0, z), (0.22, 0.15, z), 0.015, "rust")


# --------------------------------------------------------------------------- neon & light
def p_neon_blade(bm):
    """Vertical blade sign on a wall arm."""
    box(bm, (0.5, 0.14, 2.0), (0, 0, 1.0), "dark")
    box(bm, (0.52, 0.12, 2.02), (0, 0, 1.0), "metal")
    rod(bm, (-0.25, 0, 0.12), (0.25, 0, 0.12), 0.015, "neon_pink")
    rod(bm, (-0.25, 0, 1.88), (0.25, 0, 1.88), 0.015, "neon_pink")
    for side, color in ((-1, "neon_pink"), (1, "neon_cyan")):
        glyphs(bm, 5, (-0.09, side * 0.075, 1.75), 0.06, color, seed=10 + side, vertical=True)
    for z in (0.3, 1.7):                                                     # arms back to the wall
        rod(bm, (0.26, 0, z), (0.6, 0, z), 0.02, "metal")


def p_neon_sign(bm):
    box(bm, (1.6, 0.08, 0.5), (0, 0, 0.25), "dark")
    path_tube(bm, [(-0.76, -0.05, 0.03), (0.76, -0.05, 0.03), (0.76, -0.05, 0.47), (-0.76, -0.05, 0.47), (-0.76, -0.05, 0.03)],
              0.012, "neon_cyan", segs=8)
    glyphs(bm, 6, (-0.62, -0.06, 0.12), 0.05, "neon_pink", seed=21)
    for x in (-0.6, 0.6):
        rod(bm, (x, 0.04, 0.45), (x, 0.04, 0.75), 0.012, "metal")


def p_neon_arrow(bm):
    pts = [(-0.6, 0, 0.3), (0.3, 0, 0.3), (0.3, 0, 0.12), (0.62, 0, 0.42), (0.3, 0, 0.72), (0.3, 0, 0.54),
           (-0.6, 0, 0.54), (-0.6, 0, 0.3)]
    path_tube(bm, pts, 0.018, "neon_amber", segs=8)
    for x in (-0.5, 0.2):
        box(bm, (0.04, 0.08, 0.04), (x, 0.04, 0.42), "metal")


def p_neon_ring(bm):
    cyl(bm, 0.48, 0.04, (0, 0.03, 0.5), "dark", axis="Y", segs=40)
    ring(bm, 0.4, 0.02, (0, -0.02, 0.5), "neon_pink", axis="Y", segs=40)
    ring(bm, 0.28, 0.014, (0, -0.02, 0.5), "neon_cyan", axis="Y", segs=32)
    glyphs(bm, 2, (-0.08, -0.03, 0.42), 0.04, "neon_amber", seed=33)


def p_holo_ad(bm):
    """Glass ad panel with a glowing frame, on a wall bracket."""
    box(bm, (1.2, 0.03, 0.8), (0, 0, 0.5), "glass")
    box(bm, (1.1, 0.01, 0.7), (0, 0.02, 0.5), "screen")
    path_tube(bm, [(-0.6, -0.02, 0.1), (0.6, -0.02, 0.1), (0.6, -0.02, 0.9), (-0.6, -0.02, 0.9), (-0.6, -0.02, 0.1)],
              0.012, "neon_cyan", segs=8)
    glyphs(bm, 5, (-0.38, -0.03, 0.62), 0.045, "neon_pink", seed=44)
    for x in (-0.4, 0.4):
        box(bm, (0.05, 0.25, 0.05), (x, 0.12, 0.88), "metal")
        box(bm, (0.05, 0.25, 0.05), (x, 0.12, 0.12), "metal")


def p_hanging_lamp(bm):
    rod(bm, (0, 0, 0.35), (0, 0, 1.2), 0.008, "dark")
    cyl(bm, 0.22, 0.2, (0, 0, 0.25), "paint_teal", segs=20, r2=0.05)
    cyl(bm, 0.07, 0.08, (0, 0, 0.14), "window", segs=14)
    box(bm, (0.1, 0.1, 0.04), (0, 0, 1.2), "metal")


def p_lantern_string(bm):
    """A 3 m string of warm bulbs (raise it with Up)."""
    pts = sag_points((-1.5, 0, 0.6), (1.5, 0, 0.6), 0.45, 24)
    path_tube(bm, pts, 0.006, "dark", segs=6)
    for i in range(2, 23, 2):
        p = pts[i]
        rod(bm, p, (p.x, p.y, p.z - 0.06), 0.005, "dark")
        cyl(bm, 0.035, 0.07, (p.x, p.y, p.z - 0.1), "window" if i % 6 else "neon_pink", segs=10)


def p_light_strip(bm):
    box(bm, (2.0, 0.1, 0.07), (0, 0, 0.035), "metal")
    box(bm, (1.9, 0.05, 0.03), (0, -0.04, 0.05), "neon_pink")


def p_bollard(bm):
    cyl(bm, 0.1, 0.9, (0, 0, 0.45), "paint_ochre", segs=16)
    cyl(bm, 0.105, 0.08, (0, 0, 0.75), "neon_cyan", segs=16)
    cyl(bm, 0.13, 0.05, (0, 0, 0.025), "metal", segs=16)
    cyl(bm, 0.105, 0.04, (0, 0, 0.92), "metal", segs=16)


# --------------------------------------------------------------------------- props
def p_dumpster(bm):
    box(bm, (1.6, 0.9, 1.0), (0, 0, 0.6), "paint_teal")
    for x in (-0.82, 0.82):
        box(bm, (0.04, 0.95, 0.9), (x, 0, 0.6), "paint_teal")
    box(bm, (1.7, 0.08, 0.08), (0, -0.48, 1.05), "metal")                   # rim
    box(bm, (0.8, 0.95, 0.04), (-0.4, 0.02, 1.13), "dark", rot=rx(4))        # lids, one ajar
    box(bm, (0.8, 0.95, 0.04), (0.4, 0.18, 1.28), "dark", rot=rx(-28))
    for x in (-0.6, 0.6):
        for y in (-0.3, 0.3):
            cyl(bm, 0.06, 0.05, (x, y, 0.06), "dark", axis="X", segs=12)
            box(bm, (0.08, 0.1, 0.06), (x, y, 0.12), "metal")
    lump(bm, 0.25, (0.35, 0.0, 1.12), "trash", squash=(1.1, 1, 0.8), seed=5)
    box(bm, (0.4, 0.02, 0.15), (-0.4, -0.46, 0.75), "neon_amber")            # glowing bin-day stripe


def p_trash_bags(bm):
    rng = random.Random(12)
    for i, (x, y, r) in enumerate(((0, 0, 0.32), (0.45, 0.1, 0.26), (-0.4, 0.12, 0.28), (0.15, 0.35, 0.22), (0.2, -0.25, 0.2))):
        lump(bm, r, (x, y, r * 0.75), "trash", squash=(1, 1, 0.8 + rng.random() * 0.2), rough=0.14, seed=i + 20, subdiv=3)
        rod(bm, (x, y, r * 1.5), (x + 0.03, y, r * 1.5 + 0.08), 0.02, "trash")  # knotted tops
    box(bm, (0.3, 0.25, 0.18), (-0.15, -0.35, 0.09), "cardboard", rot=rz(25))


def p_crates(bm):
    def crate(cx, cy, cz, w, d, h, rot):
        box(bm, (w, d, h), (cx, cy, cz + h / 2), "paint_ochre", rot=rz(rot))
        for z in (0.2, 0.5, 0.8):                                            # vent slots
            box(bm, (w * 0.7, d + 0.01, 0.03), (cx, cy, cz + h * z), "dark", rot=rz(rot))
    crate(0, 0, 0, 0.6, 0.4, 0.35, 0)
    crate(0.62, 0.05, 0, 0.6, 0.4, 0.35, 4)
    crate(0.3, 0.0, 0.35, 0.6, 0.4, 0.35, -6)
    box(bm, (0.5, 0.4, 0.3), (-0.55, 0.05, 0.15), "cardboard", rot=rz(10))


def p_boxes(bm):
    rng = random.Random(3)
    z = 0
    for i in range(4):
        w, d, h = rng.uniform(0.35, 0.55), rng.uniform(0.3, 0.45), rng.uniform(0.2, 0.35)
        box(bm, (w, d, h), (rng.uniform(-0.05, 0.05), rng.uniform(-0.05, 0.05), z + h / 2), "cardboard", rot=rz(rng.uniform(-15, 15)))
        box(bm, (w * 0.98, 0.06, 0.005), (0, 0, z + h + 0.002), "cardboard", rot=rz(rng.uniform(-15, 15)))  # tape
        z += h


def p_barrel_fire(bm):
    cyl(bm, 0.3, 0.9, (0, 0, 0.45), "rust", segs=24)
    for z in (0.15, 0.45, 0.75):
        cyl(bm, 0.31, 0.04, (0, 0, z), "metal", segs=24)
    cyl(bm, 0.27, 0.03, (0, 0, 0.91), "neon_amber", segs=24)                 # embers
    for i in range(5):
        a = i * 72
        box(bm, (0.04, 0.04, 0.3), (0.12 * math.cos(math.radians(a)), 0.12 * math.sin(math.radians(a)), 0.95), "dark", rot=rx(20) @ rz(a))
    for a in range(0, 360, 40):                                              # punched air holes
        cyl(bm, 0.025, 0.02, (0.3 * math.cos(math.radians(a)), 0.3 * math.sin(math.radians(a)), 0.25), "neon_amber",
            axis=rz(a + 90) @ rx(90), segs=8)


def p_gas_cans(bm):
    for i, (x, y) in enumerate(((-0.18, 0), (0.18, 0.02), (0, 0.22))):
        cyl(bm, 0.14, 0.9, (x, y, 0.45), "paint_teal" if i != 1 else "paint_ochre", segs=18)
        cyl(bm, 0.06, 0.08, (x, y, 0.94), "metal", segs=12)
    ring(bm, 0.33, 0.02, (0, 0.07, 0.6), "dark", axis="Z", segs=32, tube_segs=6)  # strap
    box(bm, (0.08, 0.02, 0.12), (0.15, -0.13, 0.6), "neon_amber")            # charge indicator


def p_vending(bm):
    box(bm, (1.0, 0.7, 2.0), (0, 0.05, 1.0), "paint_ochre")                 # body; front face at y = -0.3
    box(bm, (0.7, 0.14, 1.4), (-0.12, -0.36, 1.2), "paint_ochre")            # display case frame
    box(bm, (0.62, 0.02, 1.3), (-0.12, -0.3, 1.2), "dark")                   # back of the case
    for row in range(5):                                                     # products on shelves
        for col in range(4):
            colour = ("neon_pink", "neon_cyan", "neon_amber", "window")[(row + col) % 4]
            box(bm, (0.08, 0.07, 0.14), (-0.33 + col * 0.14, -0.36, 0.68 + row * 0.25), colour)
        box(bm, (0.6, 0.1, 0.015), (-0.12, -0.36, 0.6 + row * 0.25), "metal")
    box(bm, (0.64, 0.02, 1.32), (-0.12, -0.44, 1.2), "glass")
    box(bm, (0.2, 0.02, 0.3), (0.33, -0.31, 1.45), "screen")
    for i in range(3):
        box(bm, (0.05, 0.02, 0.05), (0.28 + i * 0.06, -0.31, 1.15), "metal")
    box(bm, (0.5, 0.06, 0.18), (-0.12, -0.32, 0.3), "dark")                  # pickup tray
    box(bm, (1.02, 0.72, 0.05), (0, 0.05, 2.0), "neon_cyan")
    box(bm, (1.02, 0.72, 0.08), (0, 0.05, 0.04), "metal")


def p_food_stall(bm):
    box(bm, (1.8, 0.7, 0.95), (0, 0.1, 0.475), "metal")                      # counter
    box(bm, (1.9, 0.8, 0.05), (0, 0.05, 0.975), "paint_teal")
    box(bm, (1.8, 0.02, 0.15), (0, -0.26, 0.8), "neon_amber")
    for x in (-0.88, 0.88):                                                  # canopy poles
        rod(bm, (x, 0.42, 0.95), (x, 0.42, 2.3), 0.025, "metal")
        rod(bm, (x, -0.35, 2.15), (x, 0.42, 2.3), 0.02, "metal")
    box(bm, (2.0, 1.0, 0.04), (0, 0.05, 2.25), "paint_ochre", rot=rx(-10))   # canopy
    box(bm, (2.0, 0.02, 0.15), (0, -0.44, 2.13), "neon_pink")
    box(bm, (0.9, 0.04, 0.35), (0, 0.42, 1.9), "screen")                     # menu board
    glyphs(bm, 5, (-0.32, 0.39, 1.97), 0.025, "neon_amber", seed=55)
    cyl(bm, 0.18, 0.3, (-0.45, 0.2, 1.15), "metal", segs=20)                 # steaming pot
    cyl(bm, 0.19, 0.03, (-0.45, 0.2, 1.31), "dark", segs=20)
    for x in (0.25, 0.55):
        cyl(bm, 0.12, 0.05, (x, 0.15, 1.03), "window", segs=16)              # bowls under heat lamps
    for x in (-0.5, 0.5):                                                    # stools
        cyl(bm, 0.17, 0.05, (x, -0.65, 0.68), "paint_teal", segs=16)
        rod(bm, (x, -0.65, 0.0), (x, -0.65, 0.66), 0.025, "metal")
        cyl(bm, 0.15, 0.02, (x, -0.65, 0.01), "metal", segs=16)


def p_awning(bm):
    box(bm, (2.0, 1.0, 0.04), (0, -0.45, 0.3), "paint_teal", rot=rx(-14))
    box(bm, (2.0, 0.02, 0.18), (0, -0.95, 0.12), "paint_teal")
    box(bm, (1.9, 0.04, 0.03), (0, -0.85, 0.13), "neon_cyan")
    for x in (-0.95, 0.95):
        rod(bm, (x, 0.02, 0.45), (x, -0.95, 0.2), 0.018, "metal")
    box(bm, (2.0, 0.06, 0.1), (0, 0.02, 0.48), "metal")


def p_dish(bm):
    box(bm, (0.15, 0.08, 0.3), (0, 0.15, 0.15), "metal")
    rod(bm, (0, 0.15, 0.25), (0, -0.05, 0.4), 0.02, "metal")
    cyl(bm, 0.35, 0.12, (0, -0.1, 0.5), "paint_teal", axis=rx(-70), segs=28, r2=0.05)
    rod(bm, (0, -0.12, 0.45), (0, -0.35, 0.6), 0.008, "dark")
    cyl(bm, 0.02, 0.03, (0, -0.36, 0.61), "neon_pink", segs=8)


def p_antennas(bm):
    box(bm, (0.5, 0.5, 0.1), (0, 0, 0.05), "metal")
    rng = random.Random(8)
    for i in range(5):
        x, y, h = rng.uniform(-0.18, 0.18), rng.uniform(-0.18, 0.18), rng.uniform(0.8, 2.0)
        rod(bm, (x, y, 0.1), (x, y, h), 0.012 + 0.006 * (i % 2), "metal")
        for z in (0.4 * h, 0.7 * h):
            if rng.random() > 0.4:
                rod(bm, (x - 0.12, y, z), (x + 0.12, y, z), 0.006, "metal")
        cyl(bm, 0.018, 0.04, (x, y, h + 0.02), "neon_pink" if i % 2 else "neon_amber", segs=8)
    path_tube(bm, [(0.2, 0.2, 0.1), (0.3, 0.3, 0.05), (0.45, 0.35, 0.0)], 0.01, "dark")


def p_kiosk(bm):
    box(bm, (0.6, 0.3, 1.8), (0, 0, 0.9), "metal")
    box(bm, (0.5, 0.02, 0.9), (0, -0.16, 1.2), "screen")
    box(bm, (0.52, 0.03, 0.92), (0, -0.165, 1.2), "glass")
    glyphs(bm, 3, (-0.12, -0.185, 1.55), 0.025, "neon_cyan", seed=66)
    box(bm, (0.62, 0.32, 0.04), (0, 0, 1.82), "neon_pink")
    box(bm, (0.7, 0.4, 0.06), (0, 0, 0.03), "ground")
    box(bm, (0.2, 0.08, 0.06), (0, -0.18, 0.6), "dark")


PARTS = [
    # id, label, category, builder
    ("wall_concrete", "Concrete wall", "walls", p_wall_concrete),
    ("wall_shutter", "Shutter front", "walls", p_wall_shutter),
    ("wall_window", "Lit window", "walls", p_wall_window),
    ("wall_door", "Back door", "walls", p_wall_door),
    ("wall_vent", "Vent wall", "walls", p_wall_vent),
    ("pillar", "Pillar", "walls", p_pillar),
    ("floor_ground", "Ground", "ground", p_floor_ground),
    ("floor_drain", "Drain", "ground", p_floor_drain),
    ("puddle", "Puddle", "ground", p_puddle, {"bevel": 0}),
    ("manhole", "Manhole", "ground", p_manhole),
    ("cables_hanging", "Hanging cables", "cables", p_cables_hanging, {"bevel": 0}),
    ("cables_wall", "Wall cables", "cables", p_cables_wall, {"bevel": 0}),
    ("pipe_run", "Pipe run", "pipes", p_pipe_run),
    ("drainpipe", "Drainpipe", "pipes", p_drainpipe),
    ("duct", "Duct", "pipes", p_duct),
    ("ac_unit", "AC unit", "pipes", p_ac_unit),
    ("junction_box", "Junction box", "pipes", p_junction_box),
    ("fire_escape", "Fire escape", "structure", p_fire_escape),
    ("ladder", "Ladder", "structure", p_ladder),
    ("neon_blade", "Blade sign", "neon", p_neon_blade),
    ("neon_sign", "Neon sign", "neon", p_neon_sign),
    ("neon_arrow", "Neon arrow", "neon", p_neon_arrow, {"bevel": 0}),
    ("neon_ring", "Neon ring", "neon", p_neon_ring),
    ("holo_ad", "Glass ad", "neon", p_holo_ad),
    ("hanging_lamp", "Hanging lamp", "lights", p_hanging_lamp),
    ("lantern_string", "Bulb string", "lights", p_lantern_string, {"bevel": 0}),
    ("light_strip", "Light strip", "lights", p_light_strip),
    ("bollard", "Bollard", "lights", p_bollard),
    ("dumpster", "Dumpster", "props", p_dumpster),
    ("trash_bags", "Trash bags", "props", p_trash_bags, {"bevel": 0}),
    ("crates", "Crates", "props", p_crates),
    ("boxes", "Boxes", "props", p_boxes),
    ("barrel_fire", "Burn barrel", "props", p_barrel_fire),
    ("gas_cans", "Power cells", "props", p_gas_cans),
    ("vending", "Vending machine", "props", p_vending),
    ("food_stall", "Noodle stall", "props", p_food_stall),
    ("awning", "Awning", "props", p_awning),
    ("dish", "Dish", "roof", p_dish),
    ("antennas", "Antennas", "roof", p_antennas),
    ("kiosk", "Info kiosk", "props", p_kiosk),
]

if __name__ == "__main__":
    # .gltf + shared textures/: every part uses the same grime textures, stored once
    run("alley", "Used-future alley", MATERIALS, PARTS, extra={"looks": LOOKS}, bevel=0.006, uv="cube", fmt="gltf",
        recenter=True)
