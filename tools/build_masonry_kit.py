"""Masonry kit: one brick and the wall bays built from it, all from tools/data/masonry.json.

    pip install bpy
    python3 tools/build_masonry_kit.py            # writes site/kit/masonry/
    python3 tools/masonry_layout.py               # just the layout check

The first composite part (DESIGN.md in ImmSim1, §9 Composite parts): a bay is a brick plus a layout rule
(running bond, openings), never a list of bricks. Every brick is modelled: 44 triangles with every edge
bevelled and shaded round by its vertex normals, porous clay textures, and a little seeded noise in how it
sits, like a bricklayer's hand. The detail lives on the brick and the bond, so every bay inherits it. Damaged and Ruined are seeded states of the same layout:
missing, loose and fallen bricks, a broken top, and anything left unsupported falls. Each brick's id is
"<bay>/c<course>s<slot>", the index a save would use.
"""
import json
import math
import os
import random
import sys
import tempfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitlib  # noqa: E402  (imports bpy first)
from kitlib import Matrix, Vector, bmesh, mat, run  # noqa: E402
import masonry_layout as ml  # noqa: E402
import textures as tx  # noqa: E402

SPEC = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "masonry.json")))
MM = 0.001
BL, BD, BH = SPEC["brick"]["size_mm"]
BEV = SPEC["brick"]["bevel_mm"] * MM
REC = SPEC["mortar"]["recess_mm"] * MM
T_MM = ml.wall_mm(SPEC)               # solid wall, two wythes and the collar joint (240 mm), centred on y = 0
FRONT = -T_MM / 2 * MM                # the front face (-Y); the back face is at -FRONT


def Y(mm):
    """Depth in the wall, in mm from the front face, to Blender y."""
    return FRONT + mm * MM

TEX = tempfile.mkdtemp(prefix="masonry_tex_")
# sRGB tints of four firings; one shared roughness and normal map (pores and sand)
_BRICKS = tx.make_brick(TEX, "brick", [(0.52, 0.22, 0.15), (0.60, 0.29, 0.19), (0.43, 0.18, 0.12), (0.64, 0.36, 0.24)])
MATERIALS = {
    "brick_a": mat((1, 1, 1), rough=1.0, **_BRICKS[0]),
    "brick_b": mat((1, 1, 1), rough=1.0, **_BRICKS[1]),
    "brick_c": mat((1, 1, 1), rough=1.0, **_BRICKS[2]),
    "brick_d": mat((1, 1, 1), rough=1.0, **_BRICKS[3]),
    # mortar joints and stones are too small for a texture's repeat to show, so the viewer draws them plainly: its vary
    # shader samples each map four times, and a brick wall is mostly joints (it made the x-rayed café crawl)
    "mortar":  mat((1, 1, 1), rough=1.0, **dict(tx.make_mortar(TEX), vary=None)),
    "stone":   mat((1, 1, 1), rough=1.0, **dict(tx.make_concrete(TEX, "stone", tint=(0.66, 0.63, 0.56), seed=71), vary=None)),
}
LOOKS = [
    {"id": "dry", "label": "Dry", "materials": {}},
    {"id": "wet", "label": "Rain-soaked", "materials": {
        "masonry_brick_*": {"roughness": 0.3, "envMapIntensity": 1.6},
        "masonry_mortar": {"roughness": 0.45}, "masonry_stone": {"roughness": 0.25, "envMapIntensity": 1.6}}},
    {"id": "xray", "label": "X-ray", "materials": {"masonry_*": {"opacity": 0.06}}},   # bricks stack several faces deep
]


# --------------------------------------------------------------------------- geometry
UV_TILE = 0.5  # metres per texture tile: the clay and mortar textures are about 1 mm a pixel


def _layers(bm):
    cn = bm.verts.layers.float_vector.get("cn") or bm.verts.layers.float_vector.new("cn")
    return cn, bm.loops.layers.uv.verify()


def _uv(local, axis):
    """Planar UV for a vertex on a face along `axis` (0 x, 1 y, 2 z), from its unmoved position."""
    u, v = [local[i] for i in range(3) if i != axis]
    return (u / UV_TILE, v / UV_TILE)


def _face(bm, verts, m, uvs, layers):
    f = bm.faces.new(verts)
    f.material_index = kitlib._M[m]
    for loop in f.loops:
        loop[layers[1]].uv = uvs[loop.vert]
    return f


def bevelled(bm, lo, hi, m, bevel, M=None):
    """A box with every edge bevelled (one segment): 24 vertices, each owned by one face and carrying that
    face's normal, so faces stay flat and the bevels shade round (44 triangles). M: Matrix (4x4) moves it."""
    layers = _layers(bm)
    M = M or Matrix.Identity(4)
    R = M.to_3x3()
    b = min(bevel, *[(hi[i] - lo[i]) / 3 for i in range(3)])
    vs, uvs, centre = {}, {}, Vector([(lo[i] + hi[i]) / 2 for i in range(3)])
    for sx in (0, 1):
        for sy in (0, 1):
            for sz in (0, 1):
                s3 = (sx, sy, sz)
                corner = [hi[i] if s3[i] else lo[i] for i in range(3)]
                for ax in range(3):  # the corner's vertex on the face across axis `ax`: inset on the other two
                    p = Vector([corner[i] if i == ax else corner[i] + (-b if s3[i] else b) for i in range(3)])
                    n = Vector([(1 if s3[i] else -1) if i == ax else 0 for i in range(3)])
                    v = bm.verts.new(M @ p)
                    v[layers[0]] = R @ n
                    vs[s3 + (ax,)] = v
                    uvs[v] = _uv(p, ax)

    def add(keys):
        verts = [vs[k] for k in keys]
        f = _face(bm, verts, m, uvs, layers)
        mid = sum((M.inverted() @ v.co for v in verts), Vector()) / len(verts)
        f.normal_update()
        if f.normal.dot(R @ (mid - centre)) < 0:
            f.normal_flip()
    for ax in range(3):  # six faces
        o = [i for i in range(3) if i != ax]
        for s in (0, 1):
            ks = []
            for a_, c_ in ((0, 0), (1, 0), (1, 1), (0, 1)):
                k = [0, 0, 0]
                k[ax], k[o[0]], k[o[1]] = s, a_, c_
                ks.append(tuple(k) + (ax,))
            add(ks)
    for ax in range(3):  # twelve edge bevels: an edge along `ax` joins the two other faces' vertices
        o = [i for i in range(3) if i != ax]
        for a_ in (0, 1):
            for c_ in (0, 1):
                def k(s, face):
                    t = [0, 0, 0]
                    t[ax], t[o[0]], t[o[1]] = s, a_, c_
                    return tuple(t) + (face,)
                add([k(0, o[0]), k(1, o[0]), k(1, o[1]), k(0, o[1])])
    for sx in (0, 1):  # eight corner triangles
        for sy in (0, 1):
            for sz in (0, 1):
                add([(sx, sy, sz, 0), (sx, sy, sz, 1), (sx, sy, sz, 2)])


def flat_box(bm, lo, hi, m, faces="all", M=None):
    """A plain box (mortar, backing), each face with its own vertices and normal. faces: names to keep."""
    layers = _layers(bm)
    M = M or Matrix.Identity(4)
    R = M.to_3x3()
    keep = {"front", "back", "left", "right", "top", "bottom"} if faces == "all" else set(faces.split())
    names = {(1, 0): "front", (1, 1): "back", (0, 0): "left", (0, 1): "right", (2, 0): "bottom", (2, 1): "top"}
    for (ax, s), name in names.items():
        if name not in keep:
            continue
        o = [i for i in range(3) if i != ax]
        pts = []
        for a_, c_ in ((0, 0), (1, 0), (1, 1), (0, 1)):
            p = [0, 0, 0]
            p[ax] = hi[ax] if s else lo[ax]
            p[o[0]] = hi[o[0]] if a_ else lo[o[0]]
            p[o[1]] = hi[o[1]] if c_ else lo[o[1]]
            pts.append(Vector(p))
        n = Vector([(1 if s else -1) if i == ax else 0 for i in range(3)])
        verts, uvs = [], {}
        for p in pts:
            v = bm.verts.new(M @ p)
            v[layers[0]] = R @ n
            uvs[v] = _uv(p, ax)
            verts.append(v)
        f = _face(bm, verts, m, uvs, layers)
        f.normal_update()
        if f.normal.dot(R @ n) < 0:
            f.normal_flip()


def brick_mat(bid):
    return "brick_" + "abcd"[zlib.crc32(bid.encode()) % 4]


def laid(p, W):
    """The bricklayer's hand: a small seeded offset, proud and tilt per brick, from its id (deterministic).
    A brick cut at the bay edge is half of one shared with the next bay, so it moves only by its course's
    seed and doesn't turn: both halves move together and still meet."""
    L = SPEC["bond"]["laying"]
    edge = p["x0"] == 0 or p["x1"] == W
    rng = random.Random(zlib.crc32((f"edge/c{p['course']}/{p['wythe']}" if edge else p["id"]).encode()))
    dx = 0 if edge else rng.uniform(-1, 1) * L["offset_mm"]
    dz = rng.uniform(-1, 1) * L["offset_mm"]
    dy = rng.uniform(-1, 1) * L["proud_mm"]
    tilt = 0 if edge else rng.uniform(-1, 1) * L["tilt_deg"]
    turn = 0 if edge else rng.uniform(-1, 1) * L["turn_deg"]
    c = Vector((((p["x0"] + p["x1"]) / 2 - W / 2) * MM, Y((p["y0"] + p["y1"]) / 2), (p["z0"] + p["z1"]) / 2 * MM))
    R = (Matrix.Rotation(math.radians(turn), 4, "Z") @ Matrix.Rotation(math.radians(tilt), 4, "Y"))
    return Matrix.Translation(c + Vector((dx * MM, dy * MM, dz * MM))) @ R @ Matrix.Translation(-c)


def brick_at(bm, p, W, M=None):
    lo = ((p["x0"] - W / 2) * MM, Y(p["y0"]), p["z0"] * MM)
    hi = ((p["x1"] - W / 2) * MM, Y(p["y1"]), p["z1"] * MM)
    bevelled(bm, lo, hi, brick_mat(p["id"]), BEV, M=(M or Matrix.Identity(4)) @ laid(p, W))


def stone_at(bm, p, W, M=None):
    lo = ((p["x0"] - W / 2) * MM, Y(0) - p["proud"] * MM, p["z0"] * MM)
    hi = ((p["x1"] - W / 2) * MM, Y(T_MM) + p.get("proud_back", 0) * MM, p["z1"] * MM)   # a coping is proud of both faces
    bevelled(bm, lo, hi, "stone", BEV, M=M)


def _turn(center, deg, out):
    """Loose brick: pushed `out` metres along y (out of its face) and turned about its own vertical axis."""
    return (Matrix.Translation(center + Vector((0, out, 0))) @ Matrix.Rotation(math.radians(deg), 4, "Z")
            @ Matrix.Translation(-center))


def bay_builder(bay, state=None):
    lay = ml.layout(SPEC, bay)
    W = bay["width_mm"]
    off = SPEC["bond"]["offset_mm"]

    def build(bm):
        if state is None:
            kept = {b["id"] for b in lay["bricks"]} | {s["id"] for s in lay["stones"]}
            loose, fallen, top, fate = {}, [], [lay["courses"]] * (W // off), {}
        else:
            kept, loose, fallen, top, fate = ml.damage(SPEC, lay, SPEC["states"][state])
        # bricks and stones in place
        for p in lay["bricks"]:
            if p["id"] not in kept:
                continue
            M = None
            if p["id"] in loose:
                out, deg = loose[p["id"]]
                cx, cz = ((p["x0"] + p["x1"]) / 2 - W / 2) * MM, (p["z0"] + p["z1"]) / 2 * MM
                side = 1 if p["wythe"] == "back" else -1   # a back-face brick works loose out of the back
                M = _turn(Vector((cx, Y((p["y0"] + p["y1"]) / 2), cz)), deg, side * out * MM)
            brick_at(bm, p, W, M)
        for s in lay["stones"]:
            if s["id"] in kept:
                stone_at(bm, s, W)
        # mortar: half beds and head joints, set back by the recess. Whole pieces in a row merge into one strip;
        # pieces next to a lost brick follow their fate (chipped on the wall, stuck to a brick, a crumb, gone)
        strips = {}
        solid = {p["id"]: p for p in lay["bricks"] + lay["stones"]}
        for m in lay["mortar"]:
            f = fate.get(m["id"])
            if f is None:
                if m["band"] == "head":
                    mortar_at(bm, m, m["x0"], m["x1"], m["z0"], m["z1"], W)
                else:
                    strips.setdefault((m["z0"], m["z1"], m["y0"], m["y1"], m["wythe"]), []).append((m["x0"], m["x1"]))
            elif f[0] == "chipped":  # still on the wall, but only where a standing brick backs it
                if m["band"] == "head" or "ground" in m["touches"]:
                    sup = [(-10 ** 9, 10 ** 9)]
                else:
                    sup = [(solid[i]["x0"], solid[i]["x1"]) for i in m["touches"] if i in kept and i in solid]
                crumble(bm, m, sup, W)
        for (z0, z1, y0, y1, wy), xs in strips.items():
            xs.sort()
            run = [list(xs[0])]
            for a, b in xs[1:]:
                if a == run[-1][1]:
                    run[-1][1] = b
                else:
                    run.append([a, b])
            for a, b in run:
                flat_box(bm, ((a - W / 2) * MM, Y(y0), z0 * MM), ((b - W / 2) * MM, Y(y1), z1 * MM), "mortar",
                         faces=WALL_FACES[wy])
        # fallen bricks and stones, with mortar stuck to them, and loose crumbs: a rubble mound at the wall's foot
        if fallen:
            byid = {m["id"]: m for m in lay["mortar"]}
            stuck, crumbs = {}, []
            for mid, f in fate.items():
                if f[0] == "stuck":
                    stuck.setdefault(f[1], []).append((byid[mid], f[2]))
                elif f[0] == "crumb":
                    crumbs.append((byid[mid], f[1]))
            rubble(bm, fallen, stuck, crumbs, W, SPEC["states"][state]["seed"])

    return build, lay


def chip(m, keep, from_left):
    """The part of a mortar piece left after chipping: `keep` of its length, along x (beds) or z (heads)."""
    x0, x1, z0, z1 = m["x0"], m["x1"], m["z0"], m["z1"]
    if m["band"] == "head":
        cut = round((z1 - z0) * keep)
        return (x0, x1, z0, z0 + cut) if from_left else (x0, x1, z1 - cut, z1)
    cut = round((x1 - x0) * keep)
    return (x0, x0 + cut, z0, z1) if from_left else (x1 - cut, x1, z0, z1)


CELL = (0.034, 0.05)   # mortar breaks on a jittered grid of cells about this size (m), along the joint and through it
DEEP = (0.08, 0.12)    # cell depth deep inside a thick joint
BORDER = 0.04          # how far in from an exposed edge the mortar crumbles; deeper than that it stays solid


def crumble(bm, m, supports, W, M=None, tag=""):
    """A broken mortar piece as chunky cells instead of needles. Only the length still backed by a brick
    (`supports`, mm ranges along the joint) stays. Within BORDER of an exposed edge (where the backing ends,
    and the front face) the joint is cut on a jittered grid, along its length and through its depth, and
    each cell is kept or lost by a seeded roll that grows likelier toward the edge; kept cells shrink a little.
    The rest is one solid box. Seeded by the piece's id, so it breaks the same way every time."""
    rng = random.Random(zlib.crc32((m["id"] + tag).encode()))
    FACES = "all" if M is not None else WALL_FACES[m["wythe"]]
    out_front, out_back = m["wythe"] in ("front", "header"), m["wythe"] in ("back", "header")  # exposed faces
    ax = 2 if m["band"] == "head" else 0          # along the joint: z for head joints, x for beds
    k = 0 if ax == 2 else 2                        # across the joint (its thickness)
    lo0, hi0 = mortar_box(m["x0"], m["x1"], m["z0"], m["z1"], m["y0"], m["y1"], W)
    y_front, y_back = lo0[1], hi0[1]
    lo_l, hi_l = (m["z0"], m["z1"]) if ax == 2 else (m["x0"], m["x1"])
    for s0, s1 in sorted(supports):
        a_mm, b_mm = max(lo_l, s0), min(hi_l, s1)
        if b_mm - a_mm < 4:
            continue
        a = (a_mm - (0 if ax == 2 else W / 2)) * MM
        b = (b_mm - (0 if ax == 2 else W / 2)) * MM
        open_a, open_b = a_mm > lo_l or tag != "", b_mm < hi_l or tag != ""   # edges where the backing ends
        # solid core: in from the open ends and back from the face
        ca, cb = a + (BORDER if open_a else 0), b - (BORDER if open_b else 0)
        cy0 = y_front + (BORDER * 0.5 if out_front else 0)
        cy1 = y_back - (BORDER * 0.5 if out_back else 0)
        if cb - ca > 0.004 and cy1 - cy0 > 0.004:
            lo, hi = list(lo0), list(hi0)
            lo[ax], hi[ax], lo[1], hi[1] = ca, cb, cy0, cy1
            flat_box(bm, lo, hi, "mortar", faces=FACES, M=M)
        # grid cells over the border band: along the joint at the open ends, and the front strip
        xs = [a]
        while xs[-1] < b - 0.003:
            xs.append(min(b, xs[-1] + rng.uniform(*CELL)))
        ys = [y_front]   # fine cells near an exposed face, coarser ones deep in the joint (a solid wall is 240 mm)
        while ys[-1] < y_back - 0.003:
            near = (out_front and ys[-1] - y_front < BORDER) or (out_back and y_back - ys[-1] < BORDER + CELL[1])
            ys.append(min(y_back, ys[-1] + rng.uniform(*(CELL if near else DEEP))))
        for x0, x1 in zip(xs, xs[1:]):
            for y0, y1 in zip(ys, ys[1:]):
                in_core = x0 >= ca - 1e-6 and x1 <= cb + 1e-6 and y0 >= cy0 - 1e-6 and y1 <= cy1 + 1e-6
                if in_core and cb - ca > 0.004 and cy1 - cy0 > 0.004:
                    continue
                d_end = min(x0 - a if open_a else 1, b - x1 if open_b else 1)
                d = min(d_end, (y0 - y_front) * 2 if out_front else 1, (y_back - y1) * 2 if out_back else 1)
                t = max(0.0, 1 - d / BORDER)                 # 1 at the edge, 0 deep inside
                if rng.random() < 0.15 + 0.6 * t:
                    continue
                lo, hi = list(lo0), list(hi0)
                lo[ax], hi[ax], lo[1], hi[1] = x0, x1, y0, y1
                th = hi[k] - lo[k]
                cut = rng.uniform(0, 0.4) * t * th
                if rng.random() < 0.5:
                    lo[k] += cut
                else:
                    hi[k] -= cut
                shave = rng.uniform(0, 0.3) * t * (x1 - x0)
                if rng.random() < 0.5:
                    lo[ax] += shave
                else:
                    hi[ax] -= shave
                flat_box(bm, lo, hi, "mortar", faces=FACES, M=M)


def chunk(bm, dims, m, M, rng):
    """An irregular lump (a crumb of mortar): an icosahedron with every vertex pushed in or out, scaled to
    dims, flat faces."""
    layers = _layers(bm)
    tmp = bmesh.new()
    bmesh.ops.create_icosphere(tmp, subdivisions=1, radius=0.5)
    pos = {v: Vector((v.co.x * dims[0], v.co.y * dims[1], v.co.z * dims[2])) * rng.uniform(0.65, 1.2) for v in tmp.verts}
    R = M.to_3x3()
    for f in tmp.faces:
        pts = [pos[v] for v in f.verts]
        n = (pts[1] - pts[0]).cross(pts[2] - pts[0]).normalized()
        if n.dot(sum(pts, Vector()) / 3) < 0:
            pts.reverse()
            n = -n
        ax = max(range(3), key=lambda i: abs(n[i]))
        verts, uvs = [], {}
        for p in pts:
            v = bm.verts.new(M @ p)
            v[layers[0]] = R @ n
            uvs[v] = _uv(p, ax)
            verts.append(v)
        _face(bm, verts, m, uvs, layers)
    tmp.free()


# mortar faces that show on the wall: a wythe's joints face out of their own side (the inner side, at the
# collar joint, is hidden); header courses' joints run through the wall and show on both faces
WALL_FACES = {"front": "front left right top bottom", "back": "back left right top bottom", "header": "all"}


def mortar_box(x0, x1, z0, z1, y0, y1, W):
    return ((x0 - W / 2) * MM, Y(y0), z0 * MM), ((x1 - W / 2) * MM, Y(y1), z1 * MM)


def mortar_at(bm, m, x0, x1, z0, z1, W, M=None):
    lo, hi = mortar_box(x0, x1, z0, z1, m["y0"], m["y1"], W)
    flat_box(bm, lo, hi, "mortar", faces="all" if M else WALL_FACES[m["wythe"]], M=M)


def rubble(bm, pieces, stuck, crumbs, W, seed):
    """Drops pieces onto a heightfield on each side of the wall: front-wythe bricks and stones fall in front,
    back-wythe bricks behind, headers either way. A brick keeps the mortar stuck to it, in place on its faces;
    crumbs are small bits of mortar on their own."""
    rng = random.Random(seed + 2)
    cell = 0.025
    nx, ny = int(W * MM / cell), int(1.4 / cell)
    hf = {s: [[0.0] * ny for _ in range(nx)] for s in (-1, 1)}
    items = []
    for p in pieces:
        L = (p["x1"] - p["x0"]) * MM
        y0 = Y(p["y0"]) - p.get("proud", 0) * MM
        y1 = Y(p["y1"])
        wy = p.get("wythe", "front")
        side = 1 if wy == "back" else -1 if wy != "header" else rng.choice((-1, 1))
        centre = Vector((((p["x0"] + p["x1"]) / 2 - W / 2) * MM, (y0 + y1) / 2, (p["z0"] + p["z1"]) / 2 * MM))
        items.append(dict(p=p, dims=(L, y1 - y0, (p["z1"] - p["z0"]) * MM), centre=centre, z=p["z0"], side=side,
                          mat=brick_mat(p["id"]) if p.get("kind") == "brick" else "stone",
                          edge_ok=p.get("kind") == "brick", stuck=stuck.get(p["id"], [])))
    for m, frac in crumbs:
        size = max(0.015, frac * max(m["x1"] - m["x0"], m["z1"] - m["z0"]) * MM)
        items.append(dict(p=m, dims=(size, rng.uniform(0.02, 0.05), rng.uniform(0.008, 0.016)), centre=None,
                          z=m["z0"], side=1 if m.get("wythe") == "back" else -1, mat="mortar", edge_ok=False,
                          stuck=[]))
    for it in sorted(items, key=lambda it: -it["z"]):  # the highest came down first and lies lowest... roughly
        p, (L, D, H), side = it["p"], it["dims"], it["side"]
        face = FRONT if side < 0 else -FRONT
        edge = it["edge_ok"] and rng.random() < 0.25
        E = Matrix.Rotation(math.radians(90), 3, "X") if edge else Matrix.Identity(3)
        fx, fy, hz = (L, H, D / 2) if edge else (L, D, H / 2)
        cx = ((p["x0"] + p["x1"]) / 2 - W / 2) * MM + rng.gauss(0, 0.35)
        cx = max(-W * MM / 2 + L / 2 + 0.05, min(W * MM / 2 - L / 2 - 0.05, cx))
        yaw = rng.uniform(0, 180)
        r = math.radians(yaw)
        ex = abs(fx / 2 * math.cos(r)) + abs(fy / 2 * math.sin(r))
        ey = abs(fx / 2 * math.sin(r)) + abs(fy / 2 * math.cos(r))
        dist = 0.04 + ey + abs(rng.gauss(0, 0.32 + p["z0"] * MM * 0.12))   # clear of the face
        dist = min(1.3 - ey, dist)
        cy = face + side * dist
        i0, i1 = int((cx - ex + W * MM / 2) / cell), int((cx + ex + W * MM / 2) / cell)
        k0, k1 = int((dist - ey) / cell), int((dist + ey) / cell)
        hfs = hf[side]
        cells = [(i, k) for i in range(max(0, i0), min(nx, i1 + 1)) for k in range(max(0, k0), min(ny, k1 + 1))]
        base = max((hfs[i][k] for i, k in cells), default=0.0)
        tx, ty = (rng.uniform(-8, 8), rng.uniform(-8, 8)) if base > 0.04 else (0, 0)
        R = Matrix.Rotation(math.radians(yaw), 3, "Z") @ Matrix.Rotation(math.radians(tx), 3, "X") @ \
            Matrix.Rotation(math.radians(ty), 3, "Y") @ E
        M = Matrix.Translation(Vector((cx, cy, base + hz))) @ R.to_4x4()
        if it["centre"] is None:  # a crumb of mortar: an irregular lump
            chunk(bm, (L, D, H), "mortar", M, random.Random(zlib.crc32(p["id"].encode())))
        else:
            bevelled(bm, (-L / 2, -D / 2, -H / 2), (L / 2, D / 2, H / 2), it["mat"], BEV, M=M)
        for m, keep in it["stuck"]:  # mortar that came away with this brick, in its place on the brick's faces
            sup = [(-10 ** 9, 10 ** 9)] if m["band"] == "head" else [(p["x0"], p["x1"])]
            crumble(bm, m, sup, W, M=M @ Matrix.Translation(-it["centre"]), tag="/stuck")
        for i, k in cells:
            hfs[i][k] = max(hfs[i][k], base + hz * 1.8)


def p_brick(bm):
    bevelled(bm, (-BL / 2 * MM, -BD / 2 * MM, 0), (BL / 2 * MM, BD / 2 * MM, BH * MM), "brick_b", BEV)


def composite_entry(bay, lay, state, facts):
    e = {"child": "brick", "child_id": f"{bay['id']}/c<course><s|b|h><slot>", "bond": SPEC["bond"]["kind"],
         "header_every": SPEC["bond"]["header_every"], "wall_mm": T_MM,
         "size_mm": [bay["width_mm"], bay["height_mm"]], "openings": bay["openings"],
         **({"coping": bay["coping"]} if "coping" in bay else {}),
         "bricks": len(lay["bricks"]), "check": facts}
    if state:
        kept, loose, fallen, _, fate = ml.damage(SPEC, lay, SPEC["states"][state])
        e.update(state=state, seed=SPEC["states"][state]["seed"],
                 delta={"gone": len([b for b in lay["bricks"] if b["id"] not in kept]), "loose": len(loose),
                        "fallen_shown": len(fallen),
                        "mortar": {k: sum(1 for f in fate.values() if f[0] == k) for k in ("chipped", "stuck", "crumb", "gone")}})
    return e


if __name__ == "__main__":
    parts, composites = [("brick", "Brick", "parts", p_brick, {"bevel": 0})], {}
    for bay in SPEC["bays"]:                     # one part per bay, and one per state it lists
        for state in [None] + bay.get("states", []):
            pid = bay["id"] + (f"_{state}" if state else "")
            fn, lay = bay_builder(bay, state)
            facts = ml.check(SPEC, lay)
            composites[pid] = composite_entry(bay, lay, state, facts)
            opts = {"bevel": 0}
            if not state and any(o["x_mm"] <= 0 or o["x_mm"] + o["w_mm"] >= bay["width_mm"] for o in bay["openings"]):
                # an opening at an edge (a corner left open) leaves the bricks short of the bay: its size is still the
                # bay's, so runs lay it end to end with its neighbours
                proud = max([0] + [o[k]["proud_mm"] for o in bay["openings"] for k in ("sill", "lintel") if k in o])
                opts["manifest"] = {"size": [bay["width_mm"] / 1000, bay["height_mm"] / 1000, round((T_MM + proud) / 1000, 3)]}
            parts.append((pid, bay["label"] + (f", {state}" if state else ""), "walls", fn, opts))
    for f in composites["bay_window"]["check"]:
        print("check:", f)
    bv = BL * BD * BH * 1e-9
    dens = SPEC["materials"][SPEC["brick"]["material"]]["density_kg_m3"]
    extra = {"looks": LOOKS, "model": "recipe + deltas (DESIGN.md §9 Composite parts); data in tools/data/masonry.json",
             "materials_table": SPEC["materials"],
             "brick": dict(SPEC["brick"], mass_kg=round(bv * dens, 2)),
             "composites": composites}
    run("masonry", "Masonry (brick up)", MATERIALS, parts, extra=extra, bevel=0, uv="own", fmt="gltf", recenter=False)
