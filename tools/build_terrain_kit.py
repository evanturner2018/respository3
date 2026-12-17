"""Build the terrain kit with Blender's Python module (pip install bpy, fastscapelib==0.3.0, scipy).

Run:  python3 tools/build_terrain_kit.py            (--no-thumbs to skip renders, --only <part> ... for some)
Writes site/kit/terrain/: <tile>.gltf + .bin per tile, baked ground textures in textures/, thumbs/ and kit.json.

Each tile is ImmSim's own ground (DESIGN.md section 11): tools/data/terrain.json holds the ground intent in the
generator's format and tools/generate_ground.py (a copy of the project's offline generator) turns it into the
heightmap and masks Unreal reads: height, height above water, flow wetness, deposition and nearness to water.
This script meshes the height and bakes M_Ground's layers (sediment, mud, soil, grass, rock, scree) into one
texture per tile from those masks, so the phone shows what the ground material would do. The viewer has no
physics and no landscape material: final looks are judged in Unreal.
"""
import json
import os
import random
import sys
import tempfile

import numpy as np
from PIL import Image
from scipy import ndimage

import generate_ground as gen
import textures as tx
from kitlib import Vector, lump, mat, run, _M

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
    L["mud"] = (tx.lerp((0.17, 0.13, 0.09), (0.08, 0.06, 0.045), sl) * (0.9 + 0.2 * grain[..., None]),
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
    return {k: tuple(_small(a, int(LAYER_PX * REPEAT.get(k, REPEAT_M) / REPEAT_M)) for a in v) for k, v in L.items()}


ORDER = ["sediment", "mud", "soil", "grass", "rock", "scree"]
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
    else:
        boggy = ss(t["wet"] + 0.15 * wobble, 0.82, 0.95)          # wettest hollows go to mud
        bare = ss(t["dep"] + 0.2 * wobble, 0.45, 0.75) * (1 - boggy)  # gully floors where water gathers
        W["mud"], W["soil"], W["grass"] = boggy, bare, 1 - boggy - bare
    # grass can't hold steep ground: it gives way to soil
    steep = ss(slope, LAYERS["grass_max_deg"] - 8, LAYERS["grass_max_deg"])
    W["soil"] += W["grass"] * steep
    W["grass"] *= 1 - steep
    # rock on steep faces, then scree below them (the talus apron)
    rock = ss(slope + 4 * wobble, LAYERS["rock_from_deg"], LAYERS["rock_full_deg"])
    lift = 1 - ss(t["haw"], LAYERS["sediment_below_m"], LAYERS["mud_below_m"]) if t["water"] else 0 * h
    rock *= 1 - lift
    hard = rock > 0.5
    scree = 0 * h
    if hard.any():
        dist, (ri, rj) = ndimage.distance_transform_edt(~hard, return_indices=True)
        below = h < h[ri, rj] - 0.2
        reach = LAYERS["scree_reach_m"] * (0.75 + 0.5 * (0.5 + 0.5 * wobble))
        scree = (1 - ss(dist * cell, 0.3 * reach, reach)) * below * (1 - ss(slope, LAYERS["scree_max_deg"] - 6,
                                                                              LAYERS["scree_max_deg"]))
        scree *= 1 - (lift if t["water"] else 0)
    for k in ("sediment", "mud", "soil", "grass"):
        W[k] *= (1 - rock) * (1 - scree)
    W["rock"], W["scree"] = rock * (1 - scree), scree
    tot = sum(np.clip(W[k], 0, None) for k in ORDER) + 1e-6
    return {k: np.clip(W[k], 0, None) / tot for k in ORDER}, slope


# --------------------------------------------------------------------------- bake
def bake(slug, t, W, maps):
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
        if key == "grass":   # the second grass variant, mixed by the large-scale noise
            c = tx.lerp(c, c * np.float32([1.15, 1.0, 0.7]), tx.smooth_step(macro, 0.0, 0.5))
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
    base = os.path.join(TEX, slug)
    return dict(base_tex=tx.save(base + "_basecolor.jpg", color, quality=85),
                rough_tex=tx.save(base + "_roughness.jpg",
                                  np.asarray(Image.fromarray((np.clip(rough, 0, 1) * 255).astype("uint8"))
                                             .resize((N // 2, N // 2)))[..., None].repeat(3, -1) / 255.0, quality=85),
                normal_tex=tx.save(base + "_normal.jpg", tx.normal_from_height(height * (1 - 0.6 * wet), 2.5), quality=88))


# --------------------------------------------------------------------------- mesh
def tile_builder(slug, t, W):
    h, cell = t["h"], t["meta"]["cell"] / 100
    n = h.shape[0]
    size = cell * (n - 1)
    floor = h.min() - TILE["base_depth_m"]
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
        # boulders and scree stones on the talus, each sunk a third into the ground
        rng = random.Random(seed)
        scree, rock = W["scree"], W["rock"]
        cand = np.argwhere((scree > 0.5) | (rock > 0.6))
        count = int(min(len(cand), (scree > 0.5).sum() * 0.02 + (rock > 0.6).sum() * 0.004))
        for _ in range(count):
            i, j = cand[rng.randrange(len(cand))]
            on_face = rock[i, j] > 0.6
            r = rng.uniform(0.12, 0.35) if on_face else rng.choice([rng.uniform(0.08, 0.2)] * 3 + [rng.uniform(0.3, 0.9)])
            lim = size / 2 - 1.3 * r
            px = min(max(x0 + (j + rng.uniform(-0.5, 0.5)) * cell, -lim), lim)
            py = min(max(x0 + (i + rng.uniform(-0.5, 0.5)) * cell, -lim), lim)
            zz = h[max(i - 1, 0):i + 2, max(j - 1, 0):j + 2].min()
            vs = lump(bm, r, (px, py, zz + r * 0.35), "boulder",
                      squash=(rng.uniform(0.8, 1.3), rng.uniform(0.8, 1.3), rng.uniform(0.45, 0.75)),
                      rough=0.22, seed=rng.randrange(10 ** 6), subdiv=1 if r < 0.25 else 2)
            for f in {f for v in vs for f in v.link_faces}:
                nrm = f.normal
                ax = max(range(3), key=lambda a: abs(nrm[a]))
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
        "terrain_boulder": {"roughness": 0.35, "envMapIntensity": 1.6},
        "terrain_water": {"opacity": 0.8, "envMapIntensity": 2}}},
]


def main():
    tiles = run_generator()
    maps = layer_maps()
    materials, parts, about = {}, [], {}
    for slug, t in tiles.items():
        W, slope = layer_weights(t)
        materials[slug] = mat((1, 1, 1), rough=1.0, **bake(slug, t, W, maps))
        parts.append((slug, t["site"]["label"], "ground", tile_builder(slug, t, W), {"bevel": 0, "uv": "own"}))
        about[slug] = {"layers_pct": {k: round(float(W[k].mean()) * 100, 1) for k in ORDER},
                       "relief_m": round(float(t["h"].max() - t["h"].min()), 2),
                       "max_slope_deg": round(float(slope.max()), 1),
                       "water_level_m": t["water"][0] if t["water"] else None}
    beds, grain = tx.noise(81, 2.0, stretch=(1.0, 0.05)), tx.noise(82, 0.5)   # subsoil in level beds
    strata = tx._write(TEX, "strata", tx.lerp((0.33, 0.25, 0.17), (0.16, 0.12, 0.09), beds) * (0.85 + 0.3 * grain[..., None]),
                       0.92 + 0.0 * grain, beds * 0.5 + grain * 0.5, 2.0)
    materials["strata"] = mat((1, 1, 1), rough=1.0, **strata)
    c, r, hgt = maps["rock"]
    rock_tex = dict(base_tex=tx.save(os.path.join(TEX, "boulder_basecolor.jpg"), np.asarray(c)),
                    rough_tex=tx.save(os.path.join(TEX, "boulder_roughness.jpg"), np.stack([r] * 3, -1)),
                    normal_tex=tx.save(os.path.join(TEX, "boulder_normal.jpg"), tx.normal_from_height(hgt, 2.0)))
    materials["boulder"] = mat((1, 1, 1), rough=1.0, **rock_tex)
    materials["water"] = mat((0.02, 0.045, 0.04), rough=0.04, alpha=0.7)
    extra = {"looks": LOOKS, "source": "tools/data/terrain.json through tools/generate_ground.py (DESIGN.md section 11)",
             "tile_m": TILE["size_m"], "tiles": about}
    run("terrain", "Terrain (ground tiles)", materials, parts, extra=extra, fmt="gltf", recenter=True)
    for slug, a in about.items():
        print(slug, a)


if __name__ == "__main__":
    main()
