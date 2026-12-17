"""Brick layout for a wall bay, from tools/data/masonry.json. Pure Python (no bpy), integer millimetres.

A bay is a composite: one brick, a bond and the bay's numbers. `layout(spec, bay)` lists every piece:
bricks (with a stable index: course and slot), stone sills and lintels, and mortar strips, and
`check(...)` proves the pieces tile the bay exactly. `damage(...)` applies a Damaged or Ruined state
from its seed: missing and loose bricks, a broken top, and anything no longer connected to the ground
falls (connectivity only, no stress).

Coordinates: x along the wall from the bay's left edge, z up from its foot.
"""
import random


def module(spec):
    bl, _, bh = spec["brick"]["size_mm"]
    j = spec["mortar"]["joint_mm"]
    return bl + j, bh + j, j // 2  # module length, course height, half joint


def voids(spec, bay):
    """Rectangles the bricks stay out of: openings (empty) and their stone sills and lintels."""
    _, C, _ = module(spec)
    out = []
    for o in bay["openings"]:
        x0, z0, x1, z1 = o["x_mm"], o["z_mm"], o["x_mm"] + o["w_mm"], o["z_mm"] + o["h_mm"]
        out.append(dict(kind="opening", x0=x0, x1=x1, z0=z0, z1=z1))
        if "sill" in o:
            s = o["sill"]
            out.append(dict(kind="sill", x0=x0 - s["bear_mm"], x1=x1 + s["bear_mm"], z0=z0 - s["courses"] * C, z1=z0,
                            proud=s["proud_mm"]))
        if "lintel" in o:
            s = o["lintel"]
            out.append(dict(kind="lintel", x0=x0 - s["bear_mm"], x1=x1 + s["bear_mm"], z0=z1, z1=z1 + s["courses"] * C,
                            proud=s["proud_mm"]))
    return out


def _minus(iv, cuts):
    """Interval list minus cut intervals."""
    out = list(iv)
    for a, b in cuts:
        nxt = []
        for p, q in out:
            if q <= a or p >= b:
                nxt.append((p, q))
                continue
            if p < a:
                nxt.append((p, a))
            if q > b:
                nxt.append((b, q))
        out = nxt
    return out


def layout(spec, bay):
    L, C, h = module(spec)
    W, H = bay["width_mm"], bay["height_mm"]
    off = spec["bond"]["offset_mm"]
    vs = voids(spec, bay)
    courses = H // C
    bricks, mortar = [], []
    for c in range(courses):
        zc = c * C
        cuts = [(v["x0"], v["x1"]) for v in vs if v["z0"] <= zc and v["z1"] >= zc + C]
        phase = 0 if c % 2 == 0 else off
        slot = 0
        s = phase - L
        row = []
        while s < W:
            p, q = s + h, s + L - h
            p, q = max(p, 0), min(q, W)  # at the bay edge a brick is cut with no joint: it meets its neighbour's half
            for a, b in cuts:  # at a void it stops half a joint short, so the void's edge is mortar
                if q > a - h and p < b + h:
                    if p < a - h:
                        q = a - h
                    elif q > b + h:
                        p = b + h
                    else:
                        q = p
            if q > p:
                row.append((p, q))
                bricks.append(dict(id=f"{bay['id']}/c{c:02d}s{slot:02d}", course=c, slot=slot, x0=p, x1=q,
                                   z0=zc + h, z1=zc + C - h))
            slot += 1
            s += L
        # mortar in this course, as parts too: head joints between the bricks, and half beds below and
        # above them cut at the head joints' centres, so each piece belongs to one brick's bed
        free = _minus([(0, W)], cuts)
        heads = _minus(free, row)
        # cut only at joints with a brick on both sides, so no bed piece is left touching nothing
        ends = {q for _, q in row}
        starts = {p for p, _ in row}
        cuts_at = sorted({(a + b) // 2 for a, b in heads if a in ends and b in starts})
        k = 0
        for z0, z1 in ((zc, zc + h), (zc + C - h, zc + C)):
            for x0, x1 in free:
                xs = [x0] + [x for x in cuts_at if x0 < x < x1] + [x1]
                for a, b in zip(xs, xs[1:]):
                    mortar.append(dict(id=f"{bay['id']}/c{c:02d}m{k:02d}", course=c, x0=a, x1=b, z0=z0, z1=z1,
                                       band="bottom" if z0 == zc else "top"))
                    k += 1
        for x0, x1 in heads:
            mortar.append(dict(id=f"{bay['id']}/c{c:02d}m{k:02d}", course=c, x0=x0, x1=x1, z0=zc + h, z1=zc + C - h,
                               band="head"))
            k += 1
    stones = [dict(v, id=f"{bay['id']}/{v['kind']}{i}") for i, v in enumerate(vs) if v["kind"] != "opening"]
    # what each mortar piece touches: the bricks or stones it is bedded between ("ground" under course 0)
    solids = [(b["id"], b["course"], b["course"] + 1, b["x0"], b["x1"]) for b in bricks] + \
             [(t["id"], t["z0"] // C, t["z1"] // C, t["x0"], t["x1"]) for t in stones]
    for m in mortar:
        c = m["course"]
        if m["band"] == "head":
            near = [i for i, c0, c1, a, b in solids if c0 <= c < c1 and (abs(a - m["x1"]) <= 2 * h or abs(b - m["x0"]) <= 2 * h)]
        else:
            other = c - 1 if m["band"] == "bottom" else c + 1
            near = [i for i, c0, c1, a, b in solids if (c0 <= c < c1 or c0 <= other < c1) and min(b, m["x1"]) > max(a, m["x0"])]
            if m["band"] == "bottom" and c == 0:
                near.append("ground")
        assert near, f"mortar {m['id']} touches nothing"
        m["touches"] = near
    return dict(bay=bay, bricks=bricks, mortar=mortar, stones=stones, voids=vs, courses=courses)


def check(spec, lay):
    """Proves the layout is exact. Returns a list of the facts checked; raises AssertionError on a gap or overlap."""
    L, C, h = module(spec)
    bay = lay["bay"]
    W, H = bay["width_mm"], bay["height_mm"]
    off = spec["bond"]["offset_mm"]
    bl = spec["brick"]["size_mm"][0]
    facts = []
    assert W % L == 0, f"bay width {W} is not a whole number of {L} mm modules"
    assert H % (2 * C) == 0, f"bay height {H} is not a whole number of two-course ({2 * C} mm) repeats"
    assert 2 * off == L, "running bond needs a half-module offset"
    facts.append(f"{W} mm = {W // L} modules of {L} mm, {H} mm = {H // C} courses of {C} mm (even, so bays stack)")
    for v in lay["voids"]:
        assert v["x0"] % off == 0 and v["x1"] % off == 0, f"{v['kind']} x edges must sit on the {off} mm half-brick grid"
        assert v["z0"] % C == 0 and v["z1"] % C == 0, f"{v['kind']} z edges must sit on course lines"
        assert 0 <= v["x0"] < v["x1"] <= W and 0 <= v["z0"] < v["z1"] <= H, f"{v['kind']} is outside the bay"
    facts.append("every opening, sill and lintel edge is on the half-brick grid and on a course line")
    total = 0
    for c in range(lay["courses"]):
        zc = c * C
        cells = [(b["x0"], b["x1"], b["z0"], b["z1"]) for b in lay["bricks"] if b["course"] == c]
        cells += [(m["x0"], m["x1"], m["z0"], m["z1"]) for m in lay["mortar"] if m["course"] == c]
        cells += [(max(v["x0"], 0), min(v["x1"], W), zc, zc + C) for v in lay["voids"] if v["z0"] <= zc and v["z1"] >= zc + C]
        # sweep each horizontal band of the course: the pieces must cover [0, W] once, end to end
        for z0, z1 in ((zc, zc + h), (zc + h, zc + C - h), (zc + C - h, zc + C)):
            band = sorted((a, b) for a, b, p, q in cells if p <= z0 and q >= z1)
            x = 0
            for a, b in band:
                assert a == x, f"course {c}, z {z0}-{z1}: {'gap' if a > x else 'overlap'} at x={x}"
                x = b
            assert x == W, f"course {c}: ends at {x}, not {W}"
        total += sum((b - a) * (q - p) for a, b, p, q in cells)
        row = sorted((b["x0"], b["x1"]) for b in lay["bricks"] if b["course"] == c)
        for a, b in row:
            assert (b - a) in (bl, bl // 2, bl // 2 - h), f"course {c}: brick piece of {b - a} mm"
        # tiling with the next bay: what is cut at the right edge is completed by the left edge's piece
        left = row[0][0] == 0 and (row[0][1] - row[0][0]) or 0
        right = row[-1][1] == W and (row[-1][1] - row[-1][0]) or 0
        assert left + right in (0, bl), f"course {c}: edge halves {left} + {right} do not make a brick"
    lay_ = spec["bond"].get("laying")
    if lay_:  # the bricklayer's noise must stay inside half a joint, so neighbours never touch
        import math
        reach = lay_["offset_mm"] + math.hypot(bl, spec["brick"]["size_mm"][2]) / 2 * math.sin(math.radians(lay_["tilt_deg"]))
        assert reach < h, f"laying noise reaches {reach:.2f} mm, more than half a joint ({h} mm)"
        facts.append(f"laying noise moves a brick at most {reach:.1f} mm, inside the {h} mm half joint")
    assert total == W * H, f"pieces cover {total} mm², bay is {W * H}"
    facts.append(f"each of the {lay['courses']} courses is covered once, end to end, by bricks, mortar and voids "
                 f"(total {total / 1e6:.2f} m² = the bay)")
    facts.append(f"brick pieces are whole ({bl} mm) or halves ({bl // 2} mm at a bay edge, {bl // 2 - h} mm at a jamb); "
                 "the halves at the two bay edges add up to one brick, so bays tile side by side")
    return facts


# --------------------------------------------------------------------------- damage states
def _supported(pieces, C, joint):
    """Connectivity only, no stress: a piece stands if a chain of touching pieces (mortared above, below or
    beside it) reaches the ground. Anything cut off from the ground falls."""
    rows = [(p, p["z0"] // C, -(-p["z1"] // C)) for p in pieces]  # course range [c0, c1)

    def touch(a, b):
        (p, a0, a1), (q, b0, b1) = a, b
        over = min(p["x1"], q["x1"]) - max(p["x0"], q["x0"])
        if (a1 == b0 or b1 == a0) and over > 0:
            return True
        return a0 < b1 and b0 < a1 and -joint <= over <= 0
    standing = [r for r in rows if r[1] == 0]
    seen = {r[0]["id"] for r in standing}
    rest = [r for r in rows if r[0]["id"] not in seen]
    while standing:
        r = standing.pop()
        nxt = []
        for q in rest:
            if touch(r, q):
                seen.add(q[0]["id"])
                standing.append(q)
            else:
                nxt.append(q)
        rest = nxt
    return seen


def damage(spec, lay, state):
    """Applies a state from tools/data/masonry.json `states`. Returns (kept, loose, fallen, col_top, mortar):
    kept = ids still in place, loose = {id: (out_mm, turn_deg)} for bricks pushed out of the face,
    fallen = pieces that came down (bricks and stones), col_top = courses still standing per 125 mm column,
    mortar = {id: fate} for pieces next to a lost brick: ("chipped", keep fraction, from left), ("stuck", brick id,
    fraction), ("crumb", fraction) or ("gone",). Pieces not listed stay whole."""
    L, C, h = module(spec)
    bay = lay["bay"]
    W = bay["width_mm"]
    off = spec["bond"]["offset_mm"]
    rng = random.Random(state["seed"])
    ncol = W // off
    top = [lay["courses"]] * ncol
    if "top_courses" in state:  # a broken top: a random walk along the wall, in courses
        lo, hi = state["top_courses"]
        t = rng.randint(lo, hi)
        for j in range(ncol):
            t = min(hi, max(lo, t + rng.randint(-state["walk_courses"], state["walk_courses"])))
            top[j] = t

    def cols(p):
        return range(p["x0"] // off, min(ncol, (p["x1"] - 1) // off + 1))

    def near_edge(p):  # damage starts at edges: the bay's sides, openings, the top
        d = min(p["x0"], W - p["x1"], *[abs(p["x0"] - v["x1"]) for v in lay["voids"]],
                *[abs(v["x0"] - p["x1"]) for v in lay["voids"]],
                *[abs(p["z0"] - v["z1"]) for v in lay["voids"]], *[abs(v["z0"] - p["z1"]) for v in lay["voids"]],
                (min(top[j] for j in cols(p)) * C) - p["z1"])
        return max(0.0, 1.0 - d / 600.0)

    pieces = [dict(b, kind="brick") for b in lay["bricks"]] + [dict(s) for s in lay["stones"]]
    gone = set()
    for p in pieces:
        if p["z1"] > min(top[j] for j in cols(p)) * C:
            gone.add(p["id"])
        elif p["kind"] == "brick" and rng.random() < state["missing"] * (1 + state["edge_bias"] * near_edge(p)):
            gone.add(p["id"])
    left = [p for p in pieces if p["id"] not in gone]
    kept = _supported(left, C, spec["mortar"]["joint_mm"])
    fallen = [p for p in pieces if p["id"] not in kept]
    rng2 = random.Random(state["seed"] + 1)
    fallen = [p for p in fallen if p["kind"] != "brick" or rng2.random() < state["fallen_keep"]]
    loose = {}
    for p in pieces:
        if p["id"] in kept and p["kind"] == "brick" and rng.random() < state["loose"] * (1 + state["edge_bias"] * near_edge(p)):
            a, b = state["loose_out_mm"]
            loose[p["id"]] = (rng.uniform(a, b), rng.uniform(-1, 1) * state["loose_turn_deg"])
    # mortar: a piece whose bricks all stand stays as it is; next to a lost brick it may stay on the wall
    # (chipped), come away stuck to a fallen brick, or fall alone as a crumb
    M = state.get("mortar", {"stay": 0.5, "stuck": 0.3})
    fell = {p["id"] for p in fallen}
    mortar = {}
    for m in lay["mortar"]:
        lost = [i for i in m["touches"] if i != "ground" and i not in kept]
        if not lost:
            continue
        held = len(lost) < len(m["touches"])
        r = rng.random()
        if held and r < M["stay"]:
            mortar[m["id"]] = ("chipped", rng.uniform(0.35, 0.9), rng.random() < 0.5)
        elif r < (M["stay"] if held else 0) + M["stuck"] + (0 if held else 0.3) and any(i in fell for i in lost):
            mortar[m["id"]] = ("stuck", rng.choice([i for i in lost if i in fell]), rng.uniform(0.25, 0.7))
        elif rng.random() < state["fallen_keep"] * 0.6:
            mortar[m["id"]] = ("crumb", rng.uniform(0.15, 0.5))
        else:
            mortar[m["id"]] = ("gone",)
    col_top = [0] * ncol
    for p in pieces:
        if p["id"] in kept:
            for j in cols(p):
                col_top[j] = max(col_top[j], -(-p["z1"] // C))
    return kept, loose, fallen, col_top, mortar


if __name__ == "__main__":
    import json
    import os
    spec = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "masonry.json")))
    for bay in spec["bays"]:
        print(bay["id"])
        for fact in check(spec, layout(spec, bay)):
            print("  ok:", fact)
