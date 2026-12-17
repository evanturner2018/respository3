"""Layer 6, output: what the viewer, the runs kit and the game read. Into site/kit/<kit>/scenes/:

  <place>_<state>.json   a kitbash-scene layout per state (each object carries its record id)
  <place>.records.json   the world records (id, part, what it serves, why), the checks, and per later state only
                         the deltas (DESIGN.md §9 recipe plus deltas); "trace" holds each record's chain of needs and
                         each fixture's services back to their sources (graph.py)
  <place>.runs.json      the service runs, which tools/build_runs_kit.py turns into the place's runs kit
"""
import json
import os

from .geom import r4, r6

RECORD_KEYS = ("material", "tags", "state", "mass_kg")
RUN_KEYS = ("service", "size_in", "material", "main")


def scenes_dir(place):
    d = os.path.join(place.root, "site", "kit", place.data["place"]["kit"], "scenes")
    os.makedirs(d, exist_ok=True)
    return d


def write_runs(place):
    with open(os.path.join(scenes_dir(place), f"{place.pid}.runs.json"), "w") as f:
        json.dump({"place": place.pid, "runs": place.runs}, f, indent=1)


def layout(recs, looks=None):
    out = {"format": "kitbash-scene", "version": 1, "units": "metres", "up": "+Y"}
    if looks:
        out["looks"] = looks
    out["objects"] = []
    for r in recs:
        if r.gone:
            continue
        o = {"kit": r.kit, "part": r.part, "p": r4(r.p), "q": r6(r.q), "s": r.s if not isinstance(r.s, list) else r4(r.s),
             "id": r.id}
        if r.why:
            o["why"] = r.why
        if r.locked:
            o["l"] = 1
        out["objects"].append(o)
    return out


def records(place, states, notes, hits, trace=None):
    d = place.data
    first, later = place.states[0], place.states[1:]
    base = {r.id: r for r in states[first]}
    out = {"place": d["place"], "context": d.get("context", {}), "materials": d.get("materials", {}),
           "check": notes, "records": [], "states": {}}
    for r in states[first]:
        m = place.meta(r.part)
        e = {"id": r.id, "kit": r.kit, "part": r.part, "row": r.row, "serves": r.serves, "why": r.why,
             "p": r4(r.p), "q": r6(r.q)}
        for k in RECORD_KEYS:
            if k in m:
                e[k] = m[k]
        if hasattr(r, "run"):
            e.update({k: r.run[k] for k in RUN_KEYS if k in r.run})
        out["records"].append(e)
    for st in later:
        deltas = []
        for r in states[st]:
            b = base.get(r.id)
            if b is None:
                deltas.append({"id": r.id, "new": True, "part": r.part, "kit": r.kit, "p": r4(r.p), "q": r6(r.q),
                               "serves": r.serves, "why": r.why, "events": r.events})
                continue
            dlt = {}
            if r.gone:
                dlt["gone"] = True
            else:
                if r.part != b.part:
                    dlt["part"] = r.part
                if r4(r.p) != r4(b.p) or r6(r.q) != r6(b.q):
                    dlt["p"], dlt["q"] = r4(r.p), r6(r.q)
            if r.state:
                dlt["state"] = r.state
            if dlt:
                deltas.append({"id": r.id, **dlt, "events": [e for e in r.events if e not in b.events]})
        out["states"][st] = {"label": d["place"]["states"][st], "deltas": deltas}
    out["decay_events"] = [{"id": e["id"], "state": e["state"], "why": e.get("why", ""), "source": e.get("source", ""),
                            "hit": hits.get(e["id"])} for e in d.get("decay", [])]
    if trace is not None:
        out["trace"] = trace
    return out


def write(place, states, notes, hits, trace=None):
    sd = scenes_dir(place)
    with open(os.path.join(sd, f"{place.pid}.records.json"), "w") as f:
        json.dump(records(place, states, notes, hits, trace), f, indent=1)
    lk = looks(place)
    for st in place.states:
        with open(os.path.join(sd, f"{place.pid}_{st}.json"), "w") as f:
            json.dump(layout(states[st], lk[st]), f)


def looks(place):
    """The kit looks each state shows: every decay event's looks, from its state on."""
    out = {st: {} for st in place.states}
    for ev in place.data.get("decay", []):
        for st in place.states[place.states.index(ev["state"]):]:
            out[st].update(ev.get("looks", {}))
    return out
