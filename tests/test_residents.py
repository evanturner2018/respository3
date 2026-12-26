"""Tests for the residents: tools/residents.py prepares the place (on tools/navgrid.py), site/app/life.js lives in it
(run here with node, as the viewer runs it live). No browser or Blender needed:

    python3 tests/test_residents.py          (or: python3 -m pytest tests/test_residents.py)

One preparation of tools/data/residents.json (about 35 s) and one run back every test: its own checks pass, the
preparation writes exactly the files committed in site/kit/residents/, the tracks the run recorded walk only over each
kind's own walkable ground, no faster than that kind walks, and put each resident at the thing it's using, and the
pieces of the place it moved (the salvage yard's hand truck and scrap) only move beside their hauler and end where
they're set down, clear of each other and of the rest of the place. Kinds differ only by data: a raccoon's ground
isn't a person's, and the crowd rule that draws people to company puts a raccoon off where people are. A seed gives
the same run every time, and a new seed a different one.
"""
import functools
import json
import math
import os
import subprocess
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
def place():
    return residents.Place(json.load(open(DATA)))


@functools.lru_cache(maxsize=None)
def world():
    """The prepared world, written where node can read it: (dict, path)."""
    w = place().world()
    path = os.path.join(tempfile.mkdtemp(), "world.json")
    residents.write(path, w)
    return w, path


@functools.lru_cache(maxsize=None)
def run(seed=0):
    return residents.run(world()[1], seed)


def people():
    return run()["trace"]["residents"]


def svc_by_label(label):
    return next(s for s in place().data["services"] if s["label"] == label)


def at(track, t):
    """Where a track puts its resident at time t, as the viewer does: between the keys either side of t."""
    i = max(i for i, k in enumerate(track) if k[0] <= t)
    a, b = track[i], track[min(i + 1, len(track) - 1)]
    f = min(1, (t - a[0]) / (b[0] - a[0])) if b[0] > a[0] else 0
    return [a[j] + (b[j] - a[j]) * f for j in (1, 2, 3)], a[4]


def test_checks_pass():
    bad = [line for line in run()["checks"] if not line.startswith("ok")]
    assert not bad, bad


def test_committed_files_are_current():
    """site/kit/residents/ is made by tools/residents.py: edit the data and rerun it, never the files."""
    data = place().data
    got = {"kit.json": residents.kit_json(data["place"]), f"{data['place']['id']}.world.json": world()[0]}
    for name, obj in got.items():
        assert json.loads(json.dumps(obj)) == json.load(open(os.path.join(OUT, name))), \
            f"{name} is out of date: run tools/residents.py"


def test_tracks_keep_time_and_walking_pace():
    tr = run()["trace"]
    for r in tr["residents"]:
        top = place().data["kinds"][r["kind"]]["body"]["speed_mps"] * 1.05
        keys = r["track"]
        assert keys[0][0] == tr["start"] and keys[-1][0] == tr["end"], r["label"]
        for a, b in zip(keys, keys[1:]):
            assert b[0] >= a[0], (r["label"], a, b)
            if a[4] == 0 and b[4] == 0 and b[0] > a[0]:                # keys' times are rounded to 0.1 s
                v = math.dist(a[1:4], b[1:4]) / (b[0] - a[0] + 0.1)
                assert v <= top, f"{r['label']} moves at {v:.2f} m/s from {a} to {b}"
        assert all(a[1] is not None for a in r["acts"]), f"{r['label']} has an act with no end after the days"


def test_walks_stay_on_walkable_ground():
    """Every stretch walked crosses only spots a body fits, the ground under it at the height the viewer moves the
    body there (give or take a layer): no walking through walls, furniture or air, nor sinking into a stair."""
    S = round(navgrid.SLOPE_TOL / navgrid.LAYER) + 1
    for r in people():
        nav = place().kinds[r["kind"]].nav
        for a, b in zip(r["track"], r["track"][1:]):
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
                    f"{r['label']} walks off the ground at {x:.2f}, {y:.2f}, {z:.2f} ({a} to {b})"


def test_residents_are_at_what_they_use():
    """At the end of each act the resident is at the record the act names: on it when it's a seat or a bed, else
    within reach of it."""
    recs = place().records
    for r in people():
        for start, end, label, rid, why in r["acts"]:
            assert rid in recs, (r["label"], rid)
            rec = recs[rid]
            size = navgrid.part_size(rec["kit"], rec["part"])
            reach = 0.5 * math.hypot(size[0], size[2]) + 0.65
            p, pose = at(r["track"], end - 1)
            d = math.hypot(p[0] - rec["p"][0], p[2] - rec["p"][2])
            assert d <= reach, f"{r['label']} is {d:.2f} m from {rid} at the end of '{label}' ({start}-{end})"
            assert abs(p[1] - rec["p"][1]) < 1.2, (r["label"], rid, p, rec["p"])
            assert pose == residents.POSES[svc_by_label(label)["pose"]], (r["label"], label, pose)


def test_each_kind_walks_its_own_ground():
    """A raccoon's walkable ground comes from its own body: it runs where a person has no head room, and with the
    doors shut to it, it can't reach the tavern's stools that people eat on."""
    pl = place()
    man, coon = pl.kinds["human"].nav, pl.kinds["raccoon"].nav
    low = [c for c in coon.cells if man.idx[tuple(c)] < 0]
    assert len(low) > 1000, f"only {len(low)} spots for a raccoon that a person can't stand on"
    stool = next(r for r in pl.records.values() if r["part"] == "stool" and r.get("serves") == "tavern")
    assert pl.spot(pl.kinds["human"], stool["p"], navgrid.part_size("cafe", "stool")) is not None
    assert pl.spot(pl.kinds["raccoon"], stool["p"], navgrid.part_size("cafe", "stool")) is None
    assert all(s["kind"] == "human" for s in world()[0]["slots"] if s["svc"] in ("eat", "sleep", "repair"))


CROWD = """
import { readFileSync } from "node:fs";
import { Life } from "%s";
const life = new Life(JSON.parse(readFileSync(process.argv[1], "utf8")));
const coon = life.res.find((r) => r.kind.id === "raccoon"), people = life.res.filter((r) => r.kind.id === "human");
const forage = life.svcs.forage, bin = life.slots.forage[0], stools = life.slots.eat;
const out = { alone: life.crowd(coon, forage, bin.use_at, 0)[0] };
const near = { use_at: [bin.use_at[0] + 2, bin.use_at[1], bin.use_at[2]] };
people[0].act = { svc: life.svcs.eat, slot: near, arrive: 0 };
people[1].act = { svc: life.svcs.eat, slot: stools[0], arrive: 0 };
const [f, there] = life.crowd(coon, forage, bin.use_at, 0);
Object.assign(out, { one: f, who: there.map((q) => q.id), first: people[0].id });
people[1].act.slot = near;
out.two = life.crowd(coon, forage, bin.use_at, 0)[0];
coon.act = { svc: forage, slot: stools[1], arrive: 0 };
out.company = life.others_near(people[2], stools[1].use_at, 0).includes(coon);
process.stdout.write(JSON.stringify(out));
"""


def test_crowd_draws_people_and_puts_a_raccoon_off():
    """One rule for both: a crowd factor counts whom the offer names near its spot. A person settled by the tavern's
    dumpster puts the raccoon off raiding it (0.3 of the offer, none with two); company counts only people, so a
    raccoon at the bar would be no one's company."""
    js = CROWD % os.path.join(ROOT, "site", "app", "life.js")
    out = json.loads(subprocess.run(["node", "--input-type=module", "-e", js, world()[1]], capture_output=True,
                                    text=True, check=True).stdout)
    assert out["alone"] == 1.0, out
    assert out["who"] == [out["first"]] and abs(out["one"] - 0.3) < 1e-9, out
    assert out["two"] == 0.0, out
    assert not out["company"], "a raccoon isn't company"


def test_a_seed_gives_its_own_run():
    """The viewer's new runs: the same seed lives the same days twice, another seed different ones (from starting
    needs shuffled a little), and seed 0 is the data as written."""
    a, b = run(7)["trace"], residents.run(world()[1], 7)["trace"]
    assert a == b, "a seed lives the same days every time"
    acts = lambda tr: [[x[:4] for x in r["acts"]] for r in tr["residents"]]
    assert acts(a) != acts(run()["trace"]), "a new run's days differ from the data as written"
    assert run()["trace"]["seed"] == 0 and a["seed"] == 7


def footprint(p, yaw, size, scale=(1, 1, 1)):
    """A placed part's box from its size, as [x0, x1, z0, z1, y0, y1]: the bounds of its turned footprint."""
    hx, hz = size[0] * scale[0] / 2, size[2] * scale[2] / 2
    c, sn = math.cos(yaw), math.sin(yaw)
    xs, zs = zip(*[(p[0] + x * c + z * sn, p[2] - x * sn + z * c) for x in (-hx, hx) for z in (-hz, hz)])
    return [min(xs), max(xs), min(zs), max(zs), p[1], p[1] + size[1] * scale[1]]


def overlap(a, b, floor=0.02):
    return a[0] < b[1] and b[0] < a[1] and a[2] < b[3] and b[2] < a[3] and a[4] + floor < b[5] and b[4] + floor < a[5]


def haul_svc():
    return next(s for s in place().data["services"] if s.get("haul"))


def test_moved_pieces_go_with_their_hauler():
    """A moved piece's keys keep time, and at each one a resident hauling is beside it (it never moves by itself);
    hauled pieces end on the load-out stack and the hand truck where it was."""
    res, tr = run(), run()["trace"]
    h = haul_svc()
    hauls = {r["label"]: [(a, b) for a, b, lab, rid, why in r["acts"] if lab == h["label"]] for r in tr["residents"]}
    reach = h["haul"]["stack"]["reach_m"] + 0.05
    moves = {m["id"]: m["keys"] for m in tr["moves"]}
    assert moves, "nothing was moved"
    trucks = {s["rec"] for s in world()[0]["slots"] if s["svc"] == h["id"]}
    for rid, keys in moves.items():
        rec = place().records[rid]
        for a, b in zip(keys, keys[1:]):
            assert b[0] >= a[0], (rid, a, b)
        for k in keys:
            near = [r["label"] for r in tr["residents"] for a, b in hauls[r["label"]] if a - 1 <= k[0] <= b + 1
                    and math.hypot(at(r["track"], k[0])[0][0] - k[1], at(r["track"], k[0])[0][2] - k[3]) <= reach]
            assert near, f"{rid} moves on its own at {k}"
        if rid in trucks:
            assert keys[-1][1:] == [round(v, 3) for v in rec["p"]] + [0.0], (rid, keys[-1])
    places = {st["piece"]: st for st in res["end"]["stack"] if st["piece"]}
    assert len(places) == sum(res["end"]["hauled"].values()) == len(moves) - 1
    for rid, st in places.items():
        assert moves[rid][-1][1:4] == [round(v, 3) for v in st["p"]], (rid, moves[rid][-1], st["p"])


def test_stacked_pieces_stand_clear():
    """The hauled pieces stand in the load-out stack's kept-out box, clear of each other and of every other part of
    the place (what stands on the ground under them aside)."""
    pl = place()
    box = pl.data["place"]["keep_out"][0]
    set_down = []
    for st in run()["end"]["stack"]:
        if st["piece"]:
            rec = pl.records[st["piece"]]
            set_down.append((st["piece"], footprint(st["p"], st["yaw"], navgrid.part_size(rec["kit"], rec["part"]))))
    for i, (rid, a) in enumerate(set_down):
        assert box["min"][0] <= a[0] and a[1] <= box["max"][0] and box["min"][2] <= a[2] and a[3] <= box["max"][2], \
            f"{rid} stands outside the kept-out box: {a}"
        for rid2, b in set_down[i + 1:]:
            assert not overlap(a, b), (rid, rid2)
    for o in pl.scene["objects"]:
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
