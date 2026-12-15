"""Build the sci-fi starter kit with Blender's Python module (pip install bpy).

Run:  python3 tools/build_scifi_kit.py            (--no-thumbs to skip renders, --only <part> ... for some)
Writes site/kit/scifi/: one .glb per part, thumbs/<part>.png, kit.json. Shared code: tools/kitlib.py.
"""
import math

from kitlib import Matrix, Vector, box, cyl, mat, rod, run, rx, rz, sweep_tube

MATERIALS = {
    "hull":   mat((0.50, 0.53, 0.57), metal=0.85, rough=0.38),
    "dark":   mat((0.06, 0.065, 0.075), metal=0.70, rough=0.55),
    "accent": mat((0.95, 0.38, 0.05), metal=0.15, rough=0.45),
    "glow":   mat((0.05, 0.55, 0.80), rough=0.30, emit=(0.15, 0.85, 1.0), strength=6.0),
    "glass":  mat((0.02, 0.05, 0.08), rough=0.05),
}


# --------------------------------------------------------------------------- parts
def wall_frame(bm):
    box(bm, (2, 0.25, 0.2), (0, 0, 2.9), "hull")
    box(bm, (2, 0.25, 0.25), (0, 0, 0.125), "hull")
    for x in (-0.925, 0.925):
        box(bm, (0.15, 0.25, 3), (x, 0, 1.5), "hull")


def p_wall_panel(bm):
    wall_frame(bm)
    box(bm, (1.7, 0.2, 2.6), (0, 0, 1.5), "dark")
    box(bm, (1.55, 0.23, 1.05), (0, 0, 0.9), "hull")
    box(bm, (1.55, 0.23, 1.05), (0, 0, 2.1), "hull")
    box(bm, (1.55, 0.235, 0.05), (0, 0, 1.5), "accent")
    for x in (-0.6, 0.6):
        box(bm, (0.25, 0.24, 0.04), (x, 0, 2.7), "glow")


def p_wall_vent(bm):
    wall_frame(bm)
    box(bm, (1.7, 0.14, 2.6), (0, 0, 1.5), "dark")
    box(bm, (1.7, 0.23, 0.5), (0, 0, 2.5), "hull")
    box(bm, (1.7, 0.23, 0.35), (0, 0, 0.42), "hull")
    z = 0.7
    while z < 2.2:
        box(bm, (1.6, 0.18, 0.035), (0, 0, z), "hull", rot=rx(35))
        z += 0.12
    box(bm, (0.04, 0.22, 1.6), (0, 0, 1.45), "dark")
    box(bm, (1.2, 0.235, 0.05), (0, 0, 2.62), "accent")


def p_wall_window(bm):
    wall_frame(bm)
    box(bm, (1.7, 0.2, 0.95), (0, 0, 0.6), "dark")
    box(bm, (1.7, 0.2, 0.55), (0, 0, 2.525), "dark")
    box(bm, (1.7, 0.04, 1.2), (0, 0, 1.65), "glass")
    box(bm, (0.08, 0.14, 1.2), (0, 0, 1.65), "hull")
    box(bm, (1.8, 0.32, 0.06), (0, 0, 1.05), "hull")
    box(bm, (1.7, 0.22, 0.06), (0, 0, 2.25), "hull")
    box(bm, (1.2, 0.21, 0.04), (0, 0, 0.6), "accent")


def p_door_frame(bm):
    for x in (-0.8, 0.8):
        box(bm, (0.4, 0.3, 3), (x, 0, 1.5), "hull")
        box(bm, (0.05, 0.31, 2.0), (x * 0.76, 0, 1.15), "glow")
    box(bm, (1.2, 0.3, 0.75), (0, 0, 2.625), "dark")
    for i in range(6):
        box(bm, (0.2, 0.32, 0.12), (-0.5 + i * 0.2, 0, 2.33), "accent" if i % 2 == 0 else "dark")
    box(bm, (1.2, 0.3, 0.04), (0, 0, 0.02), "dark")
    box(bm, (2.0, 0.34, 0.12), (0, 0, 2.94), "hull")


def p_floor_grate(bm):
    for y in (-0.95, 0.95):
        box(bm, (2, 0.1, 0.15), (0, y, 0.075), "hull")
    for x in (-0.95, 0.95):
        box(bm, (0.1, 1.8, 0.15), (x, 0, 0.075), "hull")
    box(bm, (1.8, 1.8, 0.03), (0, 0, 0.015), "dark")
    x = -0.8
    while x < 0.85:
        box(bm, (0.035, 1.8, 0.09), (x, 0, 0.085), "dark")
        x += 0.1
    box(bm, (1.8, 0.08, 0.11), (0, 0, 0.075), "hull")


def p_floor_plate(bm):
    box(bm, (2, 2, 0.1), (0, 0, 0.05), "hull")
    for sx in (-0.5, 0.5):
        for sy in (-0.5, 0.5):
            box(bm, (0.88, 0.88, 0.03), (sx, sy, 0.11), "hull")
            for bx in (-0.38, 0.38):
                for by in (-0.38, 0.38):
                    cyl(bm, 0.025, 0.03, (sx + bx, sy + by, 0.135), "dark", segs=8)
    box(bm, (0.08, 2, 0.02), (0, 0, 0.105), "dark")
    box(bm, (2, 0.08, 0.02), (0, 0, 0.105), "dark")


def p_pillar(bm):
    box(bm, (0.4, 0.4, 3), (0, 0, 1.5), "hull")
    box(bm, (0.5, 0.5, 0.3), (0, 0, 0.15), "dark")
    box(bm, (0.5, 0.5, 0.25), (0, 0, 2.875), "dark")
    for z in (0.9, 2.1):
        box(bm, (0.44, 0.44, 0.08), (0, 0, z), "accent")
    box(bm, (0.06, 0.41, 1.0), (0, 0, 1.5), "glow")
    box(bm, (0.41, 0.06, 1.0), (0, 0, 1.5), "glow")


def p_beam_i(bm):
    box(bm, (2, 0.2, 0.03), (0, 0, 0.015), "hull")
    box(bm, (2, 0.2, 0.03), (0, 0, 0.285), "hull")
    box(bm, (2, 0.03, 0.24), (0, 0, 0.15), "hull")
    for x in (-0.985, 0.985):
        box(bm, (0.03, 0.22, 0.3), (x, 0, 0.15), "dark")
    for x in (-0.5, 0, 0.5):
        box(bm, (0.02, 0.18, 0.24), (x, 0, 0.15), "dark")


def p_truss(bm):
    ys, zs = (-0.17, 0.17), (0.03, 0.37)
    for y in ys:
        for z in zs:
            rod(bm, (-1, y, z), (1, y, z), 0.03, "hull", segs=10)
    n = 4
    xs = [-1 + 2 * i / n for i in range(n + 1)]
    for i in range(n):
        a, b = xs[i], xs[i + 1]
        for y in ys:  # side faces
            rod(bm, (a, y, zs[i % 2]), (b, y, zs[(i + 1) % 2]), 0.018, "dark")
        for z in zs:  # top/bottom faces
            rod(bm, (a, ys[i % 2], z), (b, ys[(i + 1) % 2], z), 0.018, "dark")
    for x in (-0.98, 0.98):
        box(bm, (0.04, 0.42, 0.42), (x, 0, 0.2), "accent")


PIPE_R, PIPE_Z = 0.15, 0.2


def p_pipe_straight(bm):
    cyl(bm, PIPE_R, 2, (0, 0, PIPE_Z), "hull", axis="X")
    for x in (-0.97, 0.97):
        cyl(bm, 0.2, 0.06, (x, 0, PIPE_Z), "dark", axis="X")
    for x in (-0.45, 0.45):
        cyl(bm, 0.16, 0.06, (x, 0, PIPE_Z), "accent", axis="X")
        box(bm, (0.1, 0.36, 0.06), (x, 0, 0.03), "dark")


def p_pipe_elbow(bm):
    c, R, steps = Vector((-0.5, 0.5, PIPE_Z)), 0.5, 16
    pts, tans = [], []
    for i in range(steps + 1):
        th = math.radians(-90 + 90 * i / steps)
        pts.append(c + Vector((R * math.cos(th), R * math.sin(th), 0)))
        tans.append(Vector((-math.sin(th), math.cos(th), 0)))
    sweep_tube(bm, pts, tans, PIPE_R, "hull")
    cyl(bm, 0.2, 0.06, pts[0] + Vector((0.03, 0, 0)), "dark", axis="X")
    cyl(bm, 0.2, 0.06, pts[-1] - Vector((0, 0.03, 0)), "dark", axis="Y")
    cyl(bm, 0.16, 0.06, pts[steps // 2], "accent", axis=rz(45) @ Matrix.Rotation(math.pi / 2, 3, "Y"))


def p_crate(bm):
    box(bm, (0.9, 0.9, 0.9), (0, 0, 0.5), "hull")
    t = 0.1
    for a in (-0.45, 0.45):
        for b in (-0.45, 0.45):
            box(bm, (1, t, t), (0, a, 0.5 + b), "dark")
            box(bm, (t, 1, t), (a, 0, 0.5 + b), "dark")
            box(bm, (t, t, 1), (a, b, 0.5), "dark")
    box(bm, (0.5, 0.92, 0.1), (0, 0, 0.72), "accent")
    box(bm, (0.92, 0.5, 0.1), (0, 0, 0.72), "accent")


def p_canister(bm):
    cyl(bm, 0.28, 0.8, (0, 0, 0.45), "hull")
    for z in (0.08, 0.45, 0.82):
        cyl(bm, 0.3, 0.06, (0, 0, z), "dark")
    cyl(bm, 0.285, 0.18, (0, 0, 0.64), "accent")
    cyl(bm, 0.2, 0.08, (0, 0, 0.89), "dark")
    cyl(bm, 0.06, 0.06, (0.1, 0, 0.95), "glow", segs=12)


def p_console(bm):
    box(bm, (1.0, 0.6, 0.8), (0, 0.05, 0.4), "dark")
    box(bm, (1.02, 0.62, 0.06), (0, 0.05, 0.03), "accent")
    box(bm, (1.0, 0.5, 0.06), (0, -0.08, 0.86), "hull", rot=rx(-18))
    for i in range(4):
        box(bm, (0.08, 0.08, 0.03), (-0.3 + i * 0.2, -0.16, 0.86), "accent" if i % 2 else "glow", rot=rx(-18))
    box(bm, (0.95, 0.08, 0.6), (0, 0.22, 1.15), "hull", rot=rx(12))
    box(bm, (0.82, 0.02, 0.48), (0, 0.17, 1.16), "glow", rot=rx(12))


def p_greeble_box(bm):
    box(bm, (0.6, 0.4, 0.35), (0, 0, 0.175), "dark")
    box(bm, (0.62, 0.42, 0.05), (0, 0, 0.375), "hull")
    for i in range(5):
        box(bm, (0.04, 0.41, 0.2), (-0.2 + i * 0.07, 0, 0.18), "hull")
    for x in (0.12, 0.22):
        cyl(bm, 0.035, 0.08, (x, 0.05, 0.42), "accent", segs=12)
    box(bm, (0.1, 0.405, 0.04), (0.17, 0, 0.25), "glow")


def p_antenna(bm):
    box(bm, (0.6, 0.6, 0.2), (0, 0, 0.1), "dark")
    box(bm, (0.4, 0.4, 0.1), (0, 0, 0.25), "hull")
    cyl(bm, 0.05, 2.1, (0, 0, 1.35), "hull", segs=12)
    for z in (1.7, 2.05):
        cyl(bm, 0.02, 0.6, (0, 0, z), "dark", axis="X", segs=8)
    cyl(bm, 0.045, 0.1, (0, 0, 2.45), "glow", segs=12)
    dish_rot = rx(-60)
    cyl(bm, 0.38, 0.12, (0, -0.12, 1.15), "hull", axis=dish_rot, segs=24, r2=0.06)
    rod(bm, (0, -0.05, 1.1), (0, -0.3, 1.32), 0.012, "dark")


def p_light_strip(bm):
    box(bm, (2, 0.15, 0.08), (0, 0, 0.04), "dark")
    box(bm, (1.88, 0.08, 0.03), (0, 0, 0.09), "glow")
    for x in (-0.97, 0.97):
        box(bm, (0.06, 0.17, 0.11), (x, 0, 0.055), "hull")


def p_stairs(bm):
    for i in range(5):
        h = 0.2 * (i + 1)
        y = -0.8 + 0.4 * i
        box(bm, (1.8, 0.4, h), (0, y, h / 2), "hull")
        box(bm, (1.8, 0.05, 0.025), (0, y - 0.175, h + 0.0125), "accent")
    for x in (-0.95, 0.95):
        box(bm, (0.1, 2.0, 1.0), (x, 0, 0.5), "dark")


PARTS = [
    # id, label, category, builder
    ("wall_panel", "Wall panel", "walls", p_wall_panel),
    ("wall_vent", "Wall vent", "walls", p_wall_vent),
    ("wall_window", "Wall window", "walls", p_wall_window),
    ("door_frame", "Door frame", "walls", p_door_frame),
    ("floor_grate", "Floor grate", "floors", p_floor_grate),
    ("floor_plate", "Floor plate", "floors", p_floor_plate),
    ("stairs", "Stairs", "floors", p_stairs),
    ("pillar", "Pillar", "structure", p_pillar),
    ("beam_i", "I-beam", "structure", p_beam_i),
    ("truss", "Truss", "structure", p_truss),
    ("pipe_straight", "Pipe", "pipes", p_pipe_straight),
    ("pipe_elbow", "Pipe elbow", "pipes", p_pipe_elbow),
    ("crate", "Crate", "props", p_crate),
    ("canister", "Canister", "props", p_canister),
    ("console", "Console", "props", p_console),
    ("greeble_box", "Greeble box", "greebles", p_greeble_box),
    ("antenna", "Antenna", "greebles", p_antenna),
    ("light_strip", "Light strip", "greebles", p_light_strip),
]


if __name__ == "__main__":
    run("scifi", "Sci-fi starter kit", MATERIALS, PARTS)
