"""Layer 1, placement rules: rows. A row places one kind of thing for one function and says what it serves and why.

Row kinds (one key each; see README.md for every option):
  fixed    parts modelled in the place's own frame (room shells, ground), set at their pivot_at
  at       fixed spots [x, y, z, yaw, tilt]
  line     repeated along a line (stools, cones, tree pits)
  run      different parts laid end to end along a line (a wall of masonry bays), once or storey over storey
  attach   offsets from each record of an earlier row (chairs round a table, soap by a hand sink), or on each floor
           of the parent's building, or on its roof
  on       packed on a named surface of each record of an earlier row (cups on a table, bottles on a shelf)
  scatter  loose on a floor area (debris, litter)

A row's records serve its "serves" (a need, such as "customers"), a record of another row ({"row": id, "n": i} or
{"row": id, "each": true}, resolved after every row so a row can serve one placed later), or, for attach and on, the
record they're attached to. Each row draws from its own seeded stream, so editing one row never moves another.
"""
import math

from .geom import add, qaxis, qmul, qrot, rng_for, yaw_q
from .model import Rec

KINDS = ("fixed", "at", "line", "run", "on", "attach", "scatter")


def place_layers(place):
    """Every row of every layer, in order, then each row's `serves` reference resolved."""
    for layer in place.data["layers"]:
        for row in layer["rows"]:
            row.setdefault("layer", layer["id"])
            place_row(place, row)
    resolve_serves(place)


def place_row(place, row):
    kind = next((k for k in KINDS if k in row), None)
    if kind is None:
        raise SystemExit(f"row {row.get('id')} has none of {', '.join(KINDS)}")
    KIND_FN[kind](place, row, rng_for(place.pid, row["id"]))


def resolve_serves(place):
    """Rows may serve rows placed later (an outlet before the oven it feeds)."""
    for r in place.recs:
        ref = getattr(r, "serves_ref", None)
        if ref:
            pool = place.by_row.get(ref["row"], [])
            if not pool:
                raise SystemExit(f"{r.id}: serves row '{ref['row']}', which placed nothing")
            r.serves = (pool[min(ref["i"], len(pool) - 1)] if ref.get("each") else pool[ref.get("n", 0)]).id


# --------------------------------------------------------------------------- records
def new(place, row, part, p, q, serves=None, n=None, s=1.0, rid=None):
    """One record of a row. Its id is positional: <served record id>/<row><n> under a parent, else
    <place>/<row>/<n>, so changing one row's count never renumbers another row's records."""
    n = len(place.by_row.get(row["id"], [])) if n is None else n
    rid = rid or (f"{serves.id}/{row['id']}{n:02d}" if serves is not None else f"{place.pid}/{row['id']}/{n:02d}")
    ref = None
    if serves is None and isinstance(row.get("serves"), dict):   # serves a record of another row (resolved last)
        ref = dict(row["serves"], i=n)
    r = Rec(rid, place.kit_of(part), part, p, q, row["id"],
            serves.id if serves else (None if ref else row.get("serves", "place")),
            row.get("scale", s), row.get("why", ""), bool(row.get("locked")))
    r.serves_ref = ref
    place.size(r.kit, part)   # fails early on unknown parts
    place.recs.append(r)
    place.by_row.setdefault(row["id"], []).append(r)
    return r


def install(place, row, part, p, q, floor=True):
    """Where a part goes: rows give the floor (or the face of the wall, with "wall": true) it belongs to.
    Wall-hung parts rise by their mount height; with "wall" the part comes forward by half its depth."""
    p = list(p)
    m = place.meta(part)
    if floor and "mount" in m:
        p[1] += m["mount"]
    if m.get("place_by") == "origin" and "origin" in m:   # the spot is the builder's origin (a pole's foot)
        o = qrot(q, m["origin"])
        p = [p[0] - o[0], p[1], p[2] - o[2]]
    if row.get("wall"):
        d = place.size(place.kit_of(part), part)[2] / 2
        f = qrot(q, [0, 0, 1])
        p = [p[0] + f[0] * d, p[1], p[2] + f[2] * d]
    return p


def pick_part(row, rng, parent=None):
    """A row's part: one name, or [[name, weight], ...] drawn from the row's stream. An attach row's part may be a map
    from the parent's part to its own ({"front_shop": "facade_a", ...}: a shopfront for each kind of bay)."""
    parts = row["part"]
    if isinstance(parts, dict):
        parts = parts[parent.part]
    if isinstance(parts, str):
        return parts
    total = sum(w for _, w in parts)
    x = rng.uniform(0, total)
    for name, w in parts:
        x -= w
        if x <= 0:
            return name
    return parts[-1][0]


def count(row, rng):
    c = row.get("count", 1)
    if isinstance(c, list):
        c = rng.randint(c[0], c[1])
    return sum(1 for _ in range(c) if rng.random() <= row.get("chance", 1))


# --------------------------------------------------------------------------- row kinds
def row_fixed(place, row, rng):
    """Parts modelled in the place's frame sit at their pivot_at."""
    for i, part in enumerate(row["fixed"]):
        pa = place.meta(part).get("pivot_at")
        if pa is None:
            raise SystemExit(f"{part} has no pivot_at: it isn't modelled in the place's frame")
        r = new(place, dict(row, locked=True), part, pa, [0, 0, 0, 1], n=i, rid=f"{place.pid}/{part}")
        r.fixed = True


def row_at(place, row, rng):
    for i, spot in enumerate(row["at"]):
        x, y, z, yaw, tilt = (spot + [0, 0])[:5]   # tilt: lean about the part's own x axis (a ladder)
        if rng.random() <= row.get("chance", 1):
            part = pick_part(row, rng)
            q = qmul(yaw_q(yaw), qaxis((1, 0, 0), tilt))
            new(place, row, part, install(place, row, part, [x, y, z], q), q, n=i)


def row_line(place, row, rng):
    ln = row["line"]
    a, b = ln["from"], ln["to"]
    dist = math.dist(a, b)
    n_all = ln.get("count") or int(dist / ln["pitch"] + 1e-6) + 1
    for i in range(n_all):
        t = i / (n_all - 1) if n_all > 1 else 0.5
        if "pitch" in ln and not ln.get("count"):
            t = i * ln["pitch"] / dist if dist else 0
        if i in ln.get("skip", []) or rng.random() > row.get("chance", 1):
            continue
        yaw = ln.get("yaw", 0) + rng.uniform(-1, 1) * ln.get("jitter", 0)
        part = pick_part(row, rng)
        q = yaw_q(yaw)
        new(place, row, part, install(place, row, part, [a[j] + (b[j] - a[j]) * t for j in range(3)], q), q, n=i)


def row_run(place, row, rng):
    """Parts laid end to end from `from` to `to`, each centred on its own width (its kit size x), all turned by `yaw`.
    The widths must add up to the run's length: a wall of bays has no gaps and no overlaps. A part may be
    {"part", "why", "storeys"}: one lot's front in a street wall, with its own reason and how many storeys its building
    has (attach rows with "up" stack the floors above on it). "up": {"step", "count"} lays the whole run count times,
    each step higher than the last: a blank wall several storeys tall."""
    rn = row["run"]
    a, b = rn["from"], rn["to"]
    length = math.dist(a, b)
    q = yaw_q(rn.get("yaw", 0))
    up = rn.get("up", {})
    n = 0
    for level in range(up.get("count", 1)):
        done = 0.0
        for item in rn["parts"]:
            part = item["part"] if isinstance(item, dict) else item
            w = place.size(place.kit_of(part), part)[0]
            t = (done + w / 2) / length
            own = dict(row, why=item["why"]) if isinstance(item, dict) and "why" in item else row
            p = [a[j] + (b[j] - a[j]) * t for j in range(3)]
            p[1] += level * up.get("step", 0)
            r = new(place, own, part, p, q, n=n)
            if isinstance(item, dict) and "storeys" in item:
                r.storeys = item["storeys"]
            n += 1
            done += w
    if abs(done - length) > 0.002:
        place.fail.append(f"run {row['id']}: its parts add up to {done:.3f} m, the run is {length:.3f} m")


def storey_rises(row, parent):
    """Heights above the parent at which an attach row's offsets repeat. With "up": {"step", "each"} the parent must
    say how many storeys its building has (a run part's "storeys"): "floor" is every floor above the ground storey,
    each step higher; "roof" is once, on the roof over the top floor."""
    up = row["attach"].get("up")
    if not up:
        return [0.0]
    n = getattr(parent, "storeys", None)
    if n is None:
        raise SystemExit(f"{row['id']}: {parent.id} doesn't say how many storeys its building has (a run part's storeys)")
    if up["each"] == "floor":
        return [k * up["step"] for k in range(n - 1)]
    if up["each"] == "roof":
        return [(n - 1) * up["step"]]
    raise SystemExit(f"{row['id']}: up.each is floor or roof, not {up['each']!r}")


def row_attach(place, row, rng):
    """Offsets [x, y, z, yaw] in each parent's frame, y from the parent's floor (not its mount); "up" stacks them on
    each floor of the parent's building, or on its roof (storey_rises)."""
    at = row["attach"]
    for parent in place.rows_recs(at["to"]):
        if isinstance(row["part"], dict) and parent.part not in row["part"]:
            continue    # mapped by the parent's part, and this kind of parent gets nothing
        prng = rng_for(parent.id, row["id"])
        if prng.random() > row.get("chance_parent", 1):
            continue
        rises = storey_rises(row, parent)
        for i, off in enumerate(at["offsets"]):
            for k, rise in enumerate(rises):
                x, y, z, yaw = (off + [0])[:4]
                if prng.random() > row.get("chance", 1):
                    continue
                yaw += prng.uniform(-1, 1) * at.get("jitter", 0)
                shift = [prng.uniform(-1, 1) * at.get("slide", 0), 0, prng.uniform(-1, 1) * at.get("slide", 0)]
                part = pick_part(row, prng, parent)
                q = qmul(parent.q, yaw_q(yaw))
                floor = place.world(parent, add([x, y + rise - place.meta(parent.part).get("mount", 0), z], shift))
                new(place, row, part, install(place, row, part, floor, q), q, serves=parent, n=i * len(rises) + k)


def row_on(place, row, rng):
    """Items on a named surface [x0, x1, z0, z1, y] of each record of an earlier row, packed without overlaps."""
    on = row["on"]
    for parent in place.rows_recs(on["of"]):
        prng = rng_for(parent.id, row["id"])
        if prng.random() > row.get("chance_parent", 1):
            continue
        surf = place.meta(parent.part).get("surfaces", {}).get(on["surface"])
        if surf is None:
            place.fail.append(f"{row['id']}: {parent.part} has no surface '{on['surface']}'")
            continue
        x0, x1, z0, z1, y = surf
        taken = list(parent.__dict__.setdefault("_taken", {}).setdefault(on["surface"], []))
        n_want = count(row, prng)
        placed = 0
        margin = on.get("margin", 0.01)
        for i in range(n_want):
            part = pick_part(row, prng)
            w, h, d = place.size(place.kit_of(part), part)
            ok = False
            for _ in range(60):
                turn = on.get("yaw", 0) + prng.uniform(-1, 1) * on.get("turn", 0)
                c, s_ = abs(math.cos(math.radians(turn))), abs(math.sin(math.radians(turn)))
                hw, hd = (w * c + d * s_) / 2 + margin, (w * s_ + d * c) / 2 + margin
                if hw * 2 > x1 - x0 or hd * 2 > z1 - z0:
                    break
                u = prng.uniform(x0 + hw, x1 - hw)
                v = prng.uniform(z0 + hd, z1 - hd)
                pref = on.get("prefer")
                if pref in ("back", "front"):
                    v = z0 + hd if pref == "back" else z1 - hd
                    v += prng.uniform(0, on.get("depth", 0.0))
                if pref in ("left", "right"):
                    u = (x0 + hw + prng.uniform(0, on.get("depth", 0.0)) if pref == "left"
                         else x1 - hw - prng.uniform(0, on.get("depth", 0.0)))
                box = (u - hw, u + hw, v - hd, v + hd)
                if any(box[0] < b[1] and b[0] < box[1] and box[2] < b[3] and b[2] < box[3] for b in taken):
                    continue
                taken.append(box)
                new(place, row, part, place.world(parent, [u, y, v]), qmul(parent.q, yaw_q(turn)), serves=parent,
                    n=placed)
                placed += 1
                ok = True
                break
            if not ok:
                place.log.append(f"{row['id']}: no room on {parent.id} {on['surface']} for item {i + 1} of {n_want}")
        parent._taken[on["surface"]] = taken
        if placed < on.get("min", 0):
            place.fail.append(f"{row['id']}: only {placed} of the minimum {on['min']} fit on {parent.id}")


def row_scatter(place, row, rng):
    sc = row["scatter"]
    x0, z0, x1, z1 = sc["region"]
    for i in range(count(row, rng)):
        p = [rng.uniform(x0, x1), sc["y"], rng.uniform(z0, z1)]
        q = qmul(yaw_q(rng.uniform(0, 360)), qaxis((1, 0, 0), rng.choice(sc.get("tilt", [0]))))
        new(place, row, pick_part(row, rng), p, q, n=i)


KIND_FN = {"fixed": row_fixed, "at": row_at, "line": row_line, "run": row_run, "attach": row_attach, "on": row_on,
           "scatter": row_scatter}
