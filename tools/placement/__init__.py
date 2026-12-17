"""Functional placement in layers: every object is placed by what it serves, and every service it needs traces back
through its own branch and shared mains to where the service enters the place (DESIGN.md §5 Needs, §9).

    rows.py      1  placement rules: what goes where, for which need
    services.py  2  service routing: mains and one branch per fixture port
    graph.py     3  the needs graph: what serves what, and each fixture's services back to their sources
    checks.py    4  rules from codes and standards, and the graph's own checks
    decay.py     5  later states (10 and 30 years on) as seeded events
    output.py    6  scenes for the viewer, world records, runs for the runs kit

Each layer reads only what the layers before it made. The data format is in README.md; run a place with
`python3 tools/place.py tools/data/<place>.json`.
"""
from . import checks, decay, graph, output, rows, services
from .model import ROOT, Place


def build(data, root=ROOT, write=True):
    """Lays out a place (a data file's path or its parsed data) through every layer. Returns the Place, with
    .states, .notes, .hits and .trace set, and .fail listing every broken rule."""
    place = Place(data, root)
    rows.place_layers(place)
    services.route(place)
    services.run_records(place)
    if write:
        output.write_runs(place)
    services.seat_run_records(place)
    place.graph = graph.Graph(place)
    place.notes = checks.run(place) + graph.check(place)
    place.states_recs, place.hits = decay.states(place)
    place.trace = place.graph.traces()
    if write:
        output.write(place, place.states_recs, place.notes, place.hits, place.trace)
    return place


def summary(place):
    """The lines the command line prints: counts, then every kept rule, note and broken rule."""
    n = {st: sum(1 for r in place.states_recs[st] if not r.gone) for st in place.states}
    out = [f"{place.pid}: " + ", ".join(f"{st} {n[st]} objects" for st in place.states) +
           f", {len(place.runs)} service runs"]
    out += ["  ok   " + line for line in place.notes]
    out += ["  note " + line for line in place.log]
    out += ["  FAIL " + line for line in place.fail]
    return out
