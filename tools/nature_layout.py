"""Plant layouts for the nature kit, from tools/data/nature.json. Pure Python (numpy only for light): metres, z up,
front -y, the plant's foot at the origin.

A plant is a composite (DESIGN.md §9 Composite parts, recipe plus deltas): bark segments along branch paths and
leaves placed on them, by one branching rule whose numbers come from its species, the way a wall bay is a brick
plus a bond. `grow(spec, part_id)` lays a part out from its species, age and seed; `check(lay)` proves it
hangs together and returns the facts it checked (raises AssertionError otherwise):
- every bark segment reaches the ground through its parents (a fallen log lies on it instead),
- every leaf, flower and fruit sits on its twig or stalk,
- radii only shrink toward the tips, and a branch is never thicker than its parent where it joins,
- height, crown spread and trunk diameter are within tolerance of the species at that age,
- nothing is under the ground.
A fallen log is laid out from a grown tree's trunk. Ivy grows over a masonry bay (tools/data/masonry.json), clear
of its openings, in the bay's own frame.

Ids are positional, like a brick's course and slot: a branch's path is its stem's index, then each child's index
on its parent ("0", "0.3", "0.3.2"; a fork of stem 0 is "0f1"). Segment k of a branch is "<part>/b<path>s<k>", leaf
k on it "<part>/l<path>-<k>". Nothing is stored for a child until it changes.

    python3 tools/nature_layout.py            # lays out every part and prints its check
"""
import json
import math
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
UP = (0.0, 0.0, 1.0)


# --------------------------------------------------------------------------- vectors (tuples)
def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def length(a):
    return math.sqrt(dot(a, a))


def norm(a):
    n = length(a)
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-12 else (0.0, 0.0, 1.0)


def lerp(a, b, t):
    return a + (b - a) * t


def rotate(v, axis, deg):
    """v turned `deg` degrees about the unit vector `axis` (Rodrigues)."""
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    k = axis
    return add(add(mul(v, c), mul(cross(k, v), s)), mul(k, dot(k, v) * (1 - c)))


def perp(d):
    """A unit vector square to d that rolls are measured from: the upper side of a leaning branch, or +x round a
    near-vertical stem, so it doesn't swing about as the stem wobbles."""
    ref = (1.0, 0.0, 0.0) if abs(d[2]) > 0.9 else UP
    return norm(sub(ref, mul(d, dot(ref, d))))


def bend(d, target, deg):
    """d turned toward `target` by up to `deg` degrees, never past it (tropism: toward the light, or sagging)."""
    ang = math.degrees(math.acos(max(-1.0, min(1.0, dot(d, target)))))
    if ang < 1e-6:
        return d
    ax = cross(d, target)
    if length(ax) < 1e-9:
        ax = perp(d)
    return norm(rotate(d, norm(ax), min(deg, ang)))


def jitter(d, deg, rng):
    """d turned about a random axis square to it, by a normal draw of `deg` degrees (wobble, gnarl)."""
    ax = rotate(perp(d), d, rng.uniform(0, 360))
    return norm(rotate(d, ax, rng.gauss(0, deg)))


def interp(table, x):
    """Piecewise-linear lookup in [[x, y], ...] (sorted by x), held flat past the ends."""
    if x <= table[0][0]:
        return table[0][1]
    for (x0, y0), (x1, y1) in zip(table, table[1:]):
        if x <= x1:
            return lerp(y0, y1, (x - x0) / (x1 - x0))
    return table[-1][1]


def merged(base, over):
    """`base` with `over`'s keys laid on top (a stage's or a part's deltas on the species rule): dicts merge key by
    key, and a list of dicts item by item, so [{}, {"per_m": 3}] changes only the second level's density (the list's
    length is the delta's)."""
    out = dict(base)
    for k, v in over.items():
        b = base.get(k)
        if isinstance(v, dict) and isinstance(b, dict):
            out[k] = merged(b, v)
        elif isinstance(v, list) and isinstance(b, list) and v and all(isinstance(x, dict) for x in v + b):
            out[k] = [merged(b[i], x) if i < len(b) else x for i, x in enumerate(v)]
        else:
            out[k] = v
    return out


# --------------------------------------------------------------------------- leaf shapes
VARIANTS = 6  # seeded variants of each leaf shape (a leaf takes the one its seed picks)


def leaf_mesh(t, variant=0, petiole=True):
    """A leaf template as a small mesh in the leaf's own frame: x across, y along from the petiole's base (where it
    meets the twig), z out of the blade's upper face; metres at size 1. Returns (verts, tris, area m², tone), tone a
    shade per vertex (paler along the veins, darker toward the stalk).
    Kinds: profile (simple leaves: rows of [y, half-width] along the midrib), palmate (toothed lobes fanned from the
    top of the petiole), pinnate (leaflets along a rachis), blade (grass and cattail: a keeled strap that bends over).
    `variant` seeds how this one differs from the shape's other variants: how far it droops, cups and curls, how it
    sways to one side and twists; a blade also bends at its own place along it, by its own amount, toward its own side.
    petiole=False leaves out the petiole's sliver (an ivy leaf's stalk is drawn from its stem)."""
    rng = random.Random(7919 * (variant + 1))
    v = {"rng": rng, "droop": rng.uniform(0.55, 1.45), "cup": rng.uniform(0.6, 1.4), "sway": rng.uniform(-1, 1),
         "twist": rng.uniform(-1, 1)}
    k = t["kind"]
    if k == "profile":
        out = _profile(t, t["length_mm"] / 1000, t["width_mm"] / 1000, t.get("petiole_mm", 0) / 1000, v, sliver=petiole)
    elif k == "palmate":
        out = _palmate(t, v, sliver=petiole)
    elif k == "pinnate":
        out = _pinnate(t, v)
    elif k == "blade":
        out = _blade(t, v)
    else:
        raise ValueError(k)
    verts, tris, area, tone = out
    return (verts if k == "blade" else _sway(verts, t, v)), tris, area, tone


def _sway(verts, t, v):
    """The whole leaf bowed to one side and twisted about its midrib, more toward the tip (seeded per variant)."""
    L = max((p[1] for p in verts), default=0.0) or 1.0
    sw = t.get("sway", 0.06) * v["sway"]
    tw = math.radians(t.get("twist_deg", 8)) * v["twist"]
    out = []
    for x, y, z in verts:
        u = max(0.0, y / L)
        a = tw * u
        x, z = x * math.cos(a) - z * math.sin(a), x * math.sin(a) + z * math.cos(a)
        out.append((x + sw * L * u * u, y, z))
    return out


def _tone(y, L, vein=1.0):
    return (0.84 + 0.16 * min(1.0, max(0.0, y / L))) * vein


def _smooth(rows, n):
    """The outline rows resampled at n even steps along the midrib, through a smooth curve (Catmull-Rom)."""
    ys, ws = [r[0] for r in rows], [r[1] for r in rows]
    out = []
    for i in range(n):
        y = i / (n - 1)
        k = max(0, min(len(ys) - 2, next((j for j in range(len(ys) - 1) if y <= ys[j + 1]), len(ys) - 2)))
        f = (y - ys[k]) / max(ys[k + 1] - ys[k], 1e-9)
        p0, p1, p2, p3 = ws[max(k - 1, 0)], ws[k], ws[k + 1], ws[min(k + 2, len(ws) - 1)]
        w = 0.5 * (2 * p1 + (p2 - p0) * f + (2 * p0 - 5 * p1 + 4 * p2 - p3) * f * f + (3 * p1 - p0 - 3 * p2 + p3) * f ** 3)
        out.append([y, max(0.0, w) if i < n - 1 else ws[-1]])
    return out


def _profile(t, L, W, pet, v, y0=0.0, sliver=True):
    """Rows of [y, w] (y 0..1 along the blade, w 0..1 of the half-width): a midrib vertex and two edge vertices per
    row, folded along the midrib (edges lifted: `cup`), drooping toward the tip, the margin waved (`wave`)."""
    rows = _smooth(t["rows"], t["smooth"]) if t.get("smooth") else t["rows"]
    cup = t.get("cup", 0.12) * v["cup"]
    droop = t.get("droop", 0.1) * v["droop"]
    wave = t.get("wave", 0.0)
    ph = v["rng"].uniform(0, 2 * math.pi)
    verts, tris, tone, idx = [], [], [], []
    for i, (y, w) in enumerate(rows):
        yy = y0 + pet + y * L
        z = -droop * L * y * y
        hw = w * W / 2
        if w <= 1e-6:
            idx.append([len(verts)])
            verts.append((0.0, yy, z))
            tone.append(_tone(yy - y0, L + pet))
        else:
            wz = wave * W * math.sin(ph + 9.0 * y) if 0 < i < len(rows) - 1 else 0.0
            idx.append([len(verts), len(verts) + 1, len(verts) + 2])
            verts += [(-hw, yy, z + cup * hw + wz), (0.0, yy, z), (hw, yy, z + cup * hw - wz)]
            tone += [_tone(yy - y0, L + pet), _tone(yy - y0, L + pet, 1.08), _tone(yy - y0, L + pet)]
    for a, b in zip(idx, idx[1:]):
        if len(a) == 1 and len(b) == 1:
            continue
        if len(a) == 1:
            tris += [(a[0], b[i + 1], b[i]) for i in range(len(b) - 1)]
        elif len(b) == 1:
            tris += [(a[i], a[i + 1], b[0]) for i in range(len(a) - 1)]
        else:
            for i in range(len(a) - 1):
                tris += [(a[i], a[i + 1], b[i + 1]), (a[i], b[i + 1], b[i])]
    if pet > 0 and sliver:  # the petiole: one sliver from the twig to the blade's base
        base = idx[0][len(idx[0]) // 2]
        w = max(0.0015, W * 0.012)
        verts += [(-w, y0, 0.0), (w, y0, 0.0)]
        tone += [0.8, 0.8]
        tris.append((len(verts) - 2, len(verts) - 1, base))
    area = sum((rows[i + 1][0] - rows[i][0]) * (rows[i][1] + rows[i + 1][1]) / 2 for i in range(len(rows) - 1)) * L * W
    return verts, tris, area, tone


def _palmate(t, v, sliver=True):
    """A palmate leaf (plane, maple, ivy): lobes fanned from the top of the petiole, each lobe's sides bowed out
    (`broad`) and toothed toward its tip (`teeth`: per side of the biggest lobe, and how deep), the blade pleated along
    its main veins (one to each lobe tip: `fold`) and drooping toward the tips. One fan of triangles from the top of
    the petiole round the margin, so its corners are the leaf's whole outline."""
    L, W, pet = t["length_mm"] / 1000, t["width_mm"] / 1000, t.get("petiole_mm", 0) / 1000
    rng = v["rng"]
    sinus = t.get("sinus", 0.4)
    lobes = [(a + rng.gauss(0, 2.5), l * rng.uniform(0.95, 1.05)) for a, l in sorted(t["lobes"], key=lambda l: l[0])]
    base, base_len = t.get("base_deg", 150), t.get("base_len", 0.12)
    n_teeth, depth = t.get("teeth", [0, 0.0])
    broad = t.get("broad", 0.6)
    fold = t.get("fold", 0.04) * v["cup"]
    droop = t.get("droop", 0.08) * v["droop"]
    lmax = max(l for _, l in lobes)
    sx = W / max(2 * L * max(math.sin(math.radians(min(abs(a), 90))) * l for a, l in lobes), 1e-6)

    def xy(a, r):
        return (r * L * math.sin(math.radians(a)) * sx, pet + r * L * math.cos(math.radians(a)))

    def side(S, T, size):
        """The margin from a sinus (or the base) S toward a lobe's tip T, both ends left out: bowed out from the chord
        by `broad`, toothed on its outer part, each tooth's point toward the tip. Points as (x, y, vein weight)."""
        n = round(n_teeth * size)
        us = [0.5] if n == 0 else []
        for k in range(n):   # a tooth: its notch, then its point a little nearer the tip
            uk = 0.3 + 0.55 * (k + 1) / (n + 1)
            us += [uk - 0.55 * 0.55 / (n + 1), uk]
        mx, my = (S[0] + T[0]) / 2, (S[1] + T[1]) / 2
        cx, cy = T[0] - S[0], T[1] - S[1]
        out_ = (-cy, cx)                       # one of the chord's normals: turn it away from the lobe's axis (J to T)
        ax, ay = T[0], T[1] - pet
        al = math.hypot(ax, ay) or 1.0
        side_of = ((mx * ay - (my - pet) * ax) / al)  # which side of the axis the chord's middle lies
        if (out_[0] * ay - out_[1] * ax) * side_of < 0:
            out_ = (-out_[0], -out_[1])
        ol = math.hypot(*out_) or 1.0
        C = (mx + out_[0] / ol * broad * 0.5 * math.hypot(cx, cy), my + out_[1] / ol * broad * 0.5 * math.hypot(cx, cy))
        res = []
        for j, u in enumerate(us):
            x = (1 - u) ** 2 * S[0] + 2 * u * (1 - u) * C[0] + u * u * T[0]
            y = (1 - u) ** 2 * S[1] + 2 * u * (1 - u) * C[1] + u * u * T[1]
            if n and j % 2 == 1:   # a tooth's point: out square to the margin
                tx = 2 * (1 - u) * (C[0] - S[0]) + 2 * u * (T[0] - C[0])
                ty = 2 * (1 - u) * (C[1] - S[1]) + 2 * u * (T[1] - C[1])
                tl = math.hypot(tx, ty) or 1.0
                nx, ny = -ty / tl, tx / tl
                if nx * out_[0] + ny * out_[1] < 0:
                    nx, ny = -nx, -ny
                d = depth * L * size * rng.uniform(0.75, 1.2)
                x, y = x + nx * d + tx / tl * d * 0.3, y + ny * d + ty / tl * d * 0.3
            res.append((x, y, u ** 2))
        return res
    # round the outline from one side of the base to the other, the angle from J only growing
    rim = [(*xy(-base, base_len), 0.0)]
    prev = xy(-base, base_len)
    for i, (a, l) in enumerate(lobes):
        size = l / lmax
        tip = xy(a, l)
        rim += side(prev, tip, size)
        rim.append((*tip, 1.0))
        nxt = xy(base, base_len) if i + 1 == len(lobes) else xy((a + lobes[i + 1][0]) / 2, min(l, lobes[i + 1][1]) * (1 - sinus))
        rim += list(reversed(side(nxt, tip, size)))
        rim.append((*nxt, 0.0))
        prev = nxt
    # keep the fan's angles in order (a tooth may not reach back past its neighbour)
    J = (0.0, pet)
    ang = lambda p: math.atan2(p[0] - J[0], p[1] - J[1])
    for i in range(1, len(rim) - 1):
        if not ang(rim[i - 1]) < ang(rim[i]) < ang(rim[i + 1]):
            mx, my = (rim[i - 1][0] + rim[i + 1][0]) / 2, (rim[i - 1][1] + rim[i + 1][1]) / 2
            rim[i] = (mx, my, rim[i][2])
    verts, tone = [(0.0, pet, 0.0)], [_tone(pet, L + pet)]
    for x, y, w in rim:
        r = math.hypot(x / sx, y - pet) / L
        z = -droop * L * r * r + fold * L * r * (1 - w)
        verts.append((x, y, z))
        tone.append(_tone(y, L + pet, 0.96 + 0.1 * w))
    n = len(rim)
    tris = [(0, i + 2, i + 1) for i in range(n - 1)]       # wound so +z is the upper face
    area = 0.0
    for a, b, c in tris:
        p, q, r = verts[a], verts[b], verts[c]
        area += abs((q[0] - p[0]) * (r[1] - p[1]) - (r[0] - p[0]) * (q[1] - p[1])) / 2
    if pet > 0 and sliver:
        w = max(0.0015, W * 0.012)
        verts += [(-w, 0.0, 0.0), (w, 0.0, 0.0)]
        tone += [0.8, 0.8]
        tris.append((len(verts) - 2, len(verts) - 1, 0))
    return verts, tris, area, tone


def _pinnate(t, v):
    """Leaflets in pairs along a rachis that arches down and sways to a side; the pairs fold up into a shallow V
    (`fold_deg`), and leaflet count and sizes vary leaf to leaf."""
    rng = v["rng"]
    L, pet = t["length_mm"] / 1000, t.get("petiole_mm", 0) / 1000
    lf = t["leaflet"]
    lL, lW = lf["length_mm"] / 1000, lf["width_mm"] / 1000
    pairs = rng.randint(*t["pairs"])
    arch = t.get("arch", 0.15) * v["droop"]
    rw0, rw1 = t.get("rachis_mm", [6, 2])
    fold = math.radians(t.get("fold_deg", 12)) * v["cup"]
    verts, tris, tone = [], [], []

    def centre(y):  # rachis centreline at distance y along it (arching down, in the leaf's frame)
        u = y / L
        return (0.0, y, -arch * L * u * u)

    def tangent(y):
        u = y / L
        return norm((0.0, 1.0, -2 * arch * u))
    n = 4   # rachis: a flat strip, tapering
    for i in range(n + 1):
        y = L * i / n
        c = centre(y)
        w = lerp(rw0, rw1, i / n) / 2000
        verts += [(c[0] - w, c[1], c[2]), (c[0] + w, c[1], c[2])]
        tone += [_tone(y, L, 0.95)] * 2
        if i:
            a = len(verts) - 4
            tris += [(a, a + 1, a + 3), (a, a + 3, a + 2)]
    area = 0.0
    sizes = t.get("sizes", [[0, 1], [1, 1]])
    ang = t.get("angle_deg", 70)
    slots = [(pet + (L - pet) * (i + 0.5) / pairs) for i in range(pairs)]
    items = [(y, s) for y in slots for s in (-1, 1)]
    if t.get("terminal", True):
        items.append((L, 0))
    for y, side in items:
        u = (y - pet) / max(L - pet, 1e-6)
        sc = interp(sizes, u) * rng.uniform(0.88, 1.08)
        c, tg = centre(min(y, L)), tangent(min(y, L))
        if side == 0:
            d = tg
        else:  # turned out from the rachis by `ang`, in the blade's plane
            d = norm(rotate(tg, (0.0, 0.0, 1.0), -side * (ang + rng.gauss(0, 4))))
        across = norm(cross(d, (0.0, 0.0, 1.0)))
        nrm = norm(cross(across, d))
        if side:  # each side of the pair lifted a little about its own axis: the leaf folds into a V
            across, nrm = rotate(across, d, side * math.degrees(fold)), rotate(nrm, d, side * math.degrees(fold))
        lv, lt, la, lto = _profile(lf, lL * sc, lW * sc, 0.0, {"rng": rng, "droop": v["droop"], "cup": v["cup"]})
        base = len(verts)
        for x, yy, z in lv:
            verts.append(add(add(c, mul(across, x)), add(mul(d, yy), mul(nrm, z))))
        tone += lto
        tris += [(a + base, b + base, c_ + base) for a, b, c_ in lt]
        area += la
    return verts, tris, area, tone


def _blade(t, v):
    """A strap leaf (grass, cattail) rising along +y and keeled (folded along its midrib: `keel`). It bends back,
    away from its upper face: how far (`arch_deg`) and where along it (`bend_at`: 1 evenly, 3 near the tip) are seeded
    per variant, and so are a bend to one side (`side_deg`) and a twist (`twist_deg`), which carry the bend round, so
    the blade curves in three dimensions; some are kinked (`kink`: chance and degrees), snapped over at one point."""
    rng = v["rng"]
    L, W = t["length_mm"] / 1000, t["width_mm"] / 1000
    rows = t.get("rows", [[0, 1], [0.5, 0.9], [0.85, 0.6], [1, 0]])
    arch = t.get("arch_deg", 60) * v["droop"]
    p = rng.uniform(*t.get("bend_at", [1.2, 2.6]))
    lat = t.get("side_deg", 25) * rng.uniform(-1, 1)
    twist = t.get("twist_deg", 20) * v["twist"]
    keel = t.get("keel", 0.3)
    kc, kd = t.get("kink", [0.0, [0, 0]])
    ku, ka = (rng.uniform(0.35, 0.8), rng.uniform(*kd)) if rng.random() < kc else (None, 0.0)
    segs = t.get("segments", 8)
    steps = segs * 4
    d, s, n = (0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)   # along, across, out of the upper face
    pos, cl = (0.0, 0.0, 0.0), []

    def turned(u):   # how far it has bent back by u (degrees)
        k = ka / (1 + math.exp(-(u - ku) / 0.012)) if ku is not None else 0.0
        return arch * u ** p + k
    for i in range(steps + 1):
        u = i / steps
        cl.append((u, pos, s, n))
        if i == steps:
            break
        db = turned((i + 1) / steps) - turned(u)
        d, n = rotate(d, s, -db), rotate(n, s, -db)                       # back, away from the upper face
        d, s = rotate(d, n, lat / steps), rotate(s, n, lat / steps)       # to one side
        s, n = rotate(s, d, twist / steps), rotate(n, d, twist / steps)   # twisting, so the bend goes round
        pos = add(pos, mul(d, L / steps))
    verts, tris, tone, idx = [], [], [], []
    for j in range(segs + 1):
        u, c, s, n = cl[j * 4]
        hw = interp(rows, u) * W / 2
        if hw <= 1e-6:
            idx.append([len(verts)])
            verts.append(c)
            tone.append(_tone(u, 0.3))
        else:
            lift = mul(n, keel * hw)
            idx.append([len(verts), len(verts) + 1, len(verts) + 2])
            verts += [add(sub(c, mul(s, hw)), lift), c, add(add(c, mul(s, hw)), lift)]
            tone += [_tone(u, 0.3), _tone(u, 0.3, 1.06), _tone(u, 0.3)]
    for a, b in zip(idx, idx[1:]):
        if len(b) == 1:
            tris += [(a[0], a[1], b[0]), (a[1], a[2], b[0])]
        elif len(a) == 1:
            tris += [(a[0], b[1], b[0]), (a[0], b[2], b[1])]
        else:
            tris += [(a[0], a[1], b[1]), (a[0], b[1], b[0]), (a[1], a[2], b[2]), (a[1], b[2], b[1])]
    area = sum((rows[i + 1][0] - rows[i][0]) * (rows[i][1] + rows[i + 1][1]) / 2 for i in range(len(rows) - 1)) * L * W
    return verts, tris, area, tone


def leaf_area(spec, shape):
    t = spec["leaves"][shape]
    return leaf_mesh(t)[2]


# --------------------------------------------------------------------------- the crown envelope
class Crown:
    """The space a species fills at an age: a solid of revolution about a vertical axis from z0 (crown base) to z1
    (top), radius R at its widest (at `widest` of the way up), narrowing to `foot` below and `top` above, with a few
    seeded lobes so the outline isn't a perfect egg."""

    def __init__(self, z0, z1, R, c, rng, axis=(0.0, 0.0)):
        self.z0, self.z1, self.R, self.ax, self.ay = z0, z1, R, axis[0], axis[1]
        self.w, self.foot, self.top = c.get("widest", 0.5), c.get("foot", 0.2), c.get("top", 0.0)
        self.flat = c.get("flat", 2.0)
        a = c.get("lobes", 0.0)
        self.lobes = [(k, rng.uniform(0, 2 * math.pi), a / math.sqrt(k)) for k in (2, 3, 5)]

    def radius(self, z, theta):
        if z < self.z0 - 1e-9 or z > self.z1 + 1e-9:
            return 0.0
        t = (z - self.z0) / max(self.z1 - self.z0, 1e-6)
        if t < self.w:
            u = (self.w - t) / self.w
            prof = self.foot + (1 - self.foot) * math.sqrt(max(0.0, 1 - u * u))
        else:
            u = (t - self.w) / (1 - self.w)
            prof = self.top + (1 - self.top) * math.sqrt(max(0.0, 1 - u ** self.flat))
        return self.R * prof * (1 + sum(a * math.sin(k * theta + ph) for k, ph, a in self.lobes))

    def inside(self, p, slack=1.0):
        """Within the envelope grown by `slack` about its middle (so tips may poke a little past every side)."""
        dx, dy = p[0] - self.ax, p[1] - self.ay
        zc = (self.z0 + self.z1) / 2
        z = zc + (p[2] - zc) / slack
        return math.hypot(dx, dy) <= self.radius(z, math.atan2(dy, dx)) * slack + 1e-9

    def reach(self, p, d, cap):
        """How far from p along d before leaving the crown (at most cap)."""
        step = max(self.R / 40, 0.02)
        s = 0.0
        while s < cap and self.inside(add(p, mul(d, s + step))):
            s += step
        return s

    def outward(self, p):
        dx, dy = p[0] - self.ax, p[1] - self.ay
        h = math.hypot(dx, dy)
        return (dx / h, dy / h, 0.0) if h > 1e-6 else (0.0, 0.0, 0.0)


# --------------------------------------------------------------------------- branches
class Branch:
    """A path of bark: points from its base (on its parent, or the ground) to its tip, a radius at each point.
    end: tip (still growing), broken (snapped off) or cut (pruned)."""

    def __init__(self, path, level, parent, at, pts):
        self.path, self.level, self.parent, self.at, self.pts = path, level, parent, at, pts
        self.kids, self.leaves, self.fruit = [], [], []
        self.r, self.end, self.bark = [], "tip", None
        self.cum = [0.0]
        for a, b in zip(pts, pts[1:]):
            self.cum.append(self.cum[-1] + length(sub(b, a)))

    @property
    def length(self):
        return self.cum[-1]

    def seg_at(self, s):
        s = max(0.0, min(s, self.length))
        for i in range(len(self.pts) - 1):
            if s <= self.cum[i + 1] + 1e-12:
                return i, (s - self.cum[i]) / max(self.cum[i + 1] - self.cum[i], 1e-12)
        return len(self.pts) - 2, 1.0

    def point(self, s):
        i, f = self.seg_at(s)
        a, b = self.pts[i], self.pts[i + 1]
        return add(a, mul(sub(b, a), f))

    def dir(self, s):
        i, _ = self.seg_at(s)
        return norm(sub(self.pts[i + 1], self.pts[i]))

    def radius(self, s):
        if not self.r:
            return 0.0
        i, f = self.seg_at(s)
        return lerp(self.r[i], self.r[i + 1], f)

    def s_at_height(self, z):
        """Arc length where the branch first reaches height z (0 if it starts above)."""
        for i in range(len(self.pts) - 1):
            a, b = self.pts[i], self.pts[i + 1]
            if b[2] >= z:
                f = 0.0 if b[2] == a[2] else max(0.0, (z - a[2]) / (b[2] - a[2]))
                return self.cum[i] + f * (self.cum[i + 1] - self.cum[i])
        return self.length

    def cut(self, s, end):
        """Shortens the branch to arc length s (keeping the radii it had there)."""
        if s >= self.length - 1e-9:
            return
        i, f = self.seg_at(s)
        p, r = self.point(s), self.radius(s)
        self.pts = self.pts[:i + 1] + [p]
        self.cum = self.cum[:i + 1] + [s]
        if self.r:
            self.r = self.r[:i + 1] + [r]
        self.end = end
        self.kids = [k for k in self.kids if k.at <= s]
        self.leaves = [l for l in self.leaves if l["s"] <= s]
        self.fruit = []


def extend(p0, d, L, seg, up, wobble, rng, crown=None, slack=1.0, min_steps=1, bends=(), zigzag=0.0, span=None):
    """A branch's points: from p0 along d for L, turning toward the vertical by `up` degrees a metre (negative sags)
    and wandering by `wobble`; it stops where it would leave the crown.
    up may be a table [[share of the branch's length, degrees a metre], ...]: a branch that sags first, then turns up.
    bends: [(at, degrees, width, toward)] smooth turns, each centred `at` along the branch (a share of its length),
    spread over `width` (a share: narrow is a kink, wide a sweep), toward `toward` degrees round the branch from its
    upper side (see bends_for). zigzag: degrees it swings at each step, one way then the other (a twig, bud to bud).
    span: the length the shares refer to (a branch that grows to the crown's edge: the reach it is expected to have)."""
    n = max(1, int(math.ceil(L / seg)))
    step = L / n
    span = span or L
    pts = [p0]
    ref = perp(d)
    turns = [(at * span, deg, max(w * span, 1e-3), norm(rotate(ref, d, ax))) for at, deg, w, ax in bends]
    for i in range(n):
        s0, s1 = i * step, (i + 1) * step
        u = interp(up, (s0 + s1) / 2 / span) if isinstance(up, list) else up
        if u:
            d = bend(d, UP if u > 0 else (0.0, 0.0, -1.0), abs(u) * step)
        for at, deg, w, e in turns:   # the share of each bend that falls in this step
            a = deg * (_cdf((s1 - at) / w) - _cdf((s0 - at) / w))
            e_ = sub(e, mul(d, dot(e, d)))
            if abs(a) > 1e-6 and length(e_) > 1e-6:
                d = norm(rotate(d, norm(cross(d, norm(e_))), a))
        if zigzag:
            d = norm(rotate(d, ref, zigzag * (0.5 if i == 0 else 1.0) * (1 if i % 2 else -1)))
        if wobble:
            d = jitter(d, wobble * step, rng)
        p = add(pts[-1], mul(d, step))
        if crown is not None and i >= min_steps and not crown.inside(p, slack):
            break
        pts.append(p)
    return pts


def _cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bends_for(rule, rng):
    """A branch's own bends, drawn from its level's numbers: rule {"n": [min, max] bends, "deg": [min, max] each turns,
    "width": [min, max] share of the length each spreads over, "at": [first, last] share where they may fall,
    "toward": [min, max] degrees round the branch from its upper side (0 up, 180 down; default any side)}.
    A list of rules draws from each in turn: a sweep down, then a curve back up."""
    if not rule:
        return []
    if isinstance(rule, list):
        return [b for r in rule for b in bends_for(r, rng)]
    out = []
    for _ in range(rng.randint(*rule.get("n", [1, 2]))):
        out.append((rng.uniform(*rule.get("at", [0.1, 0.9])), rng.uniform(*rule["deg"]), rng.uniform(*rule.get("width", [0.05, 0.25])),
                    rng.uniform(*rule.get("toward", [0, 360]))))
    return out


def polyline_length(pts):
    return sum(length(sub(b, a)) for a, b in zip(pts, pts[1:]))


def trim(pts, L):
    """The polyline cut to arc length L."""
    out, acc = [pts[0]], 0.0
    for a, b in zip(pts, pts[1:]):
        d = length(sub(b, a))
        if acc + d >= L:
            if L - acc > 1e-6:
                out.append(add(a, mul(sub(b, a), (L - acc) / d)))
            return out
        out.append(b)
        acc += d
    return out


PHYLLO = {"spiral": 137.5, "alternate": 180.0, "opposite": 90.0}


def rolls(kind, n, rng, var=12.0):
    """Angles round the parent for n children (or leaves): spiral (137.5°), alternate (two ranks) or opposite (pairs,
    each pair a quarter turn from the last). Returns [(index along the parent, roll)]."""
    out, r = [], rng.uniform(0, 360)
    if kind == "opposite":
        for i in range(n):
            out += [(i, r + rng.gauss(0, var)), (i, r + 180 + rng.gauss(0, var))]
            r += 90
        return out
    for i in range(n):
        out.append((i, r + rng.gauss(0, var)))
        r += PHYLLO[kind]
    return out


def child_dir(pd, roll, angle):
    side = rotate(perp(pd), pd, roll)
    return norm(rotate(pd, side, angle)), side


# --------------------------------------------------------------------------- growth forms
def load_spec():
    with open(os.path.join(HERE, "data", "nature.json")) as f:
        return json.load(f)


def part_of(spec, pid):
    return next(p for p in spec["parts"] if p["id"] == pid)


def rule_at(sp, age):
    """The species' rule with the deltas of the stage this age falls in laid on top (a young plant's own numbers): a
    stage applies below its `until` age, and the first that applies wins."""
    for st in sorted(sp.get("stages", []), key=lambda s: s["until"]):
        if age < st["until"]:
            return merged(sp["rule"], {k: v for k, v in st.items() if k != "until"})
    return sp["rule"]


def grow(spec, pid):
    part = part_of(spec, pid)
    sp = spec["species"][part["species"]] if "species" in part else None
    rng = random.Random(part.get("seed", 1))
    form = part.get("form") or sp["form"]
    if form == "tree":
        lay = _tree(spec, sp, part, rng)
    elif form == "rosette":
        lay = _rosette(spec, sp, part, rng)
    elif form == "ivy":
        lay = _ivy(spec, part, rng)
    elif form == "moss":
        lay = _moss(spec, part, rng)
    elif form == "litter":
        lay = _litter(spec, part, rng, (0.0, 0.0), part["litter"])
    elif form == "log":
        lay = _log(spec, part, rng)
    else:
        raise ValueError(form)
    lay.setdefault("pieces", [])
    lay["part"], lay["form"] = pid, form
    return lay


def _leaf(b, s, roll, lf, crown, rng, shape, k, pid, size_scale=1.0, tip=False):
    pd = b.dir(s) if b is not None else UP
    p = b.point(s) if b is not None else (0.0, 0.0, 0.0)
    ang = lf.get("tip_deg", 40) if tip else lf.get("petiole_deg", 50)
    axis, side = child_dir(pd, roll, ang + rng.gauss(0, 8))
    axis = norm(add(axis, (0.0, 0.0, -lf.get("droop", 0.2))))
    want = add(mul(UP, lf.get("face_up", 1.0)), mul(crown.outward(p) if crown else (0.0, 0.0, 0.0), lf.get("face_out", 0.4)))
    want = jitter(norm(want), lf.get("face_var", 25), rng)
    n = sub(want, mul(axis, dot(want, axis)))
    n = norm(n) if length(n) > 1e-4 else perp(axis)
    size = rng.uniform(*lf.get("size_var", [0.82, 1.12])) * lf.get("scale", 1.0) * size_scale
    return {"id": f"{pid}/l{b.path if b else 'r'}-{k}", "on": b.path if b else None, "s": s, "p": p, "axis": axis,
            "normal": n, "size": size, "shape": shape, "mat": lf.get("mat", "leaf"), "seed": rng.randrange(1 << 30)}


def _tree(spec, sp, part, rng):
    pid, age = part["id"], part["age"]
    rule = merged(rule_at(sp, age), part.get("rule", {}))
    H = interp(sp["height_m"], age)
    S = interp(sp["spread_m"], age)
    D = interp(sp["dbh_m"], age)
    cr, tr = rule["crown"], rule["trunk"]
    clear = part.get("clear_m")
    z0 = clear if clear is not None else cr["base"] * H
    branches = []
    nst = tr.get("stems", 1)
    stems = []
    for k in range(nst):
        if nst > 1:  # a clonal clump (sumac): stems spread over a patch, leaning out a little, shorter at the edge
            a = 2 * math.pi * (k + rng.uniform(-0.3, 0.3)) / nst
            rr = tr.get("clump_m", 1.0) * math.sqrt(rng.uniform(0.05, 1.0)) if k else 0.0
            foot = (rr * math.cos(a), rr * math.sin(a), 0.0)
            hk = H * (1.0 if k == 0 else rng.uniform(0.7, 0.95)) * (1 - 0.25 * rr / max(tr.get("clump_m", 1.0), 1e-6))
            lean = tr.get("lean_deg", 3) + 10 * rr / max(tr.get("clump_m", 1.0), 1e-6)
            az = math.degrees(a) if rr else rng.uniform(0, 360)
        else:
            foot, hk, lean, az = (0.0, 0.0, 0.0), H, abs(rng.gauss(0, tr.get("lean_deg", 3))), rng.uniform(0, 360)
        d0 = norm(rotate(UP, rotate((1.0, 0.0, 0.0), UP, az), lean))
        stems.append((str(k), foot, hk, d0))
    # one crown envelope over the whole plant, centred over the trunk(s)
    cx = sum(f[0] for _, f, _, _ in stems) / nst
    cy = sum(f[1] for _, f, _, _ in stems) / nst
    lean_off = mul(stems[0][3], H * 0.5)
    crown = Crown(z0, H, S / 2 * cr.get("fill", 0.92), cr, rng, (cx + lean_off[0] * 0.5, cy + lean_off[1] * 0.5))
    for path, foot, hk, d0 in stems:
        L0 = hk * tr["leader"]
        trunk = Branch(path, 0, None, 0.0, extend(foot, d0, L0, tr.get("seg_m", 0.5), tr.get("up_deg_m", 2),
                                                   tr.get("wobble_deg_m", 3), rng, bends=bends_for(tr.get("bends"), rng)))
        branches.append(trunk)
        forks = tr.get("forks")
        if forks:  # decurrent: the trunk divides into leaders that fill the crown (silver maple, sumac)
            nf = rng.randint(*forks)
            top = trunk.pts[-1]
            ra = rng.uniform(0, 360)
            for j in range(nf):
                ang = tr.get("fork_deg", 30) + rng.gauss(0, 6)
                d, _ = child_dir(trunk.dir(trunk.length), ra + j * 360 / nf + rng.gauss(0, 15), ang)
                rest = max(0.3, (hk - top[2]) / max(d[2], 0.3)) * rng.uniform(0.85, 1.0)
                pts = extend(top, d, rest, tr.get("seg_m", 0.5), tr.get("fork_up_deg_m", 4),
                             tr.get("wobble_deg_m", 3) * 1.5, rng, crown, 1.04, min_steps=2,
                             bends=bends_for(tr.get("fork_bends", tr.get("bends")), rng))
                f = Branch(f"{path}f{j}", 0, trunk.path, trunk.length, pts)
                trunk.kids.append(f)
                branches.append(f)
    # limbs, branches, twigs: each level's children placed along the level above
    levels = rule["levels"][:rule.get("depth", len(rule["levels"]))]
    for li, lv in enumerate(levels):
        parents = [b for b in branches if b.level == li]
        for par in parents:
            _children(par, lv, li + 1, crown, rng, z0 if li == 0 else None, branches)
    # leaves along the leaf-bearing levels, clustered at the tips
    lf = rule["leaves"]
    leaf_levels = lf.get("on", [len(levels)])
    k_leaf = 0
    for b in branches:
        if b.level not in leaf_levels:
            continue
        L = b.length
        s0 = max(lf.get("start", 0.2) * L, L - lf.get("outer_m", 1e9), b.s_at_height(lf.get("above_m", 0.0)))
        n = int(round(max(0.0, L - s0) * lf.get("per_m", 0) * rng.uniform(0.85, 1.15)))
        for i, roll in rolls(lf.get("phyllotaxis", "spiral"), n, rng):
            s = s0 + (L - s0) * min(1.0, (i + 0.5 + rng.uniform(-0.3, 0.3)) / max(n, 1))
            b.leaves.append(_leaf(b, s, roll, lf, crown, rng, rule["leaves"]["shape"], k_leaf, pid))
            k_leaf += 1
        nt = lf.get("tip", 0)
        if b.end == "tip" and nt:
            ntip = rng.randint(*nt) if isinstance(nt, list) else nt
            r0 = rng.uniform(0, 360)
            for j in range(ntip):
                b.leaves.append(_leaf(b, L, r0 + j * 360 / ntip + rng.gauss(0, 12), lf, crown, rng,
                                      rule["leaves"]["shape"], k_leaf, pid, tip=True))
                k_leaf += 1
    grown = sum(len(b.leaves) for b in branches)
    _budget(branches, lf.get("max"), rng)
    _fruit(branches, rule.get("fruit"), rng, pid)
    _radii(branches, rule["twig_r_m"], D, H, tr)
    lay = {"species": part["species"], "age": age, "branches": branches, "crown": crown,
           "ref": {"height_m": H, "spread_m": S, "dbh_m": D}, "bark": sp["bark"], "rule": rule, "leaves_grown": grown}
    pot = part.get("pot")
    if pot:  # grown in a pot: the plant stands on the soil
        h = pot["soil_m"]
        for b in lay["branches"]:
            b.pts = [(p[0], p[1], p[2] + h) for p in b.pts]
            for l in b.leaves:
                l["p"] = (l["p"][0], l["p"][1], l["p"][2] + h)
            for f in b.fruit:
                f["p"] = (f["p"][0], f["p"][1], f["p"][2] + h)
        lay["raised"], lay["pot"] = h, pot
    return lay


def _children(par, lv, level, crown, rng, clear, out):
    L = par.length
    s0 = lv.get("start", 0.0) * L
    if clear is not None:
        s0 = max(s0, par.s_at_height(clear))
    s1 = L * (1 - lv.get("end", 0.0))
    if s1 - s0 <= 0.05:
        return
    n = int(round((s1 - s0) * lv["per_m"] * rng.uniform(0.85, 1.15)))
    if n <= 0:
        return
    kind = lv.get("phyllotaxis", "spiral")
    k = 0
    for i, roll in rolls(kind, n, rng):
        s = s0 + (s1 - s0) * min(0.999, (i + 0.5 + rng.uniform(-0.35, 0.35)) / n)
        p, pd = par.point(s), par.dir(s)
        frac = s / L
        ang = lerp(lv["angle_deg"][0], lv["angle_deg"][1], frac) + rng.gauss(0, lv.get("angle_var", 8))
        d, _ = child_dir(pd, roll, ang)
        # a branch growing back into the crown or straight down is shaded out before it amounts to anything
        out_ = crown.outward(p)
        h = (d[0], d[1], 0.0)
        if length(h) > 1e-3 and length(out_) > 0 and dot(norm(h), out_) < lv.get("inward", -1.0):
            continue
        if d[2] < lv.get("down", -1.0):
            continue
        seg, up, wob, slack = lv.get("seg_m", 0.3), lv.get("up_deg_m", 0), lv.get("wobble_deg_m", 8), lv.get("slack", 1.0)
        bends, zz = bends_for(lv.get("bends"), rng), lv.get("zigzag_deg", 0.0)
        if lv.get("length") == "reach":  # grows until it meets the crown's edge, then stops short of it by a share
            span = max(crown.reach(p, d, lv.get("max_m", 50.0)), seg)
            pts = extend(p, d, lv.get("max_m", 50.0), seg, up, wob, rng, crown, slack, bends=bends, zigzag=zz, span=span)
            pts = trim(pts, polyline_length(pts) * rng.uniform(*lv.get("reach", [0.75, 1.0])))
        else:
            Lc = rng.uniform(*lv["length_m"]) if "length_m" in lv else (L - s) * rng.uniform(*lv["length"])
            pts = extend(p, d, min(Lc, lv.get("max_m", 1e9)), seg, up, wob, rng, crown, slack, bends=bends, zigzag=zz)
        if len(pts) < 2 or polyline_length(pts) < lv.get("min_m", 0.05):
            continue
        c = Branch(f"{par.path}.{k}", level, par.path, s, pts)
        k += 1
        par.kids.append(c)
        out.append(c)


def _budget(branches, cap, rng):
    """The viewer shows at most `cap` leaves of a plant: past it, leaves along the twigs are thinned evenly (tip
    clusters are kept), and the kit says how many the rule grew."""
    leaves = [l for b in branches for l in b.leaves]
    if not cap or len(leaves) <= cap:
        return
    along = [l for b in branches for l in b.leaves if l["s"] < b.length - 1e-9]
    drop = set(id(l) for l in rng.sample(along, min(len(along), len(leaves) - cap)))
    for b in branches:
        b.leaves = [l for l in b.leaves if id(l) not in drop]


def _fruit(branches, fr, rng, pid):
    if not fr:
        return
    k = 0
    for b in branches:
        if b.level in fr.get("on", []) and b.end == "tip" and rng.random() < fr.get("chance", 0.1):
            d = b.dir(b.length)
            b.fruit.append({"id": f"{pid}/f{b.path}-{k}", "kind": fr["kind"], "p": b.pts[-1], "dir": d,
                            "size": rng.uniform(0.85, 1.15), "seed": rng.randrange(1 << 30), "on": b.path})
            k += 1


def _radii(branches, r_tip, D, H, tr):
    """The pipe model: a branch's cross-section carries everything above it, so radius grows with the leaves and
    tips it supports, r = r_tip * load^p; p is set so the trunk at breast height (1.3 m, or its foot on a plant
    under 2 m) matches the species' diameter."""
    by = {b.path: b for b in branches}
    order = _topo(branches, by)                       # every child before its parent
    load_at = {}
    for b in order:
        n = len(b.pts)
        loads = [0.0] * n
        evts = [(l["s"], 1.0) for l in b.leaves]
        evts += [(c.at, load_at[c.path]) for c in b.kids]
        if b.end == "tip":
            evts.append((b.length, 1.0))
        evts.sort()
        acc, j = 0.0, len(evts) - 1
        for i in range(n - 1, -1, -1):
            while j >= 0 and evts[j][0] >= b.cum[i] - 1e-9:
                acc += evts[j][1]
                j -= 1
            loads[i] = max(acc, 1.0)
        b.loads = loads
        load_at[b.path] = loads[0]
    roots = [b for b in branches if b.parent is None]
    trunk = max(roots, key=lambda b: b.loads[0])
    zb = breast_height(H)
    lb = trunk.loads[trunk.seg_at(trunk.s_at_height(zb))[0]]
    p = math.log(max(D / 2 / r_tip, 1.0001)) / math.log(max(lb, 1.0001))
    taper = tr.get("taper", 0.1)
    for b in branches:
        b.r = [r_tip * l ** p for l in b.loads]
        if b.level == 0:  # a stem tapers on its own a little, below its first limbs too
            b.r = [r * (1 + taper * (1 - b.cum[i] / max(b.length, 1e-6))) for i, r in enumerate(b.r)]
    # the stem's own taper moves breast height off the species' diameter: scale every girth to put it back,
    # keeping twigs at r_tip or more
    got = trunk.radius(trunk.s_at_height(zb))
    f = (D / 2) / got if got > 0 else 1.0
    for b in branches:
        b.r = [max(r_tip, r * f) for r in b.r]
        b.pipe = p
    _fit_radii(order, by)


def _fit_radii(order, by):
    """Parents first: no branch thicker than 0.97 of its parent where it joins, and none thickening toward its tip."""
    for b in reversed(order):
        if b.parent is not None:
            lim = by[b.parent].radius(b.at) * 0.97
            if b.r[0] > lim:
                g = lim / b.r[0]
                b.r = [r * g for r in b.r]
        for i in range(1, len(b.r)):
            b.r[i] = min(b.r[i], b.r[i - 1])


def breast_height(H):
    """Where a trunk's diameter is measured: 1.3 m, or near the foot of a plant under 2 m."""
    return 1.3 if H >= 2.0 else min(0.1, H * 0.1)


def _topo(branches, by):
    """Branches with every child before its parent."""
    out, seen = [], set()

    def visit(b):
        if b.path in seen:
            return
        seen.add(b.path)
        for c in b.kids:
            visit(c)
        out.append(b)
    for b in branches:
        if b.parent is None:
            visit(b)
    return out


# --------------------------------------------------------------------------- rosettes: leaves from one point
def _rosette(spec, sp, part, rng):
    """Leaves fanned from a crown at ground level (dandelion, fern, grass, cattail), in groups each with its own
    leaf shape, count and tilt, plus flowering stalks. A stalk is a branch from the ground; its flower or fruit sits
    at its tip."""
    pid = part["id"]
    branches, loose = [], []
    k_leaf = 0
    for gi, g in enumerate(sp["groups"]):
        cx, cy = g.get("at", [0.0, 0.0])
        n = rng.randint(*g["count"])
        r0 = rng.uniform(0, 360)
        for i in range(n):
            roll = r0 + i * g.get("roll_deg", 137.5) + rng.gauss(0, g.get("roll_var", 15))
            tilt = rng.uniform(*g["tilt_deg"])
            az = rotate((1.0, 0.0, 0.0), UP, roll)
            axis = norm(rotate(UP, norm(cross(UP, az)), tilt))
            base = add((cx, cy, 0.0), mul(az, rng.uniform(0, g.get("spread_m", 0.02))))
            n_ = sub(UP, mul(axis, dot(UP, axis)))
            n_ = norm(n_) if length(n_) > 1e-4 else perp(axis)
            n_ = jitter(n_, g.get("face_var", 10), rng)
            n_ = norm(sub(n_, mul(axis, dot(n_, axis))))
            loose.append({"id": f"{pid}/l{gi}-{k_leaf}", "on": None, "s": 0.0, "p": base, "axis": axis, "normal": n_,
                          "size": rng.uniform(*g.get("size", [0.8, 1.15])), "shape": g["leaf"],
                          "mat": g.get("mat", "leaf"), "seed": rng.randrange(1 << 30), "group": gi})
            k_leaf += 1
        st = g.get("stalks")
        if st:
            ns = rng.randint(*st["count"])
            for j in range(ns):
                az = rotate((1.0, 0.0, 0.0), UP, rng.uniform(0, 360))
                lean = rng.uniform(*st.get("lean_deg", [0, 15]))
                d = norm(rotate(UP, norm(cross(UP, az)), lean))
                foot = add((cx, cy, 0.0), mul(az, rng.uniform(0, g.get("spread_m", 0.02))))
                h = rng.uniform(*st["height_m"])
                pts = extend(foot, d, h, h / st.get("segs", 4), st.get("up_deg_m", 0), st.get("wobble_deg_m", 10), rng,
                             bends=bends_for(st.get("bends"), rng))
                b = Branch(f"{gi}.{j}", 0, None, 0.0, pts)
                b.r = [st["r_mm"][0] / 1000 + (st["r_mm"][1] - st["r_mm"][0]) / 1000 * i / (len(pts) - 1)
                       for i in range(len(pts))]
                b.bark = st.get("mat", "stalk")
                b.end = "flower"
                b.pipe = None
                b.fruit.append({"id": f"{pid}/f{gi}.{j}", "kind": st["kind"], "p": pts[-1],
                                "dir": norm(sub(pts[-1], pts[-2])), "size": rng.uniform(0.85, 1.15),
                                "seed": rng.randrange(1 << 30), "on": b.path})
                branches.append(b)
    lay = {"species": part["species"], "age": part.get("age"), "branches": branches, "leaves_loose": loose,
           "crown": None, "ref": None, "bark": None, "rule": sp}
    return lay


# --------------------------------------------------------------------------- ivy over a masonry bay
def masonry_bay(bay_id):
    """A bay of the masonry kit: its size, openings and the wall's front face, in the masonry kit's frame (x along
    the wall centred on the bay, y through it with the front face at -wall/2, z up from the foot)."""
    import masonry_layout as ml
    with open(os.path.join(HERE, "data", "masonry.json")) as f:
        ms = json.load(f)
    bay = next(b for b in ms["bays"] if b["id"] == bay_id)
    W, H = bay["width_mm"] / 1000, bay["height_mm"] / 1000
    face = -ml.wall_mm(ms) / 2 / 1000
    holes = []
    for v in ml.voids(ms, bay):
        if v["kind"] == "opening":
            holes.append((v["x0"] / 1000 - W / 2, v["x1"] / 1000 - W / 2, v["z0"] / 1000, v["z1"] / 1000))
    proud = [v for v in ml.voids(ms, bay) if v["kind"] != "opening" and v.get("proud")]
    ledges = [(v["x0"] / 1000 - W / 2, v["x1"] / 1000 - W / 2, v["z0"] / 1000, v["z1"] / 1000, v["proud"] / 1000)
              for v in proud]
    return {"id": bay_id, "W": W, "H": H, "face": face, "holes": holes, "ledges": ledges}


def _ivy(spec, part, rng):
    """Boston ivy grown up a masonry bay by space colonisation over the wall's face (Runions et al. 2007): stems
    reach for open wall, stay out of the openings and press flat against the brick; leaves stand out from the wall
    on their stalks, overlapping like shingles. Thinner toward the top, where it is still climbing."""
    import numpy as np
    pid = part["id"]
    iv = spec["ivy"]
    bay = masonry_bay(part["bay"])
    W, H, face = bay["W"], bay["H"], bay["face"]
    margin = iv.get("margin_m", 0.04)

    def in_hole(x, z, m=margin):
        return any(x0 - m < x < x1 + m and z0 - m < z < z1 + m for x0, x1, z0, z1 in bay["holes"])
    # attraction points over the face, fewer higher up
    pts = []
    tries = 0
    target = int(W * H * iv.get("points_per_m2", 60))
    reach_top = iv.get("reach", 0.95)
    while len(pts) < target and tries < target * 20:
        tries += 1
        x, z = rng.uniform(-W / 2 + 0.03, W / 2 - 0.03), rng.uniform(0.05, H * reach_top)
        if in_hole(x, z) or rng.random() > 1 - iv.get("thin_top", 0.6) * (z / H) ** 2:
            continue
        pts.append((x, z))
    A = np.array(pts)
    seg, d_inf, d_kill = iv.get("seg_m", 0.06), iv.get("influence_m", 0.5), iv.get("kill_m", 0.1)
    up = iv.get("up", 0.35)
    nodes = [(x + rng.uniform(-0.1, 0.1), 0.0, -1) for x in part.get("roots_x", [-W / 4, W / 5])]
    N = np.array([(x, z) for x, z, _ in nodes])
    d = np.hypot(A[:, None, 0] - N[None, :, 0], A[:, None, 1] - N[None, :, 1])
    near, nd = d.argmin(1), d.min(1)          # each point's nearest node, and how far
    alive = nd > d_kill
    for _ in range(iv.get("iterations", 120)):
        pull_on = alive & (nd < d_inf)
        if not pull_on.any():
            break
        v = (A[pull_on] - N[near[pull_on]]) / nd[pull_on][:, None]
        pull = np.zeros((len(N), 2))
        np.add.at(pull, near[pull_on], v)
        new = []
        for i in np.unique(near[pull_on]):
            vx, vz = pull[i]
            vz += up * (abs(vx) + abs(vz))      # ivy climbs
            n = math.hypot(vx, vz)
            if n < 1e-9:
                continue
            q = (N[i, 0] + vx / n * seg, N[i, 1] + vz / n * seg)
            if in_hole(q[0], q[1], margin * 0.5) or not (-W / 2 + 0.01 < q[0] < W / 2 - 0.01) or not (0 < q[1] < H - 0.02):
                continue
            if np.min(np.hypot(N[:, 0] - q[0], N[:, 1] - q[1])) < seg * 0.3:
                continue
            if any(math.hypot(q[0] - a, q[1] - c) < seg * 0.3 for a, c, _ in new):
                continue
            new.append((q[0], q[1], int(i)))
        if not new:
            break
        k0 = len(N)
        nodes += new
        Nn = np.array([(x, z) for x, z, _ in new])
        N = np.vstack([N, Nn])
        dn = np.hypot(A[:, None, 0] - Nn[None, :, 0], A[:, None, 1] - Nn[None, :, 1])
        j, dm = dn.argmin(1), dn.min(1)
        closer = dm < nd
        near[closer], nd[closer] = j[closer] + k0, dm[closer]
        alive &= nd > d_kill
    # node tree to branches: each node's first child carries its branch on, later children start new ones
    kids = {}
    for i, (_, _, p) in enumerate(nodes):
        if p >= 0:
            kids.setdefault(p, []).append(i)
    stem_y = face - iv.get("stem_gap_m", 0.012)
    branches, counter = [], {}

    def walk(start, path, parent, at):
        chain = [start]
        while kids.get(chain[-1]):
            ks = kids[chain[-1]]
            for j, c in enumerate(ks[1:]):
                counter[path] = counter.get(path, 0) + 1
                pending.append((c, f"{path}.{counter[path] - 1}", path, chain[-1]))
            chain.append(ks[0])
        return chain
    pending = []
    roots = [i for i, (_, _, p) in enumerate(nodes) if p < 0]
    by_node = {}
    for ri, r in enumerate(roots):
        pending.append((r, str(ri), None, None))
    while pending:
        start, path, parent, at_node = pending.pop(0)
        chain = walk(start, path, parent, at_node)
        if at_node is not None:
            chain = [at_node] + chain
        pts3 = [(nodes[i][0], stem_y, nodes[i][1]) for i in chain]
        if len(pts3) < 2:
            continue
        b = Branch(path, 0 if parent is None else 1, parent, 0.0, pts3)
        if parent is not None:
            par = by_node[parent]
            b.at = par.cum[par.node_index[at_node]]
        b.node_index = {n: k for k, n in enumerate(chain)}
        b.bark = "ivy_stem"
        by_node[path] = b
        branches.append(b)
    for b in branches:
        if b.parent is not None:
            by_node[b.parent].kids.append(b)
    # leaves: every leaf_step along the stems, alternate sides, standing out from the wall on their stalks
    lf = iv["leaves"]
    k = 0
    for b in branches:
        L = b.length
        n = int(L / lf.get("step_m", 0.09))
        for i in range(n):
            s = (i + 0.5 + rng.uniform(-0.3, 0.3)) * L / max(n, 1)
            p = b.point(s)
            if rng.random() < lf.get("skip", 0.15):
                continue
            hgt = p[2] / H
            size = rng.uniform(0.75, 1.1) * lerp(lf.get("base_scale", 1.15), lf.get("top_scale", 0.75), hgt)
            stand = rng.uniform(*lf.get("stand_m", [0.04, 0.12]))
            side = (-1) ** i
            # the blade hangs off its stalk tip down the wall, facing out and a little up
            axis = norm((side * rng.uniform(0.1, 0.5), -rng.uniform(0.15, 0.35), -1.0))
            nrm = norm((rng.uniform(-0.2, 0.2), -1.0, rng.uniform(0.15, 0.5)))
            nrm = norm(sub(nrm, mul(axis, dot(nrm, axis))))
            tip = add(p, (side * rng.uniform(0.0, 0.03), -stand, rng.uniform(0.0, 0.05)))
            b.leaves.append({"id": f"{pid}/l{b.path}-{k}", "on": b.path, "s": s, "p": tip, "stalk": p, "axis": axis,
                             "normal": nrm, "size": size, "shape": lf["shape"], "mat": lf.get("mat", "leaf_ivy"),
                             "seed": rng.randrange(1 << 30)})
            k += 1
    _radii_ivy(branches, iv)
    return {"species": "boston_ivy", "branches": branches, "crown": None, "ref": None, "bark": "ivy_stem",
            "rule": iv, "bay": bay}


def _radii_ivy(branches, iv):
    by = {b.path: b for b in branches}
    for b in _topo(branches, by):
        n = len(b.pts)
        loads = [1.0] * n
        evts = sorted([(l["s"], 1.0) for l in b.leaves] + [(c.at, c.loads[0]) for c in b.kids])
        acc, j = 1.0, len(evts) - 1
        for i in range(n - 1, -1, -1):
            while j >= 0 and evts[j][0] >= b.cum[i] - 1e-9:
                acc += evts[j][1]
                j -= 1
            loads[i] = acc
        b.loads = loads
    r_tip, r_base = iv.get("r_tip_m", 0.002), iv.get("r_base_m", 0.018)
    top = max(b.loads[0] for b in branches if b.parent is None)
    p = math.log(r_base / r_tip) / math.log(max(top, 1.0001))
    for b in branches:
        b.r = [r_tip * l ** p for l in b.loads]
        b.pipe = p
        if b.parent is not None:
            lim = by[b.parent].radius(b.at) * 0.97
            if b.r[0] > lim:
                g = lim / b.r[0]
                b.r = [r * g for r in b.r]
        for i in range(1, len(b.r)):
            b.r[i] = min(b.r[i], b.r[i - 1])


# --------------------------------------------------------------------------- moss, litter, logs
def _moss(spec, part, rng):
    """Cushion moss: domes of tight shoots, some carrying spore capsules on red stalks (Ceratodon, Bryum)."""
    m = spec["moss"]
    pieces = []
    n = rng.randint(*m["cushions"])
    R = m["patch_m"] / 2
    placed = []
    for i in range(n * 6):
        if len(placed) >= n:
            break
        r = rng.uniform(*m["radius_m"]) * (1.0 if i < 3 else 0.7)
        a, d = rng.uniform(0, 2 * math.pi), R * math.sqrt(rng.random()) * 0.8
        c = (d * math.cos(a) * 1.15, d * math.sin(a) * 0.85)
        if any(math.hypot(c[0] - q[0], c[1] - q[1]) < (r + q[2]) * 0.55 for q in placed):
            continue
        placed.append((c[0], c[1], r))
        h = r * rng.uniform(*m["height_of_radius"])
        pieces.append({"kind": "cushion", "id": f"{part['id']}/c{len(placed) - 1}", "p": (c[0], c[1], 0.0), "r": r,
                       "h": h, "seed": rng.randrange(1 << 30)})
    branches = []
    k = 0
    for c in pieces:
        if rng.random() < m.get("fruiting", 0.5):
            for j in range(rng.randint(*m["capsules"])):
                a, d = rng.uniform(0, 2 * math.pi), c["r"] * math.sqrt(rng.random()) * 0.7
                x, y = c["p"][0] + d * math.cos(a), c["p"][1] + d * math.sin(a)
                z0 = c["h"] * math.sqrt(max(0.0, 1 - (d / c["r"]) ** 2)) * 0.9
                lean = rng.uniform(0, 25)
                dd = norm(rotate(UP, rotate((1.0, 0.0, 0.0), UP, rng.uniform(0, 360)), lean))
                h = rng.uniform(*m["seta_m"])
                pts = [(x, y, z0), add((x, y, z0), mul(dd, h * 0.5)), add((x, y, z0), mul(jitter(dd, 10, rng), h))]
                b = Branch(f"c{pieces.index(c)}.{j}", 0, None, 0.0, pts)
                b.r = [0.0005, 0.0004, 0.0003]
                b.bark, b.end, b.pipe = "moss_seta", "flower", None
                b.fruit.append({"id": f"{part['id']}/f{k}", "kind": "capsule", "p": pts[-1], "dir": norm(sub(pts[-1], pts[-2])),
                                "size": rng.uniform(0.8, 1.2), "seed": rng.randrange(1 << 30), "on": b.path})
                branches.append(b)
                k += 1
    return {"species": "cushion_moss", "branches": branches, "pieces": pieces, "crown": None, "ref": None,
            "bark": None, "rule": m}


def _litter(spec, part, rng, centre, lt):
    """Leaves that have fallen and dried: each a leaf of the trees above, curled, lying where it landed, piled
    deeper toward the middle of the drift (a heightfield keeps them resting on each other, never inside)."""
    pieces = []
    n = lt["count"]
    rx, ry = lt["size_m"][0] / 2, lt["size_m"][1] / 2
    cell = 0.04
    hf = {}
    shapes = lt["leaves"]
    for i in range(n):
        a, d = rng.uniform(0, 2 * math.pi), math.sqrt(rng.random()) ** lt.get("pile", 1.3)
        x, y = centre[0] + d * rx * math.cos(a), centre[1] + d * ry * math.sin(a)
        shape = rng.choices([s for s, _ in shapes], [w for _, w in shapes])[0]
        size = rng.uniform(0.7, 1.05) * lt.get("scale", 1.0)
        yaw = rng.uniform(0, 360)
        key = (int(x / cell), int(y / cell))
        base = max(hf.get((key[0] + i_, key[1] + j_), 0.0) for i_ in (-1, 0, 1) for j_ in (-1, 0, 1))
        tilt = rng.uniform(-12, 12) if base > 0.004 else rng.uniform(-4, 4)
        z = base + 0.002
        for i_ in (-1, 0, 1):
            for j_ in (-1, 0, 1):
                hf[(key[0] + i_, key[1] + j_)] = max(hf.get((key[0] + i_, key[1] + j_), 0.0), z + 0.003)
        pieces.append({"kind": "dry_leaf", "id": f"{part['id']}/d{i}", "p": (x, y, z), "yaw": yaw, "tilt": tilt,
                       "curl": rng.uniform(*lt.get("curl", [0.1, 0.35])), "size": size, "shape": shape,
                       "tone": rng.random(), "seed": rng.randrange(1 << 30)})
    return {"species": None, "branches": [], "pieces": pieces, "crown": None, "ref": None, "bark": None, "rule": lt}


def _log(spec, part, rng):
    """A fallen tree: the trunk of a grown tree of the species, snapped near its foot, carried on into its first fork
    and broken off at length_m, with the stubs of its limbs; laid along +x and rolled so the fork lies on the
    ground. Limbs that would have gone into the ground broke off when it fell."""
    src = grow(spec, part["from"])
    br = src["branches"]
    trunk = next(b for b in br if b.parent is None)
    fork = next((b for b in br if b.parent == trunk.path and b.level == 0), None)
    s0 = trunk.s_at_height(part.get("snap_m", 0.4))
    pts = [trunk.point(s0)] + [p for p, c in zip(trunk.pts, trunk.cum) if c > s0 + 1e-6]
    rs = [trunk.radius(s0)] + [r for r, c in zip(trunk.r, trunk.cum) if c > s0 + 1e-6]
    on_log = {trunk.path: -s0}                     # a limb's place on its old parent, as arc length on the log
    if fork is not None:
        on_log[fork.path] = trunk.length - s0
        pts += fork.pts[1:]
        rs += [min(r, rs[-1]) for r in fork.r[1:]]
    for i in range(1, len(rs)):
        rs[i] = min(rs[i], rs[i - 1])
    b0 = Branch("0", 0, None, 0.0, pts)
    b0.r = rs
    b0.cut(min(part.get("length_m", 8.0), b0.length), "broken")
    b0.end, b0.bark = "broken", "wood_dead"
    out = [b0]
    for b in br:
        if b.parent not in on_log or b.level != 1:
            continue
        s = on_log[b.parent] + b.at
        if not 0.3 < s < b0.length - 0.2:
            continue
        L = min(b.length, rng.uniform(*part.get("stub_m", [0.3, 1.2])))
        if L < 0.15:
            continue
        st = Branch(f"0.{len(out) - 1}", 1, "0", s, [b0.point(s)] + b.pts[1:])
        st.r = [min(r, b0.radius(s) * 0.6) for r in [b.r[0]] + b.r[1:]]
        st.cut(L, "broken")
        for i in range(1, len(st.r)):
            st.r[i] = min(st.r[i], st.r[i - 1])
        st.bark = "wood_dead"
        out.append(st)
        b0.kids.append(st)
    # lay it down: up becomes +x; then roll it about x so the log's far end rests on the ground beside its foot
    o = b0.pts[0]
    far = (b0.pts[-1][2] - o[2], b0.pts[-1][1] - o[1], -(b0.pts[-1][0] - o[0]))
    roll = math.atan2(far[2], far[1]) if math.hypot(far[1], far[2]) > 1e-6 else 0.0
    c, sn = math.cos(-roll), math.sin(-roll)

    def place(p):
        x, y, z = p[2] - o[2], p[1] - o[1], -(p[0] - o[0])
        return (x, y * c - z * sn, y * sn + z * c)
    for b in out:
        b.pts = [place(p) for p in b.pts]
        b.cum = [0.0]
        for p, q in zip(b.pts, b.pts[1:]):
            b.cum.append(b.cum[-1] + length(sub(q, p)))
    # stubs pointing into the ground broke off where they met the log
    out = [b for b in out if b.parent is None or min(p[2] - r for p, r in zip(b.pts[1:], b.r[1:])) > -b0.r[0] * 0.6]
    b0.kids = [k for k in b0.kids if k in out]
    lowest = min(p[2] - r for b in out for p, r in zip(b.pts, b.r))
    sink = part.get("sink_m", 0.03)
    for b in out:
        b.pts = [(p[0], p[1], p[2] - lowest - sink) for p in b.pts]
        b.pipe = None
    return {"species": src.get("species"), "branches": out, "crown": None, "ref": None, "bark": "wood_dead",
            "rule": {}, "lying": True, "from": part["from"], "sink_m": sink}


# --------------------------------------------------------------------------- light
def light(lay, cell=None):
    """How open each leaf and each bark point is to the sky (0 buried in the crown, 1 in the open), by Beer-Lambert
    through the plant's own leaf area on a grid: the viewer has no shadows, so this shades the inner crown."""
    import numpy as np
    leaves = all_leaves(lay)
    pts_b = [(b, i, p) for b in lay["branches"] for i, p in enumerate(b.pts)]
    if not leaves:
        for b in lay["branches"]:
            b.open = [1.0] * len(b.pts)
        return
    P = np.array([l["c"] for l in leaves])
    A = np.array([l["area"] for l in leaves])
    allp = np.vstack([P] + ([np.array([p for _, _, p in pts_b])] if pts_b else []))
    lo, hi = allp.min(0), allp.max(0)
    ext = float(max(hi - lo))
    cell = cell or max(0.12, ext / 36)
    lo = lo - cell
    dims = np.maximum(1, np.ceil((hi - lo) / cell).astype(int) + 2)
    grid = np.zeros(dims)
    ix = np.clip(((P - lo) / cell).astype(int), 0, dims - 1)
    np.add.at(grid, (ix[:, 0], ix[:, 1], ix[:, 2]), A)
    dens = grid / cell ** 3
    dirs = [(0.0, 0.0, 1.0)]
    for ring, zen in ((6, 35.0), (8, 65.0)):
        for k in range(ring):
            a = 2 * math.pi * (k + 0.5 * (ring == 8)) / ring
            z = math.radians(zen)
            dirs.append((math.sin(z) * math.cos(a), math.sin(z) * math.sin(a), math.cos(z)))
    wts = np.array([2.0] + [1.2] * 6 + [0.8] * 8)
    wts = wts / wts.sum()
    step = cell * 0.7
    K = int(np.ceil(ext * 1.8 / step)) + 2

    def openness(Q):
        out = np.zeros(len(Q))
        for d, w in zip(dirs, wts):
            d = np.array(d)
            tau = np.zeros(len(Q))
            for k in range(1, K):
                X = Q + d * (cell * 0.6 + k * step)
                I = ((X - lo) / cell).astype(int)
                ok = np.all((I >= 0) & (I < dims), axis=1)
                if not ok.any():
                    break
                Ii = np.clip(I, 0, dims - 1)
                tau += np.where(ok, dens[Ii[:, 0], Ii[:, 1], Ii[:, 2]], 0.0) * step
            out += w * np.exp(-0.5 * tau)
        return out
    o = openness(P)
    for l, v in zip(leaves, o):
        l["open"] = float(v)
    if pts_b:
        ob = openness(np.array([p for _, _, p in pts_b]))
        for b in lay["branches"]:
            b.open = [1.0] * len(b.pts)
        for (b, i, _), v in zip(pts_b, ob):
            b.open[i] = float(v)


def all_leaves(lay):
    """Every leaf of the layout with its centre and area filled in (for light and checks)."""
    out = list(lay.get("leaves_loose", []))
    for b in lay["branches"]:
        out += b.leaves
    return out


def fill_leaves(spec, lay):
    for l in all_leaves(lay):
        if "area" in l:
            continue
        t = spec["leaves"][l["shape"]]
        a = _AREA.get(l["shape"])
        if a is None:
            a = _AREA[l["shape"]] = leaf_mesh(t)[2]
        L = (t["length_mm"] + t.get("petiole_mm", 0)) / 1000 * l["size"]
        l["area"] = a * l["size"] ** 2
        l["c"] = add(l["p"], mul(l["axis"], L * 0.55))
        l["tip"] = add(l["p"], mul(l["axis"], L))


_AREA = {}


# --------------------------------------------------------------------------- the check
def check(spec, lay, tol=None):
    """Proves the layout hangs together; returns the facts checked, raises AssertionError otherwise."""
    tol = tol or spec.get("tolerance", 0.15)
    facts = []
    br = lay["branches"]
    by = {b.path: b for b in br}
    nseg = sum(len(b.pts) - 1 for b in br)
    if br:
        for b in br:
            assert len(b.pts) >= 2, f"branch {b.path} has no segment"
            seen = set()
            c = b
            while c.parent is not None:
                assert c.path not in seen, f"branch {b.path}: parent loop"
                seen.add(c.path)
                assert c.parent in by, f"branch {c.path}: parent {c.parent} is gone"
                par = by[c.parent]
                q = par.point(c.at)
                assert length(sub(q, c.pts[0])) < 1e-6, f"branch {c.path} starts {length(sub(q, c.pts[0])):.4f} m off its parent"
                c = par
            if lay.get("lying"):
                continue
            if lay["form"] == "ivy":
                assert c.pts[0][2] < 0.02, f"ivy stem {b.path} doesn't reach the foot of the wall"
            else:
                assert abs(c.pts[0][2]) < 0.03 or lay["form"] == "moss" or lay.get("raised"), \
                    f"stem {c.path} starts at z={c.pts[0][2]:.3f}, not on the ground"
        nb = f"{len(br)} {'branch' if len(br) == 1 else 'branches'}, {nseg} segments"
        if lay.get("lying"):
            facts.append(f"{nb}: the log and the stubs of its limbs are one piece, every stub starts on the log")
        elif lay["form"] == "moss":
            facts.append(f"{nb}: every capsule's stalk stands on its cushion")
        else:
            where = {"ivy": "the foot of the wall"}.get(lay["form"], "the soil in its pot" if lay.get("raised") else "the ground")
            facts.append(f"{nb}: every one reaches {where} through its parents")
    # leaves on their twigs
    leaves = all_leaves(lay)
    for l in leaves:
        if l["on"] is None:
            continue
        b = by[l["on"]]
        q = b.point(l["s"])
        at = l.get("stalk", l["p"])
        assert length(sub(q, at)) < 1e-6, f"leaf {l['id']} is {length(sub(q, at)):.4f} m off its twig"
    fr = [f for b in br for f in b.fruit]
    for f in fr:
        b = by[f["on"]]
        assert length(sub(b.pts[-1], f["p"])) < 1e-6, f"{f['kind']} {f['id']} is off its stalk"
    if leaves:
        on = sum(1 for l in leaves if l["on"] is not None)
        facts.append(f"{len(leaves)} leaves" + (f" ({on} on twigs and stems, every one on its twig)" if on else
                                                " from the crown at the ground"))
    if fr:
        facts.append(f"{len(fr)} flowers and fruit, each at the tip of its stalk or twig")
    # radii
    pipe = None
    for b in br:
        if not b.r:
            continue
        for i in range(1, len(b.r)):
            assert b.r[i] <= b.r[i - 1] + 1e-12, f"branch {b.path} thickens toward its tip"
        if b.parent is not None:
            pr = by[b.parent].radius(b.at)
            assert b.r[0] <= pr + 1e-9, f"branch {b.path} ({b.r[0] * 1000:.1f} mm) is thicker than its parent ({pr * 1000:.1f} mm)"
        pipe = getattr(b, "pipe", None) or pipe
    if br and any(b.r for b in br):
        facts.append("radii only shrink toward the tips, and no branch is thicker than its parent where it joins"
                     + (f" (pipe model: radius ~ load^{pipe:.2f}, area exponent {2 * pipe:.2f})" if pipe else ""))
    # size against the species
    ref = lay.get("ref")
    if ref:
        st = stats(lay)
        H, S, D = ref["height_m"], ref["spread_m"], ref["dbh_m"]
        assert abs(st["height_m"] - H) <= tol * H, f"height {st['height_m']:.2f} m, species {H:.2f} m"
        assert abs(st["spread_m"] - S) <= tol * S + 0.05, f"spread {st['spread_m']:.2f} m, species {S:.2f} m"
        assert abs(st["dbh_m"] - D) <= 0.02 * D + 1e-6, f"trunk {st['dbh_m'] * 100:.1f} cm, species {D * 100:.1f} cm"
        yrs = f"{lay['age']} {'year' if lay['age'] == 1 else 'years'}"
        facts.append(f"{st['height_m']:.1f} m tall, {st['spread_m']:.1f} m across, trunk {st['dbh_m'] * 100:.0f} cm: "
                     f"within {tol:.0%} of the species at {yrs} ({H:.1f} m, {S:.1f} m, {D * 100:.0f} cm)")
    pcs = lay.get("pieces", [])
    if any(p["kind"] == "dry_leaf" for p in pcs):
        n = sum(1 for p in pcs if p["kind"] == "dry_leaf")
        facts.append(f"{n} dry leaves, each lying on the ground or on the leaves under it")
    if any(p["kind"] == "cushion" for p in pcs):
        facts.append(f"{sum(1 for p in pcs if p['kind'] == 'cushion')} cushions on the ground, none inside another")
    # ground
    low = min([p[2] - (0 if not b.r else 0) for b in br for p in b.pts] + [l["p"][2] for l in leaves] +
              [p["p"][2] for p in lay.get("pieces", [])] + [0.0])
    assert low >= -lay.get("sink_m", 0.0) - 1e-6, f"something is {-low:.3f} m under the ground"
    if lay["form"] != "ivy":
        facts.append("nothing under the ground" + (f" but the log's {lay['sink_m'] * 100:.0f} cm bed" if lay.get("sink_m") else ""))
    if lay["form"] == "ivy":
        bay = lay["bay"]
        for b in br:
            for p in b.pts:
                assert -bay["W"] / 2 <= p[0] <= bay["W"] / 2 and 0 <= p[2] <= bay["H"], f"ivy stem {b.path} leaves the bay"
                assert p[1] < bay["face"], f"ivy stem {b.path} is inside the wall"
                for x0, x1, z0, z1 in bay["holes"]:
                    assert not (x0 < p[0] < x1 and z0 < p[2] < z1), f"ivy stem {b.path} crosses an opening"
        for l in leaves:
            assert l["p"][1] < bay["face"] - 0.01, f"leaf {l['id']} is in the wall"
        n = len(bay["holes"])
        clear = f", none across its {'window' if n == 1 else f'{n} openings'}" if n else ""
        facts.append(f"every stem on the {bay['id']} face ({bay['W']:.0f} x {bay['H']:.0f} m){clear}; "
                     "every leaf stands off the brick")
    return facts


def stats(lay):
    """Height, spread (the larger of the crown's two plan widths) and trunk diameter at breast height, measured from
    the plant's own foot (the soil, for a potted plant)."""
    z0 = lay.get("raised", 0.0)
    pts = [p for b in lay["branches"] for p in b.pts] + [l[k] for l in all_leaves(lay) for k in ("c", "tip") if k in l]
    if not pts:
        return {}
    xs, ys, zs = [p[0] for p in pts], [p[1] for p in pts], [p[2] - z0 for p in pts]
    out = {"height_m": max(zs), "spread_m": max(max(xs) - min(xs), max(ys) - min(ys))}
    roots = [b for b in lay["branches"] if b.parent is None and b.r]
    if roots:
        zb = breast_height((lay.get("ref") or {}).get("height_m", out["height_m"]))
        t = max(roots, key=lambda b: b.r[0])
        out["dbh_m"] = 2 * t.radius(t.s_at_height(zb + z0))
    return out


def wood_volume(lay):
    v = 0.0
    for b in lay["branches"]:
        for i in range(len(b.pts) - 1):
            r0, r1 = b.r[i], b.r[i + 1]
            v += math.pi / 3 * (b.cum[i + 1] - b.cum[i]) * (r0 * r0 + r0 * r1 + r1 * r1)
    return v


if __name__ == "__main__":
    import sys
    spec = load_spec()
    sys.path.insert(0, HERE)
    for p in spec["parts"]:
        lay = grow(spec, p["id"])
        fill_leaves(spec, lay)
        print(p["id"])
        for f in check(spec, lay):
            print("   ", f)
