"""Residents: whatever lives in a place, each moved only by its own needs (DESIGN.md §6.5).

    python3 tools/residents.py tools/data/residents.json             run, check, write the viewer's files
    python3 tools/residents.py tools/data/residents.json --dry       run and check only
    python3 tools/residents.py tools/data/residents.json --plan walk.png   also draw each kind's walkable ground

Nothing here knows what a person or a raccoon is. The data names kinds; a kind is a body (its size, speed and the
ground it fits, tools/navgrid.py), its needs (levels that drain by the hour, or amounts it holds, like money), a body
clock, how it chooses, and the checks it must pass. Services are what things offer, to the kinds they name: the parts
that offer them (`kit/part`, so the offers are the place's real records), the place they must serve (`at`: "home",
a record's `serves`, or "any"), what using them takes once (`start`) and gives or takes by the hour (`per_h`, from
the user's needs and holdings or from the place's stocks), and when they're open. Each minute every resident's needs
drain; when a resident is free it scores every offer it can reach by the most pressing need the offer meets, times a
crowd factor for offers that count who is near (company draws people, people scare a raccoon off), less for a long
walk, and goes to the best one by its own walkable ground. Hauling moves the place's own pieces: a hauler wheels a
piece from its pile to the scale, then to the load-out stack, and the trace records where each piece was when.
Nothing is scheduled.

Writes site/kit/residents/kit.json (an example scene: the place's layout with its residents) and
site/kit/residents/<place>.json (each resident's moves, acts with the reason for each, and needs, plus the moved
pieces, for the viewer to play back). Exits 1 if a check fails.
"""
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import navgrid  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POSES = {"stand": 0, "sit": 1, "lie": 2}
GET_UP_S = 2                                                 # seconds to get up, or to sit or lie down


def yaw_of(q):
    """The turn about Y of a record's quaternion (x, y, z, w), radians."""
    x, y, z, w = q
    return math.atan2(2 * (w * y + x * z), 1 - 2 * (y * y + z * z))


def hhmm(t):
    d, s = divmod(int(t), 86400)
    return f"day {d + 1} {s // 3600:02d}:{s % 3600 // 60:02d}"


def names(people):
    people = [p.label for p in people]
    return people[0] if len(people) == 1 else ", ".join(people[:-1]) + " and " + people[-1]


class Kind:
    """A kind of resident: its body and the ground it fits, its needs, its body clock and how it chooses."""

    def __init__(self, kid, d, sim):
        self.id, self.d, self.label = kid, d, d["label"]
        self.body = d["body"]
        self.speed = self.body["speed_mps"]
        self.needs = d["needs"]
        self.drains = [n for n, nd in self.needs.items() if not nd.get("held")]
        self.order = self.drains + [n for n, nd in self.needs.items() if nd.get("held")]
        self.u = sim.data["urge"]                     # one choice rule for every kind
        self.near_m = d["near_m"]
        place = sim.data["place"]
        self.nav = navgrid.Nav(sim.scene, open_parts=d.get("open", place["open"]),
                               keep_out=place.get("keep_out", ()), body=self.body)
        lab, self.sizes = self.nav.components()
        self.main = lab == 0


class Slot:
    """One record (or one side of a bed) offering one service to one kind: where it is and the spot to use it."""

    def __init__(self, svc, rec, node, kind, side=0):
        self.svc, self.rec, self.node, self.kind = svc, rec, node, kind
        self.id = rec["id"]
        self.key = (rec["id"], side)                  # what one resident at a time can use, across services
        kp = f"{rec['kit']}/{rec['part']}"
        pose = svc["pose"]
        p = list(map(float, rec["p"]))
        self.yaw = yaw_of(rec["q"])
        if pose == "sit":
            seat = svc["seat_m"] if isinstance(svc["seat_m"], (int, float)) else svc["seat_m"][kp]
            self.use_at = [p[0], p[1] + seat, p[2]]
        elif pose == "lie":
            off = side * svc.get("sides_m", 0.0)      # along the bed's width: its own x axis
            self.use_at = [p[0] + off * math.cos(self.yaw), p[1] + svc["lie_m"], p[2] - off * math.sin(self.yaw)]
        else:
            self.use_at = [round(float(v), 3) for v in kind.nav.pos[node]]
        self.pose = POSES[pose]

    @property
    def place(self):
        return self.rec.get("serves")


class Resident:
    def __init__(self, data, kind, home, days):
        self.d, self.kind = data, kind
        self.id, self.label = data["id"], data["label"]
        self.home_slot, self.home = home, home.place  # its own bed or den, and the place that serves
        self.has = {n: float(data["start"][n]) for n in kind.needs}   # need levels (0-1) and amounts held
        self.enough = data.get("enough", {})
        self.node = home.node
        self.act = None            # {svc, slot, start, arrive, end?, busy?, pay?, why, score}
        self.track, self.acts, self.samples = [], [], []
        self.low = {n: 0 for n in kind.drains}    # the current and the longest run of minutes nearly empty
        self.low_max = {n: 0 for n in kind.drains}
        self.last_slot = None
        self.shift = None                         # (service id, end): a shift the resident comes back to
        self.times, self.hours = {}, {}           # by service: acts started, hours spent using it
        self.hauled = 0
        self.with_h = [0.0] * days                # hours spent near others of its kind, by day
        self.close = {}                           # check index -> minutes spent too close to whoever it avoids


class Sim:
    def __init__(self, data):
        self.data = data
        place = data["place"]
        self.scene = json.load(open(os.path.join(REPO, place["scene"])))
        self.records = {r["id"]: r for r in json.load(open(os.path.join(REPO, place["records"])))["records"]}
        self.kinds = {k: Kind(k, d, self) for k, d in data["kinds"].items()}
        self.svcs = {s["id"]: s for s in data["services"]}
        self.stocks = {k: float(v["start"]) for k, v in data["stocks"].items()}
        self.users = {}                                       # slot key -> the resident using it
        self.moves = {}                                       # record id -> [[t, x, y, z, turn], ...]
        self.t = 0.0
        self.problems = []
        self._slots()
        self._haul()
        self._residents()

    # -- the offers: every record each service names, with its spot on its kind's main ground
    def spot(self, kind, p, size):
        return kind.nav.spot(p, reach=0.5 * math.hypot(size[0], size[2]) + 0.6, among=kind.main)

    def _slots(self):
        self.slots = {k: [] for k in self.svcs}
        for rec in self.records.values():
            kp = f"{rec['kit']}/{rec['part']}"
            for svc in self.svcs.values():
                if kp not in svc["parts"] or (svc["at"] not in ("home", "any") and rec.get("serves") != svc["at"]):
                    continue
                if rec["id"] in svc.get("leave_out", {}):
                    continue
                for kind in (self.kinds[k] for k in svc["for"]):
                    node = self.spot(kind, rec["p"], navgrid.part_size(rec["kit"], rec["part"]))
                    if node is None:
                        self.problems.append(f"{rec['id']} ({svc['id']}): no spot for a {kind.id} to use it on "
                                             f"its walkable ground")
                        continue
                    for side in ((-1, 1) if svc.get("sides_m") else (0,)):
                        self.slots[svc["id"]].append(Slot(svc, rec, node, kind, side))

    def _haul(self):
        """The pieces a hauling service moves, the scale they're weighed on and the stack they go to."""
        self.pieces, self.stack, self.haul_svc = [], [], None
        for svc in self.svcs.values():
            h = svc.get("haul")
            if not h:
                continue
            kind = self.kinds[svc["for"][0]]
            nav = kind.nav
            scale = self.records[h["scale"]]
            self.scale = {"rec": scale, "node": self.spot(kind, scale["p"], navgrid.part_size(scale["kit"],
                                                                                               scale["part"])),
                          "top": [scale["p"][0], scale["p"][1] + h["platform_m"], scale["p"][2]]}
            for rec in self.records.values():
                if f"{rec['kit']}/{rec['part']}" in h["parts"]:
                    node = self.spot(kind, rec["p"], navgrid.part_size(rec["kit"], rec["part"]))
                    if node is None:
                        self.problems.append(f"{rec['id']}: no spot to load it from")
                        continue
                    self.pieces.append({"rec": rec, "node": node, "kg": rec["mass_kg"]})
            st = h["stack"]
            yaw = math.radians(st["yaw_deg"])
            for row in range(st["rows"]):
                for col in range(st["cols"]):
                    p = [st["origin"][0] + col * st["dx"], st["origin"][1], st["origin"][2] + row * st["dz"]]
                    node = nav.spot(p, reach=st["reach_m"], among=kind.main)
                    if node is None:
                        self.problems.append(f"the load-out stack's place {row}/{col} has no spot to set a piece "
                                             f"down from")
                        continue
                    self.stack.append({"p": p, "yaw": yaw, "node": node, "piece": None})
            if len(self.stack) < len(self.pieces):
                self.problems.append(f"the load-out stack has {len(self.stack)} places for {len(self.pieces)} pieces")
            self.haul_svc = svc

    def _residents(self):
        """Each resident starts asleep in its own home: a free side of the bed (or the den) the data names."""
        self.res = []
        days = self.data["clock"]["days"]
        for rd in self.data["residents"]:
            kind = self.kinds[rd["kind"]]
            free = [s for v in self.slots.values() for s in v if s.kind is kind and s.id == rd["home"]
                    and s.svc.get("own") and s.svc.get("asleep") and s.key not in self.users]
            if not free:
                self.problems.append(f"{rd['id']}: home {rd['home']} isn't a reachable place for a {kind.id} to "
                                     f"sleep, with room free")
                continue
            home = free[0]
            r = Resident(rd, kind, home, days)
            self.users[home.key] = r
            r.act = {"svc": home.svc, "slot": home, "start": 0, "arrive": 0, "why": "Asleep at the start",
                     "score": 0}
            self.res.append(r)

    # -- scoring
    def walk_s(self, r, a, b):
        return r.kind.nav.distance(a, b) / r.kind.speed

    def night(self, r, t):
        """The body clock, -1 (most awake) to 1 (sleepiest), shifted by the resident's own."""
        bc = r.kind.d["body_clock"]
        h = (t / 3600 - r.d.get("clock_h", 0.0)) % 24
        return math.cos(2 * math.pi * (h - bc["peak_h"]) / 24)

    def clock(self, r, t):
        return 1 + r.kind.d["body_clock"]["swing"] * self.night(r, t)

    def is_open(self, svc, t):
        if "hours" not in svc:
            return True
        a, b = svc["hours"]
        h = (t / 3600) % 24
        return a <= h < b if a < b else (h >= a or h < b)

    def level(self, r, need):
        """A need's level, 0 to 1: held amounts as a share of what's enough for this resident."""
        return r.has[need] / r.enough[need] if r.kind.needs[need].get("held") else r.has[need]

    def urge(self, r, need):
        return (1 - min(1.0, max(0.0, self.level(r, need)))) ** r.kind.needs[need].get("power", r.kind.u["power"])

    def amount(self, r, name):
        """How much of a need, a holding or a stock there is: the user's own, else the place's."""
        return r.has[name] if name in r.has else self.stocks[name]

    def change(self, r, name, v):
        """Adds v to a need (kept within 0 to 1), a holding, or a stock of the place (within 0 and its most)."""
        if name in r.has:
            held = r.kind.needs[name].get("held")
            r.has[name] = r.has[name] + v if held else min(1.0, max(0.0, r.has[name] + v))
        else:
            self.stocks[name] = min(self.data["stocks"][name]["most"], max(0.0, self.stocks[name] + v))

    def offer_urge(self, r, svc, t, keep=False):
        """How much the resident wants what svc offers now, before the walk, and the reason (the need that presses
        most, "clock", "shift" or "idle"): 0 when it can't have it. `keep`: for one already doing it, so a kitchen
        that has stopped hiring keeps its cook."""
        if not self.is_open(svc, t):
            return 0.0, None
        for name, v in svc.get("start", {}).items():             # what it costs must be there
            if v < 0 and self.amount(r, name) < -v:
                return 0.0, None
        for name, v in svc.get("per_h", {}).items():             # and what it uses up by the hour
            if v < 0 and name in self.stocks and self.stocks[name] <= 0:
                return 0.0, None
        full = svc.get("until_full")
        if full and self.stocks[full] >= (self.data["stocks"][full]["most"] if keep else svc["open_below"]):
            return 0.0, None
        if svc.get("haul") and not keep and not any(p for p in self.pieces if "taken" not in p):
            return 0.0, None
        if svc.get("idle"):
            return r.kind.u["idle"], "idle"
        u, drive = max((w * self.urge(r, n), n) for n, w in svc["urge"].items())
        if svc.get("clock"):
            u *= self.clock(r, t)
            pull = r.kind.d["body_clock"]["pull"] * max(0.0, self.night(r, t))
            drive = "clock" if pull > u else drive
            u += pull
        sh = r.shift
        if svc.get("shift") and sh and sh[0] == svc["id"] and t < sh[1] and svc["shift"] > u:
            u, drive = svc["shift"], "shift"                      # on shift: stays, or comes back to it
        return u, drive

    def others_near(self, r, p, t, who=None):
        """The other residents (of r's kind, or of the kinds `who` names) awake and settled within r's range of p,
        on the same floor, at time t."""
        who = who or (r.kind.id,)
        out = []
        for q in self.res:
            if q is r or q.kind.id not in who or not q.act or t < q.act["arrive"] or q.act["svc"].get("asleep"):
                continue
            u = q.act["slot"].use_at
            if math.hypot(u[0] - p[0], u[2] - p[2]) <= r.kind.near_m and abs(u[1] - p[1]) <= 1.0:
                out.append(q)
        return out

    def crowd(self, r, svc, p, t):
        """An offer's crowd factor, 0 to 1, and who it counted: more where others are (company), or less (a wary
        animal near people)."""
        co = svc["crowd"]
        there = self.others_near(r, p, t, co.get("who"))
        return max(0.0, min(1.0, co["base"] + co["each"] * len(there))), there

    def mine(self, r, slot):
        if slot.kind is not r.kind:
            return False
        if slot.svc["at"] == "home" and slot.place != r.home:
            return False
        if slot.svc.get("own") and slot.key != r.home_slot.key:
            return False
        return self.users.get(slot.key) in (None, r)

    def best(self, r, t):
        """The best offer: (score, svc, slot, walk seconds, urge, reason)."""
        best = None
        for sid, svc in self.svcs.items():
            if r.kind.id not in svc["for"]:
                continue
            u0, drive = self.offer_urge(r, svc, t)
            if u0 <= 0:
                continue
            for slot in self.slots[sid]:
                if not self.mine(r, slot):
                    continue
                u = u0
                if "crowd" in svc:
                    u *= self.crowd(r, svc, slot.use_at, t)[0]
                    if u <= 0:
                        continue
                w = self.walk_s(r, r.node, slot.node)
                if math.isinf(w):
                    continue
                score = u / (1 + w / 60 / r.kind.u["walk_min_half"])
                if best is None or score > best[0] + 1e-9:
                    best = (score, svc, slot, w, u, drive)
        return best

    def why(self, r, svc, slot, w, t, drive):
        """The reason for a choice, from the data's words: what pressed, what it chose, who's there, how far."""
        def lv(n):
            nd = r.kind.needs[n]
            if nd.get("held"):
                return f"{nd['unit']}{r.has[n]:.0f} of {nd['unit']}{r.enough[n]}"
            return f"{nd['label'].lower()} {round(100 * r.has[n])}%"

        if drive == "idle":
            reason = f"Nothing pressing ({', '.join(lv(n) for n in r.kind.order)})"
            for s2 in self.svcs.values():                        # unless what presses is where it won't go
                if r.kind.id in s2["for"] and s2.get("crowd", {}).get("each", 0) < 0:
                    u, n = self.offer_urge(r, s2, t)
                    there = {q.id: q for sl in self.slots[s2["id"]] for q in self.crowd(r, s2, sl.use_at, t)[1]}
                    if u > r.kind.u["idle"] and there:
                        reason = f"{r.kind.needs[n]['low']} ({lv(n)}) but put off by {names(there.values())}"
        elif drive == "shift":
            reason = "Back on shift"
        elif drive == "clock":
            need = next(iter(svc["urge"]))
            reason = f"Night by the body clock at {hhmm(t)[-5:]} ({lv(need)})"
        else:
            reason = f"{r.kind.needs[drive]['low']} ({lv(drive)})"
        text = f"{reason}: {svc['label'][0].lower()}{svc['label'][1:]}"
        if "crowd" in svc:
            there = self.crowd(r, svc, slot.use_at, t)[1]
            if there:
                text += f", with {names(there)}" if svc["crowd"]["each"] > 0 else f", though {names(there)} near"
        return text + ("" if w < 30 else f", {round(w / 60)} min walk")

    # -- acting
    def start(self, r, t, choice):
        score, svc, slot, w, u0, drive = choice
        go, arrive = t, t + w                                    # when the walk starts, and ends
        stay = r.last_slot is not None and (slot.key, slot.pose) == (r.last_slot.key, r.last_slot.pose)
        if not stay:                                             # staying put (sitting on) needs no moves
            last = r.track[-1]
            if last[4]:                                          # still seated or lying until now, then up
                self.key(r, t, last[1:4], last[4], last[5])
                go += GET_UP_S
                arrive += GET_UP_S
            self.walk(r, go, r.node, slot.node)
            if slot.pose:
                self.key(r, arrive + GET_UP_S, slot.use_at, slot.pose, slot.yaw)
        self.users[slot.key] = r
        for name, v in svc.get("start", {}).items():
            self.change(r, name, v)
        r.times[svc["id"]] = r.times.get(svc["id"], 0) + 1
        act = {"svc": svc, "slot": slot, "start": t, "arrive": arrive, "why": self.why(r, svc, slot, w, t, drive),
               "score": score}
        if "minutes" in svc:
            act["end"] = arrive + svc["minutes"] * 60
        if svc.get("shift") and not (r.shift and r.shift[0] == svc["id"] and t < r.shift[1]):
            r.shift = (svc["id"], arrive + svc["most_h"] * 3600)
        if svc.get("asleep"):                                    # going to sleep ends a shift
            r.shift = None
        r.act = act
        r.node = slot.node

    def walk(self, r, t, a, b, carry=()):
        """Walks r from node a to node b starting at t, keying its track (facing the way it goes); `carry`: pieces
        it pushes ahead of it, each (record, metres ahead, lift). Returns the arrival time."""
        nav = r.kind.nav
        path = nav.path(a, b) if a != b else [list(map(float, nav.pos[a]))]
        total = sum(math.dist(path[i], path[i + 1]) for i in range(len(path) - 1))
        done = 0.0
        for i, p in enumerate(path):
            if i:
                done += math.dist(path[i - 1], p)
            at = t + done / r.kind.speed
            j = min(i, len(path) - 2)
            dx, dz = (path[j + 1][0] - path[j][0], path[j + 1][2] - path[j][2]) if len(path) > 1 else (0.0, 0.0)
            heading = math.atan2(dx, dz) if dx or dz else r.track[-1][5]
            self.key(r, at, p, 0, heading)
            if carry and len(path) > 1:
                n = math.hypot(dx, dz) or 1.0
                for rec, ahead, lift in carry:
                    self.move(rec, at, [p[0] + dx / n * ahead, p[1] + lift, p[2] + dz / n * ahead],
                              math.atan2(dx, dz))
        return t + total / r.kind.speed

    def move(self, rec, t, p, yaw):
        """Keys where a piece of the place is at time t: its pivot, and its turn from where it was placed."""
        k = [round(t, 1), round(p[0], 3), round(p[1], 3), round(p[2], 3),
             round((yaw - yaw_of(rec["q"]) + math.pi) % (2 * math.pi) - math.pi, 3)]
        keys = self.moves.setdefault(rec["id"], [])
        if not keys or keys[-1] != k:
            keys.append(k)

    def trip(self, r, t, a):
        """One haul: from the hand truck's spot to the nearest piece left, load it, wheel it to the scale and weigh
        it, set it on the load-out stack, and park the truck again. Keys everything; returns False if none is left."""
        left = [p for p in self.pieces if "taken" not in p]
        if not left:
            return False
        h = a["svc"]["haul"]
        truck = a["slot"]
        piece = min(left, key=lambda p: r.kind.nav.distance(truck.node, p["node"]))
        piece["taken"] = t
        place = next(s for s in self.stack if s["piece"] is None)
        place["piece"] = piece["rec"]["id"]
        trec, prec = truck.rec, piece["rec"]
        tyaw, pyaw = yaw_of(trec["q"]), yaw_of(prec["q"])
        self.move(trec, t, trec["p"], tyaw)
        tt = self.walk(r, t, truck.node, piece["node"], carry=[(trec, h["truck_ahead_m"], 0.0)])
        tt += h["load_min"] * 60
        self.move(prec, tt - 1, prec["p"], pyaw)               # still in its row while it's strapped on
        load = [(trec, h["truck_ahead_m"], 0.0), (prec, h["load_ahead_m"], h["load_lift_m"])]
        tt = self.walk(r, tt, piece["node"], self.scale["node"], carry=load)
        self.move(prec, tt + 1, self.scale["top"], yaw_of(self.scale["rec"]["q"]))
        tt += h["weigh_min"] * 60
        self.move(prec, tt, self.scale["top"], yaw_of(self.scale["rec"]["q"]))
        tt = self.walk(r, tt, self.scale["node"], place["node"], carry=load)
        tt += h["stack_min"] * 60
        self.move(prec, tt, place["p"], place["yaw"])
        tt = self.walk(r, tt, place["node"], truck.node, carry=[(trec, h["truck_ahead_m"], 0.0)])
        self.move(trec, tt + 1, trec["p"], tyaw)
        a["busy"] = tt + 2
        a["pay"] = {k: piece["kg"] * v for k, v in h["pay_kg"].items()}
        a["piece"] = piece
        self.stocks[h["stock"]] -= 1
        return True

    def finish(self, r, t):
        a = r.act
        self.users.pop(a["slot"].key, None)
        last = r.acts[-1] if r.acts else None
        if last and last[3] == a["slot"].id and last[2] == a["svc"]["label"] and last[1] == round(a["start"]):
            last[1] = round(t)                                   # sat on: one act, its first reason
        elif round(t) > round(a["start"]):
            r.acts.append([round(a["start"]), round(t), a["svc"]["label"], a["slot"].id, a["why"]])
        r.last_slot = a["slot"]
        r.act = None

    def key(self, r, t, p, pose, yaw):
        k = [round(t, 1), round(p[0], 3), round(p[1], 3), round(p[2], 3), pose, round(yaw, 3)]
        if r.track and r.track[-1] == k:
            return
        r.track.append(k)

    def step(self, r, t, dt_h):
        a = r.act
        svc = a["svc"] if a else None
        using = a is not None and t >= a["arrive"]
        asleep = using and svc.get("asleep")
        near = using and not asleep and bool(self.others_near(r, a["slot"].use_at, t))
        if near:
            r.with_h[int((t - self.t0) // 86400)] += dt_h
        for n in r.kind.drains:
            nd = r.kind.needs[n]
            if near and "with_h" in nd:                          # filled by others' company instead
                r.has[n] = min(1.0, r.has[n] + dt_h / nd["with_h"])
                continue
            hours = nd.get("asleep_h", nd["awake_h"]) if asleep else nd["awake_h"]
            if hours is None:                                    # doesn't drain in this state (rest, asleep)
                continue
            r.has[n] = max(0.0, r.has[n] - r.d.get("pace", {}).get(n, 1.0) / hours * dt_h)
        if using:
            for k, v in svc.get("per_h", {}).items():
                self.change(r, k, v * dt_h)
            r.hours[svc["id"]] = r.hours.get(svc["id"], 0.0) + dt_h
        for i, ck in enumerate(r.kind.d.get("checks", ())):      # how long it was too close to what it avoids
            if "apart_from" in ck and using and not asleep:
                u = a["slot"].use_at
                if any(math.hypot(q.act["slot"].use_at[0] - u[0], q.act["slot"].use_at[2] - u[2]) <= ck["m"]
                       for q in self.others_near(r, u, t, ck["apart_from"])):
                    r.close[i] = r.close.get(i, 0) + 1
        for n in r.kind.drains:
            r.low[n] = r.low[n] + 1 if r.has[n] < 0.05 else 0
            r.low_max[n] = max(r.low_max[n], r.low[n])

    def review(self, r, t):
        """Ends what's done, and picks what's next (or keeps on, unless something is clearly better)."""
        a = r.act
        if a and (t < a["arrive"] or t < a.get("busy", 0)):
            return
        if a and a.get("pay"):                                   # a haul ends at the scale's ledger
            for k, v in a.pop("pay").items():
                self.change(r, k, v)
            r.hauled += 1
        if a and "end" in a:
            if t < a["end"]:
                return
            self.finish(r, t)
            a = None
        if a:
            svc = a["svc"]
            hours = (t - a["arrive"]) / 3600
            last = svc.get("haul", {}).get("last_trip_min", 0) * 60    # no haul is started that ends after closing
            done = (hours >= svc["most_h"] or not self.is_open(svc, t) or not self.is_open(svc, t + last)
                    or (any(self.level(r, k) >= v for k, v in svc.get("until", {}).items())
                        and self.clock(r, t) <= svc.get("wake_clock", math.inf))
                    or any(v < 0 and k in self.stocks and self.stocks[k] <= 0 for k, v in svc.get("per_h", {}).items()))
            full = svc.get("until_full")
            if full and self.stocks[full] >= self.data["stocks"][full]["most"]:
                done = True
            if not done:
                if not svc.get("haul") and int(t) % (r.kind.u["review_min"] * 60):
                    return
                keep = self.offer_urge(r, svc, t, keep=True)[0]
                if "crowd" in svc:                               # worth staying while others are near, or not
                    f, there = self.crowd(r, svc, a["slot"].use_at, t)
                    keep = max(keep * f, svc["crowd"]["stay"] if there else 0.0)
                if svc.get("asleep"):                            # a sleeper wakes only for a strong urge
                    keep = max(keep, svc["wake"] / r.kind.u["switch"])
                nxt = self.best(r, t)
                if nxt is None or nxt[2] is a["slot"] or nxt[0] <= r.kind.u["switch"] * keep:
                    if not svc.get("haul") or self.trip(r, t, a):
                        return
            self.finish(r, t)
        choice = self.best(r, t)
        if choice is None:
            self.problems.append(f"{r.id} has nothing it can do at {hhmm(t)}")
            return
        self.start(r, t, choice)

    def run(self):
        c = self.data["clock"]
        t0 = c["start_h"] * 3600
        t1 = t0 + c["days"] * 86400
        dt = c["step_min"] * 60
        self.t0, self.t1 = t0, t1
        self.stock_log = {k: [] for k in self.stocks}
        for r in self.res:
            self.key(r, t0, r.home_slot.use_at, r.home_slot.pose, r.home_slot.yaw)
            r.act["start"] = r.act["arrive"] = t0
        t = t0
        while t < t1:
            self.t = t
            if int(t - t0) % (c["sample_min"] * 60) == 0:
                for r in self.res:
                    r.samples.append([round(r.has[n], 1 if r.kind.needs[n].get("held") else 3) for n in r.kind.order])
                for k in self.stocks:
                    self.stock_log[k].append(round(self.stocks[k], 2))
            for r in self.res:
                self.step(r, t, dt / 3600)
            for r in self.res:
                self.review(r, t)
            for k, v in self.stocks.items():
                if v < -1e-9:
                    self.problems.append(f"{k} went below zero at {hhmm(t)}")
            t += dt
        for r in self.res:
            if r.act:
                if t1 < r.act.get("busy", 0):
                    self.problems.append(f"{r.id} is mid-haul when the days end")
                self.finish(r, t1)
            last = r.track[-1]
            r.track.append([round(t1, 1)] + last[1:])

    # -- checks
    def day_hours(self, r, services):
        """Hours a day (6:00 to 6:00) r spent at the services named."""
        labels = {self.svcs[s]["label"] for s in services}
        out = []
        for d in range(self.data["clock"]["days"]):
            a, b = self.t0 + d * 86400, self.t0 + (d + 1) * 86400
            out.append(sum(max(0, min(e, b) - max(s, a)) for s, e, lab, _, _ in r.acts if lab in labels) / 3600)
        return out

    def checks(self):
        """The kinds' own checks (their data's `checks`), each need never nearly empty for long and nothing held
        spent below zero, then the place's: offers reachable, nothing over capacity, opening hours kept, hauls
        done."""
        out = []
        ok = lambda cond, text: out.append(("ok  " if cond else "FAIL") + " " + text)
        ok(not self.problems, "every offer has a spot, every home is reachable, nobody was ever stuck"
           + ("" if not self.problems else ": " + "; ".join(self.problems[:5])))
        for sid, slots in self.slots.items():
            ok(bool(slots), f"{sid}: {len(slots)} offers on the walkable ground")
        days = self.data["clock"]["days"]
        for r in self.res:
            for i, ck in enumerate(r.kind.d.get("checks", ())):
                what = f"{r.label} {ck['what']}"
                if "hours_a_day" in ck:
                    h = self.day_hours(r, ck["services"])
                    ok(all(x >= ck["hours_a_day"] for x in h), f"{what}: {', '.join(f'{x:.1f} h' for x in h)}")
                elif "times_a_day" in ck:
                    n = {s: r.times.get(s, 0) for s in ck["services"]}
                    ok(sum(n.values()) >= ck["times_a_day"] * days,
                       f"{what}: {', '.join(f'{v} {self.svcs[s]['label'].lower()}' for s, v in n.items())}")
                elif "hours" in ck:
                    h = sum(r.hours.get(s, 0.0) for s in ck["services"])
                    ok(h >= ck["hours"], f"{what}: {h:.1f} h")
                elif "near_hours_a_day" in ck:
                    ok(min(r.with_h) >= ck["near_hours_a_day"],
                       f"{what}: {', '.join(f'{h:.1f} h' for h in r.with_h)}")
                elif "apart_from" in ck:
                    ok(not r.close.get(i), f"{what}: never settled within {ck['m']} m of a "
                                           f"{' or '.join(ck['apart_from'])} ({r.close.get(i, 0)} min)")
            body = {n: r.low_max[n] for n in r.kind.drains if "empty_h" in r.kind.needs[n]}
            if body:
                worst = max(body, key=lambda n: body[n] / 60 / r.kind.needs[n]["empty_h"])
                ok(all(body[n] <= 60 * r.kind.needs[n]["empty_h"] for n in body),
                   f"{r.label} never goes long with {', '.join(body)} nearly empty "
                   f"(longest: {body[worst]} min of {worst})")
            for n in r.kind.order[len(r.kind.drains):]:
                unit = r.kind.needs[n]["unit"]
                ok(r.has[n] >= 0, f"{r.label} never spends {n} they don't have (ends with {unit}{r.has[n]:.0f})")
        # one resident a thing (a bed has two sides), and only while it's open
        cap, uses = {}, {}
        for sl in (s for v in self.slots.values() for s in v):
            cap.setdefault(sl.id, set()).add(sl.key)
        for r in self.res:
            for s, e, lab, sid, _ in r.acts:
                uses.setdefault(sid, []).append((s, 1))
                uses.setdefault(sid, []).append((e, -1))
        over = [sid for sid, ev in uses.items()
                if max(np.cumsum([d for _, d in sorted(ev, key=lambda x: (x[0], x[1]))])) > len(cap.get(sid, ()))]
        ok(not over, "no more residents use a thing at once than it takes (a bed takes two)"
           + ("" if not over else ": " + ", ".join(over[:4])))
        late = []
        by_label = {s["label"]: s for s in self.svcs.values()}
        for r in self.res:
            for s, e, lab, sid, _ in r.acts:
                svc = by_label[lab]
                if "hours" in svc and not (self.is_open(svc, s) and ("minutes" in svc or self.is_open(svc, e - 61))):
                    late.append(f"{r.label} {lab} {hhmm(s)}")
        ok(not late, "every act at a service with opening hours starts while it's open and ends when it closes"
           + ("" if not late else ": " + "; ".join(late[:3])))
        if self.pieces:
            moved = [p for p in self.pieces if "taken" in p]
            stacked = [s for s in self.stack if s["piece"]]
            ends = all(self.moves[s["piece"]][-1][1:4] == [round(v, 3) for v in s["p"]] for s in stacked)
            truck = all(self.moves[sl.id][-1][1:4] == [round(v, 3) for v in sl.rec["p"]]
                        for sl in self.slots[self.haul_svc["id"]] if sl.id in self.moves)
            ok(len(moved) == len(stacked) == sum(r.hauled for r in self.res) and ends and truck,
               f"hauling: {len(moved)} of {len(self.pieces)} pieces wheeled to the scale, weighed, paid for "
               f"and stacked ({sum(p['kg'] for p in moved)} kg); the hand truck is back in its place")
        return out

    # -- output
    def write(self, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        place = self.data["place"]
        pid = place["id"]
        trace = {
            "format": "kitbash-residents", "version": 2, "place": pid,
            "start": self.t0, "end": self.t1, "sample_s": self.data["clock"]["sample_min"] * 60,
            "kinds": [{"id": k.id, "label": k.label, "size": k.body["size_m"], "color": k.body["color"],
                       "needs": [{"id": n, "label": k.needs[n]["label"],
                                  **({"unit": k.needs[n]["unit"]} if k.needs[n].get("held") else {})}
                                 for n in k.order]}
                      for k in self.kinds.values()],
            "stocks": [{"id": k, "label": v["label"], "most": v["most"], "v": self.stock_log[k]}
                       for k, v in self.data["stocks"].items()],
            "residents": [{"id": r.id, "label": r.label, "kind": r.kind.id, "why": r.d["why"],
                           "home": r.home_slot.id, "enough": r.enough, "track": r.track, "acts": r.acts,
                           "needs": r.samples}
                          for r in self.res],
            "moves": [{"id": rid, "keys": keys} for rid, keys in self.moves.items()],
        }
        with open(os.path.join(out_dir, f"{pid}.json"), "w") as f:
            json.dump(trace, f, separators=(",", ":"))
        kit = {
            "kit": "residents", "label": "Residents", "units": "m",
            "note": "Made by tools/residents.py from tools/data/residents.json; edit the data, never this file.",
            "parts": [],
            "scenes": [{
                "id": f"residents_{pid}" if pid != "intersection" else "residents",
                "label": place["label"],
                "note": place["note"],
                "file": f"../{pid}/scenes/{pid}.json",
                "residents": f"{pid}.json",
                "looks": place.get("looks", {}),
            }],
        }
        with open(os.path.join(out_dir, "kit.json"), "w") as f:
            json.dump(kit, f, indent=1)
            f.write("\n")

    def report(self):
        lines = []
        for r in self.res:
            hours = ", ".join(f"{self.svcs[s]['label'].lower()} {h:.1f} h"
                              for s, h in sorted(r.hours.items(), key=lambda x: -x[1]) if h >= 0.05)
            held = "".join(f", {r.kind.needs[n]['unit']}{r.has[n]:.0f} at the end"
                           for n in r.kind.order[len(r.kind.drains):])
            lines.append(f"{r.label} ({r.kind.label.lower()}): {hours}; {sum(r.with_h):.1f} h with others"
                         + (f", {r.hauled} hauls" if r.hauled else "") + held)
        lines.append("stocks at the end: " + ", ".join(f"{k} {v:.1f}" for k, v in self.stocks.items()))
        return lines


def main(argv):
    path = argv[0]
    data = json.load(open(path))
    sim = Sim(data)
    for k in sim.kinds.values():
        print(f"walkable ground for a {k.id}: {len(k.nav.cells)} spots, main piece {k.sizes[0]}")
    sim.run()
    for line in sim.report():
        print(line)
    results = sim.checks()
    for line in results:
        print(line)
    if "--plan" in argv:
        png = argv[argv.index("--plan") + 1]
        for k in sim.kinds.values():
            marks = [(s.rec["p"][0], s.rec["p"][2], (255, 220, 60)) for v in sim.slots.values() for s in v
                     if s.kind is k]
            k.nav.plan_png(png if len(sim.kinds) == 1 else png.replace(".png", f"_{k.id}.png"), marks)
    if "--dry" not in argv:
        sim.write(os.path.join(REPO, "site", "kit", "residents"))
    return 1 if any(x.startswith("FAIL") for x in results) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
