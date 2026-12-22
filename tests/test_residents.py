"""Tests for the residents (tools/residents.py on tools/navgrid.py). No browser or Blender needed:

    python3 tests/test_residents.py          (or: python3 -m pytest tests/test_residents.py)

One run of the sim on tools/data/residents.json (about 15 s) backs every test: its own checks pass, it writes exactly
the files committed in site/kit/residents/, and the tracks it recorded walk only over the walkable ground, no faster
than a person walks, and put each resident at the thing it's using.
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
    top = s.data["walk"]["speed_mps"] * 1.05
    for r in s.res:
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
    nav = s.nav
    S = round(navgrid.SLOPE_TOL / navgrid.LAYER) + 1
    for r in s.res:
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
