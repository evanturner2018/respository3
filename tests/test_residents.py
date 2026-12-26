"""Tests for the residents (tools/residents.py on tools/navgrid.py). No browser or Blender needed:

    python3 tests/test_residents.py          (or: python3 -m pytest tests/test_residents.py)

One run of the sim on tools/data/residents.json (about 25 s) backs every test: its own checks pass, it writes exactly
the files committed in site/kit/residents/, the tracks it recorded walk only over each kind's own walkable ground, no
faster than that kind walks, and put each resident at the thing it's using, and the pieces of the place it moved (the
salvage yard's hand truck and scrap) only move beside their hauler and end where they're set down, clear of each other
and of the rest of the place. Kinds differ only by data: a raccoon's ground isn't a person's, and the crowd rule that
draws people to company puts a raccoon off where people are.
"""
import functools
import json
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import navgrid  # noqa: E402
import residents  # noqa: E402

DATA = os.path.join(ROOT, "tools", "data", "residents.json")
OUT = os.path.join(ROOT, "site", "kit", "residents")


@functools.lru_cache(maxsize=None)
def sim():
    s = residents.Sim(json.load(open(DATA)))
    s.run()
    return s


@functools.lru_cache(maxsize=None)
def trace():
    out = tempfile.mkdtemp()
    sim().write(out)
    return out


def at(track, t):
    """Where a track puts its resident at time t, as the viewer does: between the keys either side of t."""
    i = max(i for i, k in enumerate(track) if k[0] <= t)
    a, b = track[i], track[min(i + 1, len(track) - 1)]
    f = min(1, (t - a[0]) / (b[0] - a[0])) if b[0] > a[0] else 0
    return [a[j] + (b[j] - a[j]) * f for j in (1, 2, 3)], a[4]


def test_checks_pass():
    bad = [line for line in sim().checks() if not line.startswith("ok")]
    assert not bad, bad


def test_committed_files_are_current():
    """site/kit/residents/ is made by the sim: edit the data and rerun it, never the files."""
    for name in ("kit.json", "intersection.json"):
        got = json.load(open(os.path.join(trace(), name)))
        assert got == json.load(open(os.path.join(OUT, name))), f"{name} is out of date: run tools/residents.py"


def test_tracks_keep_time_and_walking_pace():
    s = sim()
    for r in s.res:
        top = r.kind.speed * 1.05
        tr = r.track
        assert tr[0][0] == s.t0 and tr[-1][0] == s.t1, r.label
        for a, b in zip(tr, tr[1:]):
            assert b[0] >= a[0], (r.label, a, b)
            if a[4] == 0 and b[4] == 0 and b[0] > a[0]:                # keys' times are rounded to 0.1 s
                v = math.dist(a[1:4], b[1:4]) / (b[0] - a[0] + 0.1)
                assert v <= top, f"{r.label} moves at {v:.2f} m/s from {a} to {b}"


def test_walks_stay_on_walkable_ground():
    """Every stretch walked crosses only spots a body fits, the ground under it at the height the viewer moves the
    body there (give or take a layer): no walking through walls, furniture or air, nor sinking into a stair."""
    s = sim()
    S = round(navgrid.SLOPE_TOL / navgrid.LAYER) + 1
    for r in s.res:
        nav = r.kind.nav
        for a, b in zip(r.track, r.track[1:]):
            if a[4] or b[4] or a[1:4] == b[1:4]:
                continue
            n = max(2, int(math.hypot(b[1] - a[1], b[3] - a[3]) / (navgrid.CELL / 2)) + 1)
            for i in range(n):
                f = i / (n - 1)
                x, y, z = (a[j] + (b[j] - a[j]) * f for j in (1, 2, 3))
                k = round((y - nav.origin[1]) / navgrid.LAYER) - 1        # node heights are their voxel's top
                cols = {(int((x + dx - nav.origin[0]) / navgrid.CELL), int((z + dz - nav.origin[2]) / navgrid.CELL))
                        for dx in (-0.01, 0.01) for dz in (-0.01, 0.01)}  # a point on a cell's edge is on both
                assert any((nav.idx[ix, max(0, k - S):k + S + 1, iz] >= 0).any() for ix, iz in cols), \
                    f"{r.label} walks off the ground at {x:.2f}, {y:.2f}, {z:.2f} ({a} to {b})"


def test_residents_are_at_what_they_use():
    """At the end of each act the resident is at the record the act names: on it when it's a seat or a bed, else
    within reach of it."""
    s = sim()
    recs = s.records
    for r in s.res:
        for start, end, label, rid, why in r.acts:
            assert rid in recs, (r.label, rid)
            rec = recs[rid]
            size = navgrid.part_size(rec["kit"], rec["part"])
            reach = 0.5 * math.hypot(size[0], size[2]) + 0.65
            p, pose = at(r.track, end - 1)
            d = math.hypot(p[0] - rec["p"][0], p[2] - rec["p"][2])
            assert d <= reach, f"{r.label} is {d:.2f} m from {rid} at the end of '{label}' ({start}-{end})"
            assert abs(p[1] - rec["p"][1]) < 1.2, (r.label, rid, p, rec["p"])
            svc = next(v for v in s.svcs.values() if v["label"] == label)
            assert pose == residents.POSES[svc["pose"]], (r.label, label, pose)


def test_each_kind_walks_its_own_ground():
    """A raccoon's walkable ground comes from its own body: it runs where a person has no head room, and with the
    doors shut to it, it can't reach the tavern's stools that people eat on."""
    s = sim()
    man, coon = s.kinds["human"].nav, s.kinds["raccoon"].nav
    low = [c for c in coon.cells if man.idx[tuple(c)] < 0]
    assert len(low) > 1000, f"only {len(low)} spots for a raccoon that a person can't stand on"
    stool = next(r for r in s.records.values() if r["part"] == "stool" and r.get("serves") == "tavern")
    assert s.spot(s.kinds["human"], stool["p"], navgrid.part_size("cafe", "stool")) is not None
    assert s.spot(s.kinds["raccoon"], stool["p"], navgrid.part_size("cafe", "stool")) is None
    assert all(sl.kind.id == "human" for sid in ("eat", "sleep", "repair") for sl in s.slots[sid])


def test_crowd_draws_people_and_puts_a_raccoon_off():
    """One rule for both: a crowd factor counts whom the offer names near its spot. A person settled by the tavern's
    dumpster puts the raccoon off raiding it (0.3 of the offer, none with two); company counts only people, so a
    raccoon at the bar would be no one's company."""
    s = residents.Sim(json.load(open(DATA)))
    coon = next(r for r in s.res if r.kind.id == "raccoon")
    people = [r for r in s.res if r.kind.id == "human"]
    forage, bin_ = s.svcs["forage"], s.slots["forage"][0]
    assert s.crowd(coon, forage, bin_.use_at, 0)[0] == 1.0
    stools = [sl for sl in s.slots["eat"]]
    for q, at in zip(people[:2], (bin_, stools[0])):
        q.act = {"svc": s.svcs["eat"], "slot": at, "arrive": 0}
    people[0].act["slot"] = type("Spot", (), {"use_at": [bin_.use_at[0] + 2, bin_.use_at[1], bin_.use_at[2]]})()
    f, there = s.crowd(coon, forage, bin_.use_at, 0)
    assert there == [people[0]] and abs(f - 0.3) < 1e-9, (f, there)
    people[1].act["slot"] = people[0].act["slot"]
    assert s.crowd(coon, forage, bin_.use_at, 0)[0] == 0.0
    coon.act = {"svc": s.svcs["forage"], "slot": stools[1], "arrive": 0}
    assert coon not in s.others_near(people[2], stools[1].use_at, 0), "a raccoon isn't company"


def footprint(p, yaw, size, scale=(1, 1, 1)):
    """A placed part's box from its size, as [x0, x1, z0, z1, y0, y1]: the bounds of its turned footprint."""
    hx, hz = size[0] * scale[0] / 2, size[2] * scale[2] / 2
    c, sn = math.cos(yaw), math.sin(yaw)
    xs, zs = zip(*[(p[0] + x * c + z * sn, p[2] - x * sn + z * c) for x in (-hx, hx) for z in (-hz, hz)])
    return [min(xs), max(xs), min(zs), max(zs), p[1], p[1] + size[1] * scale[1]]


def overlap(a, b, floor=0.02):
    return a[0] < b[1] and b[0] < a[1] and a[2] < b[3] and b[2] < a[3] and a[4] + floor < b[5] and b[4] + floor < a[5]


def test_moved_pieces_go_with_their_hauler():
    """A moved piece's keys keep time, and at each one a resident hauling is beside it (it never moves by itself);
    hauled pieces end on the load-out stack and the hand truck where it was."""
    s = sim()
    hauls = {r.label: [(a, b) for a, b, lab, rid, why in r.acts if lab == s.haul_svc["label"]] for r in s.res}
    reach = s.haul_svc["haul"]["stack"]["reach_m"] + 0.05
    assert s.moves, "nothing was moved"
    for rid, keys in s.moves.items():
        rec = s.records[rid]
        for a, b in zip(keys, keys[1:]):
            assert b[0] >= a[0], (rid, a, b)
        for k in keys:
            near = [r.label for r in s.res for a, b in hauls[r.label] if a - 1 <= k[0] <= b + 1
                    and math.hypot(at(r.track, k[0])[0][0] - k[1], at(r.track, k[0])[0][2] - k[3]) <= reach]
            assert near, f"{rid} moves on its own at {residents.hhmm(k[0])}: {k}"
        if rid in {sl.id for sl in s.slots["haul"]}:
            assert keys[-1][1:] == [round(v, 3) for v in rec["p"]] + [0.0], (rid, keys[-1])
    places = {st["piece"]: st for st in s.stack if st["piece"]}
    assert len(places) == sum(r.hauled for r in s.res) == len(s.moves) - 1
    for rid, st in places.items():
        assert s.moves[rid][-1][1:4] == [round(v, 3) for v in st["p"]], (rid, s.moves[rid][-1], st["p"])


def test_stacked_pieces_stand_clear():
    """The hauled pieces stand in the load-out stack's kept-out box, clear of each other and of every other part of
    the place (what stands on the ground under them aside)."""
    s = sim()
    box = s.data["place"]["keep_out"][0]
    set_down = []
    for st in s.stack:
        if st["piece"]:
            rec = s.records[st["piece"]]
            set_down.append((st["piece"], footprint(st["p"], st["yaw"], navgrid.part_size(rec["kit"], rec["part"]))))
    for i, (rid, a) in enumerate(set_down):
        assert box["min"][0] <= a[0] and a[1] <= box["max"][0] and box["min"][2] <= a[2] and a[3] <= box["max"][2], \
            f"{rid} stands outside the kept-out box: {a}"
        for rid2, b in set_down[i + 1:]:
            assert not overlap(a, b), (rid, rid2)
    for o in s.scene["objects"]:
        sc = o.get("s", 1.0)
        b = footprint(o["p"], residents.yaw_of(o["q"]), navgrid.part_size(o["kit"], o["part"]),
                      [sc] * 3 if isinstance(sc, (int, float)) else sc)
        for rid, a in set_down:
            assert not overlap(a, b), f"{rid} on the stack runs into {o.get('id', o['part'])}"


if __name__ == "__main__":
    bad = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except Exception as e:  # noqa: BLE001
                bad += 1
                print("FAIL", name, "-", type(e).__name__, str(e)[:300])
    print(f"{bad} failed" if bad else "all passed")
    sys.exit(1 if bad else 0)
