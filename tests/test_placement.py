"""Tests for the functional placement layers (tools/placement/). No browser or Blender needed:

    python3 tests/test_placement.py          (or: python3 -m pytest tests/test_placement.py)

Most tests build tests/placement/demo_place.json, a complete small place, against a manifest-only kit in a temporary
root, after one edit each. The last checks that the café corner still builds to the scenes committed for it.
"""
import json
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import placement  # noqa: E402
from placement import output  # noqa: E402

DEMO = os.path.join(HERE, "placement", "demo_place.json")


def demo(edit=None, write=False, keep=False):
    """Builds the demo place (after `edit(data)`) in a temporary root holding only the demo kit's manifest."""
    data = json.load(open(DEMO))
    if edit:
        edit(data)
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "site", "kit", "demo"))
    shutil.copy(os.path.join(HERE, "placement", "demo_kit.json"), os.path.join(root, "site", "kit", "demo", "kit.json"))
    place = placement.build(data, root=root, write=write)
    if not keep:
        shutil.rmtree(root)
    return place


def main_of(data, mid):
    return next(m for m in data["mains"] if m["id"] == mid)


def test_demo_builds_clean():
    place = demo()
    assert not place.fail, place.fail
    assert any(n.startswith("services: all 11 ports") for n in place.notes), place.notes


def test_every_fixture_traces_to_the_outside():
    g = demo().graph
    for rid, r in g.recs.items():
        if g.place.meta(r.part).get("ports"):
            assert g.reaches_outside(rid), rid
    sink = g.reach("demo_room/sink/00")
    # the hot tap leads through the heater, and the heater on through its own cold branch and circuit
    for n in ("demo_room/heater/00", "demo_room/heater/00/cold_heater", "demo_room/heater/00/circuit",
              "demo_room/water_service", "demo_room/elec_service", "demo_room/stack", "demo_room/building_drain"):
        assert n in sink, n


def test_cords_and_inline_valves_connect():
    g = demo().graph
    assert g.next["demo_room/fridge/00"] == ["demo_room/rc_fridge/00"]
    assert g.via[("demo_room/fridge/00", "demo_room/rc_fridge/00")] == "a 6 ft cord reaches its outlet"
    assert g.inline["demo_room/water_service"] == ["demo_room/shutoff/00"]
    # a non-port within check is only a distance rule, never a connection
    assert "demo_room/sink/00" not in g.next.get("demo_room/sink/00/towels00", [])


def test_open_port_fails_a_strict_place():
    def no_cord(d):
        d["checks"]["within"] = [k for k in d["checks"]["within"] if k["id"] != "cord_fridge"]
    place = demo(no_cord)
    assert any("open port: fridge.power" in f for f in place.fail), place.fail


def test_open_ports_can_be_listed():
    def no_cord(d):
        d["checks"]["within"] = [k for k in d["checks"]["within"] if k["id"] != "cord_fridge"]
        for layer in d["layers"]:
            for row in layer["rows"]:
                if row["id"] in ("fridge", "rc_fridge"):
                    row["open"] = ["power"]
    assert not demo(no_cord).fail


def test_valve_off_its_pipe_is_an_open_port():
    def lift(d):
        d["layers"][1]["rows"][3]["at"] = [[2.8, 0.4, 1.4, 0]]
    place = demo(lift)
    assert any("open port: shutoff.axis" in f for f in place.fail), place.fail


def test_missing_outside_names_where_the_chain_ends():
    def no_sewer(d):
        del main_of(d, "building_drain")["outside"]
    place = demo(no_sewer)
    assert len(place.fail) == 1 and "building_drain (drain) ends a chain that 1 more mains lead into" in place.fail[0], \
        place.fail


def test_stack_needs_joins():
    def no_joins(d):
        del main_of(d, "stack")["joins"]
    place = demo(no_joins)
    assert any("stack (drain) ends a chain" in f for f in place.fail), place.fail


def test_lenient_place_notes_instead_of_failing():
    def lenient(d):
        d["place"]["strict"] = False
        del main_of(d, "building_drain")["outside"]
    place = demo(lenient)
    assert not place.fail and any("building_drain" in n for n in place.log)


def test_rows_are_seeded_independently():
    a = {r.id: (r.p, r.q) for r in demo().recs}
    def move_valve(d):
        d["layers"][1]["rows"][3]["at"] = [[2.8, 0.25, 1.0, 0]]
    b = {r.id: (r.p, r.q) for r in demo(move_valve).recs}
    assert a.keys() == b.keys()
    moved = [k for k in a if a[k] != b[k]]
    assert moved == ["demo_room/shutoff/00"], moved
    assert a == {r.id: (r.p, r.q) for r in demo().recs}   # same data, same place


def test_run_lays_parts_end_to_end():
    def run(to):
        def edit(d):
            d["layers"][0]["rows"].append({"id": "towel_run", "run": {"from": [0.5, 0, -1.0], "to": to, "yaw": 90,
                                           "parts": ["towels", "towels", "towels"]}, "serves": "staff", "why": "a test"})
        return edit
    place = demo(run([0.5, 0, -1.9]))
    recs = place.by_row["towel_run"]
    assert [r.id for r in recs] == ["demo_room/towel_run/00", "demo_room/towel_run/01", "demo_room/towel_run/02"]
    assert [[round(v, 3) for v in r.p] for r in recs] == [[0.5, 0, -1.15], [0.5, 0, -1.45], [0.5, 0, -1.75]]
    assert not [f for f in place.fail if "towel_run" in f], place.fail
    short = demo(run([0.5, 0, -2.0]))
    assert "run towel_run: its parts add up to 0.900 m, the run is 1.000 m" in short.fail, short.fail


def test_run_parts_can_carry_their_own_why():
    def edit(d):
        d["layers"][0]["rows"].append({"id": "towel_run", "run": {"from": [0.5, 0, -1.0], "to": [0.5, 0, -1.9],
                                       "yaw": 90, "parts": [{"part": "towels", "why": "the first lot"}, "towels",
                                                            {"part": "towels"}]},
                                       "serves": "staff", "why": "the row's reason"})
    recs = demo(edit).by_row["towel_run"]
    assert [r.why for r in recs] == ["the first lot", "the row's reason", "the row's reason"]
    assert [round(r.p[2], 3) for r in recs] == [-1.15, -1.45, -1.75]


def test_run_can_repeat_storey_over_storey():
    def edit(d):
        d["layers"][0]["rows"].append({"id": "towel_run", "run": {"from": [0.5, 0, -1.0], "to": [0.5, 0, -1.6],
                                       "yaw": 90, "parts": ["towels", "towels"], "up": {"step": 0.4, "count": 3}},
                                       "serves": "staff", "why": "a test"})
    place = demo(edit)
    recs = place.by_row["towel_run"]
    assert [r.id[-2:] for r in recs] == ["00", "01", "02", "03", "04", "05"]
    assert [[round(v, 3) for v in r.p] for r in recs] == [[0.5, y, z] for y in (0, 0.4, 0.8) for z in (-1.15, -1.45)]
    assert not [f for f in place.fail if "towel_run" in f], place.fail


def test_attach_can_stack_on_each_floor_and_the_roof():
    def edit(d):
        d["layers"][0]["rows"].append({"id": "lots", "run": {"from": [0.5, 0, -1.0], "to": [0.5, 0, -1.2], "yaw": 90,
                                       "parts": [{"part": "valve", "storeys": 3}, {"part": "valve", "storeys": 1}]},
                                       "open": ["axis"], "serves": "staff", "why": "two buildings, three storeys and one"})
        d["layers"][0]["rows"].append({"id": "floors", "part": "valve", "attach": {"to": "lots",
                                       "offsets": [[0, 0.4, 0, 0], [0, 0.4, -0.2, 180]], "up": {"step": 0.4, "each": "floor"}},
                                       "open": ["axis"], "why": "front and back on every floor above the ground"})
        d["layers"][0]["rows"].append({"id": "roofs", "part": "valve", "attach": {"to": "lots", "offsets": [[0, 0.4, 0, 0]],
                                       "up": {"step": 0.4, "each": "roof"}}, "open": ["axis"], "why": "on the roof"})
    place = demo(edit)
    floors = place.by_row["floors"]
    assert [r.id for r in floors] == [f"demo_room/lots/00/floors{n:02d}" for n in range(4)], [r.id for r in floors]
    assert [round(r.p[1], 3) for r in floors] == [0.4, 0.8, 0.4, 0.8]          # the one-storey lot gets no floors
    assert [round(r.p[0], 3) for r in floors] == [0.5, 0.5, 0.3, 0.3]          # the back ones 0.2 m in, along -x
    roofs = place.by_row["roofs"]
    assert [(r.serves, round(r.p[1], 3)) for r in roofs] == [("demo_room/lots/00", 1.2), ("demo_room/lots/01", 0.4)]

    def no_storeys(d):
        edit(d)
        d["layers"][0]["rows"][-3]["run"]["parts"][1] = "valve"
    try:
        demo(no_storeys)
        raise AssertionError("a parent without storeys must stop the build")
    except SystemExit as e:
        assert "demo_room/lots/01 doesn't say how many storeys" in str(e), e


def test_attach_part_can_follow_the_parents_part():
    def edit(d):
        d["layers"][1]["rows"].append({"id": "by_kind", "part": {"sink": "towels", "heater": "valve"},
                                       "attach": {"to": ["sink", "heater", "shutoff"], "offsets": [[0, 0, 0.5, 0]]},
                                       "open": ["axis"], "why": "one each, by the kind of parent"})
    place = demo(edit)
    got = {r.serves: r.part for r in place.by_row["by_kind"]}
    assert got == {"demo_room/sink/00": "towels", "demo_room/heater/00": "valve"}, got   # the shutoff gets none
    assert not place.fail, place.fail


def test_paving_lays_a_walk_flag_by_flag():
    def edit(pit_x=None):
        def e(d):
            rows = d["layers"][0]["rows"]
            if pit_x is not None:
                rows.append({"id": "pits", "part": "pit", "at": [[pit_x, 0.0, 2.5, 0]], "serves": "street",
                             "why": "a tree pit at the curb"})
            rows.append({"id": "walk", "part": "flag", "serves": "pedestrians", "why": "a test walk",
                         "paving": {"from": [0.0, 0.15, 0.0], "to": [20.0, 0.15, 0.0], "out": [0, 1], "width": 3.2,
                                    "ends": [6.0], "holes_of": ["pits"] if pit_x is not None else [],
                                    "curb": {"part": "curb", "from": 0.0, "to": 20.0}}})
        return e
    place = demo(edit())
    recs = place.by_row["walk"]
    flags = [r for r in recs if r.part == "flag"]
    stones = [r for r in recs if r.part == "curb"]
    # frontages of 6 m (four 1.5 m flags) and 14 m (nine of 1.56 m), two rows across the 3.2 m: 26 flags
    assert len(flags) == 26 and flags[0].id == "demo_room/walk/f0-0", [r.id for r in flags][:3]
    area = sum(r.s[0] * 1.524 * r.s[2] * 1.524 for r in flags)
    assert abs(area - 20.0 * 3.2) < 1e-3, area                      # the flags cover the walk exactly
    assert all(abs(r.p[1] - (0.15 - 0.102)) < 1e-9 for r in flags)  # tops at the walk
    # a 20 m curb: five 12 ft stones and a closer in the middle, each a joint short of its length
    assert [r.id.split("/")[-1] for r in stones] == [f"k{n}" for n in range(6)], [r.id for r in stones]
    assert sorted(round(r.s[0] * 3.658 + 0.006, 3) for r in stones)[0] == 1.712, [r.s for r in stones]
    assert all(abs(r.p[2] - (3.2 + 0.076)) < 1e-9 for r in stones), [r.p for r in stones]
    assert not [f for f in place.fail if "walk" in f], place.fail
    cut = demo(edit(pit_x=3.0))                   # the pit's 3.048 x 1.219 m opening, off the flags
    flags = [r for r in cut.by_row["walk"] if r.part == "flag"]
    area = sum(r.s[0] * 1.524 * r.s[2] * 1.524 for r in flags)
    assert abs(area - (20.0 * 3.2 - 3.048 * 1.219)) < 1e-3, area
    assert any(r.id.endswith("a") for r in flags)                 # cut flags carry a letter per piece


def test_apart_can_measure_from_the_parts_origins():
    def edit(centres, origin=None):
        def e(d):
            d["checks"]["apart"] = [{"id": "fridge_sink", "a": "fridge", "b": "sink", "min": 2.0, "why": "a test",
                                     **({"centres": True} if centres else {})}]
            if origin:
                d["parts"].setdefault("fridge", {})["origin"] = origin
        return e
    boxes = demo(edit(False))                  # 1.65 m between the boxes
    assert any("closest 1.65 m between" in f for f in boxes.fail), boxes.fail
    mids = demo(edit(True))                    # 2.30 m between their middles
    assert not mids.fail, mids.fail
    assert any("closest 2.30 m between demo_room/fridge/00 and demo_room/sink/00 (centre to centre)" in n
               for n in mids.notes), mids.notes
    pole = demo(edit(True, origin=[1.0, 0, 0]))   # measured from the fridge's origin, 1 m toward the sink
    assert any("closest 1.31 m between" in f for f in pole.fail), pole.fail


def test_place_by_origin_keeps_its_height():
    """A part modelled from a point that isn't its bottom (a turret from its building's corner on the ground) sits
    with that point at the row's spot: its pivot rises by how far its bottom is above the point."""
    def e(d):
        d["parts"].setdefault("fridge", {}).update(place_by="origin", origin=[0.2, -3.5, 0.0])
    plain, lifted = demo(), demo(e)
    a, b = plain.by_row["fridge"][0], lifted.by_row["fridge"][0]
    assert abs(b.p[1] - a.p[1] - 3.5) < 1e-9, (a.p, b.p)
    assert abs(math.dist([a.p[0], a.p[2]], [b.p[0], b.p[2]]) - 0.2) < 1e-9, (a.p, b.p)


def test_separate_keeps_water_off_the_sewer():
    def edit(min_=3.05, cross=0.46, y=0.3):
        def e(d):
            d["mains"].insert(2, {"id": "cross_main", "service": "cold", "size_in": 1, "material": "copper", "axis": "x",
                                  "from": "water_service", "path": [[2.8, 0.3, 0.5], [-2.0, y, 0.5]],
                                  "why": "a main over the building drain"})
            d["checks"]["separate"] = [{"id": "water_sewer", "a": ["water_service", "cross_main"],
                                        "b": "building_drain", "min": min_, "cross": cross, "above": "a",
                                        "why": "a test"}]
        return e
    ok = demo(edit())
    assert not ok.fail, ok.fail
    line = next(n for n in ok.notes if n.startswith("separate water_sewer"))
    assert "at least 0.84 m apart in height (cross_main and building_drain)" in line, line
    assert "elsewhere at least 3.74 m apart in plan (water_service and building_drain)" in line, line
    near = demo(edit(min_=4.0, cross=1.0))     # alongside within 4 m: it must clear the drain by 1 m in height
    assert any("water_service only 0.84 m from building_drain" in f for f in near.fail), near.fail
    low = demo(edit(y=-0.2))
    assert any("cross_main only 0.44 m from building_drain" in f for f in low.fail), low.fail
    under = demo(edit(y=-1.5))
    assert any("cross_main under building_drain" in f for f in under.fail), under.fail


def test_written_files_carry_the_trace():
    place = demo(write=True, keep=True)
    sd = os.path.join(place.root, "site", "kit", "demo", "scenes")
    try:
        assert sorted(os.listdir(sd)) == ["demo_room.json", "demo_room.records.json", "demo_room.runs.json"]
        rec = json.load(open(os.path.join(sd, "demo_room.records.json")))
        assert rec["trace"]["outside"]["demo_room/water_service"] == "the city water main under the street"
        assert rec["trace"]["next"]["demo_room/fridge/00"] == ["demo_room/rc_fridge/00"]
    finally:
        shutil.rmtree(place.root)


def test_cafe_builds_to_its_committed_scenes():
    data = os.path.join(ROOT, "tools", "data", "cafe_corner.json")
    if not os.path.exists(data):
        return
    place = placement.build(data, write=False)
    sd = os.path.join(ROOT, "site", "kit", "cafe", "scenes")
    assert output.layout(place.recs) == json.load(open(os.path.join(sd, "cafe_corner.json")))
    runs = json.load(open(os.path.join(sd, "cafe_corner.runs.json")))
    assert json.loads(json.dumps({"place": place.pid, "runs": place.runs})) == runs
    rec = output.records(place, place.notes)
    want = json.load(open(os.path.join(sd, "cafe_corner.records.json")))
    want.pop("trace", None)
    assert json.loads(json.dumps(rec)) == want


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
