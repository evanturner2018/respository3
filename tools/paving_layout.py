"""Paving layout for walks and corners, from tools/data/paving.json. Pure Python (no bpy), metres.

A walk is a composite (DESIGN.md §9 Composite parts): a flag and a curb stone plus the rules that lay them, never a
list of pieces.
  walk(...)            a straight walk's flags: each building's frontage divided into flags as close to 5 ft as
                       possible, the walk's width the same way, the flags cut round openings (tree pits, cellar doors)
  curb_run(...)        a straight curb's stones, from one curb return's tangent point to the next
  arc_stones(...)      a curb return's curved stones
  corner(...)          a corner quadrant's own pour: flags scored from the return's tangent lines, one round the
                       return's centre, and a cast ramp for each crosswalk, the return split between them
  frontage_ends(...)   where buildings' frontages end along a street, from a place's wall runs
  check_*(...)         prove the pieces cover what they pave and keep the recipe's sizes (run this file to see them)
Coordinates are a builder's: walk() takes u along the walk and v across it (building line to curb); corner() takes
the street kit's café corner frame (x east, z south). Ids: <name>/f<row>-<col>[a-h] a flag (a letter for each piece
of a cut one), <name>/k<n> a curb stone, <name>/ramp<n> a ramp.
"""
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def load():
    return json.load(open(os.path.join(HERE, "data", "paving.json")))


def divide(a, b, nominal):
    """a..b cut into the fewest equal pieces closest to nominal long: a frontage divided by five (feet)."""
    n = max(1, round((b - a) / nominal))
    return [a + (b - a) * i / n for i in range(n + 1)]


def frontage_lines(a, b, ends, shortest, fixed=()):
    """The joints across a walk a..b that its flags are divided between: where buildings' frontages end (ends), so
    the stretches between and beyond them are frontages too, and where openings end along it (fixed), so no flag is
    cut to a sliver at an opening's end. A stretch shorter than `shortest` joins the one beside it; fixed lines
    always stay, and a frontage's end closer than `shortest` to one gives way to it."""
    fixed = {x for x in fixed if a + 1e-6 < x < b - 1e-6}
    ends = {x for x in ends if a + 1e-6 < x < b - 1e-6 and all(abs(x - f) >= shortest for f in fixed)}
    out = [a]
    for x in sorted(ends | fixed):
        if x in fixed or x - out[-1] >= shortest:
            out.append(x)
    if len(out) > 1 and b - out[-1] < shortest and out[-1] not in fixed:
        out.pop()
    return out + [b]


def frontage_ends(place, along, line, tol=0.5):
    """Where buildings' frontages end along a building line (axis `along`: 0 x, 2 z; the line at `line` on the other
    axis), from a place's wall runs (tools/placement rows with a run): a run of front bays is a row of buildings,
    one to a bay; any other run along the line is one building's wall."""
    bays = {b["id"]: b["width_mm"] / 1000 for b in json.load(open(os.path.join(HERE, "data", "masonry.json")))["bays"]}
    other = 2 - along
    ends = set()
    for layer in place["layers"]:
        for r in layer["rows"]:
            run = r.get("run")
            if not run:
                continue
            a, b = run["from"], run["to"]
            if abs(a[other] - line) > tol or abs(b[other] - line) > tol or abs(b[along] - a[along]) < 1e-6:
                continue
            ends.update((a[along], b[along]))
            names = [p["part"] if isinstance(p, dict) else p for p in run["parts"]]
            if all(n.startswith("front_") for n in names):
                step, x = math.copysign(1, b[along] - a[along]), a[along]
                for n in names:
                    x += step * bays[n]
                    ends.add(round(x, 6))
    return sorted(ends)


def minus(r, h):
    """Rectangle r minus rectangle h (u0, u1, v0, v1): what is left, as rectangles: the strips either side of the
    hole along u (the full width of r), then the pieces before and after it along v."""
    u0, u1, v0, v1 = r
    a, b, c, d = h
    if a >= u1 - 1e-9 or b <= u0 + 1e-9 or c >= v1 - 1e-9 or d <= v0 + 1e-9:
        return [r]
    out = []
    if a > u0 + 1e-9:
        out.append((u0, a, v0, v1))
    if b < u1 - 1e-9:
        out.append((b, u1, v0, v1))
    m0, m1 = max(u0, a), min(u1, b)
    if c > v0 + 1e-9:
        out.append((m0, m1, v0, c))
    if d < v1 - 1e-9:
        out.append((m0, m1, d, v1))
    return out


def walk(spec, u0, u1, v0, v1, ends=(), holes=(), name="walk"):
    """A straight walk's flags: u0..u1 along it, v0..v1 across it (building line to curb back). ends: where
    buildings' frontages end along it; holes: openings (u0, u1, v0, v1) the flags are cut round, their ends along
    the walk joints like a frontage's (openings off the walk are left out)."""
    f = spec["flag"]
    holes = [h for h in holes if h[0] < u1 and h[1] > u0 and h[2] < v1 and h[3] > v0]
    lines = frontage_lines(u0, u1, ends, f["min_frontage_m"], fixed=[x for h in holes for x in h[:2]])
    us = [u0]
    for a, b in zip(lines, lines[1:]):
        us += divide(a, b, f["nominal_m"])[1:]
    vs = divide(v0, v1, f["nominal_m"])
    flags, dropped = [], []
    for i, (a, b) in enumerate(zip(us, us[1:])):
        for k, (c, d) in enumerate(zip(vs, vs[1:])):
            cell = (a, b, c, d)
            pieces = [cell]
            for h in holes:
                pieces = [q for p in pieces for q in minus(p, h)]
            cut = pieces != [cell]
            for j, p in enumerate(pieces):
                piece = dict(id=f"{name}/f{k}-{i}" + (chr(97 + j) if cut else ""), row=k, col=i, rect=p, cell=cell,
                             cut=cut)
                (dropped if min(p[1] - p[0], p[3] - p[2]) < f["min_cut_m"] else flags).append(piece)
    return dict(name=name, area=(u0, u1, v0, v1), lines=lines,
                frontages=[x for x in lines if x in (u0, u1) or not any(x in h[:2] for h in holes)],
                us=us, vs=vs, holes=holes, flags=flags, dropped=dropped)


def curb_run(spec, a, b, name="curb"):
    """A straight curb a..b in stones of the longest length, with one closer in the middle, or two equal stones
    there if a closer would be under the shortest length. Each stone spans joint centre to joint centre."""
    lo, hi = spec["curb"]["straight_m"]
    length = b - a
    n = int(length / hi + 1e-9)
    rest = length - n * hi
    if n == 0:
        mid = [length]
    elif rest < 1e-6:
        mid = []
    elif rest >= lo - 1e-9:
        mid = [rest]
    else:
        n -= 1
        mid = [(hi + rest) / 2] * 2
    sizes = [hi] * (n // 2) + mid + [hi] * (n - n // 2)
    stones, x = [], a
    for j, s in enumerate(sizes):
        stones.append(dict(id=f"{name}/k{j}", a=x, b=x + s, length=s))
        x += s
    return dict(name=name, run=(a, b), stones=stones)


def arc_stones(spec, radius, a0, a1, name="return"):
    """A curb return from angle a0 to a1 (radians; its curb line `radius` from the centre) in the fewest equal
    curved stones no longer than the longest curved length."""
    lo, hi = spec["curb"]["curved_m"]
    length = radius * abs(a1 - a0)
    n = max(1, math.ceil(length / hi - 1e-9))
    return dict(name=name, radius=radius, stones=[
        dict(id=f"{name}/k{j}", a=a0 + (a1 - a0) * j / n, b=a0 + (a1 - a0) * (j + 1) / n, length=length / n)
        for j in range(n)])


# --------------------------------------------------------------------------- the corner quadrant
ARC_STEP = math.radians(2.5)      # arcs are polylines with a point every 2.5 degrees


def arc_angles(a0, a1):
    n = max(1, math.ceil(abs(a1 - a0) / ARC_STEP - 1e-9))
    return [a0 + (a1 - a0) * i / n for i in range(n + 1)]


def on_return(c, r, th):
    """A point r from the return's centre c at angle th: 0 toward the side street's curb (-x), 90 degrees toward the
    avenue's (+z)."""
    return (c[0] - r * math.cos(th), c[1] + r * math.sin(th))


def clip(poly, keep):
    """A convex polygon clipped to the half-plane keep(p) >= 0 (keep is affine)."""
    out = []
    for i, p in enumerate(poly):
        q = poly[(i + 1) % len(poly)]
        kp, kq = keep(p), keep(q)
        if kp >= 0:
            out.append(p)
        if (kp >= 0) != (kq >= 0):
            t = kp / (kp - kq)
            out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return [p for i, p in enumerate(out) if math.dist(p, out[i - 1]) > 1e-7]


def in_disk(poly, c, r):
    """A convex polygon clipped to the disk of radius r round c, the disk drawn on the arcs' 2.5 degree points."""
    pts = [on_return(c, r, th) for th in arc_angles(0, 2 * math.pi)][:-1]
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        # keep the side of the chord p-q that holds the centre
        nx, nz = q[1] - p[1], -(q[0] - p[0])
        s = 1 if nx * (c[0] - p[0]) + nz * (c[1] - p[1]) > 0 else -1
        poly = clip(poly, lambda t, p=p, nx=nx, nz=nz, s=s: s * (nx * (t[0] - p[0]) + nz * (t[1] - p[1])))
        if len(poly) < 3:
            return []
    return poly


def area(poly):
    return abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(poly, poly[1:] + poly[:1]))) / 2


def corner(spec, x0, x1, z0, z1, c, radius, ramp_run, split=math.pi / 4, name="corner"):
    """A corner quadrant's pour: x0..x1 (x0 the side street's curb line) by z0..z1 (z1 the avenue's), its curb
    return round c with `radius`; x1 may stop at the return's tangent point c.x (and z0 start at c.z), leaving the
    walk beyond it to the walk's own flags. The curb stones take the curb's width inside the curb line. Two cast ramps take
    the return's band from the curb back to ramp_run inside the curb line, one for each crosswalk, split at the angle
    `split` round the return (0 at the side street's tangent point; the diagonal by default); flags scored from the
    return's tangent lines (x = c.x, z = c.z) take the rest, near 5 ft each, and the one round the centre is cut to the
    ramps' top edge."""
    nom, w = spec["flag"]["nominal_m"], spec["curb"]["top_m"]
    inner = radius - ramp_run
    xs = divide(x0 + w, c[0], nom) + (divide(c[0], x1, nom)[1:] if x1 - c[0] > 1e-6 else [])
    zs = (divide(z0, c[1], nom) if c[1] - z0 > 1e-6 else [z0]) + divide(c[1], z1 - w, nom)[1:]
    flags = []
    for i, (a, b) in enumerate(zip(xs, xs[1:])):
        for k, (d, e) in enumerate(zip(zs, zs[1:])):
            cell = (a, b, d, e)
            poly = [(a, d), (b, d), (b, e), (a, e)]
            if b <= c[0] + 1e-9 and d >= c[1] - 1e-9:          # in the return's quadrant: only what the ramps leave
                poly = in_disk(poly, c, inner)
                if len(poly) < 3 or area(poly) < 1e-4:
                    continue
            flags.append(dict(id=f"{name}/f{k}-{i}", row=k, col=i, poly=poly, cell=cell,
                              cut=len(poly) != 4))
    ends = (0.0, split, math.pi / 2)
    ramps = [dict(id=f"{name}/ramp{j}", a=ends[j], b=ends[j + 1], r0=inner, r1=radius - w) for j in range(2)]
    stones = arc_stones(spec, radius, 0.0, math.pi / 2, name=name)["stones"]
    return dict(name=name, quadrant=(x0, x1, z0, z1), centre=c, radius=radius, ramp_run=ramp_run, xs=xs, zs=zs,
                flags=flags, ramps=ramps, stones=stones)


# --------------------------------------------------------------------------- checks
def _ft(m):
    return m / 0.3048


def check_walk(spec, lay):
    """Facts about a walk's layout; raises if its pieces don't cover it exactly or break the recipe."""
    u0, u1, v0, v1 = lay["area"]
    total = (u1 - u0) * (v1 - v0)
    pieces = sum((r[1] - r[0]) * (r[3] - r[2]) for r in (p["rect"] for p in lay["flags"] + lay["dropped"]))
    holes = [(max(a, u0), min(b, u1), max(c, v0), min(d, v1)) for a, b, c, d in lay["holes"]]
    holes = [h for h in holes if h[0] < h[1] and h[2] < h[3]]
    for i, h in enumerate(holes):
        for g in holes[i + 1:]:
            assert h[1] <= g[0] or g[1] <= h[0] or h[3] <= g[2] or g[3] <= h[2], f"{lay['name']}: openings overlap"
    opened = sum((h[1] - h[0]) * (h[3] - h[2]) for h in holes)
    assert abs(pieces + opened - total) < 1e-6 * max(1.0, total), (lay["name"], pieces, opened, total)
    whole = [p for p in lay["flags"] if not p["cut"]]
    along = [r[1] - r[0] for r in (p["rect"] for p in whole)]
    across = [b - a for a, b in zip(lay["vs"], lay["vs"][1:])]
    cut = [p for p in lay["flags"] if p["cut"]]
    thin = min((min(r[1] - r[0], r[3] - r[2]) for r in (p["rect"] for p in cut)), default=None)
    facts = [f"{len(lay['flags'])} flags, {len(cut)} of them cut round {len(holes)} openings; "
             f"{len(lay['frontages']) - 1} frontages, each divided into flags as close to 5 ft as possible",
             f"flags {_ft(min(along)):.2f} to {_ft(max(along)):.2f} ft along the walk, in {len(across)} rows of "
             f"{_ft(across[0]):.2f} ft" if whole else "no whole flags",
             f"the flags and openings cover the walk's {total:.2f} m2 exactly"]
    assert not lay["dropped"], f"{lay['name']}: cut pieces under {spec['flag']['min_cut_m']} m: move an opening " + \
        ", ".join(p["id"] for p in lay["dropped"])
    if thin is not None:
        facts.append(f"thinnest cut piece {thin * 1000:.0f} mm, at an opening's side (its ends are joints)")
    return facts


def check_curb(spec, run):
    lo, hi = spec["curb"]["straight_m"]
    a, b = run["run"]
    sizes = [s["length"] for s in run["stones"]]
    assert abs(sum(sizes) - (b - a)) < 1e-6, run["name"]
    assert all(lo - 1e-6 <= s <= hi + 1e-6 for s in sizes) or len(sizes) == 1, (run["name"], sizes)
    share = sum(s for s in sizes if abs(s - hi) < 1e-6) / (b - a)
    closers = [s for s in sizes if abs(s - hi) > 1e-6]
    # the rule's own promise: every other stone is a longest one, with one closer or two equal ones in the middle
    assert len(closers) <= 1 or (len(closers) == 2 and abs(closers[0] - closers[1]) < 1e-6), (run["name"], sizes)
    return [f"{len(sizes)} stones over {b - a:.2f} m: {sum(1 for s in sizes if abs(s - hi) < 1e-6)} of 12 ft, "
            f"{share:.0%} of the run in the longest length"
            + (f", closers {', '.join(f'{_ft(s):.1f} ft' for s in sizes if abs(s - hi) > 1e-6)}" if share < 1 else "")]


def check_corner(spec, lay):
    lo, hi = spec["curb"]["curved_m"]
    x0, x1, z0, z1 = lay["quadrant"]
    w = spec["curb"]["top_m"]
    c, rb = lay["centre"], lay["radius"] - w
    flat = sum(area(p["poly"]) for p in lay["flags"])
    band = sum(area([on_return(c, r["r0"], t) for t in arc_angles(r["a"], r["b"])] +
                    [on_return(c, r["r1"], t) for t in reversed(arc_angles(r["a"], r["b"]))]) for r in lay["ramps"])
    inside = (x1 - x0 - w) * (z1 - z0 - w) - rb * rb + area([c] + [on_return(c, rb, t) for t in arc_angles(0, math.pi / 2)])
    assert abs(flat + band - inside) < 1e-3 * inside, (lay["name"], flat, band, inside)
    for s in lay["stones"]:
        assert lo - 1e-6 <= s["length"] <= hi + 1e-6, (lay["name"], s)
    return [f"{len(lay['flags'])} flags and {len(lay['ramps'])} cast ramps cover the {inside:.2f} m2 inside the curb",
            f"{len(lay['stones'])} curved stones of {_ft(lay['stones'][0]['length']):.1f} ft round the "
            f"{_ft(lay['radius']):.0f} ft return"]


if __name__ == "__main__":
    spec = load()
    demo = walk(spec, 0.0, 30.0, 0.0, 4.1148, ends=[7.62, 15.24], holes=[(10.0, 13.05, 2.4, 3.92)], name="demo")
    for fact in check_walk(spec, demo) + check_curb(spec, curb_run(spec, -1.0, 30.0)):
        print("check:", fact)
