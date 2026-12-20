"""Residents: a few people living in a place, each moved only by their own needs (DESIGN.md §6.5).

    python3 tools/residents.py tools/data/residents.json             run, check, write the viewer's files
    python3 tools/residents.py tools/data/residents.json --dry       run and check only
    python3 tools/residents.py tools/data/residents.json --plan walk.png   also draw the walkable ground and spots

Every service in the data names the parts that offer it (`kit/part`) and the place they must serve (`at`: "home",
a record's `serves`, or "any"), so the offers are the place's real records: a resident sleeps in a bed of its own
home, eats on a tavern stool, works at a garage bench, drinks at its sink or a hydrant. Each minute every resident's
needs run down; when a resident is free it scores every offer it can reach by the urge of the need the offer meets,
less for a long walk, and goes to the best one by the walkable ground (tools/navgrid.py). Nothing is scheduled.

Writes site/kit/residents/kit.json (an example scene: the place's layout with its residents) and
site/kit/residents/<place>.json (each resident's moves, acts with the reason for each, and needs, for the viewer to
play back). Exits 1 if a check fails.
"""
import fnmatch
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import navgrid  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEEDS = ("energy", "food", "water")
POSES = {"stand": 0, "sit": 1, "lie": 2}
GET_UP_S = 2                                                 # seconds to get up, or to sit or lie down


def yaw_of(q):
    """The turn about Y of a record's quaternion (x, y, z, w), radians."""
    x, y, z, w = q
    return math.atan2(2 * (w * y + x * z), 1 - 2 * (y * y + z * z))


def hhmm(t):
    d, s = divmod(int(t), 86400)
    return f"day {d + 1} {s // 3600:02d}:{s % 3600 // 60:02d}"


class Slot:
    """One record offering one service: where it is, the spot to stand to use it, and who has it."""

    def __init__(self, svc, rec, node, nav):
        self.svc, self.rec, self.node = svc, rec, node
        self.id = rec["id"]
        self.user = None
        kp = f"{rec['kit']}/{rec['part']}"
        pose = svc["pose"]
        p = list(map(float, rec["p"]))
        if pose == "sit":
            seat = svc["seat_m"] if isinstance(svc["seat_m"], (int, float)) else svc["seat_m"][kp]
            self.use_at = [p[0], p[1] + seat, p[2]]
        elif pose == "lie":
            self.use_at = [p[0], p[1] + svc["lie_m"], p[2]]
        else:
            self.use_at = [round(float(v), 3) for v in nav.pos[node]]
        self.yaw = yaw_of(rec["q"])
        self.pose = POSES[pose]


class Resident:
    def __init__(self, data, home, bed):
        self.d = data
        self.id, self.label = data["id"], data["label"]
        self.home, self.bed = home, bed
        self.needs = dict(data["start"])
        self.money = float(data["money"])
        self.node = bed.node
        self.act = None            # {svc, slot, start, arrive, end?, why, score}
        self.track, self.acts, self.samples = [], [], []
        self.low = {n: 0 for n in NEEDS}          # the current and the longest run of minutes nearly empty
        self.low_max = {n: 0 for n in NEEDS}
        self.last_slot = None
        self.meals = self.drinks = 0
        self.worked_h = self.slept_h = 0.0


class Sim:
    def __init__(self, data):
        self.data = data
        place = data["place"]
        self.scene = json.load(open(os.path.join(REPO, place["scene"])))
        self.records = {r["id"]: r for r in json.load(open(os.path.join(REPO, place["records"])))["records"]}
        self.nav = navgrid.Nav(self.scene, open_parts=place["open"])
        self.lab, self.sizes = self.nav.components()
        self.main = self.lab == 0
        self.speed = data["walk"]["speed_mps"]
        self.u = data["urge"]
        self.svcs = {s["id"]: s for s in data["services"]}
        self.stocks = {k: float(v["start"]) for k, v in data["stocks"].items()}
        self.problems = []
        self._slots()
        self._residents()

    # -- the offers: every record each service names, with its spot on the main ground
    def _slots(self):
        self.slots = {k: [] for k in self.svcs}
        for rec in self.records.values():
            kp = f"{rec['kit']}/{rec['part']}"
            for svc in self.svcs.values():
                if kp not in svc["parts"] or (svc["at"] not in ("home", "any") and rec.get("serves") != svc["at"]):
                    continue
                size = navgrid.part_size(rec["kit"], rec["part"])
                node = self.nav.spot(rec["p"], reach=0.5 * math.hypot(size[0], size[2]) + 0.6, among=self.main)
                if node is None:
                    self.problems.append(f"{rec['id']} ({svc['id']}): no spot to stand and use it on the walkable "
                                         f"ground")
                    continue
                self.slots[svc["id"]].append(Slot(svc, rec, node, self.nav))

    def _residents(self):
        self.res = []
        beds = {s.id: s for s in self.slots["sleep"]}
        for rd in self.data["residents"]:
            bed = beds.get(rd["bed"])
            if bed is None:
                self.problems.append(f"{rd['id']}: bed {rd['bed']} isn't a reachable sleep offer")
                continue
            r = Resident(rd, self.records[rd["bed"]].get("serves"), bed)
            bed.user = r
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

    def urge(self, r, need, t):
        if need == "money":
            return min(1.0, max(0.0, 1 - r.money / r.d["enough"]))
        return (1 - min(1.0, max(0.0, r.needs[need]))) ** self.u["power"]

    def offer_urge(self, r, svc, t, keep=False):
        """How much the resident wants what svc offers now, before the walk: 0 when it can't have it. `keep`: for
        one already doing it, so a kitchen that has stopped hiring keeps its cook."""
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
        if svc.get("staff_meal"):
            u = max(u, 0.8 * self.urge(r, "food", t))
        return u

    def mine(self, r, slot):
        at = slot.svc["at"]
        if at == "home" and slot.rec.get("serves") != r.home:
            return False
        if slot.svc.get("own") and slot is not r.bed:
            return False
        return slot.user is None or slot.user is r

    def best(self, r, t):
        """The best offer: (score, svc, slot, walk seconds, urge)."""
        best = None
        for sid, svc in self.svcs.items():
            u0 = self.offer_urge(r, svc, t)
            if u0 <= 0:
                continue
            for slot in self.slots[sid]:
                if not self.mine(r, slot):
                    continue
                w = self.walk_s(r.node, slot.node)
                if math.isinf(w):
                    continue
                score = u0 / (1 + w / 60 / self.u["walk_min_half"])
                if best is None or score > best[0] + 1e-9:
                    best = (score, svc, slot, w, u0)
        return best

    def why(self, r, svc, slot, w, t):
        walk = "" if w < 30 else f", {round(w / 60)} min walk"
        lv = lambda n: f"{round(100 * r.needs[n])}%"
        sid = svc["id"]
        if sid == "sleep":
            if r.needs["energy"] < 0.5:
                return f"Tired (rest {lv('energy')}) at {hhmm(t)[-5:]}: to bed{walk}"
            return f"Still night by their body clock at {hhmm(t)[-5:]} (rest {lv('energy')}): back to bed{walk}"
        if sid == "sit":
            return f"Nothing pressing (rest {lv('energy')}, food {lv('food')}, water {lv('water')}, ${r.money:.0f}): sits at home{walk}"
        if sid == "eat":
            return (f"Hungry (food {lv('food')}), ${r.money:.0f} in pocket, {int(self.stocks['tavern_meals'])} meals "
                    f"at the tavern: eats on a {'stool at the bar' if slot.rec['part'] == 'stool' else 'chair'}{walk}")
        if sid in ("drink", "hydrant"):
            return f"Thirsty (water {lv('water')}): {'the kitchen sink at home' if sid == 'drink' else 'the nearest hydrant'}{walk}"
        if sid == "cook":
            if self.urge(r, "food", t) * 0.8 > self.urge(r, "money", t):
                reason = ("the tavern is out of meals" if self.stocks["tavern_meals"] < 1 else
                          f"only ${r.money:.0f}, not enough for a meal" if r.money < self.svcs['eat']['price'] else
                          "a cook eats free")
                return f"Hungry (food {lv('food')}) and {reason}: cooks in the tavern's kitchen{walk}"
            return f"Short of money (${r.money:.0f} of ${r.d['enough']}): cooks at the tavern for $10 an hour{walk}"
        if sid == "repair":
            return f"Short of money (${r.money:.0f} of ${r.d['enough']}): a bench at the garage for $14 an hour{walk}"
        return svc["label"]

    # -- acting
    def start(self, r, t, choice):
        score, svc, slot, w, u0 = choice
        go, arrive = t, t + w                                    # when the walk starts, and ends
        if slot is not r.last_slot:                              # staying put (sitting on) needs no moves
            last = r.track[-1]
            if last[4]:                                          # still seated or lying until now, then up
                self.key(r, t, last[1:4], last[4], last[5])
                go += GET_UP_S
                arrive += GET_UP_S
            path = self.nav.path(r.node, slot.node) if slot.node != r.node else [list(map(float, self.nav.pos[r.node]))]
            total = sum(math.dist(path[i], path[i + 1]) for i in range(len(path) - 1)) or 1.0
            done = 0.0
            for i, p in enumerate(path):
                if i:
                    done += math.dist(path[i - 1], p)
                self.key(r, go + w * done / total, p, 0, 0)
            if slot.pose:
                self.key(r, arrive + GET_UP_S, slot.use_at, slot.pose, slot.yaw)
        slot.user = r
        for stock, n in svc.get("takes", {}).items():
            self.stocks[stock] -= n
        r.money -= svc.get("price", 0)
        act = {"svc": svc, "slot": slot, "start": t, "arrive": arrive, "why": self.why(r, svc, slot, w, t),
               "score": score, "fed": False}
        if "minutes" in svc:
            act["end"] = arrive + svc["minutes"] * 60
        r.act = act
        r.node = slot.node

    def finish(self, r, t):
        a = r.act
        a["slot"].user = None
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
        for n in NEEDS:
            nd = self.data["needs"][n]
            hours = nd.get("asleep_h" if asleep else "awake_h", nd["awake_h"])
            if n == "energy" and asleep:
                continue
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
        for n in NEEDS:
            r.low[n] = r.low[n] + 1 if r.needs[n] < 0.05 else 0
            r.low_max[n] = max(r.low_max[n], r.low[n])

    def review(self, r, t):
        """Ends what's done, and picks what's next (or keeps on, unless something is clearly better)."""
        a = r.act
        if a and t < a["arrive"]:
            return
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
            done = hours >= svc["most_h"] or (any(r.needs[k] >= v for k, v in svc.get("until", {}).items())
                                               and self.clock(r, t) <= svc.get("wake_clock", math.inf))
            full = svc.get("until_full")
            if full and self.stocks[full] >= self.data["stocks"][full]["most"]:
                done = True
            if not done:
                if int(t) % (self.u["review_min"] * 60):
                    return
                keep = self.offer_urge(r, svc, t, keep=True)
                if svc.get("asleep"):                            # a sleeper wakes only for a strong urge
                    keep = max(keep, svc["wake"] / self.u["switch"])
                nxt = self.best(r, t)
                if nxt is None or nxt[2] is a["slot"] or nxt[0] <= self.u["switch"] * keep:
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
            if int(t - t0) % (c["sample_min"] * 60) == 0:
                for r in self.res:
                    r.samples.append([round(r.needs[n], 3) for n in NEEDS] + [round(r.money, 1)])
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
            nights = []
            for d in range(days):
                a, b = d * 86400 + 20 * 3600, d * 86400 + 34 * 3600            # 8 pm to 10 am
                nights.append(sum(max(0, min(e, b) - max(s, a)) for s, e, lab, sid, _ in r.acts
                                  if sid == r.bed.id) / 3600)
            ok(all(h >= 6 for h in nights),
               f"{r.label} sleeps in their own bed every night: {', '.join(f'{h:.1f} h' for h in nights)}")
            ok(r.meals + sum(1 for x in r.acts if x[2].startswith("Cooking")) >= 2 * days,
               f"{r.label} eats: {r.meals} meals at the tavern, {sum(1 for x in r.acts if x[2].startswith('Cooking'))} shifts in its kitchen")
            ok(r.drinks >= 3 * days, f"{r.label} drinks: {r.drinks} times")
            ok(r.worked_h > 0, f"{r.label} works: {r.worked_h:.1f} h")
            worst = max(r.low_max, key=r.low_max.get)
            ok(r.low_max[worst] <= 120, f"{r.label} never goes two hours with a need nearly empty "
                                        f"(longest: {r.low_max[worst]} min of {worst})")
            ok(r.money >= 0, f"{r.label} never spends money they don't have (ends with ${r.money:.0f})")
        uses = {}
        clash = 0
        for r in self.res:
            for s, e, lab, sid, _ in r.acts:
                for s2, e2, r2 in uses.get(sid, []):
                    if s < e2 and s2 < e and r2 is not r:
                        clash += 1
                uses.setdefault(sid, []).append((s, e, r))
        ok(clash == 0, "no two residents use one thing at once")
        return out

    # -- output
    def write(self, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        pid = self.data["place"]["id"]
        trace = {
            "format": "kitbash-residents", "version": 1, "place": pid,
            "start": self.t0, "end": self.t1, "sample_s": self.data["clock"]["sample_min"] * 60,
            "needs": [{"id": n, "label": self.data["needs"][n]["label"]} for n in NEEDS + ("money",)],
            "stocks": [{"id": k, "label": v["label"], "most": v["most"], "v": self.stock_log[k]}
                       for k, v in self.data["stocks"].items()],
            "residents": [{"id": r.id, "label": r.label, "why": r.d["why"], "home": r.bed.id,
                           "enough": r.d["enough"], "track": r.track, "acts": r.acts, "needs": r.samples}
                          for r in self.res],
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
                "note": f"{len(self.res)} residents of the intersection, moved only by their needs: home, food, "
                        f"work and water. Play to watch them.",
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
        for r in self.res:
            lines.append(f"{r.label}: slept {r.slept_h:.1f} h, worked {r.worked_h:.1f} h, {r.meals} meals, "
                         f"{r.drinks} drinks, ${r.money:.0f} at the end")
        lines.append(f"meals left at the tavern: {self.stocks['tavern_meals']:.0f}")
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
