"""Build the terrain kit with Blender's Python module (pip install bpy, fastscapelib==0.3.0, scipy).

Run:  python3 tools/build_terrain_kit.py            (--no-thumbs to skip renders, --only <part> ... for some)
Writes site/kit/terrain/: <tile>.gltf + .bin per tile, baked ground textures in textures/, thumbs/ and kit.json.

Each tile is ImmSim's own ground (DESIGN.md section 11): tools/data/terrain.json holds the ground intent in the
generator's format and tools/generate_ground.py (a copy of the project's offline generator) turns it into the
heightmap and masks Unreal reads: height, height above water, flow wetness, deposition and nearness to water.
This script meshes the height and bakes M_Ground's layers (sediment, mud, soil, grass, rock, scree, plus gravel
and moss) into one texture per tile from those masks, so the phone shows what the ground material would do, and
places rubble by the same masks: talus graded under faces, runout boulders, outcrops, cobbles and driftwood. The viewer has no
physics and no landscape material: final looks are judged in Unreal.
"""
import json
import os
import random
import sys
import tempfile
import zlib

import numpy as np
from PIL import Image
from scipy import ndimage

import generate_ground as gen
import textures as tx
from kitlib import ROOT, Matrix, Vector, mat, path_tube, run, _M
import bmesh  # after kitlib, which imports bpy first

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = json.load(open(os.path.join(HERE, "data", "terrain.json")))
TILE, LAYERS = DATA["tile"], DATA["layers"]
TEX = tempfile.mkdtemp(prefix="terrain_tex_")
LAYER_PX = 128   # one 2 m repeat of a layer texture at the bake's density (2048 px over 32 m = 64 px a metre)
REPEAT_M = 2.0
REPEAT = {"rock": 8.0}   # rock repeats over 8 m (512 px at the bake's density), so faces don't show a 2 m grid


# --------------------------------------------------------------------------- ground layers (tiling, 512 px, 2 m)
def _small(a, px=LAYER_PX):
    """Box-filters a 512 px layer map down to the bake's density."""
    a = np.asarray(a, np.float32)
    k = a.shape[0] // px
    return a.reshape(px, k, px, k, *a.shape[2:]).mean((1, 3))


def layer_maps():
    """Colour, roughness and height (0..1) for each M_Ground layer, as seamless 2 m tiles."""
    n, ss, L = tx.noise, tx.smooth_step, {}
    grain, blot = n(61, 0.5), n(62, 2.6)
    L["soil"] = (tx.lerp((0.30, 0.22, 0.15), (0.17, 0.12, 0.08), blot) * (0.85 + 0.3 * grain[..., None]),
                 0.9 + 0.05 * grain, grain * 0.6 + blot * 0.4)
    blades = n(63, 0.15)
    clump = n(64, 2.2)
    grass = tx.lerp((0.20, 0.27, 0.09), (0.10, 0.17, 0.05), clump) * (0.7 + 0.6 * blades[..., None])
    grass = tx.lerp(grass, (0.34, 0.31, 0.16), ss(n(65, 1.8), 0.65, 0.85) * 0.6)   # dry straw patches
    L["grass"] = (grass, 0.85 + 0.1 * blades, blades * 0.5 + clump * 0.5)
    sl = n(66, 2.4)
    L["mud"] = (tx.lerp((0.27, 0.21, 0.15), (0.16, 0.12, 0.085), sl) * (0.9 + 0.2 * grain[..., None]),
                0.35 + 0.3 * ss(sl, 0.3, 0.8), sl * 0.7 + grain * 0.3)
    ripple = n(67, 2.0, stretch=(1.0, 0.12))  # current-laid ripples
    L["sediment"] = (tx.lerp((0.36, 0.32, 0.24), (0.24, 0.21, 0.16), ripple) * (0.9 + 0.2 * grain[..., None]),
                     0.5 + 0.2 * grain, ripple * 0.6 + grain * 0.4)
    beds = n(68, 2.2, stretch=(1.0, 0.06))      # bedding planes: long horizontal bands on faces
    crack = ss(1 - n(69, 1.4), 0.8, 0.9)
    stain = ss(n(73, 2.0, stretch=(0.1, 1.0)), 0.55, 0.85)   # dark streaks where water runs down faces
    rock = tx.lerp((0.36, 0.33, 0.29), (0.17, 0.155, 0.14), ss(beds, 0.2, 0.8)) * (0.8 + 0.4 * n(70, 0.8)[..., None])
    rock = tx.lerp(rock, (0.11, 0.10, 0.085), stain * 0.55)
    rock = tx.lerp(rock, (0.05, 0.045, 0.04), crack * 0.85)
    L["rock"] = (rock, 0.75 + 0.1 * beds + 0.1 * crack, beds * 0.5 + n(70, 0.8) * 0.3 - crack * 0.6 + 0.3)
    stones = n(71, 0.9)
    pebble = ss(stones, 0.45, 0.6) * (1 - ss(stones, 0.72, 0.8) * 0.5)
    scree = tx.lerp((0.20, 0.18, 0.15), (0.45, 0.42, 0.37), pebble) * (0.85 + 0.3 * n(72, 1.6)[..., None])
    L["scree"] = (scree, 0.8 + 0.1 * pebble, pebble * 0.8 + grain * 0.2)
    # gravel: rounded, water-worn pebbles in mixed colours, in stream lines and on river bars
    cob = n(74, 0.7)
    peb = ss(cob, 0.42, 0.5) * (1 - ss(cob, 0.75, 0.82) * 0.6)
    hue = n(75, 1.2)
    gravel = tx.lerp(tx.lerp((0.40, 0.36, 0.30), (0.30, 0.31, 0.32), ss(hue, 0.3, 0.7)), (0.48, 0.38, 0.28),
                     ss(n(76, 1.0), 0.7, 0.85) * 0.7)
    gravel = tx.lerp((0.12, 0.10, 0.08), gravel, 0.35 + 0.65 * peb) * (0.9 + 0.2 * grain[..., None])
    L["gravel"] = (gravel, 0.7 + 0.15 * (1 - peb), peb * 0.9 + grain * 0.1)
    # moss: soft cushions on damp rock and at the foot of faces
    cush = n(77, 1.0)
    moss = tx.lerp((0.16, 0.22, 0.06), (0.30, 0.34, 0.10), ss(n(78, 1.6), 0.4, 0.8)) * (0.75 + 0.5 * cush[..., None])
    L["moss"] = (moss, 0.92 + 0.05 * cush, cush * 0.7 + grain * 0.3)
    out = {k: tuple(_small(a, int(LAYER_PX * REPEAT.get(k, REPEAT_M) / REPEAT_M)) for a in v) for k, v in L.items()}
    # weeds in flower, one bake pixel (1.6 cm) each: dandelion yellow, clover white, a little vetch purple
    g = out["grass"][0].copy()
    for seed, col, frac in ((79, (0.85, 0.72, 0.12), 0.002), (80, (0.85, 0.84, 0.78), 0.0025), (83, (0.42, 0.22, 0.45), 0.001)):
        speck = n(seed, 0.3, size=LAYER_PX)
        g[speck >= np.quantile(speck, 1 - frac)] = col
    out["grass"] = (g, *out["grass"][1:])
    return out


ORDER = ["sediment", "mud", "gravel", "soil", "grass", "moss", "rock", "scree"]
TINT = {"grass": 0.18, "soil": 0.1}   # how much the macro variation shifts each layer


# --------------------------------------------------------------------------- generator output -> fields
def run_generator():
    out = tempfile.mkdtemp(prefix="terrain_ground_")
    tiles = {}
    for site in DATA["sites"]:
        slug = site["slug"]
        gen.site_ground(site, DATA["ground_defaults"], out, slug)
        meta = json.load(open(f"{out}/{slug}.json"))
        rd = lambda s, bits=65535: np.asarray(Image.open(f"{out}/{slug}_{s}.png")).astype(np.float64) / bits
        h = (meta["zmin"] + rd("height") * (meta["zmax"] - meta["zmin"])) / 100
        R = meta["haw_range_m"]
        haw = rd("haw") * 2 * R - R
        masks = rd("masks", 255)
        tiles[slug] = dict(site=site, meta=meta, h=h, haw=haw, wet=masks[..., 0], dep=masks[..., 1],
                           near=masks[..., 2], water=[w["level"] / 100 for w in meta["water"]])
    return tiles


def layer_weights(t):
    """Per-vertex weights of M_Ground's layers from the generator's masks (bands from the water out, then slope)."""
    h, cell = t["h"], t["meta"]["cell"] / 100
    gy, gx = np.gradient(h, cell)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    ss = tx.smooth_step
    nz = gen.Noise(t["site"]["ground"]["seed"] + 100)
    n = h.shape[0]
    Y, X = np.mgrid[0:n, 0:n] * cell
    wobble = nz.fbm(X / 3.0, Y / 3.0, 3)          # breaks every band edge up by about +-0.3 m
    W = {k: np.zeros_like(h) for k in ORDER}
    if t["water"]:
        a = t["haw"] + 0.3 * wobble
        sed = 1 - ss(a, LAYERS["sediment_below_m"] - 0.1, LAYERS["sediment_below_m"] + 0.1)
        mud = (1 - ss(a, LAYERS["mud_below_m"] - 0.15, LAYERS["mud_below_m"] + 0.15)) - sed
        soil = (1 - ss(a, LAYERS["damp_soil_below_m"] - 0.2, LAYERS["damp_soil_below_m"] + 0.2)) - sed - mud
        sparse = (1 - ss(a, LAYERS["sparse_grass_below_m"] - 0.3, LAYERS["sparse_grass_below_m"] + 0.3)) - sed - mud - soil
        grass = 1 - sed - mud - soil - sparse
        W["sediment"], W["mud"] = sed, mud
        W["soil"] = soil + sparse * (0.55 + 0.45 * wobble)  # sparse grass: soil showing through in patches
        W["grass"] = grass + sparse * (0.45 - 0.45 * wobble)
        # gentle banks at the waterline are gravel bars (inside bends); steep ones stay bare soil (cut banks)
        bar = (1 - ss(slope, 12, 22)) * (1 - ss(a, 0.6, 1.0)) * ss(a, -0.6, -0.2) * ss(wobble, -0.8, -0.2)
        W["gravel"] = bar
        for k in ("sediment", "mud", "soil", "grass"):
            W[k] *= 1 - bar
    else:
        fine = nz.fbm(X / 1.2 + 4, Y / 1.2 + 9, 3)
        boggy = ss(t["wet"] + 0.15 * wobble, 0.82, 0.95)                 # wettest hollows go to mud
        stream = ss(t["dep"] * t["wet"] + 0.15 * fine, 0.3, 0.5)        # gully floors: gravel where water runs
        bare = ss(t["dep"] + 0.25 * fine, 0.55, 0.8) * (1 - stream)     # soil showing at the gully's edges
        W["mud"] = boggy * (1 - stream)
        W["gravel"], W["soil"] = stream, bare * (1 - boggy)
        W["grass"] = np.clip(1 - W["mud"] - W["gravel"] - W["soil"], 0, 1)
    # grass can't hold steep ground: it gives way to soil
    steep = ss(slope, LAYERS["grass_max_deg"] - 8, LAYERS["grass_max_deg"])
    W["soil"] += W["grass"] * steep
    W["grass"] *= 1 - steep
    # rock on steep faces, then scree below them (the talus apron)
    rock = ss(slope + 4 * wobble, LAYERS["rock_from_deg"], LAYERS["rock_full_deg"])
    lift = 1 - ss(t["haw"], LAYERS["sediment_below_m"], LAYERS["mud_below_m"]) if t["water"] else 0 * h
    rock *= 1 - lift
    hard = rock > 0.5
    scree, dist, below, reach = 0 * h, np.full(h.shape, 1e9), np.zeros(h.shape, bool), LAYERS["scree_reach_m"]
    if hard.any():
        dist, (ri, rj) = ndimage.distance_transform_edt(~hard, return_indices=True)
        below = h < h[ri, rj] - 0.2
        reach = LAYERS["scree_reach_m"] * (0.75 + 0.5 * (0.5 + 0.5 * wobble))
        scree = (1 - ss(dist * cell, 0.3 * reach, reach)) * below * (1 - ss(slope, LAYERS["scree_max_deg"] - 6,
                                                                              LAYERS["scree_max_deg"]))
        scree *= 1 - (lift if t["water"] else 0)
    for k in ("sediment", "mud", "gravel", "soil", "grass"):
        W[k] *= (1 - rock) * (1 - scree)
    # moss: on the less steep, ledgy parts of rock faces and in the damp at their foot, in patches
    damp = np.clip(t["wet"] + (t["near"] if t["water"] else 0), 0, 1)
    foot = (1 - ss(dist * cell, 0.0, 1.5)) * (dist < 1e8) * below     # the damp strip just below a face
    moss = (rock * (1 - ss(slope, 58, 68)) + 0.8 * foot) * ss(wobble + 0.6 * damp, 0.0, 0.4) * (1 - scree * 0.7)
    W["moss"] = moss
    moss = np.clip(moss, 0, 1)
    for k in ("sediment", "mud", "gravel", "soil", "grass"):
        W[k] *= 1 - moss
    W["moss"] = moss
    W["rock"], W["scree"] = rock * (1 - scree) * (1 - moss), scree * (1 - moss)
    tot = sum(np.clip(W[k], 0, None) for k in ORDER) + 1e-6
    fields = dict(slope=slope, rock_dist_m=dist * cell, below_rock=below, reach_m=reach,
                  convex=-ndimage.laplace(ndimage.gaussian_filter(h, 3.0)) / cell ** 2)
    return {k: np.clip(W[k], 0, None) / tot for k in ORDER}, fields


# --------------------------------------------------------------------------- bake
ROCK_BEDS = np.float32([[1.0, 1.0, 1.0], [1.1, 1.0, 0.86], [0.84, 0.83, 0.82], [1.06, 0.9, 0.78], [0.95, 0.97, 1.0]])


def bake(slug, t, W, F, maps, stones):
    """Bakes the layers into base colour, roughness and normal maps over the tile's top-down UVs."""
    N, size = TILE["texture_px"], TILE["size_m"]
    n, cell = t["h"].shape[0], t["meta"]["cell"] / 100
    px = (np.arange(N) + 0.5) / N * (n - 1)                     # pixel centres in vertex-grid units
    jj, ii = np.meshgrid(px, px[::-1])                          # image row 0 = far edge (+Y), so v runs up
    at = lambda f: ndimage.map_coordinates(f, [ii, jj], order=1, mode="nearest").astype(np.float32)
    x, y, z = jj * cell, ii * cell, at(t["h"])
    gy, gx = np.gradient(t["h"], cell)
    nrm = np.stack([-at(gx), -at(gy), np.ones((N, N), np.float32)], -1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    tw = np.abs(nrm) ** 4
    tw /= tw.sum(-1, keepdims=True)                             # triplanar weights: faces take the side projections
    nz = gen.Noise(t["site"]["ground"]["seed"] + 200)
    k = LAYER_PX / REPEAT_M   # pixels a metre
    # projections in the order of the normal's components: x-facing faces take (y, z), y-facing (x, z), up (x, y);
    # on faces the rows follow height, so bedding runs level
    proj = [(z, y), (z, x), (y, x)]
    # anti-tiling: a second, larger and shifted repeat, mixed in by a noise mask, hides the 2 m repeat
    mix = tx.smooth_step(nz.fbm(x / 4 + 13, y / 4 + 5, 3), -0.2, 0.2).astype(np.float32)
    rows = [[((r * s + o).astype(np.int64), (c * s + o).astype(np.int64)) for r, c in proj]
            for s, o in ((k, 0), (k * 0.41, 37))]

    def sample(a):
        out, P = 0, a.shape[0]
        for set_i, m in ((0, 1 - mix), (1, mix)):
            for i, (r, c) in enumerate(rows[set_i]):
                r, c = r % P, c % P
                w = tw[..., i] * m
                out = out + a[r, c] * (w[..., None] if a.ndim == 3 else w)
        return out

    macro = 0.6 * nz.fbm(x / 9, y / 9, 3) + 0.4 * nz.fbm(x / 2.5 + 7, y / 2.5 + 3, 3)  # two large scales
    macro2 = nz.fbm(x / 6 + 31, y / 6 + 17, 3)
    convex = at(F["convex"])
    wet_f = at(t["wet"])
    bed_id = np.floor((z + 0.5 * nz.fbm(x / 5 + 3, y / 5 + 8, 2)) / 0.8).astype(np.int64) * 7 % len(ROCK_BEDS)
    lichen_a = tx.smooth_step(nz.fbm(x * 4 + 1, z * 4 + y * 4, 3), 0.5, 0.6)
    lichen_b = tx.smooth_step(nz.fbm(x * 5 + 9, z * 5 - y * 5, 3), 0.58, 0.66)
    color = np.zeros((N, N, 3), np.float32)
    rough = np.zeros((N, N), np.float32)
    height = np.zeros((N, N), np.float32)
    # height blend: a layer shows where its weight plus its texture's height wins, so grass arrives in clumps
    score = {key: at(W[key]) for key in ORDER}
    samples = {key: [sample(a) for a in maps[key]] for key in ORDER if score[key].max() > 0.002}
    best = np.max([score[key] + 0.5 * samples[key][2] * (score[key] > 0.01) for key in samples], 0)
    total = np.zeros((N, N), np.float32)
    for key, (c, r, hgt) in samples.items():
        w = np.clip(score[key] + 0.5 * hgt * (score[key] > 0.01) - best + LAYERS["blend_sharpness"], 0, None)
        c = c * (1 + TINT.get(key, 0.06) * macro[..., None])
        if key == "grass":
            # lush where water gathers, straw on dry convex ground, the second variant by large-scale noise
            dry = tx.smooth_step(np.clip(convex, -0.4, 0.4) * 5 - wet_f * 0.8 + 0.5 * macro2, 0.0, 0.6)
            c = tx.lerp(c, c * np.float32([1.15, 1.0, 0.7]), tx.smooth_step(macro, 0.0, 0.5))
            c = tx.lerp(c, c * np.float32([0.8, 1.05, 0.85]), tx.smooth_step(wet_f, 0.55, 0.85))
            c = tx.lerp(c, np.float32([0.33, 0.30, 0.17]) * (0.7 + 0.6 * hgt[..., None]), dry * 0.5)
        elif key == "soil":   # dark humus, tan clay and a reddish iron-stained soil in large patches
            c = tx.lerp(c, c * np.float32([1.35, 1.25, 1.1]), tx.smooth_step(macro2, 0.05, 0.45))
            c = tx.lerp(c, c * np.float32([1.12, 0.95, 0.85]), tx.smooth_step(-macro2, 0.25, 0.55))
        elif key == "rock":
            c = c * ROCK_BEDS[bed_id]   # bedding: each bed of rock has its own tint, so faces read as strata
            c = tx.lerp(c, np.float32([0.52, 0.54, 0.44]), lichen_a * 0.35)   # lichen: pale grey-green crusts
            c = tx.lerp(c, np.float32([0.55, 0.36, 0.16]), lichen_b * 0.3)    # and rusty orange spots
        color += c * w[..., None]
        rough += r * w
        height += hgt * w
        total += w
    color /= total[..., None]
    rough /= total
    height /= total
    # wetness darkens and smooths whatever is underneath (flow wetness and nearness to water)
    wet = np.clip(at(t["wet"]) * 0.6 + at(t["near"]) ** 2 * 0.6, 0, 1) * (1 - at(W["rock"]))
    if t["water"]:
        wet = np.maximum(wet, 1 - tx.smooth_step(at(t["haw"]), 0.0, 0.8))
    color *= (1 - 0.35 * wet)[..., None]
    rough = rough * (1 - 0.45 * wet)
    # contact shading: a soft ring where each stone and log meets the ground, as strong as the stone stands
    # above the ground there, so the buried part of an outcrop leaves no stain
    occ = np.ones((N, N), np.float32)
    ppm = N / size
    for st in stones:
        if st["kind"] == "stone":
            (sx, sy, sz), r = st["squash"], st["r"]
            reach = 1.6 * r * max(sx, sy)
            lo, hi = np.array(st["p"][:2]) - reach, np.array(st["p"][:2]) + reach
        else:
            P, r = np.array(st["pts"])[:, :2], st["r"]
            lo, hi = P.min(0) - 4 * r, P.max(0) + 4 * r
        c0, c1 = int(max((lo[0] + size / 2) * ppm, 0)), int(min((hi[0] + size / 2) * ppm + 1, N))
        r0, r1 = int(max((size / 2 - hi[1]) * ppm, 0)), int(min((size / 2 - lo[1]) * ppm + 1, N))
        if r1 <= r0 or c1 <= c0:
            continue
        yy, xx = np.mgrid[r0:r1, c0:c1]
        X, Y = (xx + 0.5) / ppm - size / 2, size / 2 - (yy + 0.5) / ppm     # texel centres, tile metres
        if st["kind"] == "stone":
            cs, sn = np.cos(st["yaw"]), np.sin(st["yaw"])
            dx, dy = X - st["p"][0], Y - st["p"][1]
            e = 1 - ((dx * cs + dy * sn) / (0.8 * r * sx)) ** 2 - ((dy * cs - dx * sn) / (0.8 * r * sy)) ** 2
            top = st["p"][2] + 0.8 * r * sz * np.sqrt(np.clip(e, 0, 1))
            stand = np.where(e > 0, np.clip(top - z[r0:r1, c0:c1], 0, None), 0)   # how far it stands up
            if stand.max() < 0.005:
                continue
            ring = ndimage.gaussian_filter(stand, max(0.35 * r * ppm, 1.0)) / stand.max()
            shade = 0.35 * min(1.0, stand.max() / (0.6 * r * sz)) * np.clip(2 * ring, 0, 1)
        else:   # a log lies on the ground along its whole length
            d = np.full(X.shape, np.inf)
            for a, b in zip(P[:-1], P[1:]):
                ab = b - a
                tt = np.clip(((X - a[0]) * ab[0] + (Y - a[1]) * ab[1]) / (ab @ ab + 1e-9), 0, 1)
                d = np.minimum(d, np.hypot(X - a[0] - tt * ab[0], Y - a[1] - tt * ab[1]))
            shade = 0.3 * (1 - tx.smooth_step(d, 0.6 * r, 3 * r))
        occ[r0:r1, c0:c1] = np.minimum(occ[r0:r1, c0:c1], 1 - shade)
    color *= occ[..., None]
    base = os.path.join(TEX, slug)
    return dict(base_tex=tx.save(base + "_basecolor.jpg", color, quality=85),
                rough_tex=tx.save(base + "_roughness.jpg",
                                  np.asarray(Image.fromarray((np.clip(rough, 0, 1) * 255).astype("uint8"))
                                             .resize((N // 2, N // 2)))[..., None].repeat(3, -1) / 255.0, quality=85),
                normal_tex=tx.save(base + "_normal.jpg", tx.normal_from_height(height * (1 - 0.6 * wet), 2.5), quality=88))


# --------------------------------------------------------------------------- stones, boulders and driftwood
STONES = {"stone_grey": 0.5, "stone_buff": 0.3, "stone_dark": 0.2}
STONES_WATER = {"stone_grey": 0.35, "stone_buff": 0.45, "stone_dark": 0.2}   # water-worn cobbles run browner


def scatter(t, W, F):
    """Places rubble by the same masks as the layers: a talus apron graded from fine stones under the face to
    boulders at its toe (big blocks roll furthest), rockfall runout beyond it, stones on ledges, cobbles in
    stream gravel and along the waterline, boulders at the foot of cut banks, outcrops on steep convex
    ground, field stones in grass and driftwood at the high-water line. Returns one dict per piece."""
    h, cell = t["h"], t["meta"]["cell"] / 100
    n = h.shape[0]
    size = cell * (n - 1)
    x0 = -size / 2
    rng = np.random.default_rng(t["site"]["ground"]["seed"] + 400)
    ss = tx.smooth_step
    slope, dist, below, reach = F["slope"], F["rock_dist_m"], F["below_rock"], F["reach_m"]
    talus_t = np.clip(dist / reach, 0, 1)
    out, grid = [], {}

    def free(px, py, r):
        gi, gj = int(np.floor(px)), int(np.floor(py))
        for a in range(gi - 3, gi + 4):
            for b in range(gj - 3, gj + 4):
                for qx, qy, qr in grid.get((a, b), ()):
                    if (px - qx) ** 2 + (py - qy) ** 2 < ((r + qr) * 0.85) ** 2:
                        return False
        return True

    ring = np.float32([[0, 0]] + [[f * np.cos(a), f * np.sin(a)] for f in (0.5, 0.85)
                                  for a in np.linspace(0, 2 * np.pi, 8, endpoint=False)])

    def under(px, py, r, sq, yaw):
        """The ring's points under a stone, taken as its ellipsoid trimmed a fifth for the facets (x, y, ground z)."""
        a, b = 0.8 * r * sq[0], 0.8 * r * sq[1]
        cs, sn = np.cos(yaw), np.sin(yaw)
        qx = px + ring[:, 0] * a * cs - ring[:, 1] * b * sn
        qy = py + ring[:, 0] * a * sn + ring[:, 1] * b * cs
        return ndimage.map_coordinates(h, [(qy - x0) / cell, (qx - x0) / cell], order=1, mode="nearest")

    def place(density, sizer, sink, mats, flat=(0.45, 0.8)):
        """Stones rest mostly on the lowest ground under them, so the downhill side stays in contact. A stone
        that would show less than an eighth of its height is left out, so nothing is placed only to be buried."""
        p = np.clip(density, 0, None) * cell * cell     # expected pieces per ground cell
        if p.sum() <= 0:
            return
        names, weights = list(mats), np.array(list(mats.values()))
        for c in rng.choice(p.size, size=rng.poisson(p.sum()), p=(p / p.sum()).ravel()):
            i, j = divmod(int(c), n)
            r = float(sizer(i, j))
            px, py = x0 + (j + rng.uniform(-0.5, 0.5)) * cell, x0 + (i + rng.uniform(-0.5, 0.5)) * cell
            lim = size / 2 - 1.2 * r
            if abs(px) > lim or abs(py) > lim or not free(px, py, r):
                continue
            sz = rng.uniform(*flat)
            sq = (rng.uniform(0.8, 1.25), rng.uniform(0.8, 1.25), sz)
            yaw = rng.uniform(0, 2 * np.pi)
            m = str(rng.choice(names, p=weights / weights.sum()))
            seed = int(rng.integers(1 << 30))
            g = under(px, py, r, sq, yaw)
            pz = 0.7 * g.min() + 0.3 * g[0] + r * sz * (1 - 2 * sink)
            top = pz + 0.8 * r * sz * np.sqrt(np.clip(1 - (ring ** 2).sum(1), 0, 1))
            if (top - g).max() < max(0.005, 0.25 * r * sz):
                continue
            out.append(dict(kind="stone", p=(px, py, pz), r=r, squash=sq, yaw=yaw, mat=m, seed=seed, foot=r))
            grid.setdefault((int(np.floor(px)), int(np.floor(py))), []).append((px, py, r))

    U = rng.uniform
    # big pieces first, so the small ones fill in around them
    place(0.05 * below * ((dist > reach) & (dist < 1.8 * reach)), lambda i, j: U(0.4, 1.1), 0.35, STONES)   # runout
    place(0.25 * W["scree"] * talus_t ** 2, lambda i, j: U(0.35, 0.85), 0.3, STONES)                         # toe
    if t["water"]:
        haw = t["haw"]
        place(0.25 * ss(slope, 18, 28) * (np.abs(haw + 0.2) < 0.7), lambda i, j: U(0.3, 0.7), 0.4, STONES_WATER)
        place(2.0 * (np.abs(haw) < 0.35), lambda i, j: U(0.05, 0.2), 0.4, STONES_WATER, flat=(0.4, 0.6))
    # outcrops: bedrock breaking through steep ground in clusters (a ridged-noise mask), mostly buried
    nzo = gen.Noise(t["site"]["ground"]["seed"] + 500)
    Yg, Xg = np.mgrid[0:n, 0:n] * cell
    cluster = ss(nzo.ridged(Xg / 6, Yg / 6, 3), 0.55, 0.75)
    place(0.12 * ss(slope, 14, 28) * cluster * (W["rock"] < 0.3) * (W["sediment"] + W["mud"] < 0.3),
          lambda i, j: U(0.4, 1.3), 0.6, STONES)
    place(6.0 * W["scree"], lambda i, j: (0.05 + 0.2 * talus_t[i, j] ** 1.5) * U(0.6, 1.4), 0.25, STONES)   # talus
    place(0.25 * (W["rock"] + W["moss"] > 0.5) * (slope < 62), lambda i, j: U(0.06, 0.2), 0.2, STONES)       # ledges
    place(1.5 * ss(W["gravel"], 0.3, 0.7), lambda i, j: U(0.04, 0.14), 0.35, STONES_WATER, flat=(0.4, 0.6))
    place(0.04 * ss(W["grass"], 0.5, 0.9) * (0.3 + cluster), lambda i, j: U(0.08, 0.3), 0.5, STONES)       # field stones

    if t["water"]:   # driftwood: a few logs and branches stranded along the high-water line
        cand = np.argwhere((t["haw"] > 0.5) & (t["haw"] < 1.3) & (slope < 25))
        gy, gx = np.gradient(h, cell)
        for _ in range(6 if len(cand) else 0):
            i, j = cand[rng.integers(len(cand))]
            along = np.arctan2(gx[i, j], -gy[i, j]) + U(-0.5, 0.5)     # roughly along the contour
            L, r = U(1.2, 3.6), U(0.05, 0.14)
            px, py = x0 + j * cell, x0 + i * cell
            ends = [(px + np.cos(along) * L / 2 * s_, py + np.sin(along) * L / 2 * s_) for s_ in (-1, 1)]
            if any(abs(e) > size / 2 - 0.3 for e in np.ravel(ends)) or not free(px, py, L / 2):
                continue
            hz = lambda q: float(ndimage.map_coordinates(h, [[(q[1] - x0) / cell], [(q[0] - x0) / cell]], order=1)[0])
            pts = [(q[0], q[1], hz(q) + r * 0.5) for q in [ends[0], ((ends[0][0] + ends[1][0]) / 2, (ends[0][1] + ends[1][1]) / 2), ends[1]]]
            mid = pts[1]
            pts[1] = (mid[0], mid[1], max(mid[2], (pts[0][2] + pts[2][2]) / 2))
            stub = (along + U(0.6, 1.1) * rng.choice([-1, 1]), U(0.3, 0.8))
            out.append(dict(kind="log", pts=pts, r=r, stub=stub, p=(px, py), foot=L / 2 * 0.5))
            grid.setdefault((int(np.floor(px)), int(np.floor(py))), []).append((px, py, L / 2))
    return out


def stone(bm, st):
    """A faceted stone: a jittered sphere sliced by a few random planes, so it breaks into flat faces and edges."""
    rng = random.Random(st["seed"])
    vs = bmesh.ops.create_icosphere(bm, subdivisions=1 if st["r"] < 0.3 else 2, radius=1.0)["verts"]
    cuts = [Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1))).normalized() for _ in range(rng.randint(3, 6))]
    offs = [rng.uniform(0.55, 0.85) for _ in cuts]
    rot = Matrix.Rotation(st["yaw"], 3, "Z")
    sx, sy, sz = st["squash"]
    r = st["r"]
    for v in vs:
        co = v.co * (1 + rng.uniform(-0.1, 0.1))
        for nrm, d in zip(cuts, offs):
            k = co.dot(nrm) - d
            if k > 0:
                co = co - nrm * k
        v.co = rot @ Vector((co.x * sx * r, co.y * sy * r, co.z * sz * r)) + Vector(st["p"])
    for f in {f for v in vs for f in v.link_faces}:
        f.material_index = _M[st["mat"]]


def driftwood(bm, st):
    path_tube(bm, st["pts"], st["r"], "wood", segs=8)
    a, L = st["stub"]
    p = Vector(st["pts"][1])
    path_tube(bm, [p, p + Vector((np.cos(a) * L, np.sin(a) * L, st["r"] * 0.3))], st["r"] * 0.45, "wood", segs=6)


# --------------------------------------------------------------------------- solid ground (diggable)
SOLID = DATA["solid"]
MAT = {m["id"]: i + 1 for i, m in enumerate(DATA["materials"])}   # material byte per row; 0 is air
UNIT = 1 / 128   # metres per step of the int8 distance, so it spans +-0.99 m around the surface
COVER = {*SOLID["cover_m"], "scree", "silt"}   # ground that shows the tile's baked texture until it's dug


def solid_floor(t):
    """The block's bottom: below_m under the tile's lowest ground, on the 25 cm grid (absolute height, m)."""
    c = SOLID["cell_m"]
    return float(np.floor((t["h"].min() - SOLID["below_m"]) / c) * c)


def bed_sequence():
    """Bedrock as beds drawn in sequence from SOLID['beds']: each bed's top (m, in bed-plane height) and rock."""
    rng = np.random.default_rng(SOLID["bed_seed"])
    rock, z, tops, rocks = SOLID["first_bed"], -60.0, [], []
    while z < 60:
        z += rng.uniform(*SOLID["beds"][rock]["thick_m"])
        tops.append(z)
        rocks.append(MAT[rock])
        nxt = SOLID["beds"][rock]["next"]
        rock = str(rng.choice(list(nxt), p=list(nxt.values())))
    return np.array(tops), np.array(rocks, np.uint8)


def solid(t, W, F):
    """The tile as solid ground on 25 cm samples, in three.js model axes (x; y up from the floor; z = -Blender y),
    arrays [z, y, x]: d, a signed distance to the surface (positive = solid; int8 in steps of UNIT, clamped), and
    m, a material byte (0 = air, else 1 + its row in DATA['materials']). Bedrock lies in beds by absolute height,
    and on rock faces the hard beds stand out as ledges while shale recedes. The surface is the generator's height
    plus those ledges; cover lies by depth below it (thinning out on steep ground), with scree and river silt
    where the layers put them. Then the site's records (tunnels) carve and line it. The outermost samples are air, so the block's sides stand
    exactly on the tile's edges. Returns (d, m)."""
    h, c, n = t["h"], SOLID["cell_m"], t["h"].shape[0]
    assert abs(t["meta"]["cell"] / 100 - c) < 1e-9, "samples sit on the heightmap's vertices"
    floor, ch, seed, ss = solid_floor(t), SOLID["chunk"], t["site"]["ground"]["seed"], tx.smooth_step
    ny = int(np.ceil((h.max() + 1.0 - floor) / c / ch)) * ch + 1   # whole chunks, at least 1 m of air on top
    z = floor + np.arange(ny) * c                                   # absolute height of each layer
    H = np.flipud(h)                                                # [z, x]
    gz, gx = np.gradient(H, c)
    depth = (H[:, None, :] - z[None, :, None]) / np.sqrt(1 + gx ** 2 + gz ** 2)[:, None, :]
    Xn, Yn = np.arange(n) * c, (n - 1 - np.arange(n)) * c          # the mesh's noise coordinates (j, i) * cell
    Xm, Ym = np.meshgrid(Xn, Yn)
    nw = gen.Noise(seed + 600)
    tops, rocks = bed_sequence()   # bedrock: beds by absolute height, dipping a little and rolling gently
    plane = z[None, :, None] - (SOLID["dip"][0] * (Xm - 16) + SOLID["dip"][1] * (Ym - 16)
                                - SOLID["undulation_m"] * nw.fbm(Xm / 10, Ym / 10, 2))[:, None, :]
    m = rocks[np.clip(np.searchsorted(tops, plane), 0, len(tops) - 1)]
    # rock faces weather by bed: hard beds stand out as ledges, shale recedes, plus some knobbly relief
    rockw = np.flipud(ndimage.gaussian_filter(W["rock"], 0.7))
    iz, ix = np.nonzero(rockw > 0.01)
    if len(iz):
        X, Y, Z = Xn[ix][:, None], Yn[iz][:, None], z[None, :]
        push = np.zeros((len(iz), len(z)))
        for rock, out_m in SOLID["ledges_m"].items():
            push = np.where(m[iz, :, ix] == MAT[rock], out_m, push)
        push += 0.15 * gen.Noise(seed + 300).ridged(X / 1.5, Y / 1.5 + Z / 1.5, 3)
        depth[iz, :, ix] += push * rockw[iz, ix][:, None]
    d = depth
    # cover by depth below the surface the player sees, thinning out on steep ground
    thin = 1 - ss(np.flipud(F["slope"]), *SOLID["thin_deg"])
    for k, (key, t_m) in reversed(list(enumerate(SOLID["cover_m"].items()))):   # deepest first
        wob = 1 + SOLID["wobble"] * np.clip(nw.fbm(Xm / 6 + 7 * k, Ym / 6 + 3 * k, 2), -1, 1)
        m = np.where(d < (t_m * thin * wob)[:, None, :], MAT[key], m)
    for key, w in (("silt", W["sediment"] + W["mud"]), ("scree", W["scree"])):
        lo, hi = (0.3, 0.7) if key == "silt" else (0.25, 0.6)
        m = np.where(d < (SOLID[key + "_m"] * ss(np.flipud(w), lo, hi))[:, None, :], MAT[key], m)
    # records: a tube carves its bore, then puts its lining and track bed back in
    X3, Y3, Z3 = (Xm - 16)[:, None, :], (Ym - 16)[:, None, :], z[None, :, None]   # Blender metres
    for r in t["site"].get("records", []):
        assert r["kind"] == "tube", r
        a, b = np.array(r["a"]) / 100, np.array(r["b"]) / 100
        L = np.linalg.norm(b - a)
        ax = (b - a) / L
        P = (X3 - a[0], Y3 - a[1], Z3 - a[2])
        s = P[0] * ax[0] + P[1] * ax[1] + P[2] * ax[2]
        rho = np.sqrt(sum((P[k] - s * ax[k]) ** 2 for k in range(3)))
        r_out, r_in = r["bore"] / 200, r["bore"] / 200 - r["lining"] / 100
        ring = np.minimum(rho - r_in, r_out - rho)
        slab = np.minimum(a[2] + s * ax[2] - r_in + r["bed"] / 100 - Z3, r_in + 0.02 - rho)
        struct = np.maximum(ring, slab)
        on = (s >= 0) & (s <= L)
        d = np.where(on, np.maximum(np.minimum(d, rho - r_out), struct), d)
        m = np.where(on & (struct > -c / 2) & (rho < r_out + c), MAT[r["material"]], m)
    q = np.clip(np.round(d / UNIT), -127, 127)
    q = np.where(d > 0, np.maximum(q, 1), np.minimum(q, 0)).astype(np.int8)   # the sign is what's solid
    for edge in (np.s_[0], np.s_[-1], np.s_[:, -1], np.s_[:, :, 0], np.s_[:, :, -1]):   # sides and top: air
        q[edge] = np.minimum(q[edge], 0)
    return q, np.where(q > 0, m, 0).astype(np.uint8)


def solid_textures(out):
    """A tiling 2 m texture (base colour and normal, 256 px) per material row, written to the kit's textures/."""
    n, ss, P = tx.noise, tx.smooth_step, 256
    N = lambda seed, beta, stretch=(1.0, 1.0): n(seed, beta, stretch, size=P)
    grain, blot, lam, fine = N(501, 0.5), N(502, 2.4), N(503, 1.6, (1.0, 0.08)), N(504, 1.0, (1.0, 0.15))
    clast = ss(N(505, 1.1), 0.56, 0.68)                     # stones in a finer matrix
    clast_col = tx.lerp((0.30, 0.28, 0.26), (0.64, 0.60, 0.53), N(506, 1.4))
    joints = ss(1 - N(507, 1.3, (0.12, 1.0)), 0.86, 0.93)   # near-vertical cracks in rock
    g = (0.88 + 0.24 * grain)[..., None]
    T = {
        "topsoil": (tx.lerp((0.21, 0.155, 0.105), (0.115, 0.085, 0.06), blot) * g, grain * 0.7 + blot * 0.3, 0.95),
        "clay": (tx.lerp(tx.lerp(tx.lerp((0.50, 0.37, 0.26), (0.41, 0.30, 0.21), blot), (0.47, 0.45, 0.40),
                                 ss(N(508, 2.0), 0.6, 0.8) * 0.45), (0.58, 0.36, 0.18), ss(N(509, 1.5), 0.66, 0.8) * 0.35)
                 * (0.94 + 0.12 * grain)[..., None], blot * 0.6 + grain * 0.4, 0.9),
        "weathered": (tx.lerp(tx.lerp((0.53, 0.46, 0.36), (0.44, 0.38, 0.29), blot) * g, clast_col, clast * 0.9),
                      0.3 * grain + 0.7 * clast, 0.9),
        "scree": (tx.lerp((0.20, 0.19, 0.17), clast_col * 1.05, ss(N(510, 0.9), 0.4, 0.55)) * g,
                  ss(N(510, 0.9), 0.4, 0.55) * 0.8 + grain * 0.2, 0.85),
        "silt": (tx.lerp((0.39, 0.35, 0.28), (0.26, 0.235, 0.19), fine) * (0.95 + 0.1 * grain)[..., None],
                 fine * 0.7 + grain * 0.3, 0.75),
        "limestone": (tx.lerp(np.float32([0.43, 0.41, 0.37]) * (0.86 + 0.1 * lam + 0.06 * grain)[..., None],
                              (0.20, 0.19, 0.17), joints * 0.8), lam * 0.5 + grain * 0.2 - joints * 0.5 + 0.3, 0.8),
        "shale": (np.float32([0.25, 0.235, 0.225]) * (0.8 + 0.2 * fine + 0.08 * grain)[..., None],
                  fine * 0.8 + grain * 0.2, 0.75),
        "sandstone": (tx.lerp((0.55, 0.46, 0.33), (0.46, 0.37, 0.26), ss(N(511, 1.8, (1.0, 0.3)), 0.4, 0.7) * 0.5)
                      * (0.9 + 0.08 * lam + 0.08 * grain)[..., None], lam * 0.4 + grain * 0.6, 0.85),
        "concrete": (np.float32([0.42, 0.42, 0.41]) * (0.92 + 0.05 * grain + 0.06 * blot)[..., None],
                     grain * 0.5 + blot * 0.2, 0.85),
    }
    os.makedirs(os.path.join(out, "textures"), exist_ok=True)
    rows = []
    for row in DATA["materials"]:
        color, height, rough = T[row["id"]]
        base, nrm = f"textures/solid_{row['id']}_basecolor.jpg", f"textures/solid_{row['id']}_normal.jpg"
        tx.save(os.path.join(out, base), color, quality=85)
        tx.save(os.path.join(out, nrm), tx.normal_from_height(height, 1.2), quality=85)
        rows.append({"id": row["id"], "label": row["label"], "name": f"terrain_{row['id']}", "map": base,
                     "normalMap": nrm, "roughness": rough, "cover": row["id"] in COVER})
    return rows


# --------------------------------------------------------------------------- mesh
def tile_builder(slug, t, W, pieces):
    h, cell = t["h"], t["meta"]["cell"] / 100
    n = h.shape[0]
    size = cell * (n - 1)
    floor = solid_floor(t)   # the skirt reaches the solid block's floor, so the pivot is its bottom
    seed = t["site"]["ground"]["seed"]

    # rock faces get ledges: the face is pushed out and back along its horizontal normal by level bedding
    # planes (a sawtooth in height, warped by noise) plus knobbly noise, so it reads as rock, not steep ground
    gy, gx = np.gradient(ndimage.gaussian_filter(h, 1.5), cell)
    hn = np.hypot(gx, gy) + 1e-6
    nzz = gen.Noise(seed + 300)
    Yg, Xg = np.mgrid[0:n, 0:n] * cell
    bed = (h + 0.35 * nzz.fbm(Xg / 4, Yg / 4, 2)) / 1.1
    ledge = 0.35 * (bed - np.floor(bed)) + 0.25 * nzz.ridged(Xg / 1.5, Yg / 1.5 + h / 1.5, 3)
    push = ledge * ndimage.gaussian_filter(W["rock"], 0.7) * (np.arange(n)[None, :] % (n - 1) > 0) * (np.arange(n)[:, None] % (n - 1) > 0)
    dx, dy = -gx / hn * push, -gy / hn * push

    def build(bm):
        uv = bm.loops.layers.uv.new("UVMap")
        x0 = -size / 2
        V = [[bm.verts.new((x0 + j * cell + dx[i, j], x0 + i * cell + dy[i, j], h[i, j])) for j in range(n)] for i in range(n)]
        for i in range(n - 1):
            for j in range(n - 1):
                f = bm.faces.new((V[i][j], V[i][j + 1], V[i + 1][j + 1], V[i + 1][j]))
                f.material_index = _M[slug]
                for lp, (a, b) in zip(f.loops, ((j, i), (j + 1, i), (j + 1, i + 1), (j, i + 1))):
                    lp[uv].uv = (a / (n - 1), b / (n - 1))
        # sides: the ground's edge down to a flat base, in layered subsoil
        ring = [V[0][j] for j in range(n)] + [V[i][n - 1] for i in range(1, n)] + \
               [V[n - 1][j] for j in range(n - 2, -1, -1)] + [V[i][0] for i in range(n - 2, 0, -1)]
        low = [bm.verts.new((v.co.x, v.co.y, floor)) for v in ring]
        run_m = 0.0
        for k in range(len(ring)):
            a, b, la, lb = ring[k], ring[(k + 1) % len(ring)], low[k], low[(k + 1) % len(ring)]
            f = bm.faces.new((a, la, lb, b))
            f.material_index = _M["strata"]
            seg = (b.co.xy - a.co.xy).length
            for lp, (u, v) in zip(f.loops, ((run_m, a.co.z), (run_m, floor), (run_m + seg, floor), (run_m + seg, b.co.z))):
                lp[uv].uv = (u / REPEAT_M, v / REPEAT_M)
            run_m += seg
        f = bm.faces.new(list(reversed(low)))
        f.material_index = _M["strata"]
        for lp in f.loops:
            lp[uv].uv = (lp.vert.co.x / REPEAT_M, lp.vert.co.y / REPEAT_M)
        # water: one flat sheet at each water level, inside the tile
        for level in sorted(set(t["water"])):
            e = size / 2 - 0.02
            ws = [bm.verts.new((sx * e, sy * e, level)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            f = bm.faces.new(ws)
            f.material_index = _M["water"]
            for lp in f.loops:
                lp[uv].uv = (lp.vert.co.x / size + 0.5, lp.vert.co.y / size + 0.5)
        # rubble and driftwood, textured by a box projection one tile a metre
        for st in pieces:
            (stone if st["kind"] == "stone" else driftwood)(bm, st)
        boxed = {_M[k] for k in (*STONES, "wood")}
        for f in bm.faces:
            if f.material_index in boxed:
                ax = max(range(3), key=lambda a: abs(f.normal[a]))
                for lp in f.loops:
                    c = lp.vert.co
                    lp[uv].uv = [(c.y, c.z), (c.x, c.z), (c.x, c.y)][ax]
    return build


# --------------------------------------------------------------------------- kit
LOOKS = [
    {"id": "dry", "label": "Dry", "materials": {}},
    {"id": "rain", "label": "After rain", "materials": {
        "terrain_hillside": {"roughness": 0.45, "envMapIntensity": 1.5},
        "terrain_riverbank": {"roughness": 0.45, "envMapIntensity": 1.5},
        "terrain_cliff": {"roughness": 0.45, "envMapIntensity": 1.5},
        "terrain_stone_*": {"roughness": 0.35, "envMapIntensity": 1.6},
        "terrain_wood": {"roughness": 0.5},
        "terrain_water": {"opacity": 0.8, "envMapIntensity": 2}}},
]


def main():
    tiles = run_generator()
    maps = layer_maps()
    out = os.path.join(ROOT, "site", "kit", "terrain")
    materials, parts, about = {}, [], {}
    for slug, t in tiles.items():
        W, F = layer_weights(t)
        pieces = scatter(t, W, F)
        materials[slug] = mat((1, 1, 1), rough=1.0, **bake(slug, t, W, F, maps, pieces))
        d, m = solid(t, W, F)
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, slug + ".vol"), "wb") as f:   # zlib: the int8 distances, then the materials
            f.write(zlib.compress(d.tobytes() + m.tobytes(), 9))
        volume = {"file": slug + ".vol", "dims": [d.shape[2], d.shape[1], d.shape[0]],
                  "origin": [-TILE["size_m"] / 2, 0, -TILE["size_m"] / 2], "top": f"terrain_{slug}",
                  "replaces": [f"terrain_{slug}", "terrain_strata"],   # the glTF's ground, which the volume stands in for
                  "loose": [f"terrain_{k}" for k in (*STONES, "wood")]}   # rubble that falls when its ground is dug
        parts.append((slug, t["site"]["label"], "ground", tile_builder(slug, t, W, pieces),
                      {"bevel": 0, "uv": "own", "manifest": {"volume": volume}}))
        slope = F["slope"]
        about[slug] = {"layers_pct": {k: round(float(W[k].mean()) * 100, 1) for k in ORDER},
                       "relief_m": round(float(t["h"].max() - t["h"].min()), 2),
                       "max_slope_deg": round(float(slope.max()), 1),
                       "water_level_m": t["water"][0] if t["water"] else None,
                       "stones": sum(p["kind"] == "stone" for p in pieces), "logs": sum(p["kind"] == "log" for p in pieces),
                       "solid_pct": {k: round(float((m == i).sum()) / max(int((m > 0).sum()), 1) * 100, 1)
                                     for k, i in MAT.items() if (m == i).any()}}
    beds, grain = tx.noise(81, 2.0, stretch=(1.0, 0.05)), tx.noise(82, 0.5)   # subsoil in level beds
    strata = tx._write(TEX, "strata", tx.lerp((0.33, 0.25, 0.17), (0.16, 0.12, 0.09), beds) * (0.85 + 0.3 * grain[..., None]),
                       0.92 + 0.0 * grain, beds * 0.5 + grain * 0.5, 2.0)
    materials["strata"] = mat((1, 1, 1), rough=1.0, **strata)
    c, r, hgt = maps["rock"]
    shared = dict(rough_tex=tx.save(os.path.join(TEX, "stone_roughness.jpg"), np.stack([r] * 3, -1)),
                  normal_tex=tx.save(os.path.join(TEX, "stone_normal.jpg"), tx.normal_from_height(hgt, 2.0)))
    for name, tint in (("stone_grey", (1.0, 1.0, 1.0)), ("stone_buff", (1.2, 1.05, 0.82)), ("stone_dark", (0.78, 0.76, 0.74))):
        materials[name] = mat((1, 1, 1), rough=1.0, base_tex=tx.save(os.path.join(TEX, f"{name}_basecolor.jpg"),
                                                                     np.asarray(c) * np.float32(tint)), **shared)
    fib, knot = tx.noise(91, 1.2, stretch=(1.0, 0.04)), tx.noise(92, 2.4)   # weathered, silvered driftwood
    wood = tx._write(TEX, "wood", tx.lerp((0.46, 0.43, 0.38), (0.22, 0.19, 0.16), fib * 0.7 + knot * 0.3),
                     0.85 + 0.1 * fib, fib, 2.5)
    materials["wood"] = mat((1, 1, 1), rough=1.0, **wood)
    materials["water"] = mat((0.02, 0.045, 0.04), rough=0.04, alpha=0.7)
    solid_info = {"about": "Diggable solid ground: each part's volume file is zlib of int8 signed distances "
                           "(positive = solid, in steps of unit metres) then material bytes (0 = air, else 1 + the "
                           "row in materials), on samples `cell` metres apart in three.js model axes, x fastest, then "
                           "y, then z; chunks of `chunk` cells. See tools/data/terrain.json.",
                  "cell": SOLID["cell_m"], "chunk": SOLID["chunk"], "unit": UNIT, "repeat_m": REPEAT_M,
                  "materials": solid_textures(out)}
    extra = {"looks": LOOKS, "source": "tools/data/terrain.json through tools/generate_ground.py (DESIGN.md section 11)",
             "tile_m": TILE["size_m"], "solid": solid_info, "tiles": about}
    run("terrain", "Terrain (ground tiles)", materials, parts, extra=extra, fmt="gltf", recenter=True)
    for slug, a in about.items():
        print(slug, a)


if __name__ == "__main__":
    main()
