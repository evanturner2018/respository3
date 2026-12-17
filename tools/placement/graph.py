"""Layer 3, the needs graph: what feeds each placed thing, step by step back to where the service enters or leaves
the place. A sink's hot tap leads to its branch, the hot main, the water heater, and on through the heater's own cold
branch and circuit to the city main and the utility's service drop.

Built from what the other layers already placed, so a place needs little extra data:
  branches       a fixture's own supply, drain or circuit leads to its main
  supply mains   (flow in) lead back through "from" and "start": a heater's hot main leads to the heater, which
                 leads on through its own inputs (its cold branch, its circuit)
  drain mains    (flow out: the OUT services) lead on through "to", the same-service mains that tee off them
                 ("from": the house sewer off the building drain), and the record a receptor ("at") or an "end" sits at
  within checks  a check between two ports (port_a and port_b) connects them: an appliance's cord to its outlet,
                 a relief over the sump. port_b is the end toward the outside
  inline         a port with nothing else on it that sits on a run's path (within 2 cm) is on that run: a valve, a meter
Data keys this layer reads (all optional, the café data predates them):
  "outside"  on a main: where it enters or leaves the place ("the city water main under the street"); traces end here
  "joins"    on a main: the main it runs into without a tee (the stack into the building drain's head)
  "open"     on a row: ports its parts leave unconnected on purpose
  "strict"   on "place": the audit's findings fail the build instead of being notes
"""
import math
from collections import deque

from .geom import on_path
from .model import listify
from .services import known

OUT = ("drain", "waste", "sewer", "storm", "vent", "exhaust", "flue")
INLINE_TOL = 0.02


def flow(service):
    """'out' for services that leave through the place (drains, vents, flues), else 'in'."""
    return "out" if service in OUT else "in"


class Graph:
    """Nodes are record ids (a run's node is its record's id, drawn or not); next[node] lists the nodes one step
    toward the outside, outside[node] says where a main enters or leaves the place."""

    def __init__(self, place):
        self.place = place
        self.next, self.outside, self.ports, self.via, self.inline = {}, {}, {}, {}, {}
        self.all = {r.id: r for r in place.recs}
        self.recs = {k: r for k, r in self.all.items() if not hasattr(r, "run")}
        self.runs = {}
        mains = {m["id"]: m for m in place.runs if m["kind"] != "branch"}
        self._mains(mains)
        self._branches(mains)
        self._links()
        self._inline()

    def node(self, run):
        return run["id"] if run["kind"] == "branch" else f"{self.place.pid}/{run['id']}"

    def add(self, a, b):
        nxt = self.next.setdefault(a, [])
        if b not in nxt:
            nxt.append(b)

    def touch(self, rid, port, node, outward):
        """Something connects at a record's port; outward if it leads from the record toward the outside."""
        self.ports.setdefault((rid, port), []).append((node, outward))

    def anchor(self, ref):
        return self.place.by_row[ref["row"]][ref.get("n", 0)]

    def _mains(self, mains):
        kids = {}
        for m in mains.values():
            if m.get("from"):
                kids.setdefault(m["from"], []).append(m)
        for m in mains.values():
            n = self.node(m)
            if n in self.recs:
                raise SystemExit(f"main {m['id']} has the same id as the part {n}: rename the main")
            self.runs[n] = m
            self.next.setdefault(n, [])
            if m.get("outside"):
                self.outside[n] = m["outside"]
            ends = {k: self.anchor(m[k]) for k in ("start", "end", "at") if k in m}
            supply = flow(m["service"]) == "in"
            if supply:
                if m.get("from"):
                    self.add(n, self.node(mains[m["from"]]))
                if "start" in ends:         # a heater's outlet, a meter's outlet: back through the record's inputs
                    self.add(n, ends["start"].id)
                if "end" in ends and ends["end"] is not ends.get("start"):
                    self.add(ends["end"].id, n)     # the record this main feeds (a panel's own bus is internal)
            else:
                if m.get("to"):
                    self.add(n, self.node(mains[m["to"]]))
                for k in kids.get(m["id"], []):
                    if k["service"] == m["service"]:
                        self.add(n, self.node(k))
                for k in ("end", "at"):     # into a receptor, an interceptor, a vent's grille
                    if k in ends:
                        self.add(n, ends[k].id)
                if "start" in ends:         # an interceptor's outlet discharges into this main
                    self.add(ends["start"].id, n)
            if m.get("joins"):
                self.add(n, self.node(known(mains, m["joins"], m["id"])))
            for k, r in ends.items():
                self.touch(r.id, m[k]["port"], n, k == ("end" if supply else "start"))

    def _branches(self, mains):
        ports = {b["id"]: b["port"] for b in self.place.data.get("branches", [])}
        for run in self.place.runs:
            if run["kind"] == "branch":
                n = run["id"]
                self.runs[n] = run
                self.add(n, self.node(mains[run["main"]]))
                self.add(run["serves"], n)
                self.touch(run["serves"], ports[run["row"]], n, True)

    def _links(self):
        """Port-to-port within checks: a cord, an air gap. A port already led outward by a run keeps its run."""
        place = self.place
        live = [r for r in place.live() if r.id in self.recs]
        for k in place.data.get("checks", {}).get("within", []):
            if not (k.get("port_a") and k.get("port_b")):
                continue
            bs = [r for r in live if r.row in listify(k["b"])]
            for r in [r for r in live if r.row in listify(k["a"])]:
                if not bs or any(out for _, out in self.ports.get((r.id, k["port_a"]), [])):
                    continue
                pa = place.port(r, k["port_a"])
                s = min(bs, key=lambda s: math.hypot(*(pa[i] - place.port(s, k["port_b"])[i] for i in (0, 2))))
                self.add(r.id, s.id)
                self.touch(r.id, k["port_a"], s.id, True)
                self.touch(s.id, k["port_b"], r.id, False)
                self.via[(r.id, s.id)] = k.get("why", k["id"])

    def _inline(self):
        paths = [(n, run["path"]) for n, run in self.runs.items() if run.get("path")]
        for r in self.recs.values():
            for name in self.place.meta(r.part).get("ports", {}):
                if (r.id, name) in self.ports:
                    continue
                p = self.place.port(r, name)
                for n, path in paths:
                    if on_path(path, p, INLINE_TOL):
                        self.add(r.id, n)
                        self.touch(r.id, name, n, True)
                        self.inline.setdefault(n, []).append(r.id)
                        break

    # ---- reading it
    def reach(self, node):
        """Every node some chain from `node` passes, in the order first met."""
        seen, todo = {node: None}, deque([node])
        while todo:
            for b in self.next.get(todo.popleft(), []):
                if b not in seen:
                    seen[b] = None
                    todo.append(b)
        return list(seen)

    def reaches_outside(self, node):
        return any(n in self.outside for n in self.reach(node))

    def traces(self):
        """For records.json: the graph itself, small enough to walk in the viewer."""
        return {"outside": self.outside, "next": {k: v for k, v in self.next.items() if v},
                "links": [[a, b, why] for (a, b), why in self.via.items()]}

    # ---- printing it
    def short(self, n):
        pre = self.place.pid + "/"
        return n[len(pre):] if n.startswith(pre) else n

    def label(self, n):
        if n in self.runs:
            run = self.runs[n]
            kind = run["kind"] + (", not drawn" if run.get("draw") is False else "")
            return f"{self.short(n)}  {run['service']} {kind}, {run['size_in']} in"
        r = self.recs.get(n)
        return f"{self.short(n)}  {r.part}" if r else self.short(n)

    def serves_chain(self, rid):
        """What a record is for: its serves, and theirs, up to the need at the top."""
        out, r = [], self.all.get(rid)
        while r is not None and len(out) < 20:
            s = str(r.serves)
            out.append(self.short(s))
            r = self.all.get(s) or self.all.get(f"{self.place.pid}/{s}")
        return out

    def tree(self, node):
        """Lines showing what feeds a record or run, step by step to the outside."""
        lines, seen = [self.label(node)], {node}
        if node in self.all:
            lines.append("  for: " + " > ".join(self.serves_chain(node)))

        def walk(n, pre):
            kids = self.next.get(n, [])
            for i, k in enumerate(kids):
                last = i == len(kids) - 1
                tip = pre + ("└─ " if last else "├─ ")
                text = self.label(k)
                if (n, k) in self.via:
                    text += f"  (via: {self.via[(n, k)]})"
                on = [self.short(r) for r in self.inline.get(k, [])]
                if on:
                    text += f"  [on it: {', '.join(on)}]"
                if k in seen:
                    lines.append(tip + text + "  (above)")
                    continue
                seen.add(k)
                lines.append(tip + text)
                sub = pre + ("   " if last else "│  ")
                if k in self.outside:
                    lines.append(sub + "└─ outside: " + self.outside[k])
                walk(k, sub)

        if node in self.outside:
            lines.append("└─ outside: " + self.outside[node])
        walk(node, "")
        if len(lines) == 2 and node in self.recs:
            lines.append("  needs no services")
        return lines


def check(place):
    """The needs audit: every port of every placed part is connected (or listed open), none is fed twice, and every
    main reaches the outside. Findings are notes, or failures in a strict place."""
    g = place.graph
    strict = bool(place.data["place"].get("strict"))
    rows = {row["id"]: row for layer in place.data.get("layers", []) for row in layer.get("rows", [])}
    found, open_, n_ports = [], {}, 0
    for r in g.recs.values():
        allowed = set(rows.get(r.row, {}).get("open", []))
        for name in place.meta(r.part).get("ports", {}):
            n_ports += 1
            edges = g.ports.get((r.id, name), [])
            if not edges and name not in allowed:
                open_.setdefault((r.row, name), []).append(r.id)
            if sum(1 for _, out in edges if out) > 1:
                found.append(f"port {r.id}.{name} is fed by more than one run: "
                             + ", ".join(n for n, out in edges if out))
    for (row, name), ids in open_.items():
        found.append(f"open port: {row}.{name} on {len(ids)} record(s), {ids[0]} first: nothing connects to it "
                     "(a branch, a main's start, end or at, a port-to-port within check, a run through it), "
                     "and the row doesn't list it in open")
    mains = [n for n, run in g.runs.items() if run["kind"] != "branch"]
    stuck = [n for n in mains if not g.reaches_outside(n)]
    seen = set()
    for n in stuck:     # report where chains end, not every main that leads there
        if any(m in mains and m != n for m in g.reach(n)):
            continue
        run, led = g.runs[n], [m for m in stuck if m != n and n in g.reach(m)]
        seen.update(led + [n])
        how = ("enters", "from or start") if flow(run["service"]) == "in" else ("leaves", "to, joins or a main teeing off it")
        found.append(f"{run['id']} ({run['service']}) ends a chain" + (f" that {len(led)} more mains lead into" if led else "")
                     + f" without saying where the service {how[0]} the place: add outside, or give it {how[1]}")
    found += [f"{g.runs[n]['id']} doesn't reach the outside (its chain loops)" for n in stuck if n not in seen]
    if found:
        (place.fail if strict else place.log).extend("services: " + line for line in found)
        return []
    return [f"services: all {n_ports} ports of the placed parts are connected and all {len(mains)} mains reach "
            f"the outside ({len(g.outside)} ways in or out)"]
