"""Shared pieces for the building kits (tools/build_<type>_kit.py): windows, doors, stairs, floor decks, railings,
cornices, and brick or stone laid one piece at a time where a kit needs some of its own (a chimney, a garden wall, a
brownstone front). Every helper works in three.js axes (x right, y up, z out of the wall toward the outside), metres.

A piece that fills an opening is modelled with its origin at the opening's bottom middle on the wall's centre line:
the masonry kit's bays are 244 mm thick and centred on their line, so their faces are at z = +-WALL. Its kit entry
keeps that origin (kitlib's keep_origin), and a place sets it by it (place_by "origin") at the opening's spot.
"""
import math
import random

from kitlib import B, Bc, Cy, Lathe, R, V, Vector, _M, bmesh, box

WALL = 0.122          # half a masonry bay: its faces sit this far either side of its centre line


# --------------------------------------------------------------------------- shapes
def prism(bm, pts, z0, z1, m, f=None):
    """A polygon in the x-y plane, extruded from z0 to z1. f maps a point (u, v, w) of that frame to the part's
    (three.js) frame, for a profile turned some other way (a bracket's side runs out of the wall)."""
    f = f or (lambda u, v, w: (u, v, w))
    lo = [bm.verts.new(V(f(x, y, z0))) for x, y in pts]
    hi = [bm.verts.new(V(f(x, y, z1))) for x, y in pts]
    n = len(pts)
    faces = [bm.faces.new(list(reversed(lo))), bm.faces.new(hi)]
    for i in range(n):
        faces.append(bm.faces.new((lo[i], lo[(i + 1) % n], hi[(i + 1) % n], hi[i])))
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    for f in faces:
        f.material_index = _M[m]
    return lo + hi


def band(bm, inner, outer, z0, z1, m):
    """A flat band between two open polylines in the x-y plane (an arch's ring), extruded from z0 to z1."""
    a0 = [bm.verts.new(V((x, y, z0))) for x, y in inner]
    b0 = [bm.verts.new(V((x, y, z0))) for x, y in outer]
    a1 = [bm.verts.new(V((x, y, z1))) for x, y in inner]
    b1 = [bm.verts.new(V((x, y, z1))) for x, y in outer]
    faces = []
    for i in range(len(inner) - 1):
        faces += [bm.faces.new((a0[i], b0[i], b0[i + 1], a0[i + 1])), bm.faces.new((a1[i], a1[i + 1], b1[i + 1], b1[i])),
                  bm.faces.new((a0[i], a0[i + 1], a1[i + 1], a1[i])), bm.faces.new((b0[i], b1[i], b1[i + 1], b0[i + 1]))]
    faces += [bm.faces.new((a0[0], a1[0], b1[0], b0[0])), bm.faces.new((a0[-1], b0[-1], b1[-1], a1[-1]))]
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    for f in faces:
        f.material_index = _M[m]


def arc(cx, cy, r, a0, a1, n):
    """Points on a circle's arc in the x-y plane, a0 to a1 degrees (0 = +x, 90 = up)."""
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


def segmental(w, rise, n=10):
    """A segmental arch over a span w (springing at y 0, centred on x 0) rising `rise`: its centre and radius."""
    r = (w * w / 4 + rise * rise) / (2 * rise)
    return (0.0, rise - r), r, math.degrees(math.asin(w / 2 / r))


def turn(pts, yaw, at=(0.0, 0.0, 0.0)):
    """Points (x, y, z) turned yaw degrees about the vertical (three.js: +x toward -z for +90) and moved to `at`."""
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    return [(at[0] + x * c + z * s, at[1] + y, at[2] - x * s + z * c) for x, y, z in pts]


# --------------------------------------------------------------------------- windows
def sash(bm, w, h, lites=(1, 1), m_frame="frame", m_sash="sash", m_glass="glass", face=WALL, reveal=0.1, raised=0.0,
         frame_w=0.06, rail=0.055, muntin=0.02, subsill=True):
    """A double-hung window filling an opening w x h: a frame set `reveal` back from the wall face, an upper sash
    outside and a lower one inside, each with `lites` panes (1, 2, 4, 6: across x up), and the lower sash raised
    `raised` of its height (a window left open)."""
    zf = face - reveal
    x0, x1 = -w / 2, w / 2
    B(bm, (x0, x0 + frame_w), (0, h), (zf - 0.11, zf), m_frame)
    B(bm, (x1 - frame_w, x1), (0, h), (zf - 0.11, zf), m_frame)
    B(bm, (x0, x1), (h - frame_w, h), (zf - 0.11, zf), m_frame)
    if subsill:                                                       # the wood sill under the lower sash, sloped out
        B(bm, (x0 - 0.02, x1 + 0.02), (0, 0.045), (zf - 0.11, zf + 0.03), m_frame)
    bottom = 0.045 if subsill else 0.0
    ih = h - frame_w - bottom
    sh = ih / 2 + rail / 2                                            # each sash, overlapping at the meeting rails
    lift = raised * (sh - rail)
    for k, (y0, z0) in enumerate(((bottom + ih - sh, zf - 0.045), (bottom + lift, zf - 0.09))):
        _sash_leaf(bm, x0 + frame_w, x1 - frame_w, y0, y0 + sh, z0, z0 + 0.04, lites[k] if isinstance(lites, (list, tuple)) else lites,
                   m_sash, m_glass, rail, muntin)


def _sash_leaf(bm, x0, x1, y0, y1, z0, z1, n, m, m_glass, rail, muntin):
    B(bm, (x0, x0 + rail * 0.8), (y0, y1), (z0, z1), m)
    B(bm, (x1 - rail * 0.8, x1), (y0, y1), (z0, z1), m)
    B(bm, (x0, x1), (y0, y0 + rail), (z0, z1), m)
    B(bm, (x0, x1), (y1 - rail * 0.7, y1), (z0, z1), m)
    zm = (z0 + z1) / 2
    B(bm, (x0 + 0.01, x1 - 0.01), (y0 + 0.01, y1 - 0.01), (zm - 0.003, zm + 0.003), m_glass)
    cols, rows = {1: (1, 1), 2: (2, 1), 4: (2, 2), 6: (3, 2), 8: (4, 2), 9: (3, 3), 12: (4, 3)}[n]
    for i in range(1, cols):
        x = x0 + (x1 - x0) * i / cols
        B(bm, (x - muntin / 2, x + muntin / 2), (y0, y1), (z0 + 0.008, z1 - 0.008), m)
    for j in range(1, rows):
        y = y0 + (y1 - y0) * j / rows
        B(bm, (x0, x1), (y - muntin / 2, y + muntin / 2), (z0 + 0.008, z1 - 0.008), m)


def plate(bm, x0, x1, y0, y1, zf, m_frame, m_glass, bar=0.05, depth=0.07, cols=1, rows=1, muntin=0.03):
    """A fixed light: a frame of bars round one pane (or a grid of them), its outer face at zf."""
    B(bm, (x0, x1), (y0, y0 + bar), (zf - depth, zf), m_frame)
    B(bm, (x0, x1), (y1 - bar, y1), (zf - depth, zf), m_frame)
    B(bm, (x0, x0 + bar), (y0, y1), (zf - depth, zf), m_frame)
    B(bm, (x1 - bar, x1), (y0, y1), (zf - depth, zf), m_frame)
    for i in range(1, cols):
        x = x0 + (x1 - x0) * i / cols
        B(bm, (x - muntin / 2, x + muntin / 2), (y0, y1), (zf - depth + 0.01, zf - 0.01), m_frame)
    for j in range(1, rows):
        y = y0 + (y1 - y0) * j / rows
        B(bm, (x0, x1), (y - muntin / 2, y + muntin / 2), (zf - depth + 0.01, zf - 0.01), m_frame)
    B(bm, (x0 + bar / 2, x1 - bar / 2), (y0 + bar / 2, y1 - bar / 2), (zf - depth / 2 - 0.003, zf - depth / 2 + 0.003), m_glass)


# --------------------------------------------------------------------------- doors
def door_leaf(bm, x0, x1, y0, y1, z0, z1, m, m_glass=None, panels=4, glass_top=0.0, knob="brass", hinge_x=None,
              open_deg=0.0):
    """A stile-and-rail door between x0..x1, y0..y1, thickness z0..z1: `panels` raised panels (2 or 4, or 1 and a
    glass upper part `glass_top` of its height), a knob on the side away from the hinge. open_deg swings it inward
    about its hinge (hinge_x)."""
    vs_before = set(bm.verts)
    st = 0.11
    B(bm, (x0, x0 + st), (y0, y1), (z0, z1), m)
    B(bm, (x1 - st, x1), (y0, y1), (z0, z1), m)
    B(bm, (x0, x1), (y0, y0 + 0.22), (z0, z1), m)
    B(bm, (x0, x1), (y1 - st, y1), (z0, z1), m)
    zp = (z0 + z1) / 2
    top = y1 - st
    if glass_top and m_glass:
        g0 = y1 - st - (y1 - y0) * glass_top
        B(bm, (x0, x1), (g0 - 0.1, g0), (z0, z1), m)
        B(bm, (x0 + st, x1 - st), (g0, top), (zp - 0.003, zp + 0.003), m_glass)
        top = g0 - 0.1
    lock = (y0 + y1) / 2 if not glass_top else top
    B(bm, (x0, x1), (lock - 0.05, lock + 0.05), (z0, z1), m) if panels >= 2 and top > lock + 0.1 else None
    rows = [(y0 + 0.22, lock - 0.05), (lock + 0.05, top)] if panels >= 2 and top > lock + 0.1 else [(y0 + 0.22, top)]
    cols = 2 if panels >= 4 else 1
    for a, b in rows:
        for c in range(cols):
            px0 = x0 + st + (x1 - x0 - 2 * st) * c / cols + (0.03 if c else 0)
            px1 = x0 + st + (x1 - x0 - 2 * st) * (c + 1) / cols - (0.03 if c < cols - 1 else 0)
            B(bm, (px0, px1), (a, b), (z0 + 0.012, z1 - 0.012), m)          # the panel, set in
            B(bm, (px0 + 0.04, px1 - 0.04), (a + 0.04, b - 0.04), (z0 + 0.004, z1 - 0.004), m)   # its raised field
        if cols > 1:
            B(bm, (x0 + (x1 - x0) / 2 - 0.03, x0 + (x1 - x0) / 2 + 0.03), (a, b), (z0, z1), m)   # the muntin
    hx = x0 if hinge_x is None else hinge_x
    kx = x1 - 0.07 if abs(hx - x0) < abs(hx - x1) else x0 + 0.07
    for z in (z0 - 0.03, z1 + 0.03):
        Cy(bm, 0.028, 0.02, (kx, 0.95 + y0, z), knob, segs=10)
    if open_deg:
        new = [v for v in bm.verts if v not in vs_before]
        c, s = math.cos(math.radians(open_deg)), math.sin(math.radians(open_deg))
        piv = V((hx, 0, z0))
        for v in new:
            d = v.co - piv
            v.co = piv + Vector((d.x * c - d.y * s * (1 if hx < (x0 + x1) / 2 else -1),
                                 d.x * s * (1 if hx < (x0 + x1) / 2 else -1) + d.y * c, d.z))


def door_frame(bm, w, h, m, face=WALL, reveal=0.1, jamb=0.05, depth=0.14):
    """A door frame (jambs and head) in an opening w x h, its outer face `reveal` back from the wall face."""
    zf = face - reveal
    B(bm, (-w / 2, -w / 2 + jamb), (0, h), (zf - depth, zf), m)
    B(bm, (w / 2 - jamb, w / 2), (0, h), (zf - depth, zf), m)
    B(bm, (-w / 2, w / 2), (h - jamb, h), (zf - depth, zf), m)
    B(bm, (-w / 2, w / 2), (0, 0.02), (zf - depth, zf + 0.02), m)        # the threshold


def plank_door(bm, x0, x1, y0, y1, z0, z1, m, m_strap, planks=None, open_deg=0.0, hinge="left"):
    """A board door: vertical planks with two iron straps and a brace."""
    vs_before = set(bm.verts)
    n = planks or max(3, round((x1 - x0) / 0.15))
    for i in range(n):
        a = x0 + (x1 - x0) * i / n
        b = x0 + (x1 - x0) * (i + 1) / n - 0.004
        B(bm, (a, b), (y0, y1), (z0, z1), m)
    for y in (y0 + 0.25, y1 - 0.3):
        B(bm, (x0 + 0.02, x1 - 0.02), (y - 0.03, y + 0.03), (z1, z1 + 0.006), m_strap)
    if open_deg:
        new = [v for v in bm.verts if v not in vs_before]
        hx = x0 if hinge == "left" else x1
        sg = 1 if hinge == "left" else -1
        c, s = math.cos(math.radians(open_deg)), math.sin(math.radians(open_deg))
        piv = V((hx, 0, z0))
        for v in new:
            d = v.co - piv
            v.co = piv + Vector((d.x * c - d.y * s * sg, d.x * s * sg + d.y * c, d.z))


# --------------------------------------------------------------------------- stairs, rails, floors
def stair(bm, x0, x1, y0, y1, z0, z1, n, m_tread, m_riser=None, m_stringer=None, nosing=0.025, tread_t=0.03,
          open_risers=False, stringer_d=0.28):
    """A straight flight between x0..x1 wide, climbing from (y0 at z0) to (y1 at z1) in n risers (z0 > z1 or < z1:
    it runs whichever way z goes). Treads with nosings, risers (or open), and a stringer each side."""
    dz = (z1 - z0) / n
    rise = (y1 - y0) / n
    sg = 1 if z1 > z0 else -1
    for i in range(n):
        y = y0 + rise * (i + 1)
        za = z0 + dz * i
        zb = z0 + dz * (i + 1)
        B(bm, (x0, x1), (y - tread_t, y), sorted((za - sg * nosing, zb)), m_tread)
        if not open_risers and m_riser:
            B(bm, (x0 + 0.01, x1 - 0.01), (y - rise, y - tread_t), (za - 0.012 * sg, za), m_riser)
    if m_stringer:
        L = math.hypot(z1 - z0, y1 - y0)
        ang = math.degrees(math.atan2(y1 - y0, abs(z1 - z0)))
        for x in (x0 - 0.02, x1 + 0.02):
            c = (x, (y0 + y1) / 2 - stringer_d * 0.35, (z0 + z1) / 2)
            Bc(bm, (0.04, stringer_d, L + 0.1), c, m_stringer, tilt=-ang * sg)     # its high end where the flight is


def rail(bm, a, b, h, m, posts=True, baluster=0.11, r_top=0.03, r_bal=0.009, bottom=0.08, newel=None):
    """A railing from a to b (points on the floor or the stair's pitch line, three.js), `h` high: a top rail, a bottom
    rail, balusters every `baluster` m and posts at the ends (newel: a heavier post's half-width)."""
    a, b = Vector(a), Vector(b)
    up = Vector((0, h, 0))
    R(bm, a + up, b + up, r_top, m, segs=8)
    R(bm, a + Vector((0, bottom, 0)), b + Vector((0, bottom, 0)), r_bal * 1.4, m, segs=6)
    n = max(1, int((b - a).length / baluster))
    for i in range(1, n):
        p = a.lerp(b, i / n)
        R(bm, p + Vector((0, bottom, 0)), p + up, r_bal, m, segs=6)
    if posts:
        for p in (a, b):
            s = newel or 0.035
            Bc(bm, (2 * s, h + 0.08, 2 * s), (p.x, p.y + (h + 0.08) / 2, p.z), m)


def deck(bm, x0, x1, z0, z1, y, m_board, m_joist=None, holes=(), along="z", spacing=0.406, board_t=0.022,
         joist=(0.05, 0.235), boards=0.14):
    """A timber floor: boards (strips `boards` wide, laid across the joists) with their top at y, and joists
    under them every `spacing`, both stopped round the holes [x0, x1, z0, z1] (a stair's well), the joists by a
    doubled header each side of a hole."""
    def free(ax0, ax1, az0, az1):
        return not any(ax0 < h[1] - 1e-6 and ax1 > h[0] + 1e-6 and az0 < h[3] - 1e-6 and az1 > h[2] + 1e-6 for h in holes)
    # boards run across the joists: along x when the joists run along z
    if along == "z":
        n = max(1, round((z1 - z0) / boards))
        for i in range(n):
            a, b = z0 + (z1 - z0) * i / n, z0 + (z1 - z0) * (i + 1) / n
            xs = _cuts(x0, x1, [(h[0], h[1]) for h in holes if a < h[3] and b > h[2]])
            for p, q in xs:
                B(bm, (p, q), (y - board_t, y), (a + 0.002, b - 0.002), m_board)
    else:
        n = max(1, round((x1 - x0) / boards))
        for i in range(n):
            a, b = x0 + (x1 - x0) * i / n, x0 + (x1 - x0) * (i + 1) / n
            zs = _cuts(z0, z1, [(h[2], h[3]) for h in holes if a < h[1] and b > h[0]])
            for p, q in zs:
                B(bm, (a + 0.002, b - 0.002), (y - board_t, y), (p, q), m_board)
    if not m_joist:
        return
    jw, jh = joist
    yb, yt = y - board_t - jh, y - board_t
    if along == "z":
        k = 0
        x = x0 + jw / 2
        while x <= x1 - jw / 2 + 1e-6:
            for p, q in _cuts(z0, z1, [(h[2] - jw, h[3] + jw) for h in holes if h[0] - jw <= x <= h[1] + jw]):
                B(bm, (x - jw / 2, x + jw / 2), (yb, yt), (p, q), m_joist)
            k += 1
            x = x0 + jw / 2 + k * spacing
        for h in holes:
            for z in (h[2] - jw, h[3]):
                B(bm, (h[0] - jw, h[1] + jw), (yb, yt), (z, z + jw), m_joist)
    else:
        k = 0
        z = z0 + jw / 2
        while z <= z1 - jw / 2 + 1e-6:
            for p, q in _cuts(x0, x1, [(h[0] - jw, h[1] + jw) for h in holes if h[2] - jw <= z <= h[3] + jw]):
                B(bm, (p, q), (yb, yt), (z - jw / 2, z + jw / 2), m_joist)
            k += 1
            z = z0 + jw / 2 + k * spacing
        for h in holes:
            for x in (h[0] - jw, h[1]):
                B(bm, (x, x + jw), (yb, yt), (h[2] - jw, h[3] + jw), m_joist)


def _cuts(a, b, holes):
    """[a, b] less the hole intervals, as pieces."""
    out = [(a, b)]
    for h0, h1 in holes:
        nxt = []
        for p, q in out:
            if q <= h0 or p >= h1:
                nxt.append((p, q))
                continue
            if p < h0:
                nxt.append((p, h0))
            if q > h1:
                nxt.append((h1, q))
        out = nxt
    return [(p, q) for p, q in out if q - p > 0.01]


# --------------------------------------------------------------------------- brick and stone laid piece by piece
def brick_faces(bm, x0, x1, y0, y1, z0, z1, m_brick, m_mortar, faces=("x0", "x1", "z0", "z1", "top"), seed=0,
                course=0.075, brick=0.25, proud=0.008, mats=None):
    """A small brick mass (a chimney stack, a garden wall, a pier): a mortar core and, on each named face, every
    brick's face laid in running bond, proud of the core like a real wall's joints are recessed. mats: brick
    materials to pick from per brick (several firings)."""
    rng = random.Random(seed)
    pick = mats or [m_brick]
    B(bm, (x0, x1), (y0, y1), (z0, z1), m_mortar)
    n = max(1, round((y1 - y0) / course))
    ch = (y1 - y0) / n
    for c in range(n):
        ya, yb = y0 + c * ch + 0.005, y0 + (c + 1) * ch - 0.005
        off = (brick / 2) * (c % 2)
        for f in faces:
            if f == "top":
                continue
            if f in ("z0", "z1"):
                a, b_ = x0, x1
            else:
                a, b_ = z0, z1
            x = a - off
            while x < b_ - 0.01:
                p, q = max(a, x) + 0.005, min(b_, x + brick) - 0.005
                if q - p > 0.03:
                    m = pick[rng.randrange(len(pick))]
                    if f == "z1":
                        B(bm, (p, q), (ya, yb), (z1, z1 + proud), m)
                    elif f == "z0":
                        B(bm, (p, q), (ya, yb), (z0 - proud, z0), m)
                    elif f == "x1":
                        B(bm, (x1, x1 + proud), (ya, yb), (p, q), m)
                    else:
                        B(bm, (x0 - proud, x0), (ya, yb), (p, q), m)
                x += brick


def ashlar(bm, x0, x1, y0, y1, zf, depth, openings, m_stone, m_joint, course=0.33, block=1.0, seed=0, joint=0.006,
           rustic=0.0):
    """A dressed stone face from x0 to x1, y0 to y1, its face at zf and `depth` thick: courses of blocks near
    `block` long, joints broken course to course, cut round openings [x0, x1, y0, y1]. rustic sets each block's
    face back by that much at its edges (a rusticated base reads as one block per stone)."""
    rng = random.Random(seed)
    n = max(1, round((y1 - y0) / course))
    ch = (y1 - y0) / n
    for c in range(n):
        ya, yb = y0 + c * ch, y0 + (c + 1) * ch
        over = [o for o in openings if o[2] < yb - 1e-6 and o[3] > ya + 1e-6]
        cuts = [(o[0], o[1]) for o in over]
        for o in over:                                  # a course the opening's sill or head crosses: a cut stone
            for a, b in ((ya, o[2]), (o[3], yb)):       # fills the course under or over it
                if b - a > 0.01:
                    B(bm, (o[0] + joint / 2, o[1] - joint / 2), (a + joint / 2, b - joint / 2), (zf - depth + 0.01, zf),
                      m_stone)
        for p, q in _cuts(x0, x1, cuts):
            B(bm, (p, q), (ya, yb), (zf - depth, zf - 0.004), m_joint)       # the bed behind the course's joints
            k = max(1, round((q - p) / block))
            edges = [p + (q - p) * i / k for i in range(k + 1)]
            if k > 1:                                   # break the joints: shift the inner ones by up to a third
                sh = (block / 3) * (1 if c % 2 else -1) * (0.6 + 0.4 * rng.random())
                edges = [edges[0]] + [e + sh for e in edges[1:-1]] + [edges[-1]]
            for a, b in zip(edges, edges[1:]):
                if b - a < 0.05:
                    continue
                aa, bb = a + joint / 2, b - joint / 2
                if rustic:
                    B(bm, (aa, bb), (ya + joint / 2, yb - joint / 2), (zf - depth + 0.01, zf - rustic), m_stone)
                    B(bm, (aa + rustic, bb - rustic), (ya + joint / 2 + rustic, yb - joint / 2 - rustic), (zf - rustic, zf), m_stone)
                else:
                    B(bm, (aa, bb), (ya + joint / 2, yb - joint / 2), (zf - depth + 0.01, zf), m_stone)


# --------------------------------------------------------------------------- trim
def cornice(bm, x0, x1, y, out, m, m_bracket=None, brackets=0.0, fascia=0.35, crown=0.18, z=0.0, ends=True):
    """A bracketed cornice along x0..x1 on a wall face at z: a fascia from y up, a crown `out` proud on top, and
    scroll brackets every `brackets` m under it."""
    B(bm, (x0, x1), (y, y + fascia), (z, z + 0.06), m)
    B(bm, (x0 - (out if ends else 0), x1 + (out if ends else 0)), (y + fascia, y + fascia + crown), (z, z + out), m)
    B(bm, (x0 - (out if ends else 0) - 0.02, x1 + (out if ends else 0) + 0.02), (y + fascia + crown, y + fascia + crown + 0.04),
      (z, z + out + 0.03), m)
    B(bm, (x0, x1), (y + fascia - 0.05, y + fascia), (z, z + out * 0.6), m)                 # the bed moulding
    if brackets and m_bracket:
        n = max(2, round((x1 - x0) / brackets) + 1)
        for i in range(n):
            x = x0 + 0.08 + (x1 - x0 - 0.16) * i / (n - 1)
            pts = [(0, 0), (out * 0.95, 0), (out * 0.95, -0.08), (out * 0.45, -0.16), (0.06, -fascia * 0.9), (0, -fascia * 0.9)]
            prism(bm, pts, -0.05, 0.05, m_bracket, f=lambda u, v, w, x=x: (x + w, y + fascia + v, z + u))


def column(bm, base, h, r, m, cap=0.06, plinth=0.08):
    """A round column on a square plinth with a moulded base and capital."""
    x, y, z = base
    B(bm, (x - r * 1.5, x + r * 1.5), (y, y + plinth), (z - r * 1.5, z + r * 1.5), m)
    Lathe(bm, [(r * 1.3, 0), (r * 1.25, 0.04), (r * 1.05, 0.07), (r, 0.1), (r * 0.9, h - cap - plinth - 0.1),
               (r * 1.0, h - cap - plinth - 0.05), (r * 1.25, h - cap - plinth), (r * 1.25, h - plinth)],
          (x, y + plinth, z), m, segs=16)
    B(bm, (x - r * 1.45, x + r * 1.45), (y + h - cap * 0.6, y + h), (z - r * 1.45, z + r * 1.45), m)


def corrugated(bm, x0, x1, y0, y1, z, m, pitch=0.076, amp=0.012, axis="y", face=1):
    """A corrugated sheet in the plane z (ridges running along `axis`, waves across the other), `amp` deep."""
    if axis == "y":
        n = max(2, round((x1 - x0) / (pitch / 2)))
        xs = [x0 + (x1 - x0) * i / n for i in range(n + 1)]
        prev = None
        for i, x in enumerate(xs):
            zz = z + face * amp * (i % 2)
            cur = (bm.verts.new(V((x, y0, zz))), bm.verts.new(V((x, y1, zz))))
            if prev:
                f = bm.faces.new((prev[0], cur[0], cur[1], prev[1]))
                f.material_index = _M[m]
            prev = cur
    else:
        n = max(2, round((y1 - y0) / (pitch / 2)))
        ys = [y0 + (y1 - y0) * i / n for i in range(n + 1)]
        prev = None
        for i, y in enumerate(ys):
            zz = z + face * amp * (i % 2)
            cur = (bm.verts.new(V((x0, y, zz))), bm.verts.new(V((x1, y, zz))))
            if prev:
                f = bm.faces.new((prev[0], prev[1], cur[1], cur[0]))
                f.material_index = _M[m]
            prev = cur


# --------------------------------------------------------------------------- rooms
def partition(bm, along, c, a0, a1, y0, y1, doors=(), m="plaster", m_trim="frame", t=0.12, door_h=2.1):
    """A lath-and-plaster partition on studs, t thick: along "x" at z = c, or along "z" at x = c, from a0 to a1 and
    from y0 up to y1, with a doorway at each (d0, d1): a header over it and a casing round it on both faces."""
    h = t / 2

    def box_(p0, p1, ya, yb, hw, m_):
        if along == "x":
            B(bm, (p0, p1), (ya, yb), (c - hw, c + hw), m_)
        else:
            B(bm, (c - hw, c + hw), (ya, yb), (p0, p1), m_)
    lo, hi = sorted((a0, a1))
    cuts = sorted(tuple(sorted(d)) for d in doors)
    edges = [lo] + [v for d in cuts for v in d] + [hi]
    for k in range(0, len(edges), 2):
        if edges[k + 1] - edges[k] > 0.005:
            box_(edges[k], edges[k + 1], y0, y1, h, m)
    cw, proud = 0.07, h + 0.012
    for d0, d1 in cuts:
        box_(d0, d1, y0 + door_h, y1, h, m)
        box_(d0 - cw, d0 + 0.005, y0, y0 + door_h + cw, proud, m_trim)       # the casing's jambs, just into the
        box_(d1 - 0.005, d1 + cw, y0, y0 + door_h + cw, proud, m_trim)       # opening so no face lies on the wall's
        box_(d0 + 0.005, d1 - 0.005, y0 + door_h - 0.005, y0 + door_h + cw, proud, m_trim)   # and its head
