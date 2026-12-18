"""Brick layout for a wall bay, from tools/data/masonry.json. Pure Python (no bpy), integer millimetres.

A bay is a composite: one brick, a bond and the bay's numbers. `layout(spec, bay)` lists every piece:
bricks (with a stable index: course and slot), stone sills, lintels and copings, and mortar strips, and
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


def coping(spec, bay):
    """A parapet's coping: its top `courses` laid as stones through the wall, proud of both faces, in equal lengths
    of at most max_mm on the half-brick grid."""
    _, C, _ = module(spec)
    s = bay["coping"]
    W, H, off = bay["width_mm"], bay["height_mm"], spec["bond"]["offset_mm"]
    n = -(-W // s["max_mm"])
    while W % n or (W // n) % off:
        n += 1
    L = W // n
    return [dict(kind="coping", x0=i * L, x1=(i + 1) * L, z0=H - s["courses"] * C, z1=H, proud=s["proud_mm"],
                 proud_back=s["proud_mm"]) for i in range(n)]


def voids(spec, bay):
    """Rectangles the bricks stay out of: openings (empty), their stone sills and lintels, and a parapet's coping."""
    _, C, _ = module(spec)
    out = coping(spec, bay) if "coping" in bay else []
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


def wythes(spec, c):
    """The rows of brick in course c: (name, y0, y1 in mm from the front face, module, brick length, phase, id letter).
    Common bond: two wythes of stretchers in running bond (the back one half a brick out of step with the front),
    tied every `header_every`th course by a course of headers laid through the whole wall."""
    bl, bd, _ = spec["brick"]["size_mm"]
    L, _, h = module(spec)
    off = spec["bond"]["offset_mm"]
    T = wall_mm(spec)
    rec = spec["mortar"]["recess_mm"]
    every = spec["bond"].get("header_every")
    if every and c % every == every - 1:
        return [("header", 0, T, off, bd, 0, "h", (rec, T - rec))]
    phase = 0 if c % 2 == 0 else off
    return [("front", 0, bd, L, bl, phase, "s", (rec, bd)),
            ("back", T - bd, T, L, bl, (phase + off) % L, "b", (T - bd, T - rec))]


def wall_mm(spec):
    """Wall thickness: two wythes and the collar joint between them, which is one header's length."""
    bl, bd, _ = spec["brick"]["size_mm"]
    return bl if spec["bond"].get("header_every") else bd


def layout(spec, bay):
    L, C, h = module(spec)
    W, H = bay["width_mm"], bay["height_mm"]
    T = wall_mm(spec)
    vs = voids(spec, bay)
    courses = H // C
    bricks, mortar = [], []
    for c in range(courses):
        zc = c * C
        # what the course stops at, and the joint it leaves there: an opening is laid a joint wider than its grid
        # size (the jambs are bare brick ends, as a mason sizes openings); a sill or lintel stone is mortared
        cuts = [(v["x0"] - h, v["x1"] + h, 0) if v["kind"] == "opening" else (v["x0"], v["x1"], h)
                for v in vs if v["z0"] <= zc and v["z1"] >= zc + C]
        k = 0
        for wy, y0, y1, mod, length, phase, letter, (my0, my1) in wythes(spec, c):
            slot = 0
            s = phase - mod
            row = []
            while s < W:
                p, q = s + h, s + mod - h
                p, q = max(p, 0), min(q, W)  # at the bay edge a brick is cut with no joint: it meets its neighbour's half
                for a, b, g in cuts:  # at a stone it stops half a joint short, so the stone is mortared
                    if q > a - g and p < b + g:
                        if p < a - g:
                            q = a - g
                        elif q > b + g:
                            p = b + g
                        else:
                            q = p
                if q > p:
                    row.append((p, q))
                    bricks.append(dict(id=f"{bay['id']}/c{c:02d}{letter}{slot:02d}", course=c, slot=slot, wythe=wy,
                                       x0=p, x1=q, z0=zc + h, z1=zc + C - h, y0=y0, y1=y1))
                slot += 1
                s += mod
            # mortar, as parts too: head joints between the bricks, and half beds below and above them cut at
            # the head joints' centres (only where a brick is on both sides), so each piece belongs to one bed
            free = _minus([(0, W)], [(a, b) for a, b, _ in cuts])
            heads = _minus(free, row)
            ends = {q for _, q in row}
            starts = {p for p, _ in row}
            cuts_at = sorted({(a + b) // 2 for a, b in heads if a in ends and b in starts})
            for z0, z1 in ((zc, zc + h), (zc + C - h, zc + C)):
                for x0, x1 in free:
                    xs = [x0] + [x for x in cuts_at if x0 < x < x1] + [x1]
                    for a, b in zip(xs, xs[1:]):
                        mortar.append(dict(id=f"{bay['id']}/c{c:02d}m{k:02d}", course=c, wythe=wy, x0=a, x1=b,
                                           z0=z0, z1=z1, y0=my0, y1=my1, band="bottom" if z0 == zc else "top"))
                        k += 1
            for x0, x1 in heads:
                mortar.append(dict(id=f"{bay['id']}/c{c:02d}m{k:02d}", course=c, wythe=wy, x0=x0, x1=x1,
                                   z0=zc + h, z1=zc + C - h, y0=my0, y1=my1, band="head"))
                k += 1
    stones = [dict(v, id=f"{bay['id']}/{v['kind']}{i}", y0=0, y1=T, wythe="through")
              for i, v in enumerate(vs) if v["kind"] != "opening"]
    # what each mortar piece touches: the bricks or stones it is bedded between ("ground" under course 0)
    solids = [(b["id"], b["course"], b["course"] + 1, b["x0"], b["x1"], b["y0"], b["y1"]) for b in bricks] + \
             [(t["id"], t["z0"] // C, t["z1"] // C, t["x0"], t["x1"], 0, T) for t in stones]
    for m in mortar:
        c = m["course"]
        ys = [sd for sd in solids if min(sd[6], m["y1"]) > max(sd[5], m["y0"])]
        if m["band"] == "head":
            near = [i for i, c0, c1, a, b, _, _ in ys if c0 <= c < c1 and (abs(a - m["x1"]) <= 2 * h or abs(b - m["x0"]) <= 2 * h)]
        else:
            other = c - 1 if m["band"] == "bottom" else c + 1
            near = [i for i, c0, c1, a, b, _, _ in ys if (c0 <= c < c1 or c0 <= other < c1) and min(b, m["x1"]) > max(a, m["x0"])]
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
    import math
    bd = spec["brick"]["size_mm"][1]
    every = spec["bond"].get("header_every") or 1
    period = 2 * every // math.gcd(2, every)
    assert W % L == 0, f"bay width {W} is not a whole number of {L} mm modules"
    assert H % C == 0 and (H // C) % period == 0, f"bay height {H} is not a whole number of {period}-course repeats"
    assert 2 * off == L, "running bond needs a half-module offset"
    if spec["bond"].get("header_every"):
        assert bd + 2 * h == off, "a header (brick width plus a joint) must fill half a module"
        assert wall_mm(spec) == 2 * bd + 2 * h, "two wythes and the collar joint must be one header long"
        facts.append(f"common bond: two wythes of {bd} mm and a {2 * h} mm collar joint make the {wall_mm(spec)} mm wall, "
                     f"one header long; a header course every {every} courses ties them")
    facts.append(f"{W} mm = {W // L} modules of {L} mm, {H} mm = {H // C} courses of {C} mm "
                 f"(a whole number of {period}-course repeats, so bays stack)")
    for v in lay["voids"]:
        assert v["x0"] % off == 0 and v["x1"] % off == 0, f"{v['kind']} x edges must sit on the {off} mm half-brick grid"
        assert v["z0"] % C == 0 and v["z1"] % C == 0, f"{v['kind']} z edges must sit on course lines"
        assert 0 <= v["x0"] < v["x1"] <= W and 0 <= v["z0"] < v["z1"] <= H, f"{v['kind']} is outside the bay"
    facts.append(f"every opening, sill and lintel edge is on the half-brick grid and on a course line; an opening is laid "
                 f"{2 * h} mm wider than its grid size, so its jambs are bare brick ends")
    cope = [v for v in lay["voids"] if v["kind"] == "coping"]
    if cope:
        assert sum(v["x1"] - v["x0"] for v in cope) == W and all(v["z1"] == H for v in cope), "the coping must cap the bay"
        facts.append(f"the coping caps the whole bay: {len(cope)} stones of {cope[0]['x1'] - cope[0]['x0']} mm through "
                     f"the wall, {cope[0]['proud']} mm proud of both faces")
    total = 0
    nw = 0
    for c in range(lay["courses"]):
        zc = c * C
        for wy in sorted({b["wythe"] for b in lay["bricks"] if b["course"] == c} |
                         {m["wythe"] for m in lay["mortar"] if m["course"] == c}):
            nw += 1
            cells = [(b["x0"], b["x1"], b["z0"], b["z1"]) for b in lay["bricks"] if b["course"] == c and b["wythe"] == wy]
            cells += [(m["x0"], m["x1"], m["z0"], m["z1"]) for m in lay["mortar"] if m["course"] == c and m["wythe"] == wy]
            cells += [(max(v["x0"] - g, 0), min(v["x1"] + g, W), zc, zc + C) for v in lay["voids"]
                      if v["z0"] <= zc and v["z1"] >= zc + C for g in [h if v["kind"] == "opening" else 0]]
            # sweep each horizontal band of the course: the pieces must cover [0, W] once, end to end
            for z0, z1 in ((zc, zc + h), (zc + h, zc + C - h), (zc + C - h, zc + C)):
                band = sorted((a, b) for a, b, p, q in cells if p <= z0 and q >= z1)
                x = 0
                for a, b in band:
                    assert a == x, f"course {c} {wy}, z {z0}-{z1}: {'gap' if a > x else 'overlap'} at x={x}"
                    x = b
                assert x == W, f"course {c} {wy}: ends at {x}, not {W}"
            total += sum((b - a) * (q - p) for a, b, p, q in cells)
            row = sorted((b["x0"], b["x1"]) for b in lay["bricks"] if b["course"] == c and b["wythe"] == wy)
            full = bd if wy == "header" else bl
            for a, b in row:
                assert (b - a) in (full, bl // 2, bl // 2 - h), f"course {c} {wy}: brick piece of {b - a} mm"
            # tiling with the next bay: what is cut at the right edge is completed by the left edge's piece. An
            # opening or its lintel reaching an edge (a corner left open) has no bay beside it to tile with there
            edge_open = any(v["kind"] != "coping" and (v["x0"] <= 0 or v["x1"] >= W) and v["z0"] <= zc
                            and v["z1"] >= zc + C for v in lay["voids"])
            left = row[0][0] == 0 and (row[0][1] - row[0][0]) or 0
            right = row[-1][1] == W and (row[-1][1] - row[-1][0]) or 0
            assert edge_open or left + right in (0, full), f"course {c} {wy}: edge halves {left} + {right} do not make a brick"
    lay_ = spec["bond"].get("laying")
    if lay_:  # the bricklayer's noise must stay inside half a joint, so neighbours never touch
        import math
        reach = lay_["offset_mm"] + math.hypot(bl, spec["brick"]["size_mm"][2]) / 2 * math.sin(math.radians(lay_["tilt_deg"]))
        assert reach < h, f"laying noise reaches {reach:.2f} mm, more than half a joint ({h} mm)"
        facts.append(f"laying noise moves a brick at most {reach:.1f} mm, inside the {h} mm half joint")
    assert total == W * C * nw, f"pieces cover {total} mm², the rows are {W * C * nw}"
    facts.append(f"each of the {lay['courses']} courses is covered once, end to end, in every wythe, by bricks, mortar "
                 f"and voids ({nw} rows of {W * C / 1e6:.2f} m²)")
    facts.append(f"brick pieces are whole ({bl} mm stretchers, {bd} mm headers) or halves ({bl // 2} mm at a bay edge, {bl // 2 - h} mm at a jamb); "
                 "the halves at the two bay edges add up to one brick, so bays tile side by side")
    return facts


# --------------------------------------------------------------------------- damage states
def _supported(pieces, C, joint):
    """Connectivity only, no stress: a piece stands if a chain of touching pieces (mortared above, below or
    beside it) reaches the ground. Anything cut off from the ground falls."""
    rows = [(p, p["z0"] // C, -(-p["z1"] // C)) for p in pieces]  # course range [c0, c1)

    def touch(a, b):
        (p, a0, a1), (q, b0, b1) = a, b
        if min(p["y1"], q["y1"]) <= max(p["y0"], q["y0"]):  # different wythes only meet through headers
            return False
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
