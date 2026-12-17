"""Layer 5, output: what the viewer, the runs kit and the game read. Into site/kit/<kit>/scenes/:

  <place>.json           the kitbash-scene layout (each object carries its record id)
  <place>.records.json   the world records (id, part, what it serves, why) and the checks; "trace" holds each
                         record's chain of needs and each fixture's services back to their sources (graph.py)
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


def layout(recs):
    out = {"format": "kitbash-scene", "version": 1, "units": "metres", "up": "+Y", "objects": []}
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


def records(place, notes, trace=None):
    d = place.data
    out = {"place": d["place"], "context": d.get("context", {}), "materials": d.get("materials", {}),
           "check": notes, "records": []}
    for r in place.recs:
        m = place.meta(r.part)
        e = {"id": r.id, "kit": r.kit, "part": r.part, "row": r.row, "serves": r.serves, "why": r.why,
             "p": r4(r.p), "q": r6(r.q)}
        for k in RECORD_KEYS:
            if k in m:
                e[k] = m[k]
        if hasattr(r, "run"):
            e.update({k: r.run[k] for k in RUN_KEYS if k in r.run})
        out["records"].append(e)
    if trace is not None:
        out["trace"] = trace
    return out


def write(place, notes, trace=None):
    sd = scenes_dir(place)
    with open(os.path.join(sd, f"{place.pid}.records.json"), "w") as f:
        json.dump(records(place, notes, trace), f, indent=1)
    with open(os.path.join(sd, f"{place.pid}.json"), "w") as f:
        json.dump(layout(place.recs), f)
