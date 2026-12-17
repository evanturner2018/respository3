"""Nature kit: trees, shrubs, ground plants, ivy and leaf litter, every plant a composite from tools/data/nature.json.

    pip install bpy
    python3 tools/build_nature_kit.py            # writes site/kit/nature/
    python3 tools/nature_layout.py               # just the layouts and their checks

A plant is a composite part (DESIGN.md in ImmSim1, §9 Composite parts), like a masonry bay: bark segments along
branch paths and leaves on them, laid out by one branching rule from its species' numbers (nature_layout.py), never
a list of branches. The pieces are shared, so improving one improves every plant that uses it: the bark tube and
each species' bark texture, each species' leaf (modelled from its real outline and size), the fruit and flowers.
A fallen log is laid out from a grown tree's trunk. Ivy grows over a masonry bay in the bay's own frame, so it sits
on the bay at the same position and turn.

Leaves are instances (kitlib's builder.instances, written as glTF EXT_mesh_gpu_instancing): a species has a few
seeded variants of its leaf, and every leaf on a plant is a copy of one of them with its own place, turn, size and
tint, so a tree's thousands of detailed leaves cost little more than their positions. The viewer has no shadows, so
every leaf and bark ring is tinted by how open it is to the sky (Beer-Lambert through the plant's own leaves).
"""
import json
import math
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitlib  # noqa: E402  (imports bpy first)
from kitlib import mat, run  # noqa: E402
import nature_layout as nl  # noqa: E402
import textures as tx  # noqa: E402
from nature_layout import add, cross, dot, length, mul, norm, sub  # noqa: E402

SPEC = nl.load_spec()
TEX = tempfile.mkdtemp(prefix="nature_tex_")


def _bark(kind, tile):
    return dict(mat((1, 1, 1), rough=1.0, vcol=True, **tx.make_bark(TEX, kind)), tile=tile)


# Plain colours are linear; every material is multiplied by the vertex tint (sun or shade, a leaf's own hue).
MATERIALS = {
    "bark_plane": _bark("plane", 0.8), "bark_ailanthus": _bark("ailanthus", 0.6), "bark_maple": _bark("maple", 0.7),
    "bark_sumac": _bark("sumac", 0.4), "wood_dead": _bark("dead", 0.7),
    "bark_fig": mat((0.12, 0.10, 0.07), rough=0.8, vcol=True),
    "ivy_stem": mat((0.16, 0.10, 0.06), rough=0.85, vcol=True),
    "stalk": mat((0.13, 0.24, 0.06), rough=0.7, vcol=True),
    "grass_stalk": mat((0.30, 0.30, 0.13), rough=0.8, vcol=True),
    "cattail_stem": mat((0.16, 0.25, 0.08), rough=0.7, vcol=True),
    "moss_seta": mat((0.32, 0.06, 0.03), rough=0.7, vcol=True),
    "leaf_plane": mat((0.054, 0.122, 0.025), rough=0.62, vcol=True),
    "leaf_maple": mat((0.061, 0.137, 0.032), rough=0.6, vcol=True),
    "leaf_ailanthus": mat((0.058, 0.130, 0.029), rough=0.6, vcol=True),
    "leaf_sumac": mat((0.047, 0.115, 0.025), rough=0.65, vcol=True),
    "leaf_ivy": mat((0.03, 0.095, 0.02), rough=0.55, vcol=True),
    "leaf_fern": mat((0.072, 0.187, 0.036), rough=0.7, vcol=True),
    "leaf_fig": mat((0.035, 0.11, 0.02), rough=0.6, vcol=True),
    "leaf_weed": mat((0.058, 0.144, 0.029), rough=0.65, vcol=True),
    "leaf_dry": mat((0.17, 0.095, 0.035), rough=0.9, vcol=True),
    "grass": mat((0.086, 0.158, 0.036), rough=0.7, vcol=True),
    "leaf_cattail": mat((0.079, 0.137, 0.043), rough=0.65, vcol=True),
    "seed_plane": mat((0.20, 0.13, 0.06), rough=0.9, vcol=True),
    "samara": mat((0.42, 0.24, 0.09), rough=0.8, vcol=True),
    "fruit_sumac": mat((0.30, 0.02, 0.02), rough=1.0, vcol=True),
    "flower": mat((0.85, 0.52, 0.01), rough=0.7, vcol=True),
    "seedhead": mat((0.80, 0.80, 0.76), rough=0.9, vcol=True),
    "spike": mat((0.22, 0.24, 0.10), rough=0.8, vcol=True),
    "panicle": mat((0.30, 0.30, 0.15), rough=0.85, vcol=True),
    "cattail_spike": mat((0.14, 0.07, 0.03), rough=0.95, vcol=True),
    "capsule": mat((0.30, 0.18, 0.06), rough=0.6, vcol=True),
    "moss": mat((0.028, 0.068, 0.008), rough=1.0, vcol=True),
    "terracotta": mat((0.45, 0.18, 0.09), rough=0.85, vcol=True),
    "soil": mat((0.07, 0.05, 0.035), rough=1.0, vcol=True),
}
LEAF_MATS = [k for k in MATERIALS if k.startswith("leaf_")] + ["grass"]
# how dark each textured bark reads in the viewer's light, carried in the vertex tint (a texture's colour is its own)
BARK_SHADE = {"bark_plane": 0.85, "bark_ailanthus": 0.62, "bark_maple": 0.66, "bark_sumac": 0.7, "wood_dead": 0.55}
LOOKS = [
    {"id": "summer", "label": "Summer", "materials": {}},
    {"id": "autumn", "label": "Autumn", "materials": {
        "nature_leaf_plane": {"color": "#8c6a2c"}, "nature_leaf_maple": {"color": "#b98a1c"},
        "nature_leaf_ailanthus": {"color": "#a39236"}, "nature_leaf_sumac": {"color": "#8f1a12"},
        "nature_leaf_ivy": {"color": "#7d1418"}, "nature_leaf_fern": {"color": "#9a7a3e"},
        "nature_grass": {"color": "#a49460"}, "nature_leaf_cattail": {"color": "#8c7f4c"},
        "nature_leaf_weed": {"color": "#5f6e2a"}}},
    {"id": "bare", "label": "Bare (branches only)", "materials": {f"nature_{k}": {"opacity": 0} for k in LEAF_MATS}},
]


# --------------------------------------------------------------------------- one mesh, built in plain lists
class Acc:
    """Vertices (position, normal, tint) and faces (vertex indices, material, a UV per corner), turned into one
    bmesh at the end; the normals become the part's custom normals (kitlib's "cn" layer)."""

    def __init__(self):
        self.v, self.n, self.c, self.f = [], [], [], []

    def vert(self, p, n, c):
        self.v.append(p)
        self.n.append(n)
        self.c.append(c)
        return len(self.v) - 1

    def face(self, idx, m, uvs=None):
        self.f.append((idx, m, uvs or [(0.0, 0.0)] * len(idx)))

    def to_bm(self, bm):
        col = bm.verts.layers.float_color.new(kitlib.VCOL)
        cn = bm.verts.layers.float_vector.new("cn")
        uvl = bm.loops.layers.uv.verify()
        vs = []
        for p, n, c in zip(self.v, self.n, self.c):
            v = bm.verts.new(p)
            v[cn] = n
            v[col] = (c[0], c[1], c[2], 1.0)
            vs.append(v)
        for idx, m, uvs in self.f:
            try:
                f = bm.faces.new([vs[i] for i in idx])
            except ValueError:  # a degenerate or doubled face: skip it
                continue
            f.material_index = kitlib._M[m]
            for loop, uv in zip(f.loops, uvs):
                loop[uvl].uv = uv


def grey(v):
    return (v, v, v)


def tint_mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k)


# --------------------------------------------------------------------------- bark
def frames(pts):
    """Tangent and a normal at each point, the normal carried along by parallel transport (no twist)."""
    n = len(pts)
    T = [norm(sub(pts[min(i + 1, n - 1)], pts[max(i - 1, 0)])) for i in range(n)]
    N = [nl.perp(T[0])]
    for t in T[1:]:
        v = sub(N[-1], mul(t, dot(N[-1], t)))
        N.append(norm(v) if length(v) > 1e-6 else nl.perp(t))
    return T, N


def sides_for(r):
    return 12 if r >= 0.15 else 8 if r >= 0.06 else 5 if r >= 0.025 else 4 if r >= 0.008 else 3


def rings_at(b, flare):
    """Where a branch's rings go, as arc lengths: at its points, but no closer than forty radii (at least 25 cm) unless
    it turns there, so a straight run of a thin branch is one long segment (ivy's stems are grown in 6 cm steps);
    a standing trunk gets extra rings near the ground for its root flare."""
    keep = [0.0]
    last_d = b.dir(0.0)
    for i in range(1, len(b.pts) - 1):
        d = b.dir(b.cum[i] + 1e-6)
        if b.cum[i] - keep[-1] >= max(0.25, 40 * b.r[i]) or dot(d, last_d) < 0.94:
            keep.append(b.cum[i])
            last_d = d
    keep.append(b.length)
    if flare:
        keep += [s for s in (0.04, 0.12, 0.25, 0.42) if s < b.length * 0.5]
    return sorted(set(keep))


def tube(acc, b, m, tile, rng, flare=0.0, base_cap=None, tint=None):
    """One branch as a tube: a ring at each point (more sides on thicker wood), the bark texture wrapped a whole
    number of times round it and running along it at its real scale; the tip closes in a point, a broken end in a
    jagged face of bare wood."""
    ss = rings_at(b, flare)
    pts = [b.point(s) for s in ss]
    rs = [b.radius(s) for s in ss]
    opn = [_open_at(b, s) for s in ss]
    T, N = frames(pts)
    sides = sides_for(max(rs))
    tl = tile or 0.5
    # the texture wraps a whole number of times round; untextured or twig-thin wood gets no seam (u = 0 all round)
    reps = max(1, round(2 * math.pi * rs[0] * (1 + flare) / tl)) if tile and max(rs) >= 0.012 else 0
    lobes = [(rng.uniform(0, 2 * math.pi), rng.uniform(0.6, 1.0)) for _ in range(5)] if flare else []
    rings = []
    for i, (p, t, nv, s) in enumerate(zip(pts, T, N, ss)):
        bn = cross(t, nv)
        g = (0.55 + 0.45 * opn[i]) * BARK_SHADE.get(m, 1.0)
        if b.parent is None and flare:
            g *= min(1.0, 0.78 + 0.5 * p[2])         # splashed and damp at the foot
        c = tint_mul(tint, g) if tint else grey(g)
        ring = []
        for j in range(sides):
            a = 2 * math.pi * j / sides
            d = add(mul(nv, math.cos(a)), mul(bn, math.sin(a)))
            r = rs[i]
            if flare:   # root flare: wider at the foot, in buttresses toward the roots
                fall = math.exp(-s / 0.28)
                lobe = max(max(0.0, math.cos(a - ph)) ** 6 * w for ph, w in lobes)
                r *= 1 + flare * fall * (0.55 + 0.45 * lobe)
            ring.append(acc.vert(add(p, mul(d, r)), d, c))
        rings.append(ring)
    v_of = [s / tl for s in ss]
    for i in range(len(rings) - 1):
        a, bb = rings[i], rings[i + 1]
        for j in range(sides):
            j1 = (j + 1) % sides
            u0, u1 = reps * j / sides, reps * (j + 1) / sides
            acc.face((a[j], a[j1], bb[j1], bb[j]), m, [(u0, v_of[i]), (u1, v_of[i]), (u1, v_of[i + 1]), (u0, v_of[i + 1])])
    _cap(acc, rings[-1], pts[-1], T[-1], rs[-1], b.end, m, rng, v_of[-1], reps)
    if base_cap:
        _cap(acc, list(reversed(rings[0])), pts[0], mul(T[0], -1), rs[0], base_cap, m, rng, v_of[0], reps)


def _open_at(b, s):
    o = getattr(b, "open", None)
    if not o:
        return 1.0
    i, f = b.seg_at(s)
    return o[i] + (o[min(i + 1, len(o) - 1)] - o[i]) * f


def _cap(acc, ring, p, t, r, end, m, rng, v, reps=0):
    n = len(ring)
    if end == "tip":   # grows to a point (its corners keep the ring's UVs, so no vertex is split for the cap)
        q = acc.vert(add(p, mul(t, r * 1.5)), t, acc.c[ring[0]])
        for j in range(n):
            acc.face((ring[j], ring[(j + 1) % n], q), m, [(reps * j / n, v), (reps * (j + 1) / n, v), (reps / 2, v)])
    elif end == "broken":  # snapped: the ring's edge torn up and down, bare pale wood inside
        for k in ring:
            acc.v[k] = add(acc.v[k], mul(t, r * rng.uniform(-0.5, 0.9)))
        q = acc.vert(add(p, mul(t, r * rng.uniform(-0.2, 0.4))), t, grey(0.95))
        for j in range(n):
            a, b = ring[j], ring[(j + 1) % n]
            acc.face((a, b, q), "wood_dead", [(acc.v[a][0], acc.v[a][1]), (acc.v[b][0], acc.v[b][1]), (p[0], p[1])])
    else:              # a stalk under its flower or fruit, a cut: closed flat
        q = acc.vert(p, t, acc.c[ring[0]])
        for j in range(n):
            acc.face((ring[j], ring[(j + 1) % n], q), m, [(reps * j / n, v), (reps * (j + 1) / n, v), (reps / 2, v)])


# --------------------------------------------------------------------------- leaves
_TPL = {}


def template(shape, variant=0, petiole=True):
    """A leaf shape's mesh (nature_layout.leaf_mesh) in one of its seeded variants, built once."""
    key = (shape, variant, petiole)
    if key not in _TPL:
        t = SPEC["leaves"][shape]
        v, tris, _, tone = nl.leaf_mesh(t, variant, petiole=petiole)
        _TPL[key] = (v, tris, tone, (t["length_mm"] + t.get("petiole_mm", 0)) / 1000)
    return _TPL[key]


SUN, SHADE = (0.92, 0.9, 0.74), (0.36, 0.43, 0.42)


def leaf_tint(l, rng):
    o = l.get("open", 1.0) ** 0.8
    c = tuple(SHADE[i] + (SUN[i] - SHADE[i]) * o for i in range(3))
    v = rng.uniform(0.88, 1.06)
    return (c[0] * v * rng.uniform(0.9, 1.12), c[1] * v, c[2] * v * rng.uniform(0.85, 1.1))


def leaf_shape(shape, variant, m, petiole):
    """Builds one leaf shape's mesh in its own frame (kitlib instances): every copy of it on the plant shares it, each
    copy tinted by how open it is to the sky; the mesh's own shade (paler veins, darker toward the stalk) is its
    colour attribute."""
    def build(bm):
        verts, tris, tone, _ = template(shape, variant, petiole)
        col = bm.verts.layers.float_color.new(kitlib.VCOL)
        vs = []
        for p, k in zip(verts, tone):
            v = bm.verts.new(p)
            v[col] = (k, k, k, 1.0)
            vs.append(v)
        for a, b, c in tris:
            try:
                f = bm.faces.new((vs[a], vs[b], vs[c]))
            except ValueError:  # a degenerate or doubled face: skip it
                continue
            f.material_index = kitlib._M[m]
    return build


def leaf_copy(l):
    """Where one leaf goes: its place on its twig, its axes (y along it, z out of its upper face), size and tint."""
    Y = norm(l["axis"])
    Z = norm(sub(l["normal"], mul(Y, dot(l["normal"], Y))))
    return (l["p"], cross(Y, Z), Y, Z, l["size"], leaf_tint(l, random.Random(l["seed"])))


def leaf(acc, l, curl=0.0, tint=None):
    """A leaf as plain geometry (a dried, fallen one, each curled its own way): its shape placed with y along `axis`
    and z out of its upper face (`normal`), at its size."""
    rng = random.Random(l["seed"])
    verts, tris, tone, L = template(l["shape"], l["seed"] % nl.VARIANTS)
    Y, Z = l["axis"], l["normal"]
    X = norm(cross(Y, Z))
    s = l["size"]
    c = tint or leaf_tint(l, rng)
    n = Z
    base = len(acc.v)
    for (x, y, z), k in zip(verts, tone):
        if curl:   # a dried leaf curls: its edges and tip lift
            z += curl * (abs(x) * 0.9 + y * 0.35) * (1 + 0.3 * math.sin(7 * y / max(L, 1e-6)))
        p = add(l["p"], mul(add(add(mul(X, x), mul(Y, y)), mul(Z, z)), s))
        acc.vert(p, n, tint_mul(c, k))
    for a, b, cc in tris:
        acc.face((base + a, base + b, base + cc), l["mat"])


def sliver(acc, p, q, w, m, tint):
    """A flat stalk, one triangle from a stem to the base of its leaf (an ivy leaf's petiole)."""
    t = norm(sub(q, p))
    s = nl.perp(t)
    n = norm(cross(t, s))
    a, b, c = acc.vert(add(p, mul(s, -w)), n, tint), acc.vert(add(p, mul(s, w)), n, tint), acc.vert(q, n, tint)
    acc.face((a, b, c), m)


def stalk(acc, p, q, r, m, tint):
    """A thin stalk (ivy leaf, a fruit's thread): a three-sided tube from p to q."""
    t = norm(sub(q, p))
    nv = nl.perp(t)
    bn = cross(t, nv)
    rings = []
    for c, rr in ((p, r), (q, r * 0.7)):
        ring = []
        for j in range(3):
            a = 2 * math.pi * j / 3
            d = add(mul(nv, math.cos(a)), mul(bn, math.sin(a)))
            ring.append(acc.vert(add(c, mul(d, rr)), d, tint))
        rings.append(ring)
    a, b = rings
    for j in range(3):
        acc.face((a[j], a[(j + 1) % 3], b[(j + 1) % 3], b[j]), m)


# --------------------------------------------------------------------------- small solids: fruit, flowers, moss
def blob(acc, c, rx, ry, rz, m, tint, axis=(0.0, 0.0, 1.0), rings=4, segs=6, rough=0.0, rng=None):
    """An ellipsoid (radii across, across, along `axis`) as a small lat-long sphere."""
    Z = norm(axis)
    X = nl.perp(Z)
    Y = cross(Z, X)
    top = acc.vert(add(c, mul(Z, rz)), Z, tint)
    bot = acc.vert(add(c, mul(Z, -rz)), mul(Z, -1), tint)
    rows = []
    for i in range(1, rings):
        th = math.pi * i / rings
        row = []
        for j in range(segs):
            a = 2 * math.pi * (j + 0.5 * (i % 2)) / segs
            k = 1 + (rng.uniform(-rough, rough) if rng and rough else 0)
            d = add(add(mul(X, math.sin(th) * math.cos(a) * rx), mul(Y, math.sin(th) * math.sin(a) * ry)), mul(Z, math.cos(th) * rz))
            row.append(acc.vert(add(c, mul(d, k)), norm(d), tint))
        rows.append(row)
    for j in range(segs):
        acc.face((top, rows[0][j], rows[0][(j + 1) % segs]), m)
        acc.face((bot, rows[-1][(j + 1) % segs], rows[-1][j]), m)
    for r0, r1 in zip(rows, rows[1:]):
        for j in range(segs):
            acc.face((r0[j], r1[j], r1[(j + 1) % segs], r0[(j + 1) % segs]), m)


def lathe(acc, c, prof, m, tint, axis=(0.0, 0.0, 1.0), segs=8, rng=None, rough=0.0, close_top=True, uv_tile=None):
    """A solid of revolution about `axis` through c: prof is [(radius, height)] from the bottom up."""
    Z = norm(axis)
    X = nl.perp(Z)
    Y = cross(Z, X)
    rows = []
    for r, h in prof:
        row = []
        for j in range(segs):
            a = 2 * math.pi * j / segs
            d = add(mul(X, math.cos(a)), mul(Y, math.sin(a)))
            k = 1 + (rng.uniform(-rough, rough) if rng and rough else 0)
            row.append(acc.vert(add(c, add(mul(d, r * k), mul(Z, h))), d, tint))
        rows.append(row)
    for (r0, h0), (r1, h1), a, b in zip(prof, prof[1:], rows, rows[1:]):
        for j in range(segs):
            j1 = (j + 1) % segs
            uv = None
            if uv_tile:
                uv = [(j / segs * 2, h0 / uv_tile), ((j + 1) / segs * 2, h0 / uv_tile), ((j + 1) / segs * 2, h1 / uv_tile),
                      (j / segs * 2, h1 / uv_tile)]
            acc.face((a[j], a[j1], b[j1], b[j]), m, uv)
    if close_top and prof[-1][0] > 1e-6:
        q = acc.vert(add(c, mul(Z, prof[-1][1])), Z, tint)
        for j in range(segs):
            acc.face((rows[-1][j], rows[-1][(j + 1) % segs], q), m)
    return rows


def fruit(acc, f, rng):
    """Fruit and flowers at the tip of their twig or stalk."""
    p, d, s, k = f["p"], f["dir"], f["size"], f["kind"]
    w = (1.0, 1.0, 1.0)
    if k == "plane_balls":   # seed balls in pairs, hanging on a long thread from the twig
        down = norm(add((0.0, 0.0, -1.0), mul(d, 0.3)))
        q = add(p, mul(down, 0.09 * s))
        stalk(acc, p, q, 0.0012, "seed_plane", grey(0.8))
        blob(acc, q, 0.0125 * s, 0.0125 * s, 0.0125 * s, "seed_plane", grey(rng.uniform(0.8, 1.0)), rings=3, segs=5,
             rough=0.08, rng=rng)
        q2 = add(q, mul(norm(add(down, mul(nl.perp(down), 0.5))), 0.045 * s))
        stalk(acc, q, q2, 0.001, "seed_plane", grey(0.8))
        blob(acc, q2, 0.011 * s, 0.011 * s, 0.011 * s, "seed_plane", grey(rng.uniform(0.8, 1.0)), rings=3, segs=5,
             rough=0.08, rng=rng)
    elif k == "samaras":     # a hanging bunch of twisted winged seeds
        down = norm(add((0.0, 0.0, -1.0), mul(d, 0.5)))
        for i in range(14):
            a = rng.uniform(0, 360)
            dd = norm(add(down, mul(nl.rotate(nl.perp(down), down, a), rng.uniform(0.3, 0.9))))
            c = add(p, mul(dd, rng.uniform(0.05, 0.16) * s))
            ax = nl.jitter(dd, 25, rng)
            X = nl.perp(ax)
            L, W = 0.042 * s, 0.009 * s
            g = rng.uniform(0.8, 1.05)
            vs = [acc.vert(add(c, mul(ax, -L / 2)), X, grey(g)), acc.vert(add(c, mul(X, W / 2)), X, grey(g)),
                  acc.vert(add(c, mul(ax, L / 2)), X, grey(g)), acc.vert(add(add(c, mul(X, -W / 2)), mul(cross(ax, X), W * 0.4)), X, grey(g))]
            acc.face(tuple(vs), "samara")
    elif k == "sumac_cone":  # an upright cone of red hairy drupes
        up = norm(add(d, (0.0, 0.0, 1.2)))
        h = 0.17 * s
        prof = [(0.008, -0.01), (0.03, 0.02), (0.042, h * 0.35), (0.036, h * 0.65), (0.022, h * 0.88), (0.004, h)]
        lathe(acc, p, [(r * s, z) for r, z in prof], "fruit_sumac", grey(rng.uniform(0.85, 1.0)), axis=up, segs=8,
              rng=rng, rough=0.12)
    elif k == "dandelion":   # a yellow flower head: a ring of rays round a domed centre
        X = nl.perp(d)
        Y = cross(d, X)
        R = 0.02 * s
        cen = acc.vert(add(p, mul(d, 0.006 * s)), d, w)
        rim = []
        for j in range(16):
            a = 2 * math.pi * j / 16
            e = add(mul(X, math.cos(a)), mul(Y, math.sin(a)))
            rim.append(acc.vert(add(p, add(mul(e, R), mul(d, 0.004 * s))), norm(add(d, mul(e, 0.4))), w))
        for j in range(16):
            acc.face((cen, rim[j], rim[(j + 1) % 16]), "flower")
        blob(acc, add(p, mul(d, -0.006 * s)), 0.007 * s, 0.007 * s, 0.006 * s, "stalk", grey(0.9), axis=d)
    elif k == "puff":        # the seed clock: seeds on fine stalks radiating from a small head
        c = add(p, mul(d, 0.004 * s))
        blob(acc, c, 0.004 * s, 0.004 * s, 0.004 * s, "spike", w, rings=3, segs=5)
        for i in range(40):
            z = 1 - 2 * (i + 0.5) / 40
            a = i * 2.39996
            e = (math.sqrt(1 - z * z) * math.cos(a), math.sqrt(1 - z * z) * math.sin(a), z)
            if dot(e, d) < -0.55:
                continue
            q = add(c, mul(e, 0.019 * s))
            side = mul(nl.perp(e), 0.0035 * s)
            n = norm(e)
            acc.face((acc.vert(c, n, w), acc.vert(sub(q, side), n, w), acc.vert(add(q, side), n, w)), "seedhead")
    elif k == "spike":       # plantain's narrow flower spike, carrying on up its stalk
        lathe(acc, p, [(0.0035 * s, 0.0), (0.004 * s, 0.03 * s), (0.0035 * s, 0.07 * s), (0.0005, 0.09 * s)], "spike",
              grey(rng.uniform(0.85, 1.0)), axis=d, segs=5, rng=rng, rough=0.15)
    elif k == "panicle":     # orchardgrass: dense one-sided clusters of spikelets on short branches
        for i in range(rng.randint(4, 6)):
            dd = norm(add(d, mul(nl.rotate(nl.perp(d), d, rng.uniform(0, 360)), rng.uniform(0.3, 0.8))))
            q = add(p, mul(d, -0.02 * i * s))
            c = add(q, mul(dd, rng.uniform(0.015, 0.04) * s))
            stalk(acc, q, c, 0.0008, "grass_stalk", grey(0.9))
            blob(acc, c, 0.006 * s, 0.006 * s, 0.011 * s, "panicle", grey(rng.uniform(0.8, 1.0)), axis=dd, rings=3,
                 segs=5, rough=0.2, rng=rng)
    elif k == "cattail":     # the brown female spike, and right above it (broadleaf cattail has no gap) the male spike
        lathe(acc, p, [(0.006, -0.005), (0.013 * s, 0.01), (0.0135 * s, 0.15 * s), (0.006, 0.165 * s)], "cattail_spike",
              grey(rng.uniform(0.85, 1.0)), axis=d, segs=8, close_top=True)
        q = add(p, mul(d, 0.16 * s))
        lathe(acc, q, [(0.005, 0.0), (0.0055 * s, 0.02), (0.005 * s, 0.11 * s), (0.001, 0.13 * s)], "spike",
              grey(1.0), axis=d, segs=6)
    elif k == "capsule":     # a moss's spore capsule, nodding
        ax = norm(add(d, (rng.uniform(-1, 1), rng.uniform(-1, 1), -0.6)))
        blob(acc, add(p, mul(ax, 0.0015)), 0.0011, 0.0011, 0.0022, "capsule", w, axis=ax, rings=3, segs=5)
    else:
        raise ValueError(k)


def cushion(acc, pc, rng):
    """A moss cushion: a dome of shoots, brighter on top, its rim tucked to the ground."""
    r, h, c = pc["r"], pc["h"], pc["p"]
    prof = [(r * 1.02, 0.0), (r * 0.98, h * 0.3), (r * 0.86, h * 0.62), (r * 0.62, h * 0.88), (r * 0.3, h)]
    rows = []
    segs = 14
    for i, (rr, z) in enumerate(prof):
        row = []
        for j in range(segs):
            a = 2 * math.pi * (j + 0.5 * (i % 2)) / segs
            k = 1 + rng.uniform(-0.1, 0.1)
            p = (c[0] + rr * k * math.cos(a), c[1] + rr * k * math.sin(a), c[2] + z * (1 + rng.uniform(-0.15, 0.15)))
            n = norm((math.cos(a) * h, math.sin(a) * h, 0.4 * r + z / max(h, 1e-6) * r))
            g = (0.5 + 0.5 * (z / h) ** 0.7) * rng.uniform(0.8, 1.1)
            row.append(acc.vert(p, n, (g * rng.uniform(0.85, 1.2), g, g * rng.uniform(0.7, 1.0))))
        rows.append(row)
    top = acc.vert((c[0], c[1], c[2] + h * 1.04), (0.0, 0.0, 1.0), (1.08, 1.0, 0.85))
    for r0, r1 in zip(rows, rows[1:]):
        for j in range(segs):
            acc.face((r0[j], r0[(j + 1) % segs], r1[(j + 1) % segs], r1[j]), "moss")
    for j in range(segs):
        acc.face((rows[-1][j], rows[-1][(j + 1) % segs], top), "moss")


def dry_leaf(acc, pc):
    """A fallen leaf, dried and curled, lying where it landed (tone: pale tan to dark brown)."""
    yaw, tilt = math.radians(pc["yaw"]), math.radians(pc["tilt"])
    Y = (math.cos(yaw), math.sin(yaw), 0.0)
    Z = norm((math.sin(tilt) * -math.sin(yaw), math.sin(tilt) * math.cos(yaw), math.cos(tilt)))
    Y = norm(sub(Y, mul(Z, dot(Y, Z))))
    t = pc["tone"]   # pale tan, ochre, dark brown, grey-brown
    pal = [(1.15, 1.0, 0.82), (1.2, 0.95, 0.45), (0.62, 0.45, 0.33), (0.75, 0.68, 0.6)]
    a, b = pal[int(t * 3.999)], pal[(int(t * 3.999) + 1) % 4]
    f = t * 4 % 1 * 0.5
    c = tuple(a[i] + (b[i] - a[i]) * f for i in range(3))
    l = {"p": pc["p"], "axis": Y, "normal": Z, "size": pc["size"], "shape": pc["shape"], "mat": "leaf_dry",
         "seed": pc["seed"]}
    leaf(acc, l, curl=pc["curl"], tint=c)


def pot(acc, lay, rng):
    """A plain terracotta pot (lathed, with a rolled rim and its inside) and the soil in it."""
    pt = lay["pot"]
    prof = pt["profile"]
    wall = pt["wall_m"]
    out = [(r, z) for r, z in prof]
    rim_r, rim_z = prof[-1]
    inner = [(rim_r - wall, rim_z), (rim_r - wall * 1.4, rim_z - 0.012), (prof[0][0] - wall + (rim_r - prof[0][0]) * (pt["soil_m"] / rim_z), pt["soil_m"])]
    rows = lathe(acc, (0.0, 0.0, 0.0), out + [(rim_r + 0.004, rim_z - 0.004), (rim_r, rim_z + 0.006)] + inner, "terracotta",
                 grey(0.95), segs=20, close_top=False, uv_tile=0.3)
    # the soil surface, a little lumpy, dark
    rs, zs = inner[-1]
    cen = acc.vert((0.0, 0.0, zs + 0.004), (0.0, 0.0, 1.0), grey(0.9))
    ring = rows[-1]
    for j in range(len(ring)):
        acc.face((ring[j], ring[(j + 1) % len(ring)], cen), "soil")
    # a base to sit on
    base = acc.vert((0.0, 0.0, 0.0), (0.0, 0.0, -1.0), grey(0.8))
    for j in range(len(rows[0])):
        acc.face((rows[0][(j + 1) % len(rows[0])], rows[0][j], base), "terracotta")


# --------------------------------------------------------------------------- a whole plant
def grown(pid):
    """The part's layout, its leaves' areas and centres, how open each leaf and bark point is to the sky, and the
    facts its check proved."""
    lay = nl.grow(SPEC, pid)
    nl.fill_leaves(SPEC, lay)
    facts = nl.check(SPEC, lay)
    nl.light(lay)
    return lay, facts


def plant_builder(pid):
    lay, facts = grown(pid)

    def build(bm):
        rng = random.Random(nl.part_of(SPEC, pid).get("seed", 1) * 7919)
        acc = Acc()
        bark_tile = {k: v["tile"] for k, v in MATERIALS.items() if v.get("tile")}
        standing = lay["form"] == "tree" and not lay.get("raised")
        for b in lay["branches"]:
            m = b.bark or lay.get("bark") or "wood_dead"
            root = b.parent is None
            flare = (0.55 if root and standing else 0.0)
            base_cap = "broken" if root and lay.get("lying") else None
            tint = None
            if m in ("stalk", "grass_stalk", "cattail_stem", "moss_seta"):
                tint = grey(0.85 + 0.15 * _open_at(b, b.length))
            tube(acc, b, m, bark_tile.get(m), rng, flare=flare, base_cap=base_cap, tint=tint)
            for f in b.fruit:
                fruit(acc, f, random.Random(f["seed"]))
        shapes = {}   # every living leaf is a copy of one of its species' few leaf shapes (kitlib instances)
        for l in nl.all_leaves(lay):
            if "stalk" in l:   # ivy: the leaf's own stalk out from the stem
                sliver(acc, l["stalk"], l["p"], 0.002, "ivy_stem", grey(0.9))
            key = (l["shape"], l["seed"] % nl.VARIANTS, l["mat"], "stalk" not in l)
            shapes.setdefault(key, []).append(leaf_copy(l))
        build.instances = [{"name": f"{s}_{v}", "build": leaf_shape(s, v, m, pet), "copies": c}
                           for (s, v, m, pet), c in sorted(shapes.items())]
        for pc in lay.get("pieces", []):
            if pc["kind"] == "cushion":
                cushion(acc, pc, random.Random(pc["seed"]))
            elif pc["kind"] == "dry_leaf":
                dry_leaf(acc, pc)
        if lay.get("pot"):
            pot(acc, lay, rng)
        acc.to_bm(bm)
        build.verts = len(acc.v)
    build.lay, build.facts = lay, facts
    return build


def composite_entry(pid, lay, facts):
    """What the kit says about a plant: what it is made of and how to address its pieces, its counts, size, mass,
    and the facts its check proved."""
    part = nl.part_of(SPEC, pid)
    br = lay["branches"]
    leaves = nl.all_leaves(lay)
    wood = nl.wood_volume(lay)
    dens = SPEC["materials"]["Material.DeadWood" if lay.get("lying") else "Material.Wood"]["density_kg_m3"]
    leaf_m2 = sum(l["area"] for l in leaves)
    e = {"species": lay.get("species"), "form": lay["form"],
         "children": {"bark": f"{pid}/b<path>s<segment>", "leaf": f"{pid}/l<path>-<k>", "fruit": f"{pid}/f<path>-<k>"},
         "branches": len(br), "bark_segments": sum(len(b.pts) - 1 for b in br), "leaves": len(leaves),
         "fruit": sum(len(b.fruit) for b in br), "wood_m3": round(wood, 4),
         "mass_kg": round(wood * dens + leaf_m2 * SPEC["materials"]["Material.Leaf"]["areal_kg_m2"], 1),
         "why": part.get("why", ""), "check": facts}
    for k in ("age", "seed", "replaces", "fits"):
        if part.get(k) is not None:
            e[k] = part[k]
    if lay.get("leaves_grown") and lay["leaves_grown"] > len(leaves):
        e["leaves_grown"] = lay["leaves_grown"]
    if lay.get("pieces"):
        e["pieces"] = len(lay["pieces"])
    sp = SPEC["species"].get(part.get("species", ""), {})
    if sp:
        e["label"], e["latin"] = sp["label"], sp["latin"]
    if lay.get("ref"):
        st = nl.stats(lay)
        e.update(height_m=round(st["height_m"], 2), spread_m=round(st["spread_m"], 2), dbh_cm=round(st["dbh_m"] * 100, 1))
    if lay["form"] == "ivy":
        e["bay"] = lay["bay"]["id"]
    if lay.get("from"):
        e["from"] = lay["from"]
    return e


# --------------------------------------------------------------------------- the gallery scene
def gallery(sizes):
    """Every part laid out to look over on a phone held upright: rows front to back, small plants in front and the
    big trees at the back, the ivy on its masonry bays in the middle (three.js axes, metres; +z is the front)."""
    why = {p["id"]: p["why"] for p in SPEC["parts"]}
    rows = [  # (parts, gap between them); masonry bays carry their ivy
        (["moss", "litter", "fig"], 0.5),
        (["fern", "weeds", "grass", "cattail"], 0.5),
        (["ailanthus_1", "sumac", "ailanthus_6", "plane_15"], 1.0),
        (["bay_plain", "bay_window", "log"], 1.5),
        (["ailanthus_25"], 2.0),
        (["plane_45", "silver_maple_40"], 2.0),
    ]
    ivy = {"bay_plain": "ivy_bay", "bay_window": "ivy_bay_window"}
    objs, z = [], 0.0
    for i, (row, gap) in enumerate(rows):
        dims = [sizes[p] for p in row]
        depth = max(d[2] for d in dims)
        if i:
            z -= depth / 2 + 1.5
        x = -(sum(d[0] for d in dims) + gap * (len(row) - 1)) / 2
        for p, d in zip(row, dims):
            cx = x + d[0] / 2
            if p in ivy:
                objs.append({"kit": "masonry", "part": p, "p": [round(cx, 3), 0.0, round(z, 3)], "q": [0.0, 0.0, 0.0, 1.0],
                             "s": 1, "id": f"gallery/{p}", "why": "The brick bay the ivy climbs (masonry kit)."})
                p = ivy[p]
            objs.append({"kit": "nature", "part": p, "p": [round(cx, 3), 0.0, round(z, 3)], "q": [0.0, 0.0, 0.0, 1.0],
                         "s": 1, "id": f"gallery/{p}", "why": why[p]})
            x += d[0] + (gap if p != "ivy_bay" else 0.0)
        z -= depth / 2
    return {"format": "kitbash-scene", "version": 1, "objects": objs}


def main():
    parts, composites = [], {}
    for p in SPEC["parts"]:
        fn = plant_builder(p["id"])
        composites[p["id"]] = composite_entry(p["id"], fn.lay, fn.facts)
        opts = {"bevel": 0, "recenter": p.get("form") != "ivy"}
        parts.append((p["id"], p["label"], p["category"], fn, opts))
    extra = {"looks": LOOKS, "model": "recipe + deltas (DESIGN.md §9 Composite parts); data in tools/data/nature.json",
             "materials_table": SPEC["materials"], "composites": composites,
             "scenes": [{"id": "nature_gallery", "label": "Nature gallery", "file": "scenes/gallery.json",
                         "note": "Every plant to look over, the ivy on its masonry bays."}]}
    run("nature", "Nature (trees and plants)", MATERIALS, parts, extra=extra, bevel=0, uv="own", fmt="gltf",
        recenter=True, image_format="JPEG")
    out = os.path.join(kitlib.ROOT, "site", "kit", "nature")
    if "--only" in sys.argv or not os.path.exists(os.path.join(out, "kit.json")):
        return
    kit = json.load(open(os.path.join(out, "kit.json")))
    sizes = {p["id"]: p["size"] for p in kit["parts"]}
    masonry = json.load(open(os.path.join(kitlib.ROOT, "site", "kit", "masonry", "kit.json")))
    sizes.update({p["id"]: p["size"] for p in masonry["parts"]})
    os.makedirs(os.path.join(out, "scenes"), exist_ok=True)
    with open(os.path.join(out, "scenes", "gallery.json"), "w") as f:
        json.dump(gallery(sizes), f, indent=1)


if __name__ == "__main__":
    main()
