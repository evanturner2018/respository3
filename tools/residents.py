"""Residents: people living in a place, each moved only by their own needs (DESIGN.md §6.5).

    python3 tools/residents.py tools/data/residents.json             run, check, write the viewer's files
    python3 tools/residents.py tools/data/residents.json --dry       run and check only
    python3 tools/residents.py tools/data/residents.json --plan walk.png   also draw the walkable ground and spots

Every service in the data names the parts that offer it (`kit/part`) and the place they must serve (`at`: "home",
a record's `serves`, or "any"), so the offers are the place's real records: a resident sleeps on its side of a bed in
its own home, eats on a tavern stool, works at a garage bench, drinks at its sink or a hydrant. Each minute every
resident's needs run down, except company, which fills while others are with them; when a resident is free it scores
every offer it can reach by the urge of the need the offer meets (more where others already are, for company), less
for a long walk, and goes to the best one by the walkable ground (tools/navgrid.py). Services keep opening hours.
Hauling moves the place's own pieces: a hauler wheels a scrap piece from its pile to the scale, then to the load-out
stack, and the trace records where each piece was when. Nothing is scheduled.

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


class Slot:
    """One record (or one side of a bed) offering one service: where it is and the spot to stand to use it."""

    def __init__(self, svc, rec, node, nav, side=0):
        self.svc, self.rec, self.node = svc, rec, node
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
            self.use_at = [round(float(v), 3) for v in nav.pos[node]]
        self.pose = POSES[pose]

    @property
    def place(self):
        return self.rec.get("serves")


class Resident:
    def __init__(self, data, home, bed, need_ids, days):
        self.d = data
        self.id, self.label = data["id"], data["label"]
        self.home, self.bed = home, bed
        self.needs = dict(data["start"])
        self.money = float(data["money"])
        self.node = bed.node
        self.act = None            # {svc, slot, start, arrive, end?, busy?, pay?, why, score}
        self.track, self.acts, self.samples = [], [], []
        self.low = {n: 0 for n in need_ids}       # the current and the longest run of minutes nearly empty
        self.low_max = {n: 0 for n in need_ids}
        self.last_slot = None
        self.shift = None                         # (job id, end): a shift the resident comes back to
        self.meals = self.drinks = self.hauled = 0
        self.worked_h = self.slept_h = 0.0
        self.with_h = [0.0] * days                # hours spent with others, by day


class Sim:
    def __init__(self, data):
        self.data = data
        place = data["place"]
        self.scene = json.load(open(os.path.join(REPO, place["scene"])))
        self.records = {r["id"]: r for r in json.load(open(os.path.join(REPO, place["records"])))["records"]}
        self.nav = navgrid.Nav(self.scene, open_parts=place["open"], keep_out=place.get("keep_out", ()))
        self.lab, self.sizes = self.nav.components()
        self.main = self.lab == 0
        self.speed = data["walk"]["speed_mps"]
        self.u = data["urge"]
        self.need_ids = [n for n, nd in data["needs"].items() if "awake_h" in nd]
        self.svcs = {s["id"]: s for s in data["services"]}
        self.stocks = {k: float(v["start"]) for k, v in data["stocks"].items()}
        self.users = {}                                       # slot key -> the resident using it
        self.moves = {}                                       # record id -> [[t, x, y, z, turn], ...]
        self.t = 0.0
        self.problems = []
        self._slots()
        self._haul()
        self._residents()

    # -- the offers: every record each service names, with its spot on the main ground
    def spot(self, p, size, among=None):
        return self.nav.spot(p, reach=0.5 * math.hypot(size[0], size[2]) + 0.6, among=self.main)

    def _slots(self):
        self.slots = {k: [] for k in self.svcs}
        for rec in self.records.values():
            kp = f"{rec['kit']}/{rec['part']}"
            for svc in self.svcs.values():
                if kp not in svc["parts"] or (svc["at"] not in ("home", "any") and rec.get("serves") != svc["at"]):
                    continue
                if rec["id"] in svc.get("leave_out", {}):
                    continue
                node = self.spot(rec["p"], navgrid.part_size(rec["kit"], rec["part"]))
                if node is None:
                    self.problems.append(f"{rec['id']} ({svc['id']}): no spot to stand and use it on the walkable "
                                         f"ground")
                    continue
                for side in ((-1, 1) if svc.get("sides_m") else (0,)):
                    self.slots[svc["id"]].append(Slot(svc, rec, node, self.nav, side))

    def _haul(self):
        """The pieces a hauling service moves, the scale they're weighed on and the stack they go to."""
        self.pieces, self.stack = [], []
        for svc in self.svcs.values():
            h = svc.get("haul")
            if not h:
                continue
            scale = self.records[h["scale"]]
            self.scale = {"rec": scale, "node": self.spot(scale["p"], navgrid.part_size(scale["kit"], scale["part"])),
                          "top": [scale["p"][0], scale["p"][1] + h["platform_m"], scale["p"][2]]}
            for rec in self.records.values():
                if f"{rec['kit']}/{rec['part']}" in h["parts"]:
                    node = self.spot(rec["p"], navgrid.part_size(rec["kit"], rec["part"]))
                    if node is None:
                        self.problems.append(f"{rec['id']}: no spot to load it from")
                        continue
                    self.pieces.append({"rec": rec, "node": node, "kg": rec["mass_kg"]})
            st = h["stack"]
            yaw = math.radians(st["yaw_deg"])
            for row in range(st["rows"]):
                for col in range(st["cols"]):
                    p = [st["origin"][0] + col * st["dx"], st["origin"][1], st["origin"][2] + row * st["dz"]]
                    node = self.nav.spot(p, reach=st["reach_m"], among=self.main)
                    if node is None:
                        self.problems.append(f"the load-out stack's place {row}/{col} has no spot to set a piece "
                                             f"down from")
                        continue
                    self.stack.append({"p": p, "yaw": yaw, "node": node, "piece": None})
            if len(self.stack) < len(self.pieces):
                self.problems.append(f"the load-out stack has {len(self.stack)} places for {len(self.pieces)} pieces")
            self.haul_svc = svc

    def _residents(self):
        self.res = []
        beds = {}
        for s in self.slots["sleep"]:
            beds.setdefault(s.id, []).append(s)
        days = self.data["clock"]["days"]
        for rd in self.data["residents"]:
            free = [s for s in beds.get(rd["bed"], []) if s.key not in self.users]
            if not free:
                self.problems.append(f"{rd['id']}: bed {rd['bed']} isn't a reachable sleep offer with a free side")
                continue
            bed = free[0]
            r = Resident(rd, self.records[rd["bed"]].get("serves"), bed, self.need_ids, days)
            self.users[bed.key] = r
            r.act = {"svc": self.svcs["sleep"], "slot": bed, "start": 0, "arrive": 0, "why": "Asleep at the start",
                     "score": 0}
            self.res.append(r)

    # -- scoring
    def walk_s(self, a, b):
        return self.nav.distance(a, b) / self.speed

    def night(self, r, t):
        """The body clock, -1 (mid afternoon) to 1 (the middle of the night), shifted by the resident's own."""
        bc = self.data["body_clock"]
        h = (t / 3600 - r.d.get("clock_h", 0.0)) % 24
        return math.cos(2 * math.pi * (h - bc["peak_h"]) / 24)

    def clock(self, r, t):
        return 1 + self.data["body_clock"]["swing"] * self.night(r, t)

    def is_open(self, svc, t):
        if "hours" not in svc:
            return True
        a, b = svc["hours"]
        h = (t / 3600) % 24
        return a <= h < b if a < b else (h >= a or h < b)

    def urge(self, r, need, t):
        if need == "money":
            return min(1.0, max(0.0, 1 - r.money / r.d["enough"]))
        return (1 - min(1.0, max(0.0, r.needs[need]))) ** self.u["power"]

    def offer_urge(self, r, svc, t, keep=False):
        """How much the resident wants what svc offers now, before the walk: 0 when it can't have it. `keep`: for
        one already doing it, so a kitchen that has stopped hiring keeps its cook."""
        if not self.is_open(svc, t):
            return 0.0
        if svc.get("idle"):
            return self.u["idle"]
        u = self.urge(r, svc["urge"], t)
        if svc.get("clock"):
            u = u * self.clock(r, t) + self.data["body_clock"]["pull"] * max(0.0, self.night(r, t))
        for stock, n in svc.get("takes", {}).items():
            if self.stocks[stock] < n:
                return 0.0
        if r.money < svc.get("price", 0):
            return 0.0
        full = svc.get("until_full")
        if full and self.stocks[full] >= (self.data["stocks"][full]["most"] if keep else svc["open_below"]):
            return 0.0
        if svc.get("haul") and not keep and not any(p for p in self.pieces if "taken" not in p):
            return 0.0
        if svc.get("staff_meal"):
            u = max(u, 0.8 * self.urge(r, "food", t))
        sh = r.shift
        if svc.get("shift") and sh and sh[0] == svc["id"] and t < sh[1]:    # on shift: stays, or comes back to it
            u = max(u, svc["shift"])
        return u

    def others_near(self, r, p, t):
        """The other residents awake and settled within talking range of p (same floor) at time t."""
        talk = self.data["needs"]["company"]["talk_m"]
        out = []
        for q in self.res:
            if q is r or not q.act or t < q.act["arrive"] or q.act["svc"].get("asleep"):
                continue
            u = q.act["slot"].use_at
            if math.hypot(u[0] - p[0], u[2] - p[2]) <= talk and abs(u[1] - p[1]) <= 1.0:
                out.append(q)
        return out

    def mine(self, r, slot):
        at = slot.svc["at"]
        if at == "home" and slot.place != r.home:
            return False
        if slot.svc.get("own") and slot is not r.bed:
            return False
        return self.users.get(slot.key) in (None, r)

    def best(self, r, t):
        """The best offer: (score, svc, slot, walk seconds, urge)."""
        best = None
        for sid, svc in self.svcs.items():
            u0 = self.offer_urge(r, svc, t)
            if u0 <= 0:
                continue
            co = svc.get("company")
            for slot in self.slots[sid]:
                if not self.mine(r, slot):
                    continue
                u = u0
                if co:                                   # more where others already are
                    u *= min(1.0, co["base"] + co["each"] * len(self.others_near(r, slot.use_at, t)))
                    if u <= 0:
                        continue
                w = self.walk_s(r.node, slot.node)
                if math.isinf(w):
                    continue
                score = u / (1 + w / 60 / self.u["walk_min_half"])
                if best is None or score > best[0] + 1e-9:
                    best = (score, svc, slot, w, u)
        return best

    def why(self, r, svc, slot, w, t):
        walk = "" if w < 30 else f", {round(w / 60)} min walk"
        lv = lambda n: f"{round(100 * r.needs[n])}%"
        short = f"Short of money (${r.money:.0f} of ${r.d['enough']})"
        sid = svc["id"]
        if sid == "sleep":
            if r.needs["energy"] < 0.5:
                return f"Tired (rest {lv('energy')}) at {hhmm(t)[-5:]}: to bed{walk}"
            return f"Still night by their body clock at {hhmm(t)[-5:]} (rest {lv('energy')}): back to bed{walk}"
        if sid == "sit":
            return (f"Nothing pressing (rest {lv('energy')}, food {lv('food')}, water {lv('water')}, company "
                    f"{lv('company')}, ${r.money:.0f}): sits at home{walk}")
        if sid == "eat":
            return (f"Hungry (food {lv('food')}), ${r.money:.0f} in pocket, {int(self.stocks['tavern_meals'])} meals "
                    f"at the tavern: eats on a {'stool at the bar' if slot.rec['part'] == 'stool' else 'chair'}{walk}")
        if sid == "socialize":
            there = self.others_near(r, slot.use_at, t)
            seat = "the bar" if slot.rec["part"] == "stool" else "a table"
            return (f"Lonely (company {lv('company')}): " +
                    (f"joins {names(there)} at {seat} in the tavern" if there
                     else f"sits at {seat} in the tavern, where people come") + walk)
        if sid in ("drink", "hydrant"):
            return f"Thirsty (water {lv('water')}): {'the kitchen sink at home' if sid == 'drink' else 'the nearest hydrant'}{walk}"
        if sid == "cook":
            if self.urge(r, "food", t) * 0.8 > self.urge(r, "money", t):
                reason = ("the tavern is out of meals" if self.stocks["tavern_meals"] < 1 else
                          f"only ${r.money:.0f}, not enough for a meal" if r.money < self.svcs['eat']['price'] else
                          "a cook eats free")
                return f"Hungry (food {lv('food')}) and {reason}: cooks in the tavern's kitchen{walk}"
            return f"{short}: cooks at the tavern for ${svc['per_h']['money']} an hour{walk}"
        if sid == "repair":
            return f"{short}: a bench at the garage for ${svc['per_h']['money']} an hour{walk}"
        if sid == "watch":
            if r.shift and r.shift[0] == sid and t < r.shift[1]:
                return f"Back on the night watch (${r.money:.0f}){walk}"
            return f"{short} and awake at night: the salvage yard's night watch for ${svc['per_h']['money']} an hour{walk}"
        if sid == "haul":
            left = sum(1 for p in self.pieces if "taken" not in p)
            return (f"{short}: hauls the yard's scrap to the scale, paid ${svc['haul']['pay_kg']:.2f} a kilo "
                    f"({left} pieces left){walk}")
        return svc["label"]

    # -- acting
    def start(self, r, t, choice):
        score, svc, slot, w, u0 = choice
        go, arrive = t, t + w                                    # when the walk starts, and ends
        if r.last_slot is None or slot.key != r.last_slot.key:   # staying put (sitting on) needs no moves
            last = r.track[-1]
            if last[4]:                                          # still seated or lying until now, then up
                self.key(r, t, last[1:4], last[4], last[5])
                go += GET_UP_S
                arrive += GET_UP_S
            self.walk(r, go, r.node, slot.node)
            if slot.pose:
                self.key(r, arrive + GET_UP_S, slot.use_at, slot.pose, slot.yaw)
        self.users[slot.key] = r
        for stock, n in svc.get("takes", {}).items():
            self.stocks[stock] -= n
        r.money -= svc.get("price", 0)
        act = {"svc": svc, "slot": slot, "start": t, "arrive": arrive, "why": self.why(r, svc, slot, w, t),
               "score": score, "fed": False}
        if "minutes" in svc:
            act["end"] = arrive + svc["minutes"] * 60
        if svc.get("shift") and not (r.shift and r.shift[0] == svc["id"] and t < r.shift[1]):
            r.shift = (svc["id"], arrive + svc["most_h"] * 3600)
        if svc.get("asleep"):                                    # going to bed ends a shift
            r.shift = None
        r.act = act
        r.node = slot.node

    def walk(self, r, t, a, b, carry=()):
        """Walks r from node a to node b starting at t, keying its track; `carry`: pieces it pushes ahead of it,
        each (record, metres ahead, lift). Returns the arrival time."""
        path = self.nav.path(a, b) if a != b else [list(map(float, self.nav.pos[a]))]
        total = sum(math.dist(path[i], path[i + 1]) for i in range(len(path) - 1))
        done = 0.0
        for i, p in enumerate(path):
            if i:
                done += math.dist(path[i - 1], p)
            at = t + done / self.speed
            self.key(r, at, p, 0, 0)
            if carry and len(path) > 1:
                j = min(i, len(path) - 2)
                dx, dz = path[j + 1][0] - path[j][0], path[j + 1][2] - path[j][2]
                n = math.hypot(dx, dz) or 1.0
                for rec, ahead, lift in carry:
                    self.move(rec, at, [p[0] + dx / n * ahead, p[1] + lift, p[2] + dz / n * ahead],
                              math.atan2(dx, dz))
        return t + total / self.speed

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
        piece = min(left, key=lambda p: self.nav.distance(truck.node, p["node"]))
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
        a["pay"] = piece["kg"] * h["pay_kg"]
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
        company = using and not asleep and bool(self.others_near(r, a["slot"].use_at, t))
        if company:
            r.with_h[int((t - self.t0) // 86400)] += dt_h
        for n in self.need_ids:
            nd = self.data["needs"][n]
            if n == "energy" and asleep:
                continue
            if company and "with_h" in nd:
                r.needs[n] = min(1.0, r.needs[n] + dt_h / nd["with_h"])
                continue
            hours = nd.get("asleep_h" if asleep else "awake_h", nd["awake_h"])
            rate = r.d["pace"].get(n, 1.0) / hours
            if n == "energy" and using and svc.get("tiring"):
                rate *= svc["tiring"]
            r.needs[n] = max(0.0, r.needs[n] - rate * dt_h)
        if using:
            for k, v in svc.get("per_h", {}).items():
                if k == "money":
                    r.money += v * dt_h
                else:
                    r.needs[k] = min(1.0, r.needs[k] + v * dt_h)
            for k, v in svc.get("gives", {}).items():
                r.needs[k] = min(1.0, r.needs[k] + v * dt_h * 60 / svc["minutes"])
            for k, v in svc.get("makes_h", {}).items():
                self.stocks[k] = min(self.data["stocks"][k]["most"], self.stocks[k] + v * dt_h)
            if svc.get("staff_meal") and not a["fed"] and r.needs["food"] < 0.6:
                r.needs["food"] = min(1.0, r.needs["food"] + svc["staff_meal"])
                a["fed"] = True
            if svc["id"] == "sleep":
                r.slept_h += dt_h
            if svc["service"] == "work":
                r.worked_h += dt_h
        for n in self.need_ids:
            r.low[n] = r.low[n] + 1 if r.needs[n] < 0.05 else 0
            r.low_max[n] = max(r.low_max[n], r.low[n])

    def review(self, r, t):
        """Ends what's done, and picks what's next (or keeps on, unless something is clearly better)."""
        a = r.act
        if a and (t < a["arrive"] or t < a.get("busy", 0)):
            return
        if a and a.get("pay"):                                   # a haul ends at the scale's ledger
            r.money += a.pop("pay")
            r.hauled += 1
        if a and "end" in a:
            if t < a["end"]:
                return
            if a["svc"]["id"] == "eat":
                r.meals += 1
            else:
                r.drinks += 1
            self.finish(r, t)
            a = None
        if a:
            svc = a["svc"]
            hours = (t - a["arrive"]) / 3600
            last = svc.get("haul", {}).get("last_trip_min", 0) * 60    # no haul is started that ends after closing
            done = (hours >= svc["most_h"] or not self.is_open(svc, t) or not self.is_open(svc, t + last)
                    or (any(r.needs[k] >= v for k, v in svc.get("until", {}).items())
                        and self.clock(r, t) <= svc.get("wake_clock", math.inf)))
            full = svc.get("until_full")
            if full and self.stocks[full] >= self.data["stocks"][full]["most"]:
                done = True
            if not done:
                if not svc.get("haul") and int(t) % (self.u["review_min"] * 60):
                    return
                keep = self.offer_urge(r, svc, t, keep=True)
                co = svc.get("company")
                if co:                                           # worth staying while others are near
                    n = len(self.others_near(r, a["slot"].use_at, t))
                    keep = max(keep * min(1.0, co["base"] + co["each"] * n), co["stay"] if n else 0.0)
                if svc.get("asleep"):                            # a sleeper wakes only for a strong urge
                    keep = max(keep, svc["wake"] / self.u["switch"])
                nxt = self.best(r, t)
                if nxt is None or nxt[2] is a["slot"] or nxt[0] <= self.u["switch"] * keep:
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
            self.key(r, t0, r.bed.use_at, r.bed.pose, r.bed.yaw)
            r.act["start"] = r.act["arrive"] = t0
        t = t0
        while t < t1:
            self.t = t
            if int(t - t0) % (c["sample_min"] * 60) == 0:
                for r in self.res:
                    r.samples.append([round(r.needs[n], 3) for n in self.need_ids] + [round(r.money, 1)])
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
    def checks(self):
        out = []
        ok = lambda cond, text: out.append(("ok  " if cond else "FAIL") + " " + text)
        ok(not self.problems, "every offer has a spot, every bed is reachable, nobody was ever stuck"
           + ("" if not self.problems else ": " + "; ".join(self.problems[:5])))
        for sid, slots in self.slots.items():
            ok(bool(slots), f"{sid}: {len(slots)} offers on the walkable ground")
        days = self.data["clock"]["days"]
        for r in self.res:
            sleep = []
            for d in range(days):                                # each day, 6:00 to 6:00
                a, b = self.t0 + d * 86400, self.t0 + (d + 1) * 86400
                sleep.append(sum(max(0, min(e, b) - max(s, a)) for s, e, lab, sid, _ in r.acts
                                 if sid == r.bed.id and lab == self.svcs["sleep"]["label"]) / 3600)
            ok(all(h >= 6 for h in sleep),
               f"{r.label} sleeps in their own bed every day: {', '.join(f'{h:.1f} h' for h in sleep)}")
            cooked = sum(1 for x in r.acts if x[2] == self.svcs["cook"]["label"])
            ok(r.meals + cooked >= 2 * days, f"{r.label} eats: {r.meals} meals at the tavern, {cooked} shifts in its "
                                             f"kitchen")
            ok(r.drinks >= 3 * days, f"{r.label} drinks: {r.drinks} times")
            ok(r.worked_h > 0, f"{r.label} works: {r.worked_h:.1f} h")
            ok(min(r.with_h) >= 1, f"{r.label} spends time with others every day: "
                                   f"{', '.join(f'{h:.1f} h' for h in r.with_h)}")
            body = {n: r.low_max[n] for n in self.need_ids if "empty_h" in self.data["needs"][n]}
            worst = max(body, key=lambda n: body[n] / 60 / self.data["needs"][n]["empty_h"])
            ok(all(body[n] <= 60 * self.data["needs"][n]["empty_h"] for n in body),
               f"{r.label} never goes long with {', '.join(body)} nearly empty "
               f"(longest: {body[worst]} min of {worst})")
            ok(r.money >= 0, f"{r.label} never spends money they don't have (ends with ${r.money:.0f})")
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
            truck = self.haul_svc and all(
                self.moves[sl.id][-1][1:4] == [round(v, 3) for v in sl.rec["p"]] for sl in self.slots["haul"]
                if sl.id in self.moves)
            ok(len(moved) == len(stacked) == sum(r.hauled for r in self.res) and ends and truck,
               f"hauling: {len(moved)} of {len(self.pieces)} scrap pieces wheeled to the scale, weighed, paid for "
               f"and stacked ({sum(p['kg'] for p in moved)} kg); the hand truck is back in its place")
        return out

    # -- output
    def write(self, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        pid = self.data["place"]["id"]
        trace = {
            "format": "kitbash-residents", "version": 1, "place": pid,
            "start": self.t0, "end": self.t1, "sample_s": self.data["clock"]["sample_min"] * 60,
            "needs": [{"id": n, "label": self.data["needs"][n]["label"]} for n in self.need_ids + ["money"]],
            "stocks": [{"id": k, "label": v["label"], "most": v["most"], "v": self.stock_log[k]}
                       for k, v in self.data["stocks"].items()],
            "residents": [{"id": r.id, "label": r.label, "why": r.d["why"], "home": r.bed.id,
                           "enough": r.d["enough"], "track": r.track, "acts": r.acts, "needs": r.samples}
                          for r in self.res],
            "moves": [{"id": rid, "keys": keys} for rid, keys in self.moves.items()],
        }
        with open(os.path.join(out_dir, f"{pid}.json"), "w") as f:
            json.dump(trace, f, separators=(",", ":"))
        looks = self.data["place"].get("looks", {})
        kit = {
            "kit": "residents", "label": "Residents", "units": "m",
            "note": "Made by tools/residents.py from tools/data/residents.json; edit the data, never this file.",
            "parts": [],
            "scenes": [{
                "id": f"residents_{pid}" if pid != "intersection" else "residents",
                "label": "Residents, three days",
                "note": f"{len(self.res)} residents of the intersection, moved only by their needs: rest, food, "
                        f"water, company and money. They sleep, eat, work, keep the night watch, haul the salvage "
                        f"yard's scrap and meet at the tavern. Play to watch them.",
                "file": f"../{pid}/scenes/{pid}.json",
                "residents": f"{pid}.json",
                "looks": looks,
            }],
        }
        with open(os.path.join(out_dir, "kit.json"), "w") as f:
            json.dump(kit, f, indent=1)
            f.write("\n")

    def report(self):
        lines = []
        watch = self.svcs.get("watch", {}).get("label")
        for r in self.res:
            watched = sum(e - s for s, e, lab, _, _ in r.acts if lab == watch) / 3600
            lines.append(f"{r.label}: slept {r.slept_h:.1f} h, worked {r.worked_h:.1f} h (watch {watched:.1f} h, "
                         f"{r.hauled} hauls), {r.meals} meals, {r.drinks} drinks, {sum(r.with_h):.1f} h with "
                         f"others, ${r.money:.0f} at the end")
        lines.append("stocks at the end: " + ", ".join(f"{k} {v:.0f}" for k, v in self.stocks.items()))
        return lines


def main(argv):
    path = argv[0]
    data = json.load(open(path))
    sim = Sim(data)
    print(f"walkable ground: {len(sim.nav.cells)} spots, main piece {sim.sizes[0]}")
    sim.run()
    for line in sim.report():
        print(line)
    results = sim.checks()
    for line in results:
        print(line)
    if "--plan" in argv:
        marks = [(s.rec["p"][0], s.rec["p"][2], (255, 220, 60)) for v in sim.slots.values() for s in v]
        sim.nav.plan_png(argv[argv.index("--plan") + 1], marks)
    if "--dry" not in argv:
        sim.write(os.path.join(REPO, "site", "kit", "residents"))
    return 1 if any(x.startswith("FAIL") for x in results) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
