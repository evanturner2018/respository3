"""Lay out a place from data, through the functional placement layers (tools/placement/, format in its README.md).

    python3 tools/place.py tools/data/cafe_corner.json                  lay out, check, write scenes, records, runs
    python3 tools/place.py tools/data/cafe_corner.json --trace sink_3comp
                                       also print what feeds a row's parts (or a record or main), to the outside
    python3 tools/place.py tools/data/cafe_corner.json --plan plan.png [--trace sink_3comp]
                                       also draw the place from above, runs coloured by service, a trace picked out
    --dry                              write nothing into site/ (for trace and plan only)

Exits 1 if any rule is broken (FAIL lines).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import placement  # noqa: E402


def find(place, key):
    """A trace target: a record or run id, with or without the place's prefix, or every record of a row."""
    g = place.graph
    for n in (key, f"{place.pid}/{key}"):
        if n in g.all or n in g.runs:
            return [n]
    return [r.id for r in place.by_row.get(key, [])]


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("data", nargs="+", help="place data files (tools/data/<place>.json)")
    ap.add_argument("--trace", help="a row, record or main to trace to the outside")
    ap.add_argument("--plan", help="write a top-view plan image (PNG) here")
    ap.add_argument("--dry", action="store_true", help="write nothing into site/")
    a = ap.parse_args(argv)
    ok = True
    for path in a.data:
        place = placement.build(path, write=not a.dry)
        print("\n".join(placement.summary(place)))
        ok = ok and not place.fail
        nodes = find(place, a.trace) if a.trace else []
        if a.trace and not nodes:
            print(f"\nnothing called {a.trace} in {place.pid}")
            ok = False
        for n in nodes:
            print("\n" + "\n".join(place.graph.tree(n)))
        if a.plan:
            from placement import plan
            plan.draw(place, a.plan, focus=nodes)
            print(f"\nplan: {a.plan}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
