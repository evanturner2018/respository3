"""Layer 2, service routing: mains and branches, so every fixture has its own supply, drain or circuit that connects
back through shared mains to where the service enters the place.

Mains ("mains" in the data) are polylines, listed upstream first:
  path            points, in the place's frame
  from            tees off an earlier main (the route runs square from the tee to the path's first point)
  to              ends on an earlier main ("straight" or square, "first" axis), e.g. a kitchen drain into the house drain
  start / end     begins or ends at a record's port ({"row", "n", "port"}): a heater's outlet, a meter's inlet
  at              a receptor: a fixture's own inlet that other runs end over (a floor sink's rim)
  axis            the way it runs, "x", "z" or "y" (vertical: a stack, a riser, a panel's bus)
  draw: false     traced but not modelled (a panel's bus)
Branches ("branches") run from a main to one port of each record of a row: one branch per fixture, never shared.
A supply branch leaves its main square to the run "level", then goes to the port; a drain ("drain": true) runs the
other way, from the fixture's port down to its main.
"""
from .geom import add, nearest_on, r4, square_route
from .model import Rec

PERP = {"x": "z", "z": "x"}


def od_m(run):
    """A pipe's outside diameter in metres from its nominal size: copper tube is 1/8 in over, EMT and PVC more,
    iron pipe about 0.3-0.4 in over."""
    n, m = run["size_in"], ("emt" if run["service"] == "power" else run.get("material", "copper"))
    return (n + {"copper": 0.125, "pvc": 0.4, "emt": 0.2}.get(m, 0.3 if n < 4 else 0.4)) * 0.0254


def main_point(main, near, axis=None):
    """Where a branch tees off a main (see geom.nearest_on)."""
    return nearest_on(main["path"], near, axis or main.get("axis", "z"))


def anchor(place, ref):
    """A record's port named by {"row", "n", "port"}."""
    rec = place.by_row[ref["row"]][ref.get("n", 0)]
    return place.port(rec, ref["port"]), rec


def route(place):
    """Builds place.runs from the data's mains and branches."""
    mains = {}
    for m in place.data.get("mains", []):
        path = [list(p) for p in m.get("path", [])]
        run = dict(m, kind="main")
        if "at" in m:   # a receptor: a fixture's own inlet (floor sink rim, interceptor, heater outlet)
            pt, rec = anchor(place, m["at"])
            rise = m.get("rise", [0, 0.05, 0])
            path = [pt, add(pt, rise)] + path
            run.update(kind="receptor", axis="y", serves=rec.id)
        if "start" in m:
            pt, rec = anchor(place, m["start"])
            path = [pt] + (path or [add(pt, m.get("rise", [0, 0.05, 0]))])
            run.setdefault("serves", rec.id)
        if "end" in m:
            pt, _ = anchor(place, m["end"])
            path = path + [pt]
        if m.get("from"):
            parent = known(mains, m["from"], m["id"])
            tee = main_point(parent, path[0])
            path = square_route(tee, path[0], None, PERP.get(parent.get("axis", "z"), "x"))[:-1] + path
        if m.get("to"):
            parent = known(mains, m["to"], m["id"])
            tee = main_point(parent, path[-1])
            path = path + ([tee] if m.get("straight") else square_route(path[-1], tee, None, m.get("first", "x"))[1:])
        run["path"] = path
        mains[m["id"]] = run
        place.runs.append(run)
    for b in place.data.get("branches", []):
        main = known(mains, b["main"], b["id"])
        for rec in place.rows_recs(b["to"]):
            place.runs.append(branch(place, b, main, rec))
    for r in place.runs:
        r["part"] = "run_" + r["id"].replace(place.pid + "/", "").replace("/", "_").replace(".", "_")
        r["path"] = [r4(p) for p in r["path"]]
        r["od_m"] = round(od_m(r), 4)


def known(mains, mid, user):
    if mid not in mains:
        raise SystemExit(f"{user}: main '{mid}' isn't defined above it (list mains upstream first)")
    return mains[mid]


def branch(place, b, main, rec):
    """One fixture's own branch: from its main to the port (supply), or from the port to its main (drain)."""
    end = place.port(rec, b["port"])
    axis = main.get("axis", "z")
    level = b.get("level")
    tee = main_point(main, [end[0], end[1] if level is None else level, end[2]])
    if b.get("drain"):   # waste falls from the fixture to the main: the path runs fixture -> main
        first = b.get("first", axis if axis in ("x", "z") else "z")
        path = square_route(end, tee, tee[1] if level is None else level, first)
    else:
        first = b.get("first", PERP.get(axis, "x"))
        path = square_route(tee, end, level, first)
    return dict(id=f"{rec.id}/{b['id']}", kind="branch", service=b["service"], size_in=b["size_in"],
                material=b.get("material", main.get("material")), path=[r4(p) for p in path],
                main=main["id"], serves=rec.id, end=b.get("end", "stop"), drain=bool(b.get("drain")),
                why=b.get("why", ""), source=b.get("source", ""), row=b["id"])


def run_records(place):
    """Every drawn run becomes a locked record of the place's runs kit (built by tools/build_runs_kit.py). A place
    without a "runs_kit" is laid out, routed and traced, with no pipe models yet."""
    if not place.data["place"].get("runs_kit"):
        return
    for run in place.runs:
        if run["kind"] == "receptor" or run.get("draw") is False:
            continue
        row_id = run["row"] if run["kind"] == "branch" else run["id"]
        rec = Rec(f"{place.pid}/{run['id']}" if run["kind"] == "main" else run["id"], place.data["place"]["runs_kit"],
                  run["part"], [0, 0, 0], [0, 0, 0, 1], row_id, run.get("serves", run.get("from") or "place"),
                  why=run.get("why", ""), locked=True)
        rec.run = run
        place.recs.append(rec)
        place.by_row.setdefault(row_id, []).append(rec)


def seat_run_records(place):
    """Run records sit where their built part's pivot is; a run the kit hasn't built yet fails the build."""
    if not place.data["place"].get("runs_kit"):
        return
    try:
        built = place.kit(place.data["place"]["runs_kit"])
    except FileNotFoundError:
        built = {}
    for r in place.recs:
        if hasattr(r, "run"):
            e = built.get(r.part)
            if e is None:
                place.fail.append(f"run part {r.part} isn't built yet: run tools/build_runs_kit.py {place.pid}")
                r.gone = True
            else:
                r.p = e.get("pivot_at", [0, 0, 0])
