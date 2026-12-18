"""Small maths shared by the layers: seeded randomness, quaternions, points and square-cornered routes.

Axes are three.js's: metres, Y up. Quaternions are [x, y, z, w]. Nothing here knows about places or parts.
"""
import hashlib
import math
import random


def rng_for(*keys):
    """A random stream seeded from names (a place id, a row id, a record id), so a placement never depends on what
    was placed before it: editing one row doesn't reshuffle another."""
    return random.Random(int(hashlib.sha1("/".join(map(str, keys)).encode()).hexdigest()[:12], 16))


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz]


def qaxis(axis, deg):
    h = math.radians(deg) / 2
    s = math.sin(h)
    return [axis[0] * s, axis[1] * s, axis[2] * s, math.cos(h)]


def qrot(q, v):
    x, y, z, w = q
    vx, vy, vz = v
    tx, ty, tz = 2 * (y * vz - z * vy), 2 * (z * vx - x * vz), 2 * (x * vy - y * vx)
    return [vx + w * tx + (y * tz - z * ty), vy + w * ty + (z * tx - x * tz), vz + w * tz + (x * ty - y * tx)]


def yaw_q(deg):
    return qaxis((0, 1, 0), deg)


def add(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def r4(v):
    return [round(x, 4) for x in v]


def r6(q):
    return [round(v, 6) for v in q]


def length(path):
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def along(path, point):
    """Length of a polyline from its start to a point on it."""
    L = 0.0
    for a, b in zip(path, path[1:]):
        ab = math.dist(a, b)
        if ab and abs(math.dist(a, point) + math.dist(point, b) - ab) < 1e-4:
            return L + math.dist(a, point)
        L += ab
    return L


def nearest_on(path, near, axis="z"):
    """Where something meets a polyline: the nearest point in plan on a horizontal line ("x" or "z"), the nearest
    in height on a vertical one ("y": a stack, a riser, a panel's bus)."""
    w = (0.0, 1.0, 0.0) if axis == "y" else (1.0, 0.0, 1.0)
    best, bd = None, 1e9
    for a, b in zip(path, path[1:]):
        ab = [b[i] - a[i] for i in range(3)]
        den = sum(w[i] * ab[i] * ab[i] for i in range(3))
        if den < 1e-9:   # the segment runs across the metric (a riser on a horizontal line): plain 3D
            den, ww = sum(c * c for c in ab) or 1e-9, (1, 1, 1)
        else:
            ww = w
        t = max(0.0, min(1.0, sum(ww[i] * (near[i] - a[i]) * ab[i] for i in range(3)) / den))
        p = [a[i] + ab[i] * t for i in range(3)]
        d = math.sqrt(sum(w[i] * (p[i] - near[i]) ** 2 for i in range(3))) + 1e-3 * math.dist(p, near)
        if d < bd - 1e-9:
            best, bd = p, d
    return best


def on_path(path, p, tol=1e-3):
    """True if p lies on the polyline (within tol, in 3D)."""
    for a, b in zip(path, path[1:]):
        ab = [b[i] - a[i] for i in range(3)]
        L2 = sum(c * c for c in ab)
        t = 0.0 if L2 < 1e-12 else max(0.0, min(1.0, sum((p[i] - a[i]) * ab[i] for i in range(3)) / L2))
        if math.dist([a[i] + ab[i] * t for i in range(3)], p) <= tol:
            return True
    return False


def square_route(a, b, level, first):
    """A square-cornered route from a to b, as pipes and conduit run: to the run level, along `first` (x or z),
    along the other axis, then to b. Repeated points and points in the middle of a straight run are dropped."""
    y = a[1] if level is None else level
    pts = [list(a), [a[0], y, a[2]]]
    if first == "x":
        pts += [[b[0], y, a[2]], [b[0], y, b[2]]]
    else:
        pts += [[a[0], y, b[2]], [b[0], y, b[2]]]
    pts.append(list(b))
    out = [pts[0]]
    for p in pts[1:]:
        if math.dist(p, out[-1]) > 1e-4:
            out.append(p)
    tidy = [out[0]]
    for i in range(1, len(out) - 1):
        u = [out[i][k] - tidy[-1][k] for k in range(3)]
        v = [out[i + 1][k] - out[i][k] for k in range(3)]
        cross = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
        if max(abs(c) for c in cross) > 1e-6:
            tidy.append(out[i])
    tidy.append(out[-1])
    return tidy


def seg_dist(p1, q1, p2, q2):
    """Shortest distance between two 3D segments."""
    return math.dist(*closest(p1, q1, p2, q2))


def closest(p1, q1, p2, q2):
    """The nearest points of two 3D segments, one on each."""
    d1 = [q1[i] - p1[i] for i in range(3)]
    d2 = [q2[i] - p2[i] for i in range(3)]
    r = [p1[i] - p2[i] for i in range(3)]
    a = sum(c * c for c in d1)
    e = sum(c * c for c in d2)
    f = sum(d2[i] * r[i] for i in range(3))
    if a < 1e-12 and e < 1e-12:
        return list(p1), list(p2)
    if a < 1e-12:
        s, t = 0.0, max(0.0, min(1.0, f / e))
    else:
        c = sum(d1[i] * r[i] for i in range(3))
        if e < 1e-12:
            s, t = max(0.0, min(1.0, -c / a)), 0.0
        else:
            b = sum(d1[i] * d2[i] for i in range(3))
            den = a * e - b * b
            s = max(0.0, min(1.0, (b * f - c * e) / den)) if den > 1e-12 else 0.0
            t = (b * s + f) / e
            if t < 0:
                s, t = max(0.0, min(1.0, -c / a)), 0.0
            elif t > 1:
                s, t = max(0.0, min(1.0, (b - c) / a)), 1.0
    return [p1[i] + d1[i] * s for i in range(3)], [p2[i] + d2[i] * t for i in range(3)]
