"""Writes tools/data/intersection.json: one dense four-way intersection on the café corner's streets.

Run:  python3 tools/intersection_data.py                       (writes the data)
      python3 tools/place.py tools/data/intersection.json      (lays it out: --dry to check only)

The data is generated because nearly every number in it comes from a building's frame: each building's rows, mains and
branches are written in its own coordinates (x across its front, y up from its ground floor, z back from its front)
and turned into the place's here. Change this script, never the JSON. Frame: the café's (street kit): x east, y up
from the road, z south. Reads tools/data/masonry.json (bays and their openings) and the kits' kit.json (ports,
mounts and sizes), so rebuild a kit before rerunning this after changing its parts.
"""
import json
import math
import os
import sys

FT = 0.3048
# the café corner's street (tools/build_street_kit.py; the kit asserts these match)
WALL_OUT, BLDG_Z, WALK = -0.33, 0.1, 0.15
PARK, LANE = 8 * FT, 10 * FT
CURB_AV = BLDG_Z + 12 * FT
CURB_SIDE = WALL_OUT - 10 * FT
FAR_AV = CURB_AV + PARK + 2 * LANE
FAR_SIDE = CURB_SIDE - 2 * PARK - LANE
CURB_W = 0.1524
R = 3.0
XWB = FAR_SIDE - 10 * FT          # the west building line
ZSB = FAR_AV + 12 * FT            # the south building line
XC, ZC = (CURB_SIDE + FAR_SIDE) / 2, (CURB_AV + FAR_AV) / 2
W_AV, W_SIDE = 12 * FT - CURB_W, 10 * FT - CURB_W      # flags: building line to the curb's back
PIT = (4 * FT, 10 * FT)
PIT_V_AV = CURB_AV - 0.28 - PIT[0] / 2 - BLDG_Z        # a pit's middle out from the avenue's building line
PIT_V_SIDE = WALL_OUT - (CURB_SIDE + 0.28 + PIT[0] / 2)  # ... from the side street's
LOT = 100 * FT
ALLEY = 16 * FT
Z_LOT = BLDG_Z - LOT               # the north lots' back line
Z0 = Z_LOT - ALLEY                 # the alley's far side: the scene's north edge
X0, X1, Z1 = -32.0, 19.0, 35.0
TAN_AV = WALL_OUT - (CURB_SIDE + R)   # how far the corner's tangent point on the avenue sits before the building line
TAN_SIDE = (CURB_AV - R) - BLDG_Z     # ... on the side street (negative: past it)
APRON_D, FLARE = 0.9, 0.6
SIGNAL_BACK, STOP_GAP = 0.49, 1.2
XW_AV = (WALL_OUT - 3.66, WALL_OUT - 0.66)
XW_SIDE = (CURB_AV - 3.4, CURB_AV - 0.4)

# --------------------------------------------------------------------------- buildings' footprints (x0, z0, x1, z1)
T = 0.244                                                  # a masonry bay's thickness
TAVERN = (WALL_OUT, BLDG_Z - 21.0 - T, WALL_OUT + 7.5 + T, BLDG_Z)   # pinwheel walls: each wall's bays plus one wall
ROW_LOT = (TAVERN[2], Z_LOT, TAVERN[2] + 6.0, BLDG_Z)
ROW_SET = 4.3                                              # the rowhouse's front, set back behind its stoop
ROW = (ROW_LOT[0], BLDG_Z - ROW_SET - 12.0 - 2 * T, ROW_LOT[2], BLDG_Z - ROW_SET)
LOFT = (XWB - 7.5 - T, BLDG_Z - 24.0 - T, XWB, BLDG_Z)
QUONSET = (WALL_OUT, ZSB, WALL_OUT + 60 * FT, ZSB + 40 * FT)
YARD = (X0, ZSB, XWB, Z1)


def r(v, n=4):
    return [round(x, n) for x in v] if isinstance(v, (list, tuple)) else round(v, n)


# --------------------------------------------------------------------------- the walks
def walk(rid, frm, to, out, width, ends, why, holes=(), holes_of=(), curb=None):
    pv = {"from": r(frm), "to": r(to), "out": out, "width": r(width), "ends": [r(e) for e in ends]}
    if holes:
        pv["holes"] = [r(h) for h in holes]
    if holes_of:
        pv["holes_of"] = list(holes_of)
    if curb:
        pv["curb"] = {"part": "curb_stone", "runs": [r(c) for c in curb]}
    return {"id": rid, "part": [["flag", 1], ["flag_b", 1], ["flag_c", 1], ["flag_d", 1]], "paving": pv,
            "serves": "pedestrians", "why": why}


def apron(aid, row, u0, u1, why):
    """A driveway apron across a walk's outer APRON_D, flares included in u0..u1; the curb breaks there."""
    return {"id": aid, "row": row, "u": r([u0, u1]), "depth": APRON_D, "flare": FLARE, "why": why}


SIDE_LEN_N = BLDG_Z - Z0           # the north side walks' length, to the scene's edge
SIDE_LEN_S = Z1 - ZSB
AV_LEN_E = X1 - (WALL_OUT - TAN_AV)
AV_LEN_W = (XWB + TAN_AV) - X0

APRONS = [
    apron("apron_alley_ne", "walk_side_ne", BLDG_Z - Z_LOT - FLARE, SIDE_LEN_N,
          "The alley's mouth: the curb let down and the walk's outer strip sloped to the gutter, so trucks turn in "
          "over the walk while the walk itself stays level to cross."),
    apron("apron_alley_nw", "walk_side_nw", BLDG_Z - Z_LOT - FLARE, SIDE_LEN_N,
          "The alley's mouth on the west side, opposite the east one."),
]
# the Quonset's overhead door and the garage yard's gate, on the side street
Q_DOOR = (ZSB + 40 * FT / 2 - 6 * FT, ZSB + 40 * FT / 2 + 6 * FT)      # 12 ft door in the false front's middle
G_GATE = (QUONSET[3] + 1.4, QUONSET[3] + 1.4 + 3.6)
# the salvage yard (south-west): a fence of 2.4 m bays round it, 7 ft in from the avenue's building line and 2 ft in
# from the side street's (the planted strip zoning asks for), its rolling gate across two bays on the side street
LOT_Y = 0.1                                             # the lots' ground (SITE's lots)
S_PITCH, S_BAYS = 2.4, 7
S_E, S_N = -0.61, 2.15                                  # the fence's lines in the yard's frame (x west -, z south +)
S_W, S_S = S_E - S_BAYS * S_PITCH, S_N + S_BAYS * S_PITCH
S_GATE = (S_N + 3 * S_PITCH, S_N + 5 * S_PITCH)         # the gate's opening, bays 3 and 4 of the side street's
S_LANE = (8.1, 14.2)                                    # the 20 ft lane in from the gate (z), clear to the back fence
Y_GATE = (ZSB + S_GATE[0], ZSB + S_GATE[1])
APRONS += [
    apron("apron_quonset", "walk_side_se", Q_DOOR[0] - ZSB - FLARE, Q_DOOR[1] - ZSB + FLARE,
          "The garage's driveway: cars cross the walk to its overhead door."),
    apron("apron_garage_yard", "walk_side_se", G_GATE[0] - ZSB - FLARE, G_GATE[1] - ZSB + FLARE,
          "The garage yard's gate: cars waiting for the shop, and the tow truck, come in here."),
    apron("apron_salvage", "walk_side_sw", Y_GATE[0] - ZSB - FLARE, Y_GATE[1] - ZSB + FLARE,
          "The salvage yard's gate: trucks bringing salvage in and buyers' pickups taking it out."),
]


def apron_holes(row):
    return [[a["u"][0], a["u"][1], (W_SIDE if row.startswith("walk_side") else W_AV) - a["depth"],
             (W_SIDE if row.startswith("walk_side") else W_AV)] for a in APRONS if a["row"] == row]


def curb_breaks(row, a, b):
    """The curb's runs a..b along a walk, broken at its aprons."""
    runs, x = [], a
    for ap in sorted((ap for ap in APRONS if ap["row"] == row), key=lambda ap: ap["u"][0]):
        if ap["u"][0] - x > 0.3:
            runs.append([x, ap["u"][0]])
        x = ap["u"][1]
    if b - x > 0.3:
        runs.append([x, b])
    return runs


def walks():
    rows = []
    # avenue walks run away from the corner's tangent point; side walks from the avenue's building line
    rows.append(walk("walk_av_ne", (WALL_OUT - TAN_AV, WALK, BLDG_Z), (X1, WALK, BLDG_Z), [0, 1], W_AV,
                     [TAVERN[2] - (WALL_OUT - TAN_AV), ROW_LOT[2] - (WALL_OUT - TAN_AV)],
                     "The avenue's walk on the tavern's side: 12 ft, flags along each frontage (the tavern's 25 ft, "
                     "the rowhouse's 20 ft, the vacant lot's), cut round the tree pit.",
                     holes_of=["pits_av_ne"], curb=[[0.0, AV_LEN_E]]))
    rows.append(walk("walk_side_ne", (WALL_OUT, WALK, BLDG_Z), (WALL_OUT, WALK, Z0), [-1, 0], W_SIDE,
                     [BLDG_Z - TAVERN[1], BLDG_Z - Z_LOT],
                     "The side street's walk along the tavern: 10 ft, flags along its 70 ft side and its yard, "
                     "on across the alley's mouth; cut round the tree pits and the cellar doors.",
                     holes=apron_holes("walk_side_ne"), holes_of=["pits_side_ne", "tavern_cellar_doors"],
                     curb=curb_breaks("walk_side_ne", -TAN_SIDE, SIDE_LEN_N)))
    rows.append(walk("walk_av_nw", (XWB + TAN_AV, WALK, BLDG_Z), (X0, WALK, BLDG_Z), [0, 1], W_AV,
                     [(XWB + TAN_AV) - LOFT[0]],
                     "The avenue's walk in front of the loft and the vacant lot beside it, cut round the loft's "
                     "loading platform over its vault and round the tree pit.",
                     holes_of=["pits_av_nw", "loft_platform"], curb=[[0.0, AV_LEN_W]]))
    rows.append(walk("walk_side_nw", (XWB, WALK, BLDG_Z), (XWB, WALK, Z0), [1, 0], W_SIDE,
                     [BLDG_Z - LOFT[1], BLDG_Z - Z_LOT],
                     "The side street's walk along the loft's brick side, its yard and across the alley.",
                     holes=apron_holes("walk_side_nw"), holes_of=["pits_side_nw"],
                     curb=curb_breaks("walk_side_nw", -TAN_SIDE, SIDE_LEN_N)))
    rows.append(walk("walk_av_se", (WALL_OUT - TAN_AV, WALK, ZSB), (X1, WALK, ZSB), [0, -1], W_AV,
                     [QUONSET[2] - (WALL_OUT - TAN_AV)],
                     "The avenue's walk along the Quonset's curved side.",
                     holes_of=["pits_av_se"], curb=[[0.0, AV_LEN_E]]))
    rows.append(walk("walk_side_se", (WALL_OUT, WALK, ZSB), (WALL_OUT, WALK, Z1), [-1, 0], W_SIDE,
                     [QUONSET[3] - ZSB],
                     "The side street's walk past the garage's false front and its yard, with a driveway to each.",
                     holes=apron_holes("walk_side_se"), holes_of=["pits_side_se"],
                     curb=curb_breaks("walk_side_se", -TAN_SIDE, SIDE_LEN_S)))
    rows.append(walk("walk_av_sw", (XWB + TAN_AV, WALK, ZSB), (X0, WALK, ZSB), [0, -1], W_AV, [],
                     "The avenue's walk along the salvage yard's fence.",
                     holes_of=["pits_av_sw"], curb=[[0.0, AV_LEN_W]]))
    rows.append(walk("walk_side_sw", (XWB, WALK, ZSB), (XWB, WALK, Z1), [1, 0], W_SIDE, [],
                     "The side street's walk along the salvage yard, with the driveway to its gate.",
                     holes=apron_holes("walk_side_sw"), curb=curb_breaks("walk_side_sw", -TAN_SIDE, SIDE_LEN_S)))
    return rows


# --------------------------------------------------------------------------- the street's furniture
def mx(x):
    return 2 * XC - x


def mz(z):
    return 2 * ZC - z


def street_rows():
    rows = []
    # tree pits: 4 x 10 ft at the curb, none within 40 ft of a corner (NYC Parks), 30 ft apart, 25 ft from a light
    av = CURB_AV - 0.28 - PIT[0] / 2
    side = CURB_SIDE + 0.28 + PIT[0] / 2
    pits = {
        "pits_av_ne": [[10.9, 0.0, av, 0]],
        "pits_side_ne": [[side, 0.0, -11.0, 90], [side, 0.0, -20.5, 90]],
        "pits_av_nw": [[-26.0, 0.0, av, 0]],
        "pits_side_nw": [[mx(side), 0.0, -11.0, 90], [mx(side), 0.0, -20.5, 90]],
        "pits_av_se": [[11.5, 0.0, mz(av), 0]],
        "pits_side_se": [[side, 0.0, 26.4, 90]],
        "pits_av_sw": [[-26.0, 0.0, mz(av), 0]],
    }
    for k, spots in pits.items():
        rows.append({"id": k, "part": "tree_pit", "at": [r(s) for s in spots], "serves": "street", "locked": True,
                     "why": "A 4 x 10 ft tree pit at the curb (NYC Parks: no closer than 40 ft to the corner, 30 ft "
                            "between trees, 25 ft from a street light, 4 ft of walk kept clear behind it)."})
    rows.append({"id": "street_trees", "part": "plane_15", "attach": {"to": list(pits), "offsets": [[0, 0.14, 0, 0]],
                 "jitter": 180}, "why": "A young London plane in each pit, the city's commonest street tree."})
    back = CURB_AV - SIGNAL_BACK
    rows += [
        {"id": "signal_ne", "part": "signal_pole", "at": [r([-0.75, WALK, back, 0])], "serves": "drivers",
         "why": "Mast-arm signal for the avenue's westbound traffic, on the near-side corner it arrives at, a head over "
                "each travel lane; the ped signals for both crosswalks and the push button on it."},
        {"id": "signal_nw", "part": "signal_pole_side", "at": [r([FAR_SIDE - SIGNAL_BACK, WALK, 0.0, 90])],
         "serves": "drivers",
         "why": "Mast-arm signal for the side street's southbound lane, on the near-side corner that traffic arrives at, "
                "upstream of the crosswalk, its one head over the lane; ped signals for this corner's two crosswalks."},
        {"id": "ped_se", "part": "ped_post", "at": [r([-0.75, WALK, mz(back), 180])], "serves": "pedestrians",
         "why": "Ped signals on a post where no signal pole stands, facing across the avenue and the side street, with "
                "a push button for each crossing."},
        {"id": "ped_sw", "part": "ped_post", "at": [r([mx(-0.75), WALK, mz(back), 90])],
         "serves": "pedestrians",
         "why": "Ped signals for the south-west corner's two crosswalks, on the avenue's curb beside its crosswalk "
                "(the corner light has the side street's)."},
        {"id": "lamp_ne", "part": "lamp_pole", "at": [r([CURB_SIDE + 0.5, WALK, 0.15, -90])], "serves": "street",
         "why": "The corner light, 0.5 m in from the curb, its arm out over the side street and the crossing."},
        {"id": "lamp_sw", "part": "lamp_pole", "at": [r([mx(CURB_SIDE + 0.5), WALK, mz(0.15), 90])],
         "serves": "street", "why": "The opposite corner's light, lighting the crossing from the south-west."},
        {"id": "lamp_se", "part": "lamp_pole", "at": [r([3.5, WALK, mz(CURB_AV - 0.5), 180])], "serves": "street",
         "why": "The avenue's south walk by the garage, 25 ft clear of the tree."},
        {"id": "lamp_nw", "part": "lamp_pole", "at": [r([-18.0, WALK, CURB_AV - 0.5, 0])], "serves": "street",
         "why": "The avenue's north walk in front of the loft, beyond its loading platform, 25 ft from the tree."},
        {"id": "lamp_north", "part": "lamp_pole", "at": [r([mx(CURB_SIDE + 0.5), WALK, -28.3, 90])],
         "serves": "street", "why": "The side street's north arm, lighting the alley's mouth, 25 ft from the trees."},
        {"id": "hydrant_ne", "part": "hydrant", "at": [r([CURB_SIDE + 0.55, WALK, -4.6, -90])],
         "serves": "fire department",
         "why": "Hydrant by the tavern's corner, pumper nozzle to the road, 15 ft of curb kept clear either side."},
        {"id": "hydrant_sw", "part": "hydrant", "at": [r([mx(CURB_SIDE + 0.55), WALK, mz(-4.6), 90])],
         "serves": "fire department",
         "why": "Hydrant on the opposite corner, by the salvage yard, so every building is within reach of one."},
        {"id": "basins", "part": "catch_basin", "at": [r(v) for v in (
            [XW_AV[1] + STOP_GAP + 0.7, 0.0, CURB_AV + 0.315, 0],
            [XW_AV[1] + STOP_GAP + 0.7, 0.0, FAR_AV - 0.315, 180],
            [CURB_SIDE - 0.315, 0.0, XW_SIDE[0] - STOP_GAP - 0.7, -90],
            [FAR_SIDE + 0.315, 0.0, XW_SIDE[0] - STOP_GAP - 0.7, 90])],
         "serves": "street",
         "why": "Storm inlets in the gutters just upstream of the crosswalks on the legs traffic arrives by, so the "
                "crossings don't pond; the crowned roads shed rain to them."},
        {"id": "manholes", "part": "manhole_cover", "at": [r([XC, 0.082, ZC, 0])], "serves": "street",
         "why": "The sewer manhole at the crossing's middle, on the avenue's crown, where the side street's sewers "
                "and the basins' leads join the avenue's."},
        {"id": "litter_baskets", "part": "litter_basket",
         "at": [r(v) for v in ([CURB_SIDE + 0.75, WALK, -1.6, 0], [CURB_SIDE + 0.75, WALK, mz(-1.6), 0],
                               [mx(CURB_SIDE + 0.75), WALK, -1.6, 0])],
         "serves": "pedestrians",
         "why": "Corner baskets by the curb just outside the corner quadrants, where people wait for the light: by the "
                "tavern, the garage and the loft (the salvage yard's corner has no one waiting)."},
        {"id": "letter_box", "part": "letter_box", "at": [r([CURB_SIDE + 0.75, WALK, -2.7, 90])],
         "serves": "neighbours", "why": "The corner's letter box by the side street's curb, its slot to the walk."},
        {"id": "newsracks", "part": "newsracks", "at": [r([3.4, WALK, CURB_AV - 0.59, 180])], "serves": "pedestrians",
         "why": "Newsracks by the curb in front of the tavern, where people stop on the way in."},
        {"id": "bike_rack", "part": "bike_rack", "at": [r([-20.6, WALK, CURB_AV - 0.75, 0])], "serves": "loft workers",
         "why": "Parallel to the curb in front of the loft, clear of its loading platform and the light."},
        {"id": "meters", "part": "muni_meter",
         "at": [r(v) for v in ([15.5, WALK, back, 180], [CURB_SIDE + SIGNAL_BACK, WALK, -15.75, 90],
                               [FAR_SIDE - SIGNAL_BACK, WALK, -15.75, -90])],
         "serves": "drivers",
         "why": "Pay-and-display meters for the parking lanes: the avenue's north lane and both lanes of the side "
                "street's north arm (the south arm's curbs are broken by driveways)."},
        {"id": "parking_signs", "part": "sign_pole",
         "at": [r(v) for v in ([8.4, WALK, CURB_AV - 0.3, 90], [CURB_SIDE + 0.3, WALK, -9.3, 180],
                               [FAR_SIDE - 0.3, WALK, -9.3, 180])],
         "serves": "drivers",
         "why": "Parking rules where each parking lane starts, past the corner's clearance and the hydrant's 15 ft, "
                "1 ft from the curb."},
    ]
    return rows


SITE = {
    "about": "The intersection's ground plan, read by tools/build_intersection_kit.py. Metres, the café corner's "
             "frame (x east, y up from the road, z south).",
    "extent": r([X0, Z0, X1, Z1]),
    "alleys": [{"id": "alley_ne", "rect": r([WALL_OUT, Z0, X1, Z_LOT])},
               {"id": "alley_nw", "rect": r([X0, Z0, XWB, Z_LOT])}],
    "aprons": APRONS,
    "lots": [
        {"id": "lot_tavern_yard", "rect": r([TAVERN[0], Z_LOT, TAVERN[2], TAVERN[1]]), "y": 0.05, "ground": "concrete"},
        {"id": "lot_row_areaway", "rect": r([ROW[0], ROW[3], ROW[2], BLDG_Z]), "y": -0.6, "ground": "concrete"},
        {"id": "lot_row_yard", "rect": r([ROW[0], Z_LOT, ROW[2], ROW[1]]), "y": -0.6, "ground": "soil"},
        {"id": "lot_vacant_ne", "rect": r([ROW_LOT[2], Z_LOT, X1, BLDG_Z]), "y": 0.1, "ground": "soil"},
        {"id": "lot_loft_yard", "rect": r([LOFT[0], Z_LOT, LOFT[2], LOFT[1]]), "y": 0.05, "ground": "concrete"},
        {"id": "lot_vacant_nw", "rect": r([X0, Z_LOT, LOFT[0], BLDG_Z]), "y": 0.1, "ground": "soil"},
        {"id": "lot_garage_yard", "rect": r([QUONSET[0], QUONSET[3], X1, Z1]), "y": 0.1, "ground": "asphalt"},
        {"id": "lot_garage_side", "rect": r([QUONSET[2], QUONSET[1], X1, QUONSET[3]]), "y": 0.1, "ground": "soil"},
        {"id": "lot_salvage", "rect": r([X0, ZSB, XWB, Z1]), "y": 0.1, "ground": "soil"},
    ],
    "footprints": {"tavern": r(TAVERN), "rowhouse": r(ROW), "loft": r(LOFT), "quonset": r(QUONSET)},
}


# --------------------------------------------------------------------------- the mains under the streets
YW, YG, YP, YS, YB = -1.5, -1.1, -0.75, -3.5, -2.5          # depths: water 5 ft, gas 3.5 ft, ducts, sewer, basin leads
ZW, ZG, ZP = ZC + 10 * FT, CURB_AV + 1.2, 1.65                # the avenue's water, gas and duct bank (z)
XW, XG, XP = XC - 10 * FT, CURB_SIDE - 1.2, CURB_SIDE + 2.0   # ... the side street's (x)


def main(i, service, size, material, axis, path, why, **kw):
    m = {"id": i, "service": service, "size_in": size, "material": material, "axis": axis}
    m.update(kw)
    m["path"] = [r(p) for p in path]
    m["why"] = why
    return m


def mains():
    M = [
        main("av_water", "cold", 12, "cast_iron", "x", [[X0, YW, ZW], [X1, YW, ZW]],
             "The avenue's 12 in water main, in the roadway's south half, 10 ft clear of the sewer, 5 ft down.",
             outside="the city's distribution grid, on along the avenue both ways"),
        main("side_water_n", "cold", 8, "cast_iron", "z", [[XW, YW, ZW], [XW, YW, Z0]],
             "The side street's 8 in main north of the crossing, teed off the avenue's, 10 ft clear of the sewer.",
             **{"from": "av_water"}),
        main("side_water_s", "cold", 8, "cast_iron", "z", [[XW, YW, ZW], [XW, YW, Z1]],
             "The side street's 8 in main south of the crossing, teed off the avenue's.", **{"from": "av_water"}),
        main("av_gas", "gas", 8, "cast_iron", "x", [[X0, YG, ZG], [X1, YG, ZG]],
             "The avenue's low-pressure gas main, under the parking lane, 3.5 ft down.",
             outside="the gas utility's low-pressure grid, from the regulator station up the avenue"),
        main("side_gas_n", "gas", 6, "cast_iron", "z", [[XG, YG, ZG], [XG, YG, Z0]],
             "The side street's gas main north of the crossing, under its east parking lane.", **{"from": "av_gas"}),
        main("side_gas_s", "gas", 6, "cast_iron", "z", [[XG, YG, ZG], [XG, YG, Z1]],
             "The side street's gas main south of the crossing.", **{"from": "av_gas"}),
        main("av_power", "power", 4, "pvc", "x", [[X0, YP, ZP], [X1, YP, ZP]],
             "The avenue's duct bank of power cables, under the north walk 2 ft behind the tree pits.",
             outside="the utility's network feeders, from the substation"),
        main("side_power_n", "power", 4, "pvc", "z", [[XP, YP, ZP], [XP, YP, Z0]],
             "The side street's duct bank under its east walk, north from the avenue's.", **{"from": "av_power"}),
        main("side_power_s", "power", 4, "pvc", "z", [[XP, YP, ZP], [XP, YP, Z1]],
             "The side street's duct bank south from the avenue's, under the crosswalk and the east walk.",
             **{"from": "av_power"}),
        main("av_sewer", "drain", 18, "vcp", "x", [[X1, YS, ZC], [X0, YS, ZC]],
             "The avenue's combined sewer down the middle of the roadway, falling west; the side street's sewers "
             "join it in the crossing's manhole.",
             outside="the trunk sewer west of the crossing, to the treatment plant"),
        main("side_sewer_n", "drain", 12, "vcp", "z", [[XC, YS, Z0], [XC, YS, ZC - 0.6]],
             "The side street's sewer from the north, down the middle, into the crossing's manhole.",
             to="av_sewer", straight=True),
        main("side_sewer_s", "drain", 12, "vcp", "z", [[XC, YS, Z1], [XC, YS, ZC + 0.6]],
             "The side street's sewer from the south, into the crossing's manhole.", to="av_sewer", straight=True),
    ]
    # each catch basin's lead to the crossing's manhole, coming in from its own side (DEP: basins drain to manholes)
    leads = (("lead_av_n", 0, [[0.91, YB, CURB_AV + 0.515], [0.91, YB, ZC]]),
             ("lead_av_s", 1, [[0.91, YB, FAR_AV - 0.515], [XC, YB, FAR_AV - 0.515]]),
             ("lead_side_e", 2, [[CURB_SIDE - 0.515, YB, XW_SIDE[0] - STOP_GAP - 0.7], [XC, YB, XW_SIDE[0] - STOP_GAP - 0.7]]),
             ("lead_side_w", 3, [[FAR_SIDE + 0.515, YB, XW_SIDE[0] - STOP_GAP - 0.7], [FAR_SIDE + 0.515, YB, ZC]]))
    for i, n, path in leads:
        M.append(main(i, "drain", 12, "vcp", "x", path,
                      "The catch basin's lead to the crossing's manhole, under the water and gas mains.",
                      start={"row": "basins", "n": n, "port": "outlet"}, end={"row": "manholes", "n": 0, "port": "inlet"}))
    return M


def br(i, main_, to, port, service, size, material, end, why, **kw):
    b = {"id": i, "main": main_, "to": to, "port": port, "service": service, "size_in": size, "material": material}
    b.update(kw)
    b["end"] = end
    b["why"] = why
    return b


def branches():
    pole = "Each light's and signal's own circuit from the duct bank to the handhole in its base."
    return [
        br("hydrant_ne", "side_water_n", "hydrant_ne", "inlet", "cold", 6, "cast_iron", "valve",
           "The hydrant's own 6 in branch off the nearest main, with its own valve, as DEP builds them.", level=YW),
        br("hydrant_sw", "side_water_s", "hydrant_sw", "inlet", "cold", 6, "cast_iron", "valve",
           "The hydrant's own 6 in branch off the nearest main, with its own valve.", level=YW),
        br("poles_av", "av_power", ["signal_ne", "signal_nw", "lamp_ne", "lamp_nw"], "power", "power", 1, "pvc", "box",
           pole),
        br("poles_north", "side_power_n", ["lamp_north"], "power", "power", 1, "pvc", "box", pole),
        br("hut_power", "side_power_s", "salvage_hut_meter", "power", "power", 1, "pvc", "box",
           "The salvage hut's own service: a lateral from the side street's duct bank, under the street and the "
           "yard's planted strip, up into its meter.", level=YP, first="x"),
        br("poles_south", "side_power_s", ["ped_se", "ped_sw", "lamp_sw", "lamp_se"], "power", "power", 1, "pvc", "box",
           pole),
    ]


def checks():
    poles = ["signal_ne", "signal_nw", "ped_se", "ped_sw", "lamp_ne", "lamp_sw", "lamp_se", "lamp_nw", "lamp_north",
             "hydrant_ne", "hydrant_sw"]
    quads = {"ne": [CURB_SIDE, BLDG_Z, WALL_OUT, CURB_AV], "nw": [XWB, BLDG_Z, FAR_SIDE, CURB_AV],
             "se": [CURB_SIDE, FAR_AV, WALL_OUT, ZSB], "sw": [XWB, FAR_AV, FAR_SIDE, ZSB]}
    clear = [{"id": f"corner_{q}", "rect": r(v), "y": [0.16, 2.4], "allow": poles,
              "why": "the corner quadrant, the building lines run out to the curbs: only lights, signals and hydrants "
                     "(NYC Street Design Manual)"} for q, v in quads.items()]
    fr_av, fr_side, av_w, side_w = 0.45, 0.3, 5 * FT, 4 * FT
    paths = {   # the clear path along each walk, out of the frontage zone, inside the furniture zone
        "path_av_ne": [WALL_OUT, BLDG_Z + fr_av, X1, BLDG_Z + fr_av + av_w],
        "path_av_nw": [X0, BLDG_Z + LOFT_PLAT, XWB, BLDG_Z + LOFT_PLAT + av_w],
        "path_av_se": [WALL_OUT, ZSB - fr_av - av_w, X1, ZSB - fr_av],
        "path_av_sw": [X0, ZSB - fr_av - av_w, XWB, ZSB - fr_av],
        "path_side_ne": [WALL_OUT - fr_side - side_w, Z0, WALL_OUT - fr_side, BLDG_Z],
        "path_side_nw": [XWB + fr_side, Z0, XWB + fr_side + side_w, BLDG_Z],
        "path_side_se": [WALL_OUT - fr_side - side_w, ZSB, WALL_OUT - fr_side, Z1],
        "path_side_sw": [XWB + fr_side, ZSB, XWB + fr_side + side_w, Z1],
    }
    clear += [{"id": k, "rect": r(v), "y": [0.16, 2.4],
               "why": ("the 5 ft clear path along the avenue" if "_av_" in k else "the 4 ft clear path along the side "
                       "street") + " (NYC Pedestrian Mobility Plan), off the buildings' frontage zone and inside the "
                       "trees, lights and meters at the curb"} for k, v in paths.items()]
    apart = [
        {"id": "hydrant_clear", "a": ["hydrant_ne", "hydrant_sw"],
         "b": ["meters", "parking_signs", "litter_baskets", "letter_box", "newsracks", "bike_rack"], "min": 1.0,
         "why": "nothing set within 3 ft of a hydrant (NYC DOT street furniture rules)"},
        {"id": "trees_lights", "a": ["lamp_ne", "lamp_sw", "lamp_se", "lamp_nw", "lamp_north"],
         "b": ["pits_av_ne", "pits_side_ne", "pits_av_nw", "pits_side_nw", "pits_av_se", "pits_side_se", "pits_av_sw"],
         "min": 25 * FT - 1.6, "centres": True,
         "why": "street trees 25 ft from a light (NYC Parks), measured from the pit's middle less half its length"},
    ]
    clear.append({"id": "salvage_lane", "rect": r([XWB + S_W + 0.3, ZSB + S_LANE[0], XWB + S_E - 0.4, ZSB + S_LANE[1]]),
                  "y": [0.16, 2.4],
                  "why": "the 20 ft lane in from the salvage yard's gate to its back fence, kept clear for trucks and fire "
                         "access (LADBS rules for open storage yards)"})
    apart.append({"id": "hut_clear", "a": ["salvage_hut_walls"],
                  "b": ["pile_radiators", "pile_radiators_tall", "pile_door_rack", "pile_doors", "pile_sash",
                        "pile_bathtubs", "pile_drums", "pile_tires", "pile_scrap", "pile_lumber", "pile_columns",
                        "pile_bricks", "pile_pallets"], "min": 15 * FT,
                  "why": "salvage piles 15 ft clear of buildings (LADBS rules for open storage yards)"})
    return {"clear": clear, "apart": apart}


# --------------------------------------------------------------------------- buildings
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BAYS = {b["id"]: b for b in json.load(open(REPO + "/tools/data/masonry.json"))["bays"]}


class Bldg:
    """A building's frame: its origin (the street corner's outer corner, on the ground) and its yaw in the place."""
    def __init__(self, bid, origin, yaw=0.0):
        self.id, self.o, self.yaw = bid, origin, yaw

    def P(self, x, y, z):
        c, s_ = math.cos(math.radians(self.yaw)), math.sin(math.radians(self.yaw))
        return [self.o[0] + x * c + z * s_, self.o[1] + y, self.o[2] - x * s_ + z * c]

    def Y(self, yaw):
        y = (yaw + self.yaw + 180) % 360 - 180
        return 180 if abs(y + 180) < 1e-9 else y


def wall(b, rid, a, z_or_x, yaw, y, parts, why, serves, fills):
    """A wall's storey of masonry bays: a run on the wall's centre line from a to the end (local points), and
    every opening in its bays handed to `fills` (a function of bay, opening, its spot) for what fills it."""
    pa, pb = b.P(*a), b.P(*z_or_x)
    row = {"id": rid, "run": {"from": r([pa[0], pa[1] + 0 * y, pa[2]]), "to": r([pb[0], pb[1], pb[2]]),
                              "yaw": b.Y(yaw), "parts": parts}, "locked": True, "serves": serves, "why": why}
    length = math.dist(a, z_or_x)
    done = 0.0
    for part in parts:
        bay = BAYS[part]
        w = bay["width_mm"] / 1000
        t = (done + w / 2) / length
        c = [a[j] + (z_or_x[j] - a[j]) * t for j in range(3)]
        cy_, sy_ = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        for k, o in enumerate(bay["openings"]):
            ox = (o["x_mm"] + o["w_mm"] / 2) / 1000 - w / 2
            spot = [c[0] + ox * cy_, c[1] + o["z_mm"] / 1000, c[2] - ox * sy_]
            fills(part, k, o, spot, yaw)
        done += w
    return row


def place_fills(b, fills_out, why_of):
    """`at` rows of the parts that fill a building's openings, one row per part."""
    rows = []
    for part, spots in fills_out.items():
        rows.append({"id": f"{b.id}_{part}", "part": part,
                     "at": [r(b.P(*sp) + [b.Y(yw)]) for sp, yw in spots], "serves": why_of[part][0],
                     "why": why_of[part][1]})
    return rows


def pieces(b, parts, serves):
    """Pieces modelled in the building's frame, each set at the building's corner."""
    return [{"id": f"{b.id}_{p}", "part": p, "at": [r(b.P(0, 0, 0) + [b.Y(0)])], "serves": serves, "why": w}
            for p, w in parts]


TAV = Bldg("tavern", [TAVERN[0], WALK, TAVERN[3]])


def tavern_rows():
    """The corner tavern: brick bays storey by storey (pinwheel corners: each wall runs past one corner), the
    openings filled by what each is for, and the tavern kit's pieces at its corner."""
    b = TAV
    Wd, Dp = 7.5 + T, 21.0 + T
    G, F = 4.5, 3.0
    rows = []
    fills = {}
    def fill(part, k, o, spot, yaw, storey):
        use = o.get("use")
        if use in ("shop", "turret"):
            return                                       # the corner's own pieces fill these
        if part == "tav_front" and use == "door":
            name = "door_flats"
        elif use == "door":
            name = "door_porch" if storey else "door_back"
        elif part in ("storey_window",):
            name = "window_saloon"
        elif part in ("back_6000", "back_7500", "tav_back_upper"):
            name = "window_kitchen"
        else:
            name = "window_flat_open" if (storey == 2 and k % 3 == 1) or (storey == 1 and part == "tav_upper_corner") \
                else "window_flat"
        fills.setdefault(name, []).append((spot, yaw))
    walls = [  # (name, from, to, yaw, [ground, upper, upper, parapet])
        ("front", (0, 0, -T / 2), (7.5, 0, -T / 2), 0,
         ["tav_front"], ["tav_upper_front"], ["parapet_7500"]),
        ("east", (Wd - T / 2, 0, 0), (Wd - T / 2, 0, -21.0), 90,
         ["storey_3500"] * 6, ["blank_3000"] * 7, ["parapet_3000"] * 7),
        ("rear", (Wd, 0, -Dp + T / 2), (T, 0, -Dp + T / 2), 180,
         ["back_7500"], ["tav_back_upper"], ["parapet_7500"]),
        ("west", (T / 2, 0, -Dp), (T / 2, 0, -T), -90,
         ["back_6000"] + ["storey_window"] * 4 + ["tav_side_corner"], ["upper_side"] * 6 + ["tav_upper_corner"],
         ["parapet_3000"] * 7),
    ]
    say = {"front": "the avenue front", "east": "the party wall the rowhouse shares", "rear": "the back on the yard",
           "west": "the side street front"}
    for name, a, z, yaw, ground, upper, parapet in walls:
        for storey, (y, parts) in enumerate(((0.0, ground), (G, upper), (G + F, upper), (G + 2 * F, parapet))):
            aa, zz = (a[0], y, a[2]), (z[0], y, z[2])
            label = ("ground storey", "floor 2", "floor 3", "parapet")[storey]
            rows.append(wall(b, f"tavern_{name}_{storey}", aa, zz, yaw, y, parts,
                             f"The tavern's {say[name]}, {label}: load-bearing brick, two wythes in common bond.",
                             "tavern", lambda part, k, o, spot, yw, st=storey: fill(part, k, o, spot, yw, st)))
    why_of = {
        "door_flats": ("the flats", "The flats' own street door at the front's east end, so tenants never pass "
                                    "through the saloon; their stair climbs the party wall behind it."),
        "door_back": ("tavern", "The kitchen's doors: to the yard and the alley's bins, and to the side street for "
                                "deliveries that don't come down the cellar chute."),
        "door_porch": ("the flats", "Each flat's kitchen door onto the back porch, the flats' second way out."),
        "window_saloon": ("tavern", "The saloon's side windows: high plate glass under leaded lights, a half "
                                    "curtain on a brass rod."),
        "window_kitchen": ("tavern", "2-over-2 sash where the kitchens are, at the back of every floor."),
        "window_flat": ("the flats", "The flats' 1-over-1 sash, limestone sills and lintels in the brick."),
        "window_flat_open": ("the flats", "A flat's window someone left pushed up."),
    }
    rows += place_fills(b, fills, why_of)
    rows += pieces(b, [
        ("corner_column", "The cast-iron column the open corner stands on, carrying the lintels and the turret."),
        ("corner_entry", "The saloon's door, recessed on the diagonal behind the column, as tied houses' corner "
                         "entries were: the corner is the saloon's sign."),
        ("saloon_front", "The storefront: a panelled bulkhead, plate glass and leaded transom lights."),
        ("storefront_cornice", "The pressed-metal storefront cornice over the lintels, wrapping the corner over the "
                               "column."),
        ("turret", "The corner turret over floors 2 and 3, clad in pressed metal, a window to each street and the "
                   "corner, its conical roof over the parapet."),
        ("cornice_front", "Pressed-metal cornice at the roof line of the avenue front."),
        ("cornice_side", "And along the side street, to the back corner."),
        ("gable", "The false gable over the parapet with the brewery's emblem (made up), the sign every tied house "
                  "carried."),
        ("floor_ground", "The saloon's floor: boards on joists over the cellar, the cellar stair's well cut out."),
        ("floor_2", "The first flat's floor, the stair hall's well cut out."),
        ("floor_3", "The second flat's floor."),
        ("roof", "The flat roof: tar on boards on joists, a skylight over the stair, the stack's vent and the "
                 "kitchens' chimney."),
        ("cellar", "The cellar: rubble foundation walls, a concrete floor, a girder on pipe columns."),
        ("vault", "The vault under the sidewalk doors: stone steps and the keg skid down to the cellar."),
        ("stair_flats", "The flats' stair along the party wall, from their own door to floors 2 and 3, the hall "
                        "closed off from the saloon."),
        ("stair_cellar", "The cellar stair behind the bar, for the bartender to change a keg."),
        ("porch", "The back porch: a deck at each flat's back door and its stair to the yard, the flats' second "
                  "way out."),
        ("bar", "The bar along the stair hall's side, its front to the saloon, a brass foot rail."),
        ("back_bar", "The back bar against the partition: mirror, bottles, the cash register."),
    ], "tavern")
    rows.append({"id": "tavern_cellar_doors", "part": "cellar_doors",
                 "at": [r(b.P(-0.65, 0.0, -2.3) + [b.Y(90)])], "serves": "tavern",
                 "why": "Sidewalk doors over the vault, where the brewery's wagon drops kegs down the skid to the "
                        "cellar; flush in the walk when shut."})
    rows.append({"id": "tavern_kegs", "part": "keg_rack",
                 "at": [r(b.P(0.95, -2.6, z) + [b.Y(0)]) for z in (-5.0, -9.0)], "serves": "tavern",
                 "why": "Kegs racked along the cellar's west wall, near the vault they came down."})
    return rows


ROWB = Bldg("rowhouse", [ROW[0], WALK, ROW[3]])
R_GARDEN, R_PARLOUR, R_BED, R_ROOF = -0.75, 2.25, 6.75, 9.75


def rowhouse_rows():
    """The stoop rowhouse: its brownstone front storey by storey, brick bays on the side and back (the tavern's
    east wall is its party wall), every opening filled by what it's for, the stoop and the areaway in front, the
    garden behind sunk to the garden floor."""
    b = ROWB
    Wd, Dp = 6.0, 12.0 + 2 * T
    rows, fills = [], {}
    def fill(part, k, o, spot, yaw, storey):
        use = o.get("use")
        if part == "row_back_garden":
            name = "door_kitchen" if use == "door" else "window_back_garden"
        elif part == "storey_window":
            name = "window_back_parlour"
        else:
            name = "window_back_bed"
        fills.setdefault(name, []).append((spot, yaw))
    walls = [
        ("east", (Wd - T / 2, 0, -T), (Wd - T / 2, 0, -(Dp - T)), 90,
         [(R_GARDEN, ["blank_3000"] * 4), (R_PARLOUR, ["storey_4000"] * 3), (R_BED, ["blank_3000"] * 4),
          (R_ROOF, ["parapet_3000"] * 4)]),
        ("rear", (Wd, 0, -Dp + T / 2), (0, 0, -Dp + T / 2), 180,
         [(R_GARDEN, ["row_back_garden"]), (R_PARLOUR, ["storey_window"] * 2), (R_BED, ["upper_6000"]),
          (R_ROOF, ["parapet_6000"])]),
    ]
    say = {"east": "side wall on the vacant lot, a party wall its neighbour left bare",
           "rear": "back on the garden"}
    labels = ("garden storey", "parlour storey", "bedroom storey", "parapet")
    for name, a, z, yaw, storeys in walls:
        for st_, (y, parts) in enumerate(storeys):
            rows.append(wall(b, f"rowhouse_{name}_{st_}", (a[0], y, a[2]), (z[0], y, z[2]), yaw, y, parts,
                             f"The rowhouse's {say[name]}, {labels[st_]}: brick, two wythes in common bond.",
                             "rowhouse", lambda part, k, o, spot, yw, s_=st_: fill(part, k, o, spot, yw, s_)))
    zc = -T / 2
    for name, spots in (
            ("door_garden", [(1.0, R_GARDEN)]),
            ("window_garden", [(3.0, 0.05), (5.0, 0.05)]),
            ("door_parlour", [(1.0, R_PARLOUR)]),
            ("door_hood", [(1.0, 5.5)]),
            ("window_parlour", [(3.0, 2.7), (5.0, 2.7)]),
            ("hood", [(3.0, 5.5), (5.0, 5.5), (1.0, 9.25), (3.0, 9.25), (5.0, 9.25)]),
            ("sill", [(3.0, 2.7), (5.0, 2.7), (1.0, 7.45), (3.0, 7.45), (5.0, 7.45)]),
            ("window_bed", [(1.0, 7.45), (3.0, 7.45)]),
            ("window_bed_open", [(5.0, 7.45)])):
        for x, y in spots:
            fills.setdefault(name, []).append(((x, y, zc), 0))
    why_of = {
        "door_garden": ("rowhouse", "The service door under the stoop, off the areaway: coal, ice and groceries came "
                                    "in here, New York having no alleys."),
        "window_garden": ("rowhouse", "The garden storey's front windows on the areaway, behind iron grilles."),
        "door_parlour": ("rowhouse", "The parlour floor's round-headed double door at the stoop's top, deeply "
                                     "recessed."),
        "door_hood": ("rowhouse", "The doorway's heavy hood on its consoles."),
        "window_parlour": ("rowhouse", "The parlour's tall 2-over-2 windows, folding shutters inside."),
        "hood": ("rowhouse", "A stone hood over each window above the garden storey, on console brackets."),
        "sill": ("rowhouse", "A stone sill under each, proud of the face on small brackets."),
        "window_bed": ("rowhouse", "The bedrooms' 2-over-2 sash, shutters folded back inside."),
        "window_bed_open": ("rowhouse", "A bedroom window someone left pushed up."),
        "window_back_garden": ("rowhouse", "The kitchen's back windows on the garden, behind bars."),
        "window_back_parlour": ("rowhouse", "The back parlour's wide 6-over-6 windows on the garden."),
        "window_back_bed": ("rowhouse", "The back bedroom's sash on the garden."),
        "door_kitchen": ("rowhouse", "The kitchen's door out to the garden, at the hall's end."),
    }
    rows += place_fills(b, fills, why_of)
    rows += pieces(b, [
        ("front_garden", "The garden storey's front: rusticated brownstone, a block to each stone."),
        ("front_parlour", "The parlour storey's front: smooth brownstone ashlar."),
        ("front_bed", "The bedroom storey's front, up behind the cornice."),
        ("cornice", "The Italianate cornice: deep frieze, paired brackets, modillions, in iron painted like stone."),
        ("stoop", "The stoop: thirteen brownstone steps from the walk to the parlour door, the landing over the "
                  "service door's vestibule."),
        ("stoop_rails", "Its cast-iron rails and newels, and the gate under the landing."),
        ("areaway_walls", "The areaway's curb wall on the street line and its retaining wall on the vacant lot."),
        ("areaway_steps", "The steps from the areaway gate down to the service door's level."),
        ("areaway_fence", "The areaway's spear-topped iron fence and its gate, left a little open."),
        ("floor_garden", "The garden floor: boards on sleepers over concrete."),
        ("floor_parlour", "The parlour floor, the garden stair's well cut out."),
        ("floor_bed", "The bedroom floor, the main flight's well cut out."),
        ("roof_deck", "The flat roof, tar on boards, the scuttle over the hall."),
        ("stair", "The side-hall stair against the tavern's wall, from the garden hall to the bedrooms, and the ladder "
                  "to the scuttle."),
        ("partitions_garden", "The garden storey's rooms: the dining room at the front, the kitchen at the back."),
        ("partitions_parlour", "The double parlour: the front and back parlours open to each other."),
        ("partitions_bed", "A front and a back bedroom off the hall."),
        ("chimney", "A chimney breast in the front and back rooms of every storey, their stacks over the roof: a "
                    "fireplace in every room."),
        ("yard_walls", "The garden's retaining walls: the garden is sunk to the garden floor, the yards and the "
                       "alley round it at the street's level."),
        ("yard_fence", "The garden's board fence and its gate to the alley, where the bins go out."),
    ], "rowhouse")
    xb = 6.0 - T - 0.4
    rows.append({"id": "rowhouse_mantels_parlour", "part": "mantel_parlour",
                 "at": [r(b.P(xb, R_PARLOUR, z) + [b.Y(-90)]) for z in (-3.0, -9.3)], "serves": "rowhouse",
                 "why": "Marble mantels round the front and back parlours' fireplaces."})
    rows.append({"id": "rowhouse_mantels_bed", "part": "mantel_bed",
                 "at": [r(b.P(xb, R_BED, z) + [b.Y(-90)]) for z in (-3.0, -9.3)] +
                       [r(b.P(xb, R_GARDEN, -3.0) + [b.Y(-90)])], "serves": "rowhouse",
                 "why": "Painted wooden mantels in the bedrooms and the dining room."})
    return rows


LOFTB = Bldg("loft", [LOFT[0], WALK, LOFT[3]])
LOFT_PLAT = 0.62               # the loft's vault-light platform takes this much of the walk's frontage zone
L_FLOOR0, L_STOREY = 0.6, 4.5


def loft_rows():
    """The cast-iron loft: its iron front piece by piece, brick bays on the side street, the party wall and the
    back, every opening filled by what it's for, the platform along the front, the fire escape over the walk."""
    b = LOFTB
    Wd, Dp = 7.5 + T, 24.0 + T
    rows, fills = [], {}
    def fill(part, k, o, spot, yaw, storey):
        use = o.get("use")
        if part == "storey_window":
            name = "window_side"
        elif use == "loading":
            name = "door_dock" if storey == 0 else "door_freight"
        else:
            name = "window_steel"
        fills.setdefault(name, []).append((spot, yaw))
    ys = (0.0, L_STOREY, 2 * L_STOREY)
    walls = [
        ("east", (Wd - T / 2, 0, 0), (Wd - T / 2, 0, -24.0), 90,
         [(y, ["storey_window"] * 8) for y in ys] + [(3 * L_STOREY, ["parapet_3000"] * 8)]),
        ("rear", (Wd, 0, -Dp + T / 2), (T, 0, -Dp + T / 2), 180,
         [(y, ["loft_back"]) for y in ys] + [(3 * L_STOREY, ["parapet_7500"])]),
        ("west", (T / 2, 0, -Dp), (T / 2, 0, -T), -90,
         [(y, ["storey_4000"] * 6) for y in ys] + [(3 * L_STOREY, ["parapet_3000"] * 8)]),
    ]
    say = {"east": "side wall on the side street", "rear": "back on its yard, freight doors stacked under the hoist",
           "west": "party wall on the vacant lot"}
    labels = ("ground storey", "floor 2", "floor 3", "parapet")
    for name, a, z, yaw, storeys in walls:
        for st_, (y, parts) in enumerate(storeys):
            rows.append(wall(b, f"loft_{name}_{st_}", (a[0], y, a[2]), (z[0], y, z[2]), yaw, y, parts,
                             f"The loft's {say[name]}, {labels[st_]}: brick, two wythes in common bond.",
                             "loft", lambda part, k, o, spot, yw, s_=st_: fill(part, k, o, spot, yw, s_)))
    bays = (1.4, 3.75, 6.1)
    zc = -T / 2
    for k, y in enumerate((L_STOREY, 2 * L_STOREY)):
        for i, x in enumerate(bays):
            name = "window_loft_open" if (k, i) == (1, 2) else "window_loft"
            fills.setdefault(name, []).append(((x, y + 0.75, zc), 0))
    fills["shutter_half"] = [((bays[0], L_FLOOR0, 0.0), 0)]
    fills["shutter_up"] = [((x, L_FLOOR0, 0.0), 0) for x in bays[1:]]
    why_of = {
        "window_side": ("loft", "The side wall's 2-over-2 sash, their iron shutters swung open against the brick."),
        "door_dock": ("loft", "The ground floor's freight door on the yard, its dock at the floor's level for "
                              "trucks backing in from the alley."),
        "door_freight": ("loft", "A freight door on each upper floor, under the hoist beam: goods come up the "
                                 "outside and swing in."),
        "window_steel": ("loft", "Steel sash on the back, the middle lights pivoted open for air."),
        "window_loft": ("loft", "The iron front's paired sash under arched transoms: as much glass as iron allowed."),
        "window_loft_open": ("loft", "One left pushed up, on the top floor's storage."),
        "shutter_half": ("loft", "A rolling iron shutter left half down over the stock room's window."),
        "shutter_up": ("loft", "The other bays' shutters rolled up into their boxes."),
    }
    rows += place_fills(b, fills, why_of)
    rows += pieces(b, [
        ("iron_ground", "The ground storey's cast iron on a granite base: columns at the piers and the entablature "
                        "carrying the front above, painted to look like limestone."),
        ("iron_cornice", "The iron cornice, its sign band left blank."),
        ("shopfront", "Plate glass in the outer bays, the doors in the middle one, set back behind the columns."),
        ("fire_escape", "The fire escape on the front: balconies at the upper floors' windows, a stair between, the "
                        "drop ladder hung up out of reach over the walk."),
        ("slab_ground", "The stock room's concrete floor, four risers over the walk."),
        ("frame_ground", "Iron columns down the middle carrying the girder under floor 2."),
        ("roof_bulkhead", "The flat roof, the stair's bulkhead and its door."),
        ("stair_back", "The stair in the back corner, up every storey to the roof."),
        ("water_tank", "The wooden water tank on its stand: the house pump fills it, and it gives the sprinklers "
                       "and the top floors their pressure."),
        ("hoist_beam", "The hoist beam over the stacked freight doors, its block and rope."),
    ], "loft")
    rows.append({"id": "loft_platform", "part": "platform", "at": [r(b.P(0, 0, 0) + [b.Y(0)])], "serves": "loft",
                 "why": "The vault-light platform along the front at the ground floor's level: glass lenses in iron "
                        "plates light the vault under the walk; steps down at the corner end."})
    for name, why in (("iron_upper", "An upper storey's cast iron: spandrel and sill, pilasters with engaged "
                                     "columns, segmental arched heads."),
                      ("frame_upper", "The upper storey's columns and girder."),
                      ("floor_upper", "Heavy plank floors on joists from the side walls to the girder.")):
        rows.append({"id": f"loft_{name}", "part": name,
                     "at": [r(b.P(0, y, 0) + [b.Y(0)]) for y in (0.0, L_STOREY)], "serves": "loft", "why": why})
    return rows


QB = Bldg("quonset", [QUONSET[0], WALK, QUONSET[1]], yaw=-90)
Q_BAY = (60 * FT - 0.3) / 15


def quonset_rows():
    """The Quonset garage: rib by rib and bay by bay down its length, the false front and its openings on the side
    street, the shop inside, the yard's fence past its south end."""
    b = QB
    W_ = 40 * FT
    rows = pieces(b, [
        ("false_front", "The false front on the side street, square to hide the arch's round shoulders, its sign "
                        "band left blank."),
        ("footings", "Concrete footings along both feet of the arch."),
        ("end_wall", "The plywood end wall at the back, a door to the yard's side and two steel sash."),
        ("slab_pit", "The shop's slab at the walk's level, the grease pit open in line with the door."),
        ("office", "The office in the front corner, behind the shop window and door, open to the arch."),
        ("stove", "The office's pot-belly stove, its flue straight up through the arch."),
        ("chainlink", "The yard's chain-link fence on the side street, its gates swung open for the tow truck."),
    ], "garage")
    rows.append({"id": "quonset_ribs", "part": "rib",
                 "at": [r(b.P(0, 0, -k * Q_BAY) + [b.Y(0)]) for k in range(16)], "serves": "garage",
                 "why": "Steel arch ribs every four feet, bolted to the footings: the Quonset's whole frame."})
    light = (4, 10)
    rows.append({"id": "quonset_bays", "part": "arch_bay",
                 "at": [r(b.P(0, 0, -k * Q_BAY) + [b.Y(0)]) for k in range(15) if k not in light], "serves": "garage",
                 "why": "Corrugated steel sheets between the ribs, ridges up and over, fibreboard lining inside."})
    rows.append({"id": "quonset_bays_light", "part": "arch_bay_light",
                 "at": [r(b.P(0, 0, -k * Q_BAY) + [b.Y(0)]) for k in light], "serves": "garage",
                 "why": "Two bays with translucent sheets low on each side, daylight over the benches."})
    zc = -0.15
    for rid, part, spots, why in (
            ("quonset_door", "door_overhead", [(W_ / 2, 0.0)], "The overhead door in the false front's middle, "
                                                                 "12 ft square, its driveway across the walk."),
            ("quonset_shop_door", "door_shop", [(3.45, 0.0)], "The shop door into the office, for customers."),
            ("quonset_windows", "window_shop", [(1.8, 0.9), (10.3, 0.9)], "Steel sash either side of the overhead "
                                                                            "door: the office's and the bench's.")):
        rows.append({"id": rid, "part": part, "at": [r(b.P(x, y, zc) + [b.Y(0)]) for x, y in spots],
                     "serves": "garage", "why": why})
    rows.append({"id": "quonset_lift", "part": "lift", "at": [r(b.P(9.1, 0.0, -11.5) + [b.Y(0)])],
                 "serves": "garage", "why": "A two-post lift beside the pit's line, where the arch is high enough "
                                            "for its posts."})
    rows.append({"id": "quonset_benches", "part": "bench",
                 "at": [r(b.P(0.9, 0.0, z) + [b.Y(90)]) for z in (-6.5, -13.0)] +
                       [r(b.P(W_ - 0.9, 0.0, z) + [b.Y(-90)]) for z in (-8.5, -14.6)], "serves": "garage",
                 "why": "Workbenches along the low sides, where the arch leaves only bench height."})
    rows.append({"id": "quonset_compressor", "part": "compressor", "at": [r(b.P(1.4, 0.0, -16.9) + [b.Y(0)])],
                 "serves": "garage", "why": "The air compressor in the back corner, out of the way, its line to the "
                                            "bench and the lift."})
    return rows


SB = Bldg("salvage", [XWB, LOT_Y, ZSB])
# the hut (the salvage kit's hut frame): its front's right-hand corner in the yard, its front facing the lane (north)
H_L, H_D, H_FLOOR, H_SILL = 8 * FT, 6 * FT, 0.30, 0.90
H_DOOR, H_WIN_FRONT, H_WIN_SIDE = (1.50, 2.26), 0.85, -0.90
HB = Bldg("salvage", [XWB - 0.85, LOT_Y, ZSB + 15.15], yaw=180)


def salvage_rows():
    """The salvage yard: its fence bay by bay and post by post, the rolling gate, the watchman's hut piece by piece
    beside it, his scale, and the salvage sorted into piles by kind, each pile clear of the lane and the hut."""
    b = SB

    def P(x, z, y=0.0, yaw=None, tilt=None):
        p = r(b.P(x, y, z))
        if yaw is not None:
            p.append(r(b.Y(yaw), 2))
        if tilt is not None:
            p.append(tilt)
        return p

    rows = []
    sides = {   # from, to (corner posts), the way the sheets face (yaw), skipped posts and bays, where it runs
        "north": ((S_E, S_N), (S_W, S_N), 180, [], [],
                  "along the avenue, 7 ft in from the building line: the strip in front of it is planted, as the "
                  "zoning for open storage yards asks"),
        "east": ((S_E, S_N), (S_E, S_S), 90, [0, 3, 4, 5], [3, 4],
                 "along the side street, 2 ft in for its planted strip; the gate takes its two middle bays"),
        "south": ((S_E, S_S), (S_W, S_S), 0, [0], [], "on the lot line with the next lot south"),
        "west": ((S_W, S_N), (S_W, S_S), -90, [0, S_BAYS], [], "just inside the lot line with the next lot west"),
    }
    for side, (a, z, yaw, skip_posts, skip_bays, where) in sides.items():
        ux, uz = (z[0] - a[0]) / S_BAYS, (z[1] - a[1]) / S_BAYS
        line = {"from": P(*a), "to": P(*z), "count": S_BAYS + 1}
        if skip_posts:
            line["skip"] = skip_posts
        rows.append({"id": f"salvage_posts_{side}", "part": "fence_post", "line": line, "serves": "salvage yard",
                     "why": f"The fence's posts {where}: galvanized pipe every 2.4 m, set in concrete."})
        line = {"from": P(a[0] + ux / 2, a[1] + uz / 2), "to": P(z[0] - ux / 2, z[1] - uz / 2), "count": S_BAYS,
                "yaw": yaw}
        if skip_bays:
            line["skip"] = skip_bays
        rows.append({"id": f"salvage_fence_{side}", "part": "fence_bay", "line": line, "serves": "salvage yard",
                     "why": f"The fence {where}: 8 ft corrugated sheets on rails between the posts, solid as the "
                            "zoning asks of a salvage yard (chain link doesn't count), the painted face out."})
    rows.append({"id": "salvage_gate_posts", "part": "gate_post", "at": [P(S_E, S_GATE[0]), P(S_E, S_GATE[1])],
                 "serves": "salvage yard", "why": "Heavier posts either side of the gate: the catch on the near one, "
                                                  "the guide rollers on the far one."})
    rows.append({"id": "salvage_gate", "part": "gate_rolling", "at": [P(S_E, sum(S_GATE) / 2, yaw=90)],
                 "serves": "salvage yard",
                 "why": "A rolling gate as solid and as high as the fence, on a track across the drive; it rolls "
                        "north along the fence's inside, and was left part open with its padlock hanging open."})
    hb = HB
    rows += pieces(hb, [
        ("hut_floor", "The hut on two timber skids, so it can be dragged off when the yard moves; a plank floor and "
                      "a block step at the door."),
        ("hut_walls", "A wood-frame shanty, 6 by 8 ft, board-and-batten outside, bare studs in."),
        ("hut_roof", "A shed roof falling away from the gate, tar paper held by lath strips."),
        ("hut_stove", "The watchman's wood stove in the back corner, shields on the walls behind it, its pipe out "
                      "through the roof."),
        ("hut_meter", "The hut's meter on its front, fed underground from the side street; inside, a fuse box and "
                      "one pull-chain lamp over the desk."),
        ("hut_desk", "A plank desk under the window on the gate, the yard's ledger on it: what came in, what went "
                     "out, by weight."),
    ], "watchman")
    for rid, part, spots, why in (
            ("hut_door", "hut_door", [((H_DOOR[0] + H_DOOR[1]) / 2, 0.0, 0)],
             "The hut's door on the lane, toward the gate, left ajar."),
            ("hut_windows", "hut_window", [(H_WIN_FRONT, 0.0, 0), (H_L, H_WIN_SIDE, 90)],
             "Four-pane windows on the gate and on the yard: the watchman sees who drives in and what they load."),
            ("hut_shutter_open", "hut_shutter", [(H_WIN_FRONT, 0.0, 0)],
             "The gate window's shutter propped open on its stick: the hut was in use."),
            ("hut_shutter_shut", "hut_shutter_shut", [(H_L, H_WIN_SIDE, 90)],
             "The yard window's shutter hanging shut on its hook."),
    ):
        rows.append({"id": f"salvage_{rid}", "part": part,
                     "at": [r(hb.P(x, H_FLOOR + (H_SILL if "window" in part or "shutter" in part else 0.0), z) +
                              [hb.Y(yw)]) for x, z, yw in spots], "serves": "watchman", "why": why})
    rows.append({"id": "salvage_hut_chair", "part": "chair", "at": [r(hb.P(H_WIN_FRONT, H_FLOOR, -0.8) + [hb.Y(4)])],
                 "serves": "watchman", "why": "The watchman's chair at the desk, facing the gate window."})
    rows.append({"id": "salvage_scale", "part": "scale", "at": [P(-4.15, 15.5, yaw=0)], "serves": "watchman",
                 "why": "A platform scale by the hut's door: salvage bought and sold by the pound is weighed here."})
    rows.append({"id": "salvage_hand_truck", "part": "hand_truck", "at": [P(-5.0, 15.35, yaw=200)],
                 "serves": "watchman", "why": "The hand truck that wheels pieces on and off the scale."})
    # the piles (north of the lane, and south of it past 15 ft from the hut)
    rad = [P(-2.4 - 0.75 * i, 3.0 + 0.6 * j, yaw=(i * 7 + j * 3) % 5 - 2) for j in range(3) for i in range(4)]
    rows.append({"id": "pile_radiators", "part": "salvage_radiator", "at": rad, "serves": "salvage yard",
                 "why": "Two-column radiators out of the flats and offices being gutted, stood in rows by size so a "
                        "buyer can count sections."})
    rows.append({"id": "pile_radiators_tall", "part": "salvage_radiator_tall",
                 "at": [P(-2.4 - 0.55 * i, 5.2 + 0.7 * j, yaw=(i * 5 + j) % 5 - 2) for j in range(2) for i in range(4)],
                 "serves": "salvage yard", "why": "Taller three-column radiators in their own rows."})
    rows.append({"id": "pile_door_rack", "part": "door_rack", "at": [P(-8.3, 5.2, yaw=0)], "serves": "salvage yard",
                 "why": "An A-frame rack that the doors lean on, both sides, so each one can be pulled out and looked at."})
    doors = []
    for side, n_a, n_b in ((1, 3, 2), (-1, 2, 3)):
        for x, n in ((-8.85, n_a), (-7.75, n_b)):
            for k in range(n):
                doors.append(P(x + 0.03 * (k % 2), 5.2 + side * (0.68 + 0.055 * k), yaw=(k * 3) % 5 - 2,
                               tilt=-side * 17))
    rows.append({"id": "pile_doors", "part": [["salvage_door", 3], ["salvage_door_glazed", 1]], "at": doors,
                 "serves": "salvage yard", "why": "Doors off their hinges, four-panel and half-glass, leaning on the rack."})
    sash = [P(x, S_N + 0.14 + 0.05 * k, yaw=0, tilt=-12) for x in (-6.61, -9.01) for k in range(4)]
    rows.append({"id": "pile_sash", "part": "salvage_sash", "at": sash, "serves": "salvage yard",
                 "why": "Window sash leaning against the fence between its posts, glass in, stacked four deep."})
    tubs = [P(-12.1, 3.0, yaw=1), P(-12.1, 4.05, y=0.61, yaw=-2, tilt=180), P(-13.85, 3.0, y=0.61, yaw=2, tilt=180),
            P(-13.85, 4.05, yaw=-1)]
    rows.append({"id": "pile_bathtubs", "part": "bathtub", "at": tubs, "serves": "salvage yard",
                 "why": "Cast-iron tubs, every other one upside down so rain runs off it."})
    drums = [P(x, z, yaw=(k * 37) % 90) for k, (x, z) in enumerate(
        [(-15.4, 3.0), (-16.0, 3.0), (-16.6, 3.0), (-15.4, 3.62), (-16.0, 3.62), (-16.6, 3.62), (-15.7, 4.24)])]
    drums += [P(-15.9, 4.85, y=0.296, yaw=0, tilt=90), P(-16.5, 4.85, y=0.296, yaw=0, tilt=90)]
    rows.append({"id": "pile_drums", "part": "drum", "at": drums, "serves": "salvage yard",
                 "why": "Steel drums of small hardware (hinges, knobs, sash weights) by the fence, two lying ready to roll."})
    tires = [P(x, z, y=0.22 * k, yaw=(k * 41) % 360) for x, z in ((-12.0, 6.4), (-13.05, 6.6), (-14.1, 6.3))
             for k in range(4)]
    rows.append({"id": "pile_tires", "part": "tire", "at": tires, "serves": "salvage yard",
                 "why": "Truck tires stacked four high."})
    rows.append({"id": "pile_scrap", "part": "scrap_hopper", "at": [P(-16.0, 7.1, yaw=180)], "serves": "salvage yard",
                 "why": "A hopper for cut pipe and angle, sold by weight as scrap; forks lift it by its pockets and "
                        "tip it from the lane."})
    rows.append({"id": "pile_lumber", "part": "lumber_stack", "at": [P(-10.3, 15.2, yaw=0), P(-10.3, 16.6, yaw=0)],
                 "serves": "salvage yard", "why": "Old-growth joists pulled from buildings, on stickers so air gets round them."})
    rows.append({"id": "pile_columns", "part": "iron_column", "at": [P(-10.3, 17.95, yaw=0), P(-14.6, 18.25, yaw=0)],
                 "serves": "salvage yard", "why": "Cast-iron storefront columns, laid on blocks under their ends."})
    bricks = [P(x, z, yaw=0) for x in (-13.3, -14.5, -15.7) for z in (15.2, 16.6) if (x, z) != (-15.7, 16.6)]
    rows.append({"id": "pile_bricks", "part": "brick_pallet", "at": bricks, "serves": "salvage yard",
                 "why": "Common brick cleaned of its mortar and stacked dry on pallets, banded for the forks."})
    rows.append({"id": "pile_pallets", "part": "pallet", "at": [P(-15.7, 16.6, y=0.13 * k, yaw=k * 3) for k in range(3)],
                 "serves": "salvage yard", "why": "Empty pallets stacked for the next load of brick."})
    # the planted strip along both streets
    rows.append({"id": "salvage_strip_avenue", "part": "grass",
                 "line": {"from": P(-1.6, 1.05), "to": P(-16.4, 1.05), "count": 8, "jitter": 180},
                 "serves": "salvage yard", "why": "The planted strip in front of the fence along the avenue, as the "
                                                  "zoning for open storage yards asks."})
    rows.append({"id": "salvage_strip_side", "part": "grass", "scale": 0.6,
                 "line": {"from": P(-0.3, 2.6), "to": P(-0.3, 18.5), "count": 8, "skip": [3, 4, 5], "jitter": 180},
                 "serves": "salvage yard", "why": "The 2 ft planted strip along the side street, broken by the drive."})
    return rows


def ground_rows():
    corner_parts = [f"corner_{q}_{p}" for q in ("ne", "nw", "se", "sw")
                    for p in ("f0-0", "f0-1", "f1-1", "ramp0", "ramp1", "k0", "k1")]
    return [
        {"id": "roads", "locked": True, "fixed": ["road_avenue", "road_side_n", "road_side_s", "gutters"], "serves": "street",
         "why": "The avenue, 28 ft curb to curb (parking on the north side, two westbound lanes), and the side "
                "street, 26 ft (parking both sides, one southbound lane), both crowned, their concrete gutters, "
                "crosswalks on all four legs and the stop bars where traffic arrives."},
        {"id": "corners", "fixed": corner_parts, "serves": "pedestrians",
         "why": "Each corner inside its curb return: the flags the return leaves whole, a cast ramp down to each "
                "crosswalk with its warning pad, and two curved granite curb stones."},
        {"id": "alleys", "locked": True, "fixed": ["alley_ne", "alley_nw"], "serves": "deliveries",
         "why": "A 16 ft concrete alley behind the north lots, poured in panels: where the tavern's beer and "
                "trash go in and out, and the loft's trucks back up to its rear door."},
        {"id": "aprons", "locked": True, "fixed": [a["id"] for a in APRONS], "serves": "drivers",
         "why": "Driveway aprons, each where a gate or a door takes vehicles across the walk."},
        {"id": "lots", "locked": True, "fixed": [lt["id"] for lt in SITE["lots"]], "serves": "the lots",
         "why": "The ground of each lot not under a building: yards, the rowhouse's sunken areaway and garden, "
                "two vacant lots, the garage's yard and the salvage yard."},
    ]


# --------------------------------------------------------------------------- inside: furniture, fixtures, services
KITJ = {}


def kpart(kit, part):
    if kit not in KITJ:
        KITJ[kit] = {p["id"]: p for p in json.load(open(f"{REPO}/site/kit/{kit}/kit.json"))["parts"]}
    return KITJ[kit][part]


def rot(yaw, v):
    c, s_ = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    return [v[0] * c + v[2] * s_, v[1], -v[0] * s_ + v[2] * c]


def lport(kit, part, spot, yaw, name, wall=False):
    """Where a loose part's port lands in its building's frame, the part set at spot and yaw there (as an `at` row
    sets it: mount added, brought forward by half its depth on a wall)."""
    e = kpart(kit, part)
    p = [spot[0], spot[1] + e.get("mount", 0), spot[2]]
    if wall:
        d = e["size"][2] / 2
        f = rot(yaw, [0, 0, 1])
        p = [p[0] + f[0] * d, p[1], p[2] + f[2] * d]
    v = rot(yaw, e["ports"][name])
    return [round(p[i] + v[i], 4) for i in range(3)]


def at(b, rid, part, spots, serves, why, **kw):
    """An `at` row of spots [x, y, z, yaw(, tilt)] in building b's frame."""
    row = {"id": rid, "part": part, "at": [r(b.P(*sp[:3]) + [b.Y(sp[3])] + list(sp[4:])) for sp in spots],
           "serves": serves}
    row.update(kw)
    row["why"] = why
    return row


def on(rid, part, of, surface, count, serves, why, **kw):
    row = {"id": rid, "part": part, "on": dict({"of": of, "surface": surface}, **kw), "count": count,
           "serves": serves, "why": why}
    return row


def lmain(b, i, service, size, material, axis, path, why, **kw):
    """A main whose path is given in building b's frame."""
    if axis != "y" and round(b.yaw) % 180:
        axis = {"x": "z", "z": "x"}[axis]
    return main(i, service, size, material, axis, [b.P(*p) for p in path], why, **kw)


def chairs_round(tx, ty, tz, sides=((0.5, 180), (-0.5, 0))):
    """Chairs drawn up to a table at (tx, tz): (offset in z, yaw), or ("x", offset, yaw) to sit at its ends."""
    out = []
    for s in sides:
        if s[0] == "x":
            out.append([tx + s[1], ty, tz, s[2]])
        else:
            out.append([tx, ty, tz + s[0], s[1]])
    return out


# ---- the tavern
TY2, TY3, TYR, TC = 4.5, 7.5, 10.5, -2.6          # floor 2, floor 3, the roof, the cellar floor
T_STACK = (7.23, -16.0)
T_COLD, T_HOT = (7.35, -16.45), (7.35, -16.6)     # the flats' risers beside the stack
T_GAS = (0.58, -18.9)                             # the gas riser up the kitchens' west wall
T_STEAM = (0.6, -9.3)                             # the steam riser in the pier between the side windows
T_HEATER = ([6.8, TC, -18.6], -90)
T_BOILER = ([2.2, TC, -19.4], 0)
T_METER = ([0.5825, TC, -15.0], 90)
T_SERVICE = ([0.45, TC, -11.6], 90)
T_PANEL = ([0.45, TC, -12.75], 90)
T_PREP = ([7.12, 0.0, -17.4], -90)
T_OVEN = ([3.9, 0.91, -18.3], 0)


def t_sink(Y):
    return [7.225, Y, -17.6], -90


def t_wc(Y):
    return [7.146, Y, -15.3], -90


def t_range(Y):
    return [0.609, Y, -18.244], 90


def tavern_inside():
    """The tavern's insides: the saloon and its back room, the kitchen, the cellar's plant and stock, and the two
    flats, each piece where its use puts it."""
    b = TAV
    rows = pieces(b, [("partitions_ground", "The kitchen's partition across the back, its door from the back room, "
                                            "and the flats' hall closed off behind its stair.")], "tavern")
    rows += pieces(b, [("partitions_2", "Floor 2's flat: its hall off the street door's stair, the rooms in a line from "
                                        "the front room to the kitchen, a water closet by the stack."),
                       ("partitions_3", "Floor 3's flat, the same rooms, its door off the top landing.")], "the flats")
    # the saloon
    rows.append(at(b, "tavern_stools", "stool",
                   [[2.72, 0.0, -2.4 - k * 0.733, yw] for k, yw in enumerate((0, 12, -8, 25, 5, -15, 40))],
                   "tavern", "Stools along the bar's foot rail, a stool's width apart."))
    front = [(1.35, -4.744), (1.35, -7.744)]
    rows.append(at(b, "tavern_tables", "table_two", [[x, 0.0, z, 0] for x, z in front], "tavern",
                   "Small tables by the side windows, clear of the drinkers at the bar."))
    rows.append(at(b, "tavern_chairs", "chair", [c for x, z in front for c in chairs_round(x, 0.0, z)], "tavern",
                   "Two chairs to a table."))
    rows.append(at(b, "tavern_card_table", "table_communal", [[2.4, 0.0, -12.2, 90]], "tavern",
                   "The back room's long table, for cards and the society meetings tied houses let rooms to."))
    rows.append(at(b, "tavern_card_chairs", "chair",
                   [[1.48, 0.0, z, 90] for z in (-11.5, -12.9)] + [[3.32, 0.0, z, -90] for z in (-11.6, -12.8)],
                   "tavern", "Chairs down both sides of it."))
    rows.append(at(b, "tavern_radiators", "radiator", [[0.53, 0.0, z, 90] for z in (-4.744, -7.744, -10.744, -13.744)],
                   "tavern", "A steam radiator under each side window, set out from the wall over its pipe from the "
                             "cellar."))
    # the kitchen
    rows.append(at(b, "tavern_prep_sink", "prep_sink", [T_PREP[0] + [T_PREP[1]]], "tavern",
                   "The kitchen's sink on the party wall, by the stack and the risers."))
    rows.append(at(b, "tavern_work_table", "work_table", [[3.8, 0.0, -18.3, 0]], "tavern",
                   "The work table in the middle of the kitchen: the free lunch was made here."))
    rows.append(at(b, "tavern_oven", "oven", [T_OVEN[0] + [T_OVEN[1]]], "tavern", "An oven on the work table."))
    rows.append(at(b, "tavern_kitchen_shelf", "wire_shelf", [[1.3, 0.0, -15.9, 180]], "tavern",
                   "Shelving against the kitchen's partition for the dry stores."))
    rows.append(on("tavern_kitchen_stock", [["case_small", 3], ["paper_pack", 1], ["milk_crate", 1]],
                   "tavern_kitchen_shelf", "l2", [2, 3], "tavern", "Cases of stores and paper goods."))
    rows.append(on("tavern_kitchen_stock_hi", [["case_small", 2], ["case_cups", 1]], "tavern_kitchen_shelf", "l3",
                   [1, 2], "tavern", "More on the shelf above."))
    rows.append(at(b, "tavern_trash", "trash_slim", [[5.7, 0.0, -20.45, 0]], "tavern",
                   "A can by the back door, emptied into the dumpster in the yard."))
    # the cellar
    rows.append(at(b, "tavern_cellar_shelves", "cellar_shelf", [[6.98, TC, -2.6, -90], [6.98, TC, -4.6, -90]],
                   "tavern", "Shelving along the cellar's east wall, under the front, for bottled goods and glass."))
    rows.append(on("tavern_cellar_glass", [["case_cups", 2], ["case_small", 2]], "tavern_cellar_shelves", "l2", [2, 3],
                   "tavern", "Cased glassware and spare bottles."))
    rows.append(on("tavern_cellar_crates", [["milk_crate", 2], ["milk_crate_red", 1]], "tavern_cellar_shelves", "l1",
                   [1, 3], "tavern", "Crates of empties waiting for the brewery's wagon."))
    rows.append(at(b, "tavern_boiler", "boiler", [T_BOILER[0] + [T_BOILER[1]]], "tavern",
                   "The low-pressure steam boiler at the back of the cellar, gas fired, under the building's middle so "
                   "its mains run short to both walls' risers."))
    rows.append(at(b, "tavern_heater", "water_heater", [T_HEATER[0] + [T_HEATER[1]]], "tavern",
                   "The water heater under the kitchens, its hot riser beside the cold up to the flats."))
    rows.append(at(b, "tavern_gas_meter", "gas_meter", [T_METER[0] + [T_METER[1]]], "tavern",
                   "The gas meter where the service comes through the side street wall."))
    rows.append(at(b, "tavern_water_valve", "gate_valve", [[0.85, -1.65 - 0.06, -13.6, 0]], "tavern",
                   "The main shutoff just inside the wall."))
    rows.append(at(b, "tavern_water_meter", "water_meter", [[1.35, -1.65 - 0.07, -13.6, 0]], "tavern",
                   "The water meter after it, where the meter reader can get to it."))
    rows.append(at(b, "tavern_service", "elec_service", [T_SERVICE[0] + [T_SERVICE[1]]], "tavern",
                   "The electric service where the utility's lateral comes in from the side street.", wall=True))
    rows.append(at(b, "tavern_panel", "panel", [T_PANEL[0] + [T_PANEL[1]]], "tavern",
                   "The panel beside it: the saloon's, the kitchen's and the cellar's circuits.", wall=True))
    # the flats
    for fl, Y in ((2, TY2), (3, TY3)):
        who = f"the floor {fl} flat"
        rows.append(at(b, f"tavern_radiators_{fl}", "radiator", [[4.0, Y, -T, 180], [T, Y, -7.744, 90]], who,
                       "Steam radiators under the front room's middle window and the bedroom's side window.",
                       wall=True))
        rows.append(at(b, f"tavern_armchairs_{fl}", "armchair", [[2.3, Y, -2.2, 120], [4.9, Y, -2.4, -120]], who,
                       "Two armchairs drawn up in the front room, toward the light from the avenue."))
        rows.append(at(b, f"tavern_side_table_{fl}", "table_two", [[3.6, Y, -1.6, 0]], who,
                       "A small table between them."))
        bed_z = ROOMS_T[1] + 0.06 + 0.995
        rows.append(at(b, f"tavern_bed_{fl}", "bed", [[1.4, Y, bed_z, 0]] +
                       ([[1.4, Y, ROOMS_T[2] + 0.06 + 0.995, 0]] if fl == 3 else []), who,
                       "The bed with its head to the partition, clear of the doorways in line." +
                       (" A second bedroom behind it." if fl == 3 else "")))
        rows.append(at(b, f"tavern_dresser_{fl}", "dresser", [[1.4, Y, ROOMS_T[0] - 0.06 - 0.276, 180]] +
                       ([[4.7, Y, ROOMS_T[1] - 0.06 - 0.276, 180]] if fl == 3 else []), who,
                       "A dresser against the partition across from the bed."))
        if fl == 2:
            rows.append(at(b, "tavern_dining_2", "table_two", [[1.5, Y, -12.2, 0]], who,
                           "The middle room as a dining room: a table off the line of the doorways."))
            rows.append(at(b, "tavern_dining_chairs_2", "chair", chairs_round(1.5, Y, -12.2), who, "Its chairs."))
        rows.append(at(b, f"tavern_kitchen_table_{fl}", "table_two", [[3.6, Y, -18.6, 0]], who,
                       "The kitchen table: the flat's kitchen is where it eats."))
        rows.append(at(b, f"tavern_kitchen_chairs_{fl}", "chair", chairs_round(3.6, Y, -18.6), who, "Its chairs."))
        sp, yw = t_range(Y)
        rows.append(at(b, f"tavern_range_{fl}", "kitchen_range", [sp + [yw]], who,
                       "The gas range on the west wall's pier between the kitchen windows, by the gas riser."))
        sp, yw = t_sink(Y)
        rows.append(at(b, f"tavern_sink_{fl}", "sink_kitchen", [sp + [yw]], who,
                       "The kitchen sink on the party wall beside the stack and the risers."))
        sp, yw = t_wc(Y)
        rows.append(at(b, f"tavern_wc_{fl}", "wc", [sp + [yw]], who,
                       "The water closet in its closet off the kitchen, on the stack."))
    return rows


ROOMS_T = (-5.5, -10.0, -14.5)


def tavern_services():
    b = TAV
    hx = lport("cafe", "water_heater", *T_HEATER, "hot_out")
    sx = lport("cafe", "boiler", *T_BOILER, "steam")
    svc = lport("cafe", "elec_service", *T_SERVICE, "service", wall=True)
    fd = lport("cafe", "elec_service", *T_SERVICE, "feeder", wall=True)
    bb = lport("cafe", "panel", *T_PANEL, "bus_bottom", wall=True)
    gi = lport("cafe", "gas_meter", *T_METER, "inlet")
    go = lport("cafe", "gas_meter", *T_METER, "outlet")
    assert abs(go[0] - T_GAS[0]) < 1e-3, go
    M = [
        lmain(b, "tav_water", "cold", 1.5, "copper", "x",
              [[0.3, -1.65, -13.6], [2.0, -1.65, -13.6], [2.0, -0.75, -13.6], [7.35, -0.75, -13.6],
               [7.35, -0.75, T_COLD[1]]],
              "The tavern's water service from the side street's main, through the cellar wall at the main's depth, "
              "its shutoff and meter just inside, then up under the joists to the kitchens' corner.",
              **{"from": "side_water_n"}),
        lmain(b, "tav_cold_riser", "cold", 1.0, "copper", "y", [[*T_COLD[:1], -0.75, T_COLD[1]],
                                                                 [T_COLD[0], TY3 + 1.2, T_COLD[1]]],
              "The cold riser beside the stack, up through the kitchens to floor 3.", **{"from": "tav_water"}),
        lmain(b, "tav_hot", "hot", 0.75, "copper", "z", [[hx[0], -0.85, hx[2]], [hx[0], -0.85, T_HOT[1]],
                                                         [T_HOT[0], -0.85, T_HOT[1]]],
              "Hot water from the heater over to the risers' corner.",
              start={"row": "tavern_heater", "port": "hot_out"}),
        lmain(b, "tav_hot_riser", "hot", 0.75, "copper", "y", [[T_HOT[0], -0.85, T_HOT[1]],
                                                               [T_HOT[0], TY3 + 1.2, T_HOT[1]]],
              "The hot riser beside the cold.", **{"from": "tav_hot"}),
        lmain(b, "tav_stack", "drain", 4, "cast_iron", "y", [[T_STACK[0], -2.75, T_STACK[1]],
                                                             [T_STACK[0], TYR + 0.6, T_STACK[1]]],
              "The soil stack in the kitchens' east corner, from under the cellar floor to its vent over the roof.",
              joins="tav_drain"),
        lmain(b, "tav_drain", "drain", 4, "cast_iron", "x", [[T_STACK[0], -2.75, T_STACK[1]], [-0.6, -2.75, T_STACK[1]]],
              "The building drain under the cellar floor, out through the side street wall to the sewer, 2.4 m from "
              "the water service.", to="side_sewer_n"),
        lmain(b, "tav_gas", "gas", 1.25, "steel", "x", [[0.3, -1.25, gi[2]], [gi[0], -1.25, gi[2]]],
              "The gas service from the side street's main through the cellar wall, down to its meter.",
              end={"row": "tavern_gas_meter", "port": "inlet"}, **{"from": "side_gas_n"}),
        lmain(b, "tav_gas_house", "gas", 1.0, "steel", "z", [[go[0], -0.95, go[2]], [go[0], -0.95, T_GAS[1]]],
              "The house line from the meter back along the wall to the boiler and the riser.",
              start={"row": "tavern_gas_meter", "port": "outlet"}),
        lmain(b, "tav_gas_riser", "gas", 0.75, "steel", "y", [[T_GAS[0], -0.95, T_GAS[1]], [T_GAS[0], TY3 + 0.5, T_GAS[1]]],
              "The gas riser up the kitchens' west wall to the flats' ranges.", **{"from": "tav_gas_house"}),
        lmain(b, "tav_steam", "steam", 2.5, "steel", "z", [[sx[0], -0.35, sx[2]], [1.0, -0.35, sx[2]], [1.0, -0.35, -4.0]],
              "The steam main from the boiler's header along under the saloon's side windows, pitched back to it.",
              start={"row": "tavern_boiler", "port": "steam"}),
        lmain(b, "tav_steam_riser", "steam", 2.0, "steel", "y", [[T_STEAM[0], -0.35, T_STEAM[1]],
                                                                 [T_STEAM[0], TY3 - 0.1, T_STEAM[1]]],
              "The steam riser up the pier between the side windows to the flats.", **{"from": "tav_steam"}),
        lmain(b, "tav_power", "power", 2, "steel", "x", [[0.2, svc[1], svc[2]]],
              "The electric lateral from the side street's duct bank through the cellar wall to the service.",
              end={"row": "tavern_service", "port": "service"}, **{"from": "side_power_n"}),
        lmain(b, "tav_feeder", "power", 1.5, "steel", "z", [[fd[0], -0.33, fd[2]], [fd[0], -0.33, bb[2]],
                                                            [bb[0], -0.33, bb[2]]],
              "The feeder from the service to the panel.", start={"row": "tavern_service", "port": "feeder"},
              end={"row": "tavern_panel", "port": "bus_bottom"}),
        lmain(b, "tav_bus", "power", 1, "copper", "y", [], "The panel's bus.", draw=False,
              start={"row": "tavern_panel", "port": "bus_bottom"}, end={"row": "tavern_panel", "port": "bus_top"}),
    ]
    B_ = [
        br("tav_cold_bar", "tav_water", "tavern_bar", "cold", "cold", 0.5, "copper", "stop",
           "The bar's sink: cold water only, glasses rinsed cold as saloons did.", level=TB(-0.75)),
        br("tav_cold_heater", "tav_water", "tavern_heater", "cold_in", "cold", 0.75, "copper", "valve",
           "The heater's cold feed, run beside its hot outlet.", level=TB(-0.75), first="x"),
        br("tav_cold_prep", "tav_cold_riser", "tavern_prep_sink", "cold", "cold", 0.5, "copper", "stop",
           "The kitchen sink's cold, off the riser under it.", level=TB(0.75)),
        br("tav_hot_prep", "tav_hot_riser", "tavern_prep_sink", "hot", "hot", 0.5, "copper", "stop",
           "Its hot, under the cold.", level=TB(0.6)),
        br("tav_waste_prep", "tav_stack", "tavern_prep_sink", "drain", "drain", 1.5, "cast_iron", "trap",
           "Its waste into the stack.", drain=True),
        br("tav_waste_bar", "tav_drain", "tavern_bar", "drain", "drain", 1.5, "cast_iron", "trap",
           "The bar sink's waste, down through the floor and under the cellar to the building drain.", drain=True,
           level=TB(-2.75)),
        br("tav_gas_boiler", "tav_gas_house", "tavern_boiler", "gas", "gas", 1.0, "steel", "valve",
           "The boiler's gas, with its own cock.", level=TB(-0.95)),
        br("tav_steam_saloon", "tav_steam", "tavern_radiators", "steam", "steam", 1.25, "steel", "valve",
           "Each saloon radiator's runout, up through the floor from the main.", level=TB(-0.35)),
        br("tav_power_heater", "tav_bus", "tavern_heater", "power", "power", 0.5, "steel", "box",
           "The heater's circuit, under the girder.", level=TB(-0.62)),
        br("tav_power_oven", "tav_bus", "tavern_oven", "power", "power", 0.5, "steel", "box",
           "The oven's circuit, up through the kitchen floor.", level=TB(-0.62)),
    ]
    for fl, Y in ((2, TY2), (3, TY3)):
        B_ += [
            br(f"tav_steam_{fl}", "tav_steam_riser", f"tavern_radiators_{fl}", "steam", "steam", 1.0, "steel", "valve",
               f"Floor {fl}'s radiators, their runouts in the floor from the riser.", level=TB(Y - 0.15)),
            br(f"tav_cold_sink_{fl}", "tav_cold_riser", f"tavern_sink_{fl}", "cold", "cold", 0.5, "copper", "stop",
               "The sink's cold.", level=TB(Y + 0.65)),
            br(f"tav_hot_sink_{fl}", "tav_hot_riser", f"tavern_sink_{fl}", "hot", "hot", 0.5, "copper", "stop",
               "The sink's hot, over the cold.", level=TB(Y + 0.8)),
            br(f"tav_waste_sink_{fl}", "tav_stack", f"tavern_sink_{fl}", "drain", "drain", 1.5, "cast_iron", "trap",
               "The sink's waste to the stack.", drain=True),
            br(f"tav_cold_wc_{fl}", "tav_cold_riser", f"tavern_wc_{fl}", "water", "cold", 0.5, "copper", "stop",
               "The closet's tank."),
            br(f"tav_waste_wc_{fl}", "tav_stack", f"tavern_wc_{fl}", "drain", "drain", 3, "cast_iron", "direct",
               "The closet's waste, in the floor to the stack.", drain=True, level=TB(Y - 0.15)),
            br(f"tav_gas_range_{fl}", "tav_gas_riser", f"tavern_range_{fl}", "gas", "gas", 0.5, "steel", "valve",
               "The range's gas off the riser beside it."),
        ]
    return M, B_


def TB(y):
    """A tavern-frame height in the place."""
    return round(TAV.o[1] + y, 4)


# ---- the rowhouse
RG, RP, RBD, RR = R_GARDEN, R_PARLOUR, R_BED, R_ROOF
R_HEATER = ([2.45, RG, -6.64], 180)
R_SINK = ([5.481, RG, -11.3], -90)
R_RANGE = ([5.0, RG, -9.3], -90)
R_METER = ([5.35, RG, -0.377], 180)
R_SERVICE = ([1.9, RG, -0.97], -90)
R_PANEL = ([1.9, RG, -2.9], -90)
R_WC = ([0.354, RBD, -11.2], 90)
R_STACK = (1.8, -12.1)
R_COLD = (1.75, -11.8)


def RB(y):
    return round(ROWB.o[1] + y, 4)


def rowhouse_inside():
    """The rowhouse lived in: the kitchen and dining room on the garden floor, the double parlour, the bedrooms and
    the bathroom at the hall's end; its meters and panel in the hall by the service door."""
    b = ROWB
    rows = pieces(b, [("bath_closet", "The bathroom partitioned off the hall's end on the bedroom floor, under the "
                                      "hall's back window.")], "rowhouse")
    rows += [
        at(b, "rowhouse_range", "kitchen_range", [R_RANGE[0] + [R_RANGE[1]]], "rowhouse",
           "The gas range stood in front of the kitchen's old fireplace, its pipe into the flue."),
        at(b, "rowhouse_sink", "sink_kitchen", [R_SINK[0] + [R_SINK[1]]], "rowhouse",
           "The kitchen sink in the back corner under the back window's light."),
        at(b, "rowhouse_heater", "water_heater", [R_HEATER[0] + [R_HEATER[1]]], "rowhouse",
           "The water heater against the partition, by the hall."),
        at(b, "rowhouse_kitchen_table", "table_two", [[3.4, RG, -9.0, 0]], "rowhouse", "The kitchen table."),
        at(b, "rowhouse_kitchen_chairs", "chair", chairs_round(3.4, RG, -9.0), "rowhouse", "Its chairs."),
        at(b, "rowhouse_dining", "table_communal", [[3.8, RG, -3.2, 90]], "rowhouse",
           "The dining room's table in the front room under the stoop's windows."),
        at(b, "rowhouse_dining_chairs", "chair", [[2.85, RG, z, 90] for z in (-2.6, -3.8)] +
           [[4.7, RG, z, -90] for z in (-2.6, -3.8)], "rowhouse", "Its chairs, two a side."),
        at(b, "rowhouse_armchairs", "armchair", [[4.3, RP, -2.1, 120], [4.3, RP, -3.9, 60]], "rowhouse",
           "Two armchairs at the front parlour's marble mantel."),
        at(b, "rowhouse_parlour_table", "table_two", [[3.4, RP, -9.0, 0]], "rowhouse",
           "A card table in the back parlour."),
        at(b, "rowhouse_parlour_chairs", "chair", chairs_round(3.4, RP, -9.0), "rowhouse", "Its chairs."),
        at(b, "rowhouse_beds", "bed", [[3.005, RBD, -4.7, 90], [4.4, RBD, -6.304 - 0.995, 180]], "rowhouse",
           "A bed in each bedroom, its head to a partition, clear of the doors off the hall."),
        at(b, "rowhouse_dressers", "dresser", [[4.5, RBD, -6.184 + 0.276, 0], [2.0 + 0.276, RBD, -11.0, 90]],
           "rowhouse", "A dresser in each bedroom."),
        at(b, "rowhouse_wc", "wc", [R_WC[0] + [R_WC[1]]], "rowhouse",
           "The water closet against the tavern's wall, on the stack in the hall's corner."),
        at(b, "rowhouse_water_valve", "gate_valve", [[4.6, -0.45 - 0.06, -0.65, 90]], "rowhouse",
           "The shutoff where the service comes up inside the front wall."),
        at(b, "rowhouse_water_meter", "water_meter", [[4.6, -0.45 - 0.07, -1.0, 90]], "rowhouse", "The water meter."),
        at(b, "rowhouse_gas_meter", "gas_meter", [R_METER[0] + [R_METER[1]]], "rowhouse",
           "The gas meter under the front window, where the service comes in."),
        at(b, "rowhouse_service", "elec_service", [R_SERVICE[0] + [R_SERVICE[1]]], "rowhouse",
           "The electric service in the hall by the service door.", wall=True),
        at(b, "rowhouse_panel", "panel", [R_PANEL[0] + [R_PANEL[1]]], "rowhouse", "The panel past the dining room's door.",
           wall=True),
        at(b, "rowhouse_garden_chair", "chair", [[2.6, R_GARDEN, -15.2, 160]], "rowhouse",
           "A kitchen chair carried out to the sunken garden."),
    ]
    return rows


def rowhouse_services():
    b = ROWB
    hx = lport("cafe", "water_heater", *R_HEATER, "hot_out")
    gi = lport("cafe", "gas_meter", *R_METER, "inlet")
    go = lport("cafe", "gas_meter", *R_METER, "outlet")
    rg = lport("rowhouse", "kitchen_range", *R_RANGE, "gas")
    svc = lport("cafe", "elec_service", *R_SERVICE, "service", wall=True)
    fd = lport("cafe", "elec_service", *R_SERVICE, "feeder", wall=True)
    bb = lport("cafe", "panel", *R_PANEL, "bus_bottom", wall=True)
    M = [
        lmain(b, "row_water", "cold", 1.0, "copper", "z",
              [[4.6, -1.65, 0.3], [4.6, -1.65, -0.45], [4.6, -0.45, -0.45], [4.6, -0.45, -1.25], [4.6, -0.95, -1.25],
               [4.6, -0.95, -11.3]],
              "The rowhouse's water service from the avenue's main under the areaway, up inside the front wall to its "
              "shutoff and meter, then under the garden floor's slab to the kitchen.", **{"from": "av_water"}),
        lmain(b, "row_cold_riser", "cold", 0.75, "copper", "y", [[R_COLD[0], -0.95, R_COLD[1]],
                                                                  [R_COLD[0], RBD + 0.4, R_COLD[1]]],
              "A riser up the hall's back corner to the bathroom.", **{"from": "row_water"}),
        lmain(b, "row_hot", "hot", 0.75, "copper", "z", [[hx[0], 1.0, hx[2]], [2.1, 1.0, hx[2]], [2.1, -1.1, hx[2]],
                                                         [2.1, -1.1, -11.6], [5.0, -1.1, -11.6]],
              "Hot water from the heater down under the slab to the sink.",
              start={"row": "rowhouse_heater", "port": "hot_out"}),
        lmain(b, "row_stack", "drain", 3, "cast_iron", "y", [[R_STACK[0], -1.25, R_STACK[1]],
                                                             [R_STACK[0], RR + 0.6, R_STACK[1]]],
              "The soil stack up the hall's back corner, from under the slab to its vent over the roof.",
              joins="row_drain"),
        lmain(b, "row_drain", "drain", 4, "cast_iron", "z", [[R_STACK[0], -1.25, R_STACK[1]], [R_STACK[0], -1.25, 0.3],
                                                             [R_STACK[0], -2.0, 0.3]],
              "The house drain under the slab and out under the stoop to the avenue's sewer, below the gas main.",
              to="av_sewer", first="z"),
        lmain(b, "row_gas", "gas", 1.0, "steel", "z", [[gi[0], -1.25, 0.3], [gi[0], -1.25, gi[2]]],
              "The gas service from the avenue's main up into its meter.",
              end={"row": "rowhouse_gas_meter", "port": "inlet"}, **{"from": "av_gas"}),
        lmain(b, "row_gas_house", "gas", 0.75, "steel", "z",
              [[go[0], -0.2, go[2]], [go[0], -0.2, -0.75], [go[0], -1.4, -0.75], [go[0], -1.4, rg[2]],
               [rg[0], -1.4, rg[2]]],
              "The house line from the meter under the slab to the range.",
              start={"row": "rowhouse_gas_meter", "port": "outlet"}, end={"row": "rowhouse_range", "port": "gas"}),
        lmain(b, "row_power", "power", 1.5, "steel", "z", [[1.7, -0.9, 0.3], [1.7, -0.9, -0.3], [1.7, svc[1], -0.3],
                                                           [1.7, svc[1], svc[2]]],
              "The electric lateral from the avenue's duct bank under the stoop, up into the service.",
              end={"row": "rowhouse_service", "port": "service"}, **{"from": "av_power"}),
        lmain(b, "row_feeder", "power", 1.0, "steel", "z", [[fd[0], 1.7, fd[2]], [fd[0], 1.7, bb[2]], [bb[0], 1.7, bb[2]]],
              "The feeder over the dining room's door to the panel.",
              start={"row": "rowhouse_service", "port": "feeder"}, end={"row": "rowhouse_panel", "port": "bus_bottom"}),
        lmain(b, "row_bus", "power", 1, "copper", "y", [], "The panel's bus.", draw=False,
              start={"row": "rowhouse_panel", "port": "bus_bottom"}, end={"row": "rowhouse_panel", "port": "bus_top"}),
    ]
    B_ = [
        br("row_cold_heater", "row_water", "rowhouse_heater", "cold_in", "cold", 0.75, "copper", "valve",
           "The heater's cold feed up through the floor.", level=RB(-0.95)),
        br("row_cold_sink", "row_water", "rowhouse_sink", "cold", "cold", 0.5, "copper", "stop", "The sink's cold.",
           level=RB(-0.95)),
        br("row_hot_sink", "row_hot", "rowhouse_sink", "hot", "hot", 0.5, "copper", "stop", "The sink's hot.",
           level=RB(-1.1), first="z"),
        br("row_waste_sink", "row_drain", "rowhouse_sink", "drain", "drain", 1.5, "cast_iron", "trap",
           "The sink's waste under the slab to the house drain.", drain=True, level=RB(-1.25)),
        br("row_cold_wc", "row_cold_riser", "rowhouse_wc", "water", "cold", 0.5, "copper", "stop", "The closet's tank."),
        br("row_waste_wc", "row_stack", "rowhouse_wc", "drain", "drain", 3, "cast_iron", "direct",
           "The closet's waste in the floor to the stack.", drain=True, level=RB(RBD - 0.15)),
        br("row_power_heater", "row_bus", "rowhouse_heater", "power", "power", 0.5, "steel", "box",
           "The heater's circuit along the garden floor's ceiling.", level=RB(1.85)),
    ]
    return M, B_


# ---- the loft
LF = (L_FLOOR0, L_STOREY, 2 * L_STOREY)
L_SERVICE = ([T, L_FLOOR0, -3.0], 90)
L_PANEL = ([T, L_FLOOR0, -4.3], 90)
L_PUMP = ([5.4, L_FLOOR0, -14.8], 0)
L_STACK = (7.3, -17.45)
L_DOWN = (6.9, -17.6)
L_ROOF = 3 * L_STOREY


def LB(y):
    return round(LOFTB.o[1] + y, 4)


def loft_inside():
    """The loft at work: a wholesale paper house, its stock and packing tables on the ground floor, the cutting
    room over it, storage at the top; the house pump that fills the roof tank, a slop sink on every floor off the
    tank's down-feed."""
    b = LOFTB
    F0, F2, F3 = LF
    rows = [
        at(b, "loft_service", "elec_service", [L_SERVICE[0] + [L_SERVICE[1]]], "loft",
           "The electric service on the party wall inside the front.", wall=True),
        at(b, "loft_panel", "panel", [L_PANEL[0] + [L_PANEL[1]]], "loft", "The panel beside it.", wall=True),
        at(b, "loft_water_valve", "gate_valve", [[7.0, 0.75 - 0.06, -1.1, 90]], "loft",
           "The shutoff where the service comes up through the slab."),
        at(b, "loft_water_meter", "water_meter", [[7.0, 0.75 - 0.07, -1.5, 90]], "loft", "The meter after it."),
        at(b, "loft_pump", "house_pump", [L_PUMP[0] + [L_PUMP[1]]], "loft",
           "The house pump under the tank: the city's pressure won't reach the top floors."),
        at(b, "loft_mop_0", "mop_sink", [[7.15, F0, -18.2, -90]], "loft",
           "A slop sink in the east wall's pier, on the stack, cold water off the tank.", open=["hot"]),
        at(b, "loft_mop_2", "mop_sink", [[7.15, F2, -18.2, -90]], "loft", "Floor 2's slop sink, over the first.",
           open=["hot"]),
        at(b, "loft_mop_3", "mop_sink", [[7.15, F3, -18.2, -90]], "loft",
           "Floor 3's, over those: the tank gives cold water only; nothing here heats it.", open=["hot"]),
        # the stock floor: paper on pallets and shelves, orders packed at the tables
        at(b, "loft_tables_0", "work_table", [[2.0, F0, -8.0, 90], [5.75, F0, -9.5, 90]], "loft",
           "Packing tables on the stock floor, either side of the columns, where orders are made up."),
        on("loft_orders_0", [["paper_pack", 3], ["case_small", 2]], "loft_tables_0", "top", [2, 4], "loft",
           "An order half made up: reams and cartons on the table."),
        at(b, "loft_shelves_0", "wire_shelf", [[T + 0.243, F0, -10.0, 90], [T + 0.243, F0, -11.4, 90]], "loft",
           "Shelving on the party wall for paper and ink."),
        on("loft_stock_0", [["paper_pack", 3], ["case_small", 1]], "loft_shelves_0", "l2", [2, 3], "loft",
           "Wrapped reams of paper."),
        on("loft_stock_0b", [["paper_pack", 2], ["case_small", 2]], "loft_shelves_0", "l3", [1, 3], "loft",
           "More stock above."),
        at(b, "loft_pallets_0", "pallet", [[2.2, F0, -13.6, 0], [2.2, F0, -15.1, 0]], "loft",
           "Pallets of paper as it came off the truck."),
        at(b, "loft_paper_0", "paper_pack",
           [[2.2 + dx, F0 + 0.13 + 0.22 * k, -13.6 + dz, 0] for dx, dz in ((-0.24, -0.35), (0.24, -0.35), (-0.24, 0.0),
                                                                          (0.24, 0.0), (-0.24, 0.35), (0.24, 0.35))
            for k in range(3)] +
           [[2.2 + dx, F0 + 0.13 + 0.22 * k, -15.1 + dz, 0] for dx, dz in ((-0.24, -0.35), (0.24, -0.35), (-0.24, 0.0))
            for k in range(2)], "loft", "Reams stacked on them, one pallet part used."),
        at(b, "loft_hand_truck", "hand_truck", [[6.4, F0, -21.6, 25]], "loft", "A hand truck by the dock door."),
        # the cutting room over it
        at(b, "loft_tables_2", "work_table", [[2.0, F2, z, 90] for z in (-6.0, -9.0, -12.0)], "loft",
           "The cutting room's tables down the west side, in the light from the front."),
        on("loft_cutting_2", [["paper_pack", 3]], "loft_tables_2", "top", [1, 3], "loft",
           "Reams being cut down to size."),
        at(b, "loft_stools_2", "stool", [[2.75, F2, z + dz, 0] for z in (-6.0, -9.0, -12.0) for dz in (-0.35, 0.35)],
           "loft", "Stools along them."),
        at(b, "loft_shelf_2", "wire_shelf", [[T + 0.243, F2, -15.0, 90]], "loft", "A shelf for the work in hand."),
        on("loft_work_2", [["case_small", 2], ["paper_pack", 2]], "loft_shelf_2", "l2", [2, 3], "loft",
           "Bundles waiting to go down."),
        # storage at the top
        at(b, "loft_shelves_3", "wire_shelf", [[T + 0.243, F3, z, 90] for z in (-6.0, -7.4, -8.8, -10.2, -11.6, -13.0)],
           "loft", "A run of storage shelving along the party wall."),
        on("loft_store_3", [["case_small", 2], ["case_cups", 1], ["paper_pack", 2]], "loft_shelves_3", "l1", [2, 3],
           "loft", "Old stock."),
        on("loft_store_3b", [["case_small", 2], ["paper_pack", 1]], "loft_shelves_3", "l3", [1, 3], "loft",
           "And above it."),
        at(b, "loft_pallets_3", "pallet", [[4.8, F3, -6.5, 0], [4.8, F3, -8.2, 90]], "loft",
           "Empty pallets brought up on the hoist."),
        at(b, "loft_stock_pallets_3", "pallet", [[5.0, F3, -10.6, 0], [5.0, F3, -13.4, 0]], "loft",
           "Pallets of old stock, out of the way at the top."),
        at(b, "loft_old_stock_3", "paper_pack",
           [[5.0 + dx, F3 + 0.13 + 0.22 * k, z + dz, 0] for z, n in ((-10.6, 3), (-13.4, 2))
            for dx, dz in ((-0.24, -0.35), (0.24, -0.35), (-0.24, 0.0), (0.24, 0.0), (-0.24, 0.35), (0.24, 0.35))
            for k in range(n)], "loft", "Reams stacked on them, never sold."),
    ]
    return rows


def loft_services():
    b = LOFTB
    pi = lport("loft", "house_pump", *L_PUMP, "inlet")
    svc = lport("cafe", "elec_service", *L_SERVICE, "service", wall=True)
    fd = lport("cafe", "elec_service", *L_SERVICE, "feeder", wall=True)
    bb = lport("cafe", "panel", *L_PANEL, "bus_bottom", wall=True)
    po = lport("loft", "house_pump", *L_PUMP, "outlet")
    M = [
        lmain(b, "loft_water", "cold", 2, "copper", "z",
              [[7.0, -1.65, 0.3], [7.0, -1.65, -0.8], [7.0, 0.75, -0.8], [7.0, 0.75, -1.9], [7.3, 0.75, -1.9],
               [7.3, 0.75, pi[2]], [6.2, 0.75, pi[2]], [6.2, pi[1], pi[2]]],
              "The loft's water service from the avenue's main, up through the slab to its shutoff and meter, then "
              "along the side wall to the house pump.", end={"row": "loft_pump", "port": "inlet"},
              **{"from": "av_water"}),
        lmain(b, "loft_rise", "cold", 2, "steel", "y", [[po[0], L_ROOF - 0.3, po[2]], [5.2, L_ROOF - 0.3, po[2]],
                                                        [5.2, L_ROOF - 0.3, -14.4]],
              "The pump's discharge up through the floors to the tank on the roof.",
              start={"row": "loft_pump", "port": "outlet"}, end={"row": "loft_water_tank", "port": "inlet"}),
        lmain(b, "loft_down", "cold", 1.5, "steel", "y",
              [[4.0, L_ROOF + 0.12, -15.6], [4.3, L_ROOF + 0.12, -15.6], [4.3, L_ROOF - 0.55, -15.6],
               [L_DOWN[0], L_ROOF - 0.55, -15.6], [L_DOWN[0], L_ROOF - 0.55, L_DOWN[1]], [L_DOWN[0], 1.4, L_DOWN[1]]],
              "The tank's down-feed under the roof to the east wall's pier and down past every floor's sink.",
              start={"row": "loft_water_tank", "port": "outlet"}),
        lmain(b, "loft_stack", "drain", 4, "cast_iron", "y", [[L_STACK[0], -2.2, L_STACK[1]],
                                                              [L_STACK[0], L_ROOF + 0.6, L_STACK[1]]],
              "The stack in the east wall's pier, its vent over the roof.", joins="loft_drain"),
        lmain(b, "loft_drain", "drain", 4, "cast_iron", "x", [[L_STACK[0], -2.2, L_STACK[1]], [7.95, -2.2, L_STACK[1]]],
              "The building drain out under the side street's walk to its sewer, under the water main.",
              to="side_sewer_n"),
        lmain(b, "loft_power", "power", 2, "steel", "z", [[0.6, -0.9, 0.3], [0.6, -0.9, -0.9], [0.6, svc[1], -0.9],
                                                          [0.6, svc[1], svc[2]]],
              "The electric lateral from the avenue's duct bank, up through the slab inside the front to the service.",
              end={"row": "loft_service", "port": "service"}, **{"from": "av_power"}),
        lmain(b, "loft_feeder", "power", 1.25, "steel", "z", [[fd[0], 3.0, fd[2]], [fd[0], 3.0, bb[2]], [bb[0], 3.0, bb[2]]],
              "The feeder to the panel.", start={"row": "loft_service", "port": "feeder"},
              end={"row": "loft_panel", "port": "bus_bottom"}),
        lmain(b, "loft_bus", "power", 1, "copper", "y", [], "The panel's bus.", draw=False,
              start={"row": "loft_panel", "port": "bus_bottom"}, end={"row": "loft_panel", "port": "bus_top"}),
    ]
    B_ = [
        br("loft_cold_mops", "loft_down", ["loft_mop_0", "loft_mop_2", "loft_mop_3"], "cold", "cold", 0.75, "steel",
           "stop", "Each slop sink's cold off the down-feed."),
        br("loft_power_pump", "loft_bus", "loft_pump", "power", "power", 0.75, "steel", "box",
           "The pump's motor circuit, under the girder across the stock floor.", level=LB(3.9)),
    ]
    for k, F in zip((0, 2, 3), LF):
        B_.append(br(f"loft_waste_mop_{k}", "loft_stack", f"loft_mop_{k}", "drain", "drain", 3, "cast_iron", "trap",
                     "The sink's waste in the floor to the stack.", drain=True, level=LB(F - 0.15)))
    return M, B_


# ---- the garage
Q_SERVICE = ([4.0, 0.0, -2.95], 90)
Q_PANEL = ([4.0, 0.0, -2.0], 90)


def quonset_inside():
    b = QB
    return [
        at(b, "quonset_service", "elec_service", [Q_SERVICE[0] + [Q_SERVICE[1]]], "garage",
           "The electric service on the office's side, out on the shop floor where the lateral comes in.", wall=True),
        at(b, "quonset_panel", "panel", [Q_PANEL[0] + [Q_PANEL[1]]], "garage",
           "The panel beside it, past the office door's swing.", wall=True),
        at(b, "quonset_tires", "tire", [[11.1, 0.0 + 0.22 * k, -16.6, 15 * k] for k in range(4)] +
           [[8.9, 0.0 + 0.22 * k, -17.45, 20 * k + 7] for k in range(3)], "garage",
           "Tires off their rims stacked where the arch comes down, out of the way."),
        at(b, "quonset_drums", "drum", [[1.0, 0.0, -9.6, 0], [1.05, 0.0, -10.3, 40]], "garage",
           "Drums of oil between the benches."),
        at(b, "quonset_shelf", "wire_shelf", [[10.2, 0.0, -18.18 + 0.243, 0]], "garage",
           "Parts shelving against the end wall, past its windows."),
        on("quonset_parts", [["case_small", 3], ["paper_pack", 1]], "quonset_shelf", "l2", [2, 3], "garage",
           "Boxed parts."),
    ]


def quonset_services():
    b = QB
    svc = lport("cafe", "elec_service", *Q_SERVICE, "service", wall=True)
    fd = lport("cafe", "elec_service", *Q_SERVICE, "feeder", wall=True)
    bb = lport("cafe", "panel", *Q_PANEL, "bus_bottom", wall=True)
    M = [
        lmain(b, "q_power", "power", 2, "steel", "z", [[4.05, -0.3, 0.6], [4.05, -0.3, svc[2]], [4.05, svc[1], svc[2]]],
              "The garage's lateral from the side street's duct bank under the walk and the slab, up into the service.",
              end={"row": "quonset_service", "port": "service"}, **{"from": "side_power_s"}),
        lmain(b, "q_feeder", "power", 1.25, "steel", "z", [[fd[0], 2.35, fd[2]], [fd[0], 2.35, bb[2]], [bb[0], 2.35, bb[2]]],
              "The feeder to the panel.", start={"row": "quonset_service", "port": "feeder"},
              end={"row": "quonset_panel", "port": "bus_bottom"}),
        lmain(b, "q_bus", "power", 1, "copper", "y", [], "The panel's bus.", draw=False,
              start={"row": "quonset_panel", "port": "bus_bottom"}, end={"row": "quonset_panel", "port": "bus_top"}),
    ]
    B_ = [
        br("q_power_lift", "q_bus", "quonset_lift", "power", "power", 1, "steel", "box",
           "The lift's motor circuit under the slab, round the grease pit.", level=round(QB.o[1] - 0.3, 4)),
        br("q_power_compressor", "q_bus", "quonset_compressor", "power", "power", 0.75, "steel", "box",
           "The compressor's circuit under the slab.", level=round(QB.o[1] - 0.3, 4)),
    ]
    return M, B_


# ---- the yards and alleys
def yard_rows():
    y_t, y_l, y_g = 0.05, 0.05, 0.1
    return [
        {"id": "yard_dumpster", "part": "dumpster", "at": [r([1.6, y_t, -28.8, 0])], "serves": "tavern",
         "why": "The tavern's dumpster at the back of its yard, where the hauler's truck reaches it from the alley."},
        {"id": "yard_trash_bags", "part": "trash_bags", "at": [r([3.4, y_t, -28.9, 12])], "serves": "tavern",
         "why": "Bags that didn't make it in."},
        {"id": "yard_empties", "part": "milk_crate", "at": [r([4.6, y_t + 0.28 * k, -24.0, 9 * k]) for k in range(3)] +
         [r([4.95, y_t, -24.5, 30])], "serves": "tavern",
         "why": "Crates of empties by the back door for the brewery's wagon."},
        {"id": "yard_loft_pallets", "part": "pallet", "at": [r([-21.0, y_l + 0.13 * k, -27.2, 3 * k]) for k in range(5)],
         "serves": "loft", "why": "Pallets stacked in the loft's yard, beside the dock's apron."},
        {"id": "yard_loft_crates", "part": "crates", "at": [r([-20.4, y_l, -29.6, 0])], "serves": "loft",
         "why": "Crates waiting to go back."},
        {"id": "yard_loft_boxes", "part": "boxes", "at": [r([-18.7, y_l, -29.7, 5])], "serves": "loft",
         "why": "Flattened boxes for the paper truck."},
        {"id": "yard_garage_tires", "part": "tire",
         "at": [r([15.5, y_g + 0.22 * k, 33.5, 11 * k]) for k in range(4)] +
               [r([16.6, y_g + 0.22 * k, 33.8, 13 * k + 5]) for k in range(3)], "serves": "garage",
         "why": "Scrap tires stacked in the garage's yard."},
        {"id": "yard_garage_drums", "part": "drum", "at": [r([17.5, y_g, 30.0, 0]), r([18.2, y_g, 30.4, 25])],
         "serves": "garage", "why": "Drums of waste oil for the collector."},
    ]


INSIDE_PARTS = {
    **{p_: {"kit": "cafe", "material": m_, "tags": [t_], "mass_kg": kg} for p_, m_, t_, kg in (
        ("stool", "steel", "furniture", 7), ("table_two", "wood", "furniture", 18),
        ("table_communal", "wood", "furniture", 60), ("radiator", "cast_iron", "fixture", 90),
        ("prep_sink", "stainless", "fixture", 35), ("work_table", "stainless", "furniture", 40),
        ("oven", "stainless", "appliance", 30), ("wire_shelf", "steel", "furniture", 20),
        ("cellar_shelf", "wood", "furniture", 30), ("boiler", "cast_iron", "fixture", 900),
        ("water_heater", "steel", "fixture", 55), ("gas_meter", "steel", "fixture", 15),
        ("gate_valve", "brass", "scrap", 3), ("water_meter", "brass", "scrap", 6),
        ("elec_service", "steel", "fixture", 40), ("panel", "steel", "fixture", 25),
        ("mop_sink", "concrete", "fixture", 60), ("wc", "porcelain", "fixture", 40),
        ("trash_slim", "plastic", "furniture", 3), ("case_small", "paper", "stock", 6),
        ("case_cups", "paper", "stock", 8), ("paper_pack", "paper", "stock", 23),
        ("milk_crate", "plastic", "stock", 2), ("milk_crate_red", "plastic", "stock", 2))},
    **{p_: {"kit": "rowhouse", "material": m_, "tags": [t_], "mass_kg": kg} for p_, m_, t_, kg in (
        ("bed", "iron", "furniture", 45), ("dresser", "wood", "furniture", 50), ("armchair", "fabric", "furniture", 25),
        ("kitchen_range", "steel", "appliance", 90), ("sink_kitchen", "cast_iron", "fixture", 70))},
    "bath_closet": {"kit": "rowhouse", "place_by": "origin", "material": "plaster"},
    **{p_: {"kit": "tavern", "place_by": "origin", "material": "plaster"} for p_ in (
        "partitions_ground", "partitions_2", "partitions_3")},
    "house_pump": {"kit": "loft", "material": "cast_iron", "tags": ["fixture"], "mass_kg": 120},
    **{p_: {"kit": "alley", "material": m_, "mass_kg": kg} for p_, m_, kg in (
        ("dumpster", "steel", 400), ("trash_bags", "plastic", 30), ("crates", "wood", 40), ("boxes", "paper", 8))},
}


def data():
    tm, tb = tavern_services()
    rm, rb = rowhouse_services()
    lm, lb = loft_services()
    qm, qb = quonset_services()
    return {
        "about": "One dense four-way intersection on the café corner's streets, a building or two on each corner, "
                 "every building a different type (DESIGN.md §9, Functional placement: a dense intersection). "
                 "Research: project files intersection/Intersection building types.md.",
        "place": {"id": "intersection", "kit": "intersection", "runs_kit": "intersection_runs", "strict": True,
                  "plan_note": "north at the top"},
        "context": {"era": "built 1860s to 1950s, as left", "district": "downtown edge: shops, flats, light industry"},
        "materials": {},
        "site": SITE,
        "parts": {
            "flag": {"kit": "street", "flush": True, "material": "concrete"},
            "flag_b": {"kit": "street", "flush": True, "material": "concrete"},
            "flag_c": {"kit": "street", "flush": True, "material": "concrete"},
            "flag_d": {"kit": "street", "flush": True, "material": "concrete"},
            "curb_stone": {"kit": "street", "flush": True, "material": "granite"},
            "tree_pit": {"kit": "street", "material": "soil", "hole": r([PIT[1], PIT[0]])},
            "plane_15": {"kit": "nature", "place_by": "origin", "structure": True, "material": "plant",
                         "tags": ["plant"]},
            "signal_pole": {"kit": "street", "place_by": "origin", "material": "steel",
                            "ports": {"power": [0.4084, -0.6, -3.401]}},
            "signal_pole_side": {"kit": "street", "place_by": "origin", "material": "steel",
                                 "ports": {"power": [0.4084, -0.6, -2.3721]}},
            "ped_post": {"kit": "street", "place_by": "origin", "material": "steel",
                         "ports": {"power": [-0.095, -0.6, -0.095]}},
            "lamp_pole": {"kit": "street", "place_by": "origin", "material": "steel",
                          "ports": {"power": [0, -0.6, -1.367]}},
            "hydrant": {"kit": "street", "material": "cast_iron", "mass_kg": 120, "ports": {"inlet": [0, -1.65, 0]}},
            "catch_basin": {"kit": "street", "material": "cast_iron", "ports": {"outlet": [0, -1.0, 0.2]}},
            "manhole_cover": {"kit": "street", "material": "cast_iron",
                              "ports": {"sewer": [0, -3.58, 0], "inlet": [0, -2.58, 0]}},
            "valve_box": {"kit": "street", "material": "cast_iron"},
            "muni_meter": {"kit": "street", "material": "steel", "tags": ["valuable"]},
            "sign_pole": {"kit": "street", "material": "steel"},
            "litter_basket": {"kit": "street", "material": "steel"},
            "letter_box": {"kit": "street", "material": "steel"},
            "newsracks": {"kit": "street", "material": "steel"},
            "bike_rack": {"kit": "street", "material": "steel"},
            "cellar_doors": {"kit": "street", "material": "steel", "flush": True},
            **{b_: {"kit": "masonry", "material": "brick", "structure": True} for b_ in BAYS},
            **{p_: {"kit": "tavern", "place_by": "origin", "material": m_} for p_, m_ in (
                ("corner_column", "cast_iron"), ("corner_entry", "wood"), ("saloon_front", "wood"),
                ("storefront_cornice", "steel"), ("turret", "steel"),
                ("window_flat", "wood"), ("window_flat_open", "wood"), ("window_saloon", "wood"),
                ("window_kitchen", "wood"), ("door_flats", "wood"), ("door_back", "wood"), ("door_porch", "wood"),
                ("cornice_front", "steel"), ("cornice_side", "steel"), ("gable", "brick"), ("floor_ground", "wood"),
                ("floor_2", "wood"), ("floor_3", "wood"), ("roof", "wood"), ("cellar", "stone"), ("vault", "stone"),
                ("stair_flats", "wood"), ("stair_cellar", "wood"), ("porch", "wood"), ("bar", "wood"),
                ("back_bar", "wood"))},
            "keg_rack": {"kit": "tavern", "material": "wood", "mass_kg": 600},
            **{p_: {"kit": "quonset", "place_by": "origin", "material": m_} for p_, m_ in (
                ("rib", "steel"), ("arch_bay", "steel"), ("arch_bay_light", "steel"), ("footings", "concrete"),
                ("end_wall", "wood"), ("false_front", "plaster"), ("door_overhead", "steel"), ("door_shop", "steel"),
                ("window_shop", "steel"), ("slab_pit", "concrete"), ("office", "wood"), ("stove", "cast_iron"),
                ("chainlink", "steel"))},
            **{p_: {"kit": "salvage", "place_by": "origin", "material": m_} for p_, m_ in (
                ("fence_bay", "steel"), ("gate_rolling", "steel"), ("hut_floor", "wood"), ("hut_walls", "wood"),
                ("hut_roof", "wood"), ("hut_door", "wood"), ("hut_window", "wood"), ("hut_shutter", "wood"),
                ("hut_shutter_shut", "wood"), ("hut_stove", "cast_iron"), ("hut_meter", "steel"), ("hut_desk", "wood"))},
            **{p_: {"kit": "salvage", "material": m_, "mass_kg": kg} for p_, m_, kg in (
                ("fence_post", "steel", 25), ("gate_post", "steel", 60), ("chair", "wood", 5), ("scale", "cast_iron", 120),
                ("hand_truck", "steel", 15), ("salvage_radiator", "cast_iron", 70), ("salvage_radiator_tall", "cast_iron", 75),
                ("bathtub", "cast_iron", 140), ("salvage_door", "wood", 25), ("salvage_door_glazed", "wood", 28),
                ("salvage_sash", "wood", 9), ("brick_pallet", "brick", 1050), ("pallet", "wood", 20),
                ("lumber_stack", "wood", 560), ("iron_column", "cast_iron", 450), ("drum", "steel", 25),
                ("tire", "rubber", 50), ("door_rack", "wood", 40), ("scrap_hopper", "steel", 400))},
            "grass": {"kit": "nature", "material": "plant", "tags": ["plant"]},
            "lift": {"kit": "quonset", "material": "steel", "mass_kg": 900},
            "bench": {"kit": "quonset", "material": "wood", "mass_kg": 80},
            "compressor": {"kit": "quonset", "material": "steel", "mass_kg": 150},
            **{p_: {"kit": "loft", "place_by": "origin", "material": m_} for p_, m_ in (
                ("iron_ground", "cast_iron"), ("iron_upper", "cast_iron"), ("iron_cornice", "cast_iron"),
                ("shopfront", "wood"), ("shutter_half", "steel"), ("shutter_up", "steel"), ("window_loft", "wood"),
                ("window_loft_open", "wood"), ("window_side", "wood"), ("window_steel", "steel"),
                ("door_freight", "wood"), ("door_dock", "concrete"), ("platform", "cast_iron"),
                ("fire_escape", "steel"), ("slab_ground", "concrete"), ("frame_ground", "cast_iron"),
                ("frame_upper", "cast_iron"), ("floor_upper", "wood"), ("roof_bulkhead", "wood"),
                ("stair_back", "wood"), ("water_tank", "wood"), ("hoist_beam", "steel"))},
            **{p_: {"kit": "rowhouse", "place_by": "origin", "material": m_} for p_, m_ in (
                ("front_garden", "stone"), ("front_parlour", "stone"), ("front_bed", "stone"), ("cornice", "steel"),
                ("door_parlour", "wood"), ("door_hood", "stone"), ("door_garden", "wood"), ("window_parlour", "wood"),
                ("window_bed", "wood"), ("window_bed_open", "wood"), ("window_garden", "wood"), ("hood", "stone"),
                ("sill", "stone"), ("window_back_garden", "wood"), ("window_back_parlour", "wood"),
                ("window_back_bed", "wood"), ("door_kitchen", "wood"), ("stoop", "stone"), ("stoop_rails", "cast_iron"),
                ("areaway_walls", "stone"), ("areaway_steps", "stone"), ("areaway_fence", "cast_iron"),
                ("floor_garden", "wood"), ("floor_parlour", "wood"), ("floor_bed", "wood"), ("roof_deck", "wood"),
                ("stair", "wood"), ("partitions_garden", "plaster"), ("partitions_parlour", "plaster"),
                ("partitions_bed", "plaster"), ("chimney", "brick"), ("mantel_parlour", "stone"),
                ("mantel_bed", "wood"), ("yard_walls", "stone"), ("yard_fence", "wood"))},
            **INSIDE_PARTS,
        },
        "layers": [
            {"id": "ground", "rows": ground_rows()},
            {"id": "street", "rows": street_rows()},
            {"id": "tavern", "rows": tavern_rows() + tavern_inside()},
            {"id": "rowhouse", "rows": rowhouse_rows() + rowhouse_inside()},
            {"id": "loft", "rows": loft_rows() + loft_inside()},
            {"id": "quonset", "rows": quonset_rows() + quonset_inside()},
            {"id": "salvage", "rows": salvage_rows()},
            {"id": "yards", "rows": yard_rows()},
            {"id": "paving", "rows": walks()},
        ],
        "mains": mains() + tm + rm + lm + qm,
        "branches": branches() + tb + rb + lb + qb,
        "checks": checks(),
    }


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, "tools", "data", "intersection.json")
    with open(out, "w") as f:
        json.dump(data(), f, indent=1)
    print("wrote", out)
