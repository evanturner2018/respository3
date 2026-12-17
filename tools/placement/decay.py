"""Layer 5, decay: the place's later states (DESIGN.md §8, §9: Damaged and Ruined are seeded states of the same
layout). Each event in the data's "decay" belongs to a state and runs in order on top of the state before it:

  select   which records: rows, parts, tags, id_prefix, and for runs services and materials
  chance   share of the selected records it hits, drawn per record from the record's id and the event's id
  do       "gone" | {"swap": {part: new part}} | {"fall": {radius, min, lie, tilt, into, y}} |
           {"turn": {yaw: [a, b], tilt: [a, b], shift, drop}}
  add      rows placed new in this state (debris, plants, water)
  sets     record state the game reads (e.g. {"power": false})
  looks    the kit looks the viewer shows from this state on
"""
import math

from .geom import qaxis, qmul, qrot, rng_for, yaw_q
from .rows import place_row


def states(place):
    """{state: [records]} for every state, and how many records each event hit."""
    first = place.states[0]
    out = {first: [r.copy() for r in place.recs]}
    cur = [r.copy() for r in place.recs]
    hits = {}
    for st in place.states[1:]:
        for ev in [e for e in place.data.get("decay", []) if e["state"] == st]:
            if "add" in ev:
                before = len(place.recs)
                for row in ev["add"]:
                    row.setdefault("layer", "decay")
                    place_row(place, row)
                for r in place.recs[before:]:
                    r.events = [ev["id"]]
                    cur.append(r.copy())
            if "do" in ev:
                hits[ev["id"]] = apply(place, cur, ev)
        out[st] = [r.copy() for r in cur]
    return out, hits


def selected(place, r, sel):
    rtags = set(place.meta(r.part).get("tags", []))
    run = getattr(r, "run", None)
    by_run = run is not None and (run.get("service") in sel.get("services", []) or
                                  run.get("material") in sel.get("materials", []))
    prefix = sel.get("id_prefix")
    return ((r.row in set(sel.get("rows", []))) or (r.part in set(sel.get("parts", []))) or
            (rtags & set(sel.get("tags", []))) or (prefix and r.id.startswith(prefix)) or by_run)


def apply(place, recs, ev):
    hit = 0
    sel = ev.get("select", {})
    for r in recs:
        if r.gone or not selected(place, r, sel):
            continue
        rng = rng_for(r.id, ev["id"])
        if rng.random() > ev.get("chance", 1):
            continue
        do = ev["do"]
        if do == "gone":
            r.gone = True
        elif "swap" in do:
            if r.part not in do["swap"]:
                continue
            swap(place, r, do["swap"][r.part])
        elif "fall" in do:
            fall(place, r, do["fall"], rng)
        elif "turn" in do:
            turn(place, r, do["turn"], rng)
        if "sets" in ev:
            r.state.update(ev["sets"])
        r.events.append(ev["id"])
        hit += 1
    return hit


def swap(place, r, part):
    """Another version of the part in the same place: place-frame parts sit at their own pivot_at; the rest keep the
    builder's origin (a tree's trunk, a pot, a hinge) where the old version had it, so versions stay registered."""
    if getattr(r, "fixed", False):
        r.p = list(place.meta(part)["pivot_at"])
    else:
        a = qrot(r.q, place.meta(r.part).get("origin", [0, 0, 0]))
        b = qrot(r.q, place.meta(part).get("origin", [0, 0, 0]))
        r.p = [r.p[0] + a[0] - b[0], r.p[1], r.p[2] + a[2] - b[2]]
    r.part, r.kit = part, place.kit_of(part)


def fall(place, r, f, rng):
    """Knocked over: lands within `radius` (or in a surface region `into`), lying down or tilted, on the floor."""
    ang = rng.uniform(0, 2 * math.pi)
    dist = rng.uniform(f.get("min", 0.0), f.get("radius", 0.5))
    x, z = r.p[0] + math.cos(ang) * dist, r.p[2] + math.sin(ang) * dist
    if "into" in f:   # into a surface region, e.g. the basin of a sink
        x0, z0, x1, z1, fy = f["into"]
        x, z = rng.uniform(x0, x1), rng.uniform(z0, z1)
    q = yaw_q(rng.uniform(0, 360))
    if f.get("lie"):
        q = qmul(q, qaxis((1, 0, 0) if rng.random() < 0.5 else (0, 0, 1), rng.choice([90, -90])))
    elif f.get("tilt"):
        q = qmul(q, qaxis((1, 0, 0), rng.uniform(-f["tilt"], f["tilt"])))
    r.q = q
    r.p = [x, 0, z]
    lo, _ = place.aabb(r)
    ground = f["into"][4] if "into" in f else (f["y"] if "y" in f else place.floor_y(x, z))
    r.p[1] += ground - lo[1]


def turn(place, r, t, rng):
    """Shoved: turned, tilted, shifted, and with "drop" set back down on the floor."""
    r.q = qmul(r.q, yaw_q(rng.uniform(*t.get("yaw", [0, 0]))))
    if t.get("tilt"):
        r.q = qmul(r.q, qaxis((1, 0, 0) if rng.random() < 0.5 else (0, 0, 1), rng.uniform(*t["tilt"])))
    if t.get("shift"):
        r.p = [r.p[0] + rng.uniform(-t["shift"], t["shift"]), r.p[1], r.p[2] + rng.uniform(-t["shift"], t["shift"])]
    if t.get("drop"):
        lo, _ = place.aabb(r)
        r.p[1] += place.floor_y(r.p[0], r.p[2]) - lo[1]
