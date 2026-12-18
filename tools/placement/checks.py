"""Layer 4, checks: the rules a place must keep, from codes and standards. Each returns lines; a broken rule goes to
place.fail (the build exits non-zero), a kept one to the notes that records.json carries.

From the data's "checks":
  clear       keep-clear zones (rect [x0, z0, x1, z1], optional y [y0, y1], allow: rows that may be there); flush
              parts (covers, grates: meta "flush") never block one
  apart       two sets of rows at least `min` apart in plan (hydrant and café tables): box to box, or with
              "centres" from the parts' origins (a pole's foot, a tree pit's middle), where codes measure from
              a trunk or a pole
  within      each record of rows `a` at most `max` from the nearest of rows `b` (port_a / port_b to measure from ports)
  run_length  a branch's pipe at most `max` long ("from_source": counting the mains back to their source)
  separate    runs of `a` kept clear of runs of `b` (water lines from sewers): at least `min` between their outsides
              in plan, or, where closer (crossing or alongside), at least `cross` between them in height, with "above"
              (a or b) on top (mains by id, branches by their row)
Always:
  clash       no pipe passes through another (runs joined by a tee, or bundled from one main, may touch)
  tees        every branch starts on its own main and ends at its fixture's port
  services    (graph.py) every service port is fed once, and every main traces back to a source
"""
import math

from .geom import along, closest, seg_dist
from .model import listify
from .services import main_point


def run(place):
    notes = []
    cd = place.data.get("checks", {})
    live = place.live()
    for fn in (clear, apart, within, run_length, separate):
        for k in cd.get(fn.__name__, []):
            fn(place, k, live, notes)
    clash(place, notes)
    tees(place, notes)
    return notes


def put(place, notes, ok, line):
    (notes if ok else place.fail).append(line)


def clear(place, z, live, notes):
    x0, z0, x1, z1 = z["rect"]
    y0, y1 = z.get("y", [-99, 99])
    allow = set(z.get("allow", []))
    hits = []
    for r in live:
        if r.row in allow or r.locked or place.meta(r.part).get("structure") or place.meta(r.part).get("flush"):
            continue                                  # a flush cover is walked over, so it blocks nothing
        lo, hi = place.aabb(r)
        if lo[0] < x1 and hi[0] > x0 and lo[2] < z1 and hi[2] > z0 and lo[1] < y1 and hi[1] > y0:
            hits.append(r.id)
    put(place, notes, not hits,
        f"clear zone {z['id']} ({z['why']}): " + (f"blocked by {', '.join(hits[:5])}" if hits else "clear"))


def foot(place, r):
    """Where a record stands in plan: its part's origin (a pole's foot), else its pivot (a pit's middle)."""
    return place.world(r, place.meta(r.part).get("origin", [0, 0, 0]))


def apart(place, k, live, notes):
    a = [r for r in live if r.row in listify(k["a"])]
    b = [r for r in live if r.row in listify(k["b"])]
    if k.get("centres"):
        def dist(r, s):
            p, q = foot(place, r), foot(place, s)
            return math.hypot(p[0] - q[0], p[2] - q[2])
    else:
        dist = place.gap
    worst = min((dist(r, s), r.id, s.id) for r in a for s in b if r is not s) if a and b else None
    if worst is None:
        notes.append(f"apart {k['id']}: nothing to compare")
        return
    put(place, notes, worst[0] >= k["min"] - 1e-6,
        f"apart {k['id']} ({k['why']}): closest {worst[0]:.2f} m between {worst[1]} and {worst[2]}"
        + (" (centre to centre)" if k.get("centres") else "") + f", needs {k['min']} m")


def within(place, k, live, notes):
    a = [r for r in live if r.row in listify(k["a"])]
    b = [r for r in live if r.row in listify(k["b"])]
    for r in a:
        pa = place.port(r, k["port_a"]) if k.get("port_a") else r.p
        d = min(math.hypot(pa[0] - (place.port(s, k["port_b"]) if k.get("port_b") else s.p)[0],
                           pa[2] - (place.port(s, k["port_b"]) if k.get("port_b") else s.p)[2]) for s in b)
        put(place, notes, d <= k["max"] + 1e-6, f"within {k['id']} ({k['why']}): {r.id} is {d:.2f} m away, limit {k['max']} m")


def run_length(place, k, live, notes):
    mains = {r["id"]: r for r in place.runs if r["kind"] != "branch"}
    for run_ in [r for r in place.runs if r.get("row") == k["branch"]]:
        L = sum(math.dist(a, b) for a, b in zip(run_["path"], run_["path"][1:]))
        if k.get("from_source"):   # count the mains back to their source (the heater) too
            m, at = mains[run_["main"]], run_["path"][-1] if run_.get("drain") else run_["path"][0]
            while m is not None:
                L += along(m["path"], at)
                at, m = m["path"][0], mains.get(m.get("from"))
        put(place, notes, L <= k["max"], f"run {run_['id']} ({k['why']}): {L:.2f} m of pipe, limit {k['max']} m")


def separate(place, k, live, notes):
    def pick(key):
        ids = set(listify(k[key]))
        return [r for r in place.runs if r["kind"] != "receptor" and (r["row"] if r["kind"] == "branch" else r["id"]) in ids]

    def flat(p):
        return [p[0], 0.0, p[2]]

    def short(run_):
        return run_["id"].replace(place.pid + "/", "")

    above = k.get("above")
    near, far, bad = None, None, []
    for a in pick("a"):
        for b in pick("b"):
            half = (a["od_m"] + b["od_m"]) / 2
            for p, q in zip(a["path"], a["path"][1:]):
                for u, v in zip(b["path"], b["path"][1:]):
                    plan = seg_dist(flat(p), flat(q), flat(u), flat(v)) - half
                    if plan >= k["min"] - 1e-6:     # far enough apart in plan
                        if far is None or plan < far[0]:
                            far = (plan, short(a), short(b))
                        continue
                    pa, pb = closest(p, q, u, v)    # closer: they must clear each other in height
                    up = pa[1] - pb[1] if above == "a" else pb[1] - pa[1] if above == "b" else abs(pa[1] - pb[1])
                    gap = up - half
                    if near is None or gap < near[0]:
                        near = (gap, short(a), short(b))
                    if gap < k["cross"] - 1e-6:
                        bad.append(f"{short(a)} {'under' if up < 0 else f'only {gap:.2f} m from'} {short(b)}")
    if near is None and far is None:
        notes.append(f"separate {k['id']}: nothing to compare")
        return
    line = f"separate {k['id']} ({k['why']}): "
    if near:
        line += (f"where closer than {k['min']} m in plan, at least {near[0]:.2f} m apart in height ({near[1]} and "
                 f"{near[2]}), needs {k['cross']} m" + {"a": " (a above b)", "b": " (b above a)"}.get(above, "") + "; ")
    if far:
        line += f"elsewhere at least {far[0]:.2f} m apart in plan ({far[1]} and {far[2]})"
    put(place, notes, not bad, line.rstrip("; ") + (f": {len(bad)} too close: " + "; ".join(sorted(set(bad))[:6])
                                                   if bad else ""))


def related(a, b):
    """Runs allowed to touch: a branch and its main, a main and the one it tees from or drains to, and circuits or
    drains bundled off one main."""
    return (a.get("main") == b["id"] or b.get("main") == a["id"] or a.get("from") == b["id"] or
            b.get("from") == a["id"] or a.get("to") == b["id"] or b.get("to") == a["id"] or
            (a.get("main") and a.get("main") == b.get("main") and a["service"] in ("power", "drain")))


def joins(a, b):
    """A run whose end sits on another run is joined to it (a tee, a stack base)."""
    reach = (a["od_m"] + b["od_m"]) / 2
    return any(min(seg_dist(e, e, u, v) for u, v in zip(b["path"], b["path"][1:])) < reach
               for e in (a["path"][0], a["path"][-1]))


def clash(place, notes):
    """No two runs closer than half their summed outside diameters, unless related or joined."""
    drawn = [r for r in place.runs if r["kind"] != "receptor" and r.get("draw") is not False]
    found = []
    for i, a in enumerate(drawn):
        for b in drawn[i + 1:]:
            if related(a, b) or joins(a, b) or joins(b, a):
                continue
            gap = min(seg_dist(p, q, u, v) for p, q in zip(a["path"], a["path"][1:])
                      for u, v in zip(b["path"], b["path"][1:]))
            if gap < (a["od_m"] + b["od_m"]) / 2 - 0.002:
                found.append(f"{a['id'].replace(place.pid + '/', '')} x {b['id'].replace(place.pid + '/', '')}")
    put(place, notes, not found, f"no pipe passes through another ({len(drawn)} runs)" +
        (f": {len(found)} clash: " + "; ".join(found) if found else ""))


def tees(place, notes):
    mains = {r["id"]: r for r in place.runs if r["kind"] != "branch"}
    bad = []
    for run_ in place.runs:
        if run_["kind"] != "branch":
            continue
        tee = run_["path"][-1] if run_.get("drain") else run_["path"][0]
        if math.dist(main_point(mains[run_["main"]], tee), tee) > 1e-3:
            bad.append(run_["id"])
    n = sum(1 for r in place.runs if r["kind"] == "branch")
    put(place, notes, not bad, f"every one of {n} branches tees off its own main and ends at its fixture's port"
        + (f" (not: {bad})" if bad else ""))
