"""Procedural, seamlessly tiling grime textures for kits (numpy + Pillow).

Everything is built from periodic noise (filtered in the frequency domain), so every map tiles
without seams. Each `make_*` writes base colour, roughness and normal maps and returns their paths.
"""
import math
import os

import numpy as np
from PIL import Image

SIZE = 512


def noise(seed, beta=2.0, stretch=(1.0, 1.0), size=SIZE):
    """Tiling fractal noise in 0..1. beta: higher = smoother. stretch: (x, y) frequency scale; a small x
    value gives vertical streaks (drips, rain stains), a small y value horizontal ones (brushing)."""
    rng = np.random.default_rng(seed)
    f = np.fft.fft2(rng.standard_normal((size, size)))
    fy = np.fft.fftfreq(size)[:, None] * stretch[1]
    fx = np.fft.fftfreq(size)[None, :] * stretch[0]
    r = np.sqrt(fx * fx + fy * fy)
    r[0, 0] = 1
    out = np.real(np.fft.ifft2(f / r ** (beta / 2)))
    out -= out.min()
    return out / out.max()


def smooth_step(x, lo, hi):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def normal_from_height(h, strength=2.0):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * strength
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * strength
    n = np.stack([-dx, dy, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n * 0.5 + 0.5


def save(path, arr, quality=88):
    img = Image.fromarray((np.clip(arr, 0, 1) * 255).astype("uint8"))
    if path.endswith(".jpg"):
        img.convert("RGB").save(path, quality=quality)
    else:
        img.save(path)
    return path


def lerp(a, b, t):
    t = t[..., None] if np.ndim(t) == 2 else t
    return np.asarray(a) * (1 - t) + np.asarray(b) * t


def _write(out, name, color, rough, height, nstrength):
    base = os.path.join(out, name)
    return dict(base_tex=save(base + "_basecolor.jpg", color),
                rough_tex=save(base + "_roughness.jpg", np.stack([rough] * 3, -1)),
                normal_tex=save(base + "_normal.jpg", normal_from_height(height, nstrength), quality=92))


def make_concrete(out, name="concrete", tint=(0.42, 0.41, 0.40), seed=1):
    blotch = noise(seed, 2.6)
    grain = noise(seed + 1, 0.6)
    streak = noise(seed + 2, 2.2, stretch=(0.08, 1.0))  # vertical rain/grime streaks
    dirt = smooth_step(streak, 0.45, 0.85) * 0.55 + smooth_step(blotch, 0.55, 0.9) * 0.35
    color = lerp(tint, (0.10, 0.09, 0.085), dirt) * (0.85 + 0.25 * grain[..., None])
    rough = 0.88 - 0.25 * smooth_step(streak, 0.6, 0.95) + 0.06 * (grain - 0.5)
    return _write(out, name, color, rough, grain * 0.6 + blotch * 0.4, 1.6)


def make_ground(out, name="ground", seed=11):
    grain = noise(seed, 0.4)
    blotch = noise(seed + 1, 2.8)
    wet = smooth_step(noise(seed + 2, 3.0), 0.62, 0.75)  # puddle-ish damp patches
    color = lerp((0.16, 0.16, 0.17), (0.05, 0.05, 0.055), blotch * 0.7 + wet * 0.3) * (0.85 + 0.3 * grain[..., None])
    rough = np.clip(0.85 - 0.7 * wet + 0.08 * (grain - 0.5), 0.05, 1)
    return _write(out, name, color, rough, grain, 2.2)


def make_paint(out, name, paint, seed):
    wear = noise(seed, 2.4)
    chips = noise(seed + 1, 1.2)
    grime = noise(seed + 2, 2.0, stretch=(0.12, 1.0))
    bare = smooth_step(wear * 0.7 + chips * 0.3, 0.68, 0.74)        # paint worn through to metal
    rust = smooth_step(wear * 0.6 + chips * 0.4, 0.74, 0.82)        # and rusting where it's worst
    paint_c = np.asarray(paint) * (0.85 + 0.25 * noise(seed + 3, 1.6)[..., None])
    color = lerp(paint_c, (0.30, 0.31, 0.32), bare)
    color = lerp(color, (0.36, 0.16, 0.06), rust)
    color = lerp(color, (0.08, 0.07, 0.06), smooth_step(grime, 0.55, 0.95) * 0.5)
    rough = 0.55 - 0.2 * bare + 0.35 * rust
    return _write(out, name, color, rough, chips * 0.3 - bare * 0.4 + rust * 0.5, 1.4)


def make_rust(out, name="rust", seed=21):
    a, b, c = noise(seed, 2.2), noise(seed + 1, 0.9), noise(seed + 2, 2.6)
    color = lerp((0.42, 0.20, 0.08), (0.18, 0.08, 0.04), a)
    color = lerp(color, (0.22, 0.22, 0.23), smooth_step(c, 0.7, 0.85))  # patches of bare steel
    color *= 0.85 + 0.3 * b[..., None]
    rough = 0.75 + 0.2 * b - 0.4 * smooth_step(c, 0.7, 0.85)
    return _write(out, name, color, rough, b * 0.7 + a * 0.3, 2.4)


def make_metal(out, name="metal", seed=31):
    brushed = noise(seed, 1.6, stretch=(1.0, 0.05))  # horizontal brushing
    grime = noise(seed + 1, 2.5)
    color = lerp((0.30, 0.31, 0.33), (0.10, 0.10, 0.10), smooth_step(grime, 0.55, 0.9) * 0.7) * (0.92 + 0.16 * brushed[..., None])
    rough = 0.32 + 0.25 * smooth_step(grime, 0.5, 0.9) + 0.08 * brushed
    return _write(out, name, color, rough, brushed * 0.3, 0.8)


def make_brick(out, name, tints, seed=41):
    """Porous fired clay, one tile per 0.5 m (about 1 mm a pixel): firing blotches, sand specks and pits.
    One roughness and normal map shared by every tint; returns one material dict per tint."""
    blotch = noise(seed, 2.8)
    grain = noise(seed + 1, 0.5)
    pits = smooth_step(1 - noise(seed + 2, 0.2), 0.86, 0.95)      # small dark pores
    sand = smooth_step(noise(seed + 3, 0.3), 0.88, 0.97)          # pale sand and grog specks
    height = grain * 0.5 + blotch * 0.2 - pits * 0.9
    rough = np.clip(0.82 + 0.1 * pits - 0.06 * blotch + 0.05 * (grain - 0.5), 0, 1)
    base = os.path.join(out, name)
    shared = dict(rough_tex=save(base + "_roughness.jpg", np.stack([rough] * 3, -1)),
                  normal_tex=save(base + "_normal.jpg", normal_from_height(height, 3.0), quality=92))
    mats = []
    for i, tint in enumerate(tints):
        b2 = noise(seed + 10 + i, 2.6)
        color = np.asarray(tint) * (0.82 + 0.3 * b2[..., None]) * (0.9 + 0.2 * grain[..., None])
        color = lerp(color, (0.12, 0.06, 0.04), pits * 0.7)
        color = lerp(color, (0.78, 0.66, 0.52), sand * 0.6)
        mats.append(dict(base_tex=save(f"{base}_{'abcdefgh'[i]}_basecolor.jpg", color), **shared))
    return mats


def make_mortar(out, name="mortar", tint=(0.52, 0.50, 0.46), seed=51):
    """Sandy lime mortar: grains of sand in a pale binder, a little grime."""
    grain = noise(seed, 0.3)
    sand = smooth_step(grain, 0.6, 0.8)
    blotch = noise(seed + 1, 2.4)
    color = np.asarray(tint) * (0.8 + 0.25 * grain[..., None]) * (0.85 + 0.2 * blotch[..., None])
    color = lerp(color, (0.48, 0.42, 0.34), sand * 0.5)
    rough = np.clip(0.93 + 0.05 * (grain - 0.5), 0, 1)
    return _write(out, name, color, rough, grain, 2.6)


# --------------------------------------------------------------------------- patterned surfaces (café corner)
def _grid(size=SIZE):
    y, x = np.mgrid[0:size, 0:size].astype(np.float64) + 0.5
    return x / size, y / size


def make_hex_mosaic(out, name="hex", seed=61, accent_every=7):
    """1 in (25.4 mm flat to flat) unglazed hex mosaic, white with a lattice of black accent tiles, grimy grout.
    One tile of the texture spans 12 sides across (8 columns) and 7 rows: about 176 mm, so map it at cube=0.176.
    (7 rows of sqrt(3) against 12 sides is 1% off square; nobody sees it.)"""
    u, v = _grid()
    s = 1.0 / 12.0                     # hex side in texture units across
    x, y = u, v * (7 * math.sqrt(3) * s)
    q = (2.0 / 3.0 * x) / s
    r = (-1.0 / 3.0 * x + math.sqrt(3) / 3.0 * y) / s
    cx, cz = q, r
    cy = -cx - cz
    rx, ry, rz = np.round(cx), np.round(cy), np.round(cz)
    dx, dy, dz = abs(rx - cx), abs(ry - cy), abs(rz - cz)
    fix_x = (dx > dy) & (dx > dz)
    fix_y = ~fix_x & (dy > dz)
    rx = np.where(fix_x, -ry - rz, rx)
    ry = np.where(fix_y, -rx - rz, ry)
    rz = np.where(~fix_x & ~fix_y, -rx - ry, rz)
    hx = 1.5 * s * rx
    hy = math.sqrt(3) * s * (rz + rx / 2.0)
    ox, oy = x - hx, y - hy
    c30 = math.cos(math.radians(30))
    d = np.maximum(abs(oy), np.maximum(abs(ox * c30 + oy * 0.5), abs(ox * c30 - oy * 0.5)))
    inner = math.sqrt(3) / 2 * s
    grout = smooth_step(d, inner - 0.07 * s, inner - 0.02 * s)       # 0 on the tile face, 1 in the joint
    qi, ri = np.mod(rx, 8).astype(int), np.mod(rz, 7).astype(int)
    rng = np.random.default_rng(seed)
    tint = rng.uniform(0.95, 1.0, (8, 7))[qi, ri]
    accent = ((qi * 3 + ri * 2) % accent_every) == 0
    dirt = noise(seed + 1, 2.4)
    face = np.where(accent[..., None], np.array([0.06, 0.065, 0.07]), np.array([0.86, 0.85, 0.80]) * tint[..., None])
    face = lerp(face, (0.55, 0.52, 0.47), smooth_step(dirt, 0.6, 0.95) * 0.35)
    color = lerp(face, (0.30, 0.28, 0.25), grout)
    rough = 0.55 + 0.35 * grout + 0.05 * dirt
    height = (1 - grout) * 0.8 + 0.1 * dirt
    return _write(out, name, color, rough, height, 3.0)


def make_tin_ceiling(out, name="tin", seed=71, paint=(0.86, 0.84, 0.76)):
    """Pressed-steel ceiling plate, 24 in (610 mm) square with a 12 in repeat: beaded border, four rosettes.
    Map at cube=0.61 so one texture tile is one plate."""
    u, v = _grid()
    h = np.zeros_like(u)
    edge = np.minimum(np.minimum(u, 1 - u), np.minimum(v, 1 - v))
    h += 0.9 * np.exp(-((edge - 0.025) / 0.012) ** 2)                 # beaded border
    for cx in (0.25, 0.75):
        for cy in (0.25, 0.75):
            dx, dy = u - cx, v - cy
            r = np.sqrt(dx * dx + dy * dy)
            a = np.arctan2(dy, dx)
            petals = 0.5 + 0.5 * np.cos(8 * a)
            h += 0.8 * np.exp(-((r - (0.07 + 0.03 * petals)) / 0.018) ** 2)
            h += 0.7 * np.exp(-(r / 0.03) ** 2)
            sq = np.maximum(abs(dx), abs(dy))
            h += 0.5 * np.exp(-((sq - 0.2) / 0.01) ** 2)               # square frame round each rosette
    h += 0.4 * np.exp(-((abs(u - 0.5)) / 0.012) ** 2) + 0.4 * np.exp(-((abs(v - 0.5)) / 0.012) ** 2)
    grime = noise(seed, 2.6)
    shade = 1 - 0.18 * smooth_step(grime, 0.55, 0.95)
    color = np.asarray(paint) * (shade * (0.92 + 0.08 * np.clip(h, 0, 1)))[..., None]
    rough = 0.45 + 0.15 * grime
    return _write(out, name, color, rough, h, 5.0)


def make_subway(out, name="subway", seed=81, glaze=(0.90, 0.90, 0.87)):
    """3 x 6 in (76 x 152 mm) glazed subway tile in running bond, thin grout. One texture tile = 2 x 4 tiles
    = 304.8 mm square: map at cube=0.3048."""
    u, v = _grid()
    row = np.floor(v * 4)
    uu = np.mod(u * 2 + 0.5 * np.mod(row, 2), 1.0)
    vv = np.mod(v * 4, 1.0)
    ex = np.minimum(uu, 1 - uu) * 152.4
    ey = np.minimum(vv, 1 - vv) * 76.2
    e = np.minimum(ex, ey)                                             # mm to the nearest joint
    grout = 1 - smooth_step(e, 0.8, 1.4)
    bevel = smooth_step(e, 1.0, 4.0)
    tile_id = (np.floor(uu * 0 + u * 2 + 0.5 * np.mod(row, 2)) * 7 + row).astype(int) % 16
    tint = np.random.default_rng(seed).uniform(0.94, 1.0, 16)[tile_id]
    color = lerp(np.asarray(glaze) * tint[..., None], (0.62, 0.6, 0.56), grout)
    rough = 0.12 + 0.7 * grout
    return _write(out, name, color, rough, bevel * 0.9, 4.0)


def make_brick_wall(out, name="brickwall", seed=91, tint=(0.46, 0.20, 0.13)):
    """US modular brick, running bond, as a flat texture (a 203 x 68 mm module): 2 bricks by 6 courses per tile,
    406 mm square: map at cube=0.4064."""
    u, v = _grid()
    row = np.floor(v * 6)
    uu = np.mod(u * 2 + 0.5 * np.mod(row, 2), 1.0)
    vv = np.mod(v * 6, 1.0)
    e = np.minimum(np.minimum(uu, 1 - uu) * 203, np.minimum(vv, 1 - vv) * 67.7)
    joint = 1 - smooth_step(e, 4.0, 6.0)
    bid = (np.floor(u * 2 + 0.5 * np.mod(row, 2)) * 5 + row * 3).astype(int) % 12
    rng = np.random.default_rng(seed)
    btint = rng.uniform(0.75, 1.15, 12)[bid]
    grain = noise(seed + 1, 0.6)
    soot = noise(seed + 2, 2.4)
    face = np.asarray(tint) * btint[..., None] * (0.85 + 0.3 * grain[..., None])
    face = lerp(face, (0.12, 0.08, 0.07), smooth_step(soot, 0.6, 0.95) * 0.4)
    color = lerp(face, (0.55, 0.52, 0.47), joint)
    rough = 0.85 + 0.1 * grain
    return _write(out, name, color, rough, (1 - joint) * 0.7 + grain * 0.2, 3.0)


def make_plaster(out, name="plaster", seed=101, paint=(0.80, 0.77, 0.70), stain=0.0, mould=0.0):
    """Painted plaster. stain adds tide-marked water stains running down; mould adds dark speckled colonies."""
    roller = noise(seed, 1.0, stretch=(1.0, 0.3))
    blotch = noise(seed + 1, 2.8)
    color = np.asarray(paint) * (0.95 + 0.06 * roller[..., None])
    rough = 0.8 + 0.05 * roller
    height = roller * 0.2
    if stain:
        drip = noise(seed + 2, 2.4, stretch=(0.15, 1.0))
        wet = smooth_step(drip * 0.6 + blotch * 0.4, 0.62 - 0.12 * stain, 0.7 - 0.1 * stain)
        tide = smooth_step(drip * 0.6 + blotch * 0.4, 0.6 - 0.12 * stain, 0.62 - 0.12 * stain) * (1 - wet)
        color = lerp(color, (0.52, 0.42, 0.28), wet * 0.6)
        color = lerp(color, (0.36, 0.26, 0.15), tide * 0.8)
    if mould:
        spot = smooth_step(noise(seed + 3, 0.8), 0.7, 0.8) * smooth_step(blotch, 0.55 - 0.2 * mould, 0.7 - 0.2 * mould)
        color = lerp(color, (0.08, 0.09, 0.06), spot * 0.85)
        height = height - spot * 0.3
    return _write(out, name, color, rough, height, 1.2)


def make_wood(out, name="wood", seed=111, tint=(0.36, 0.22, 0.12)):
    """Planed hardwood, grain along U (the texture's x)."""
    grain = noise(seed, 1.8, stretch=(0.04, 1.0))
    fine = noise(seed + 1, 0.6, stretch=(0.1, 1.0))
    wear = noise(seed + 2, 2.6)
    rings = 0.5 + 0.5 * np.sin(grain * 40)
    color = np.asarray(tint) * (0.75 + 0.35 * rings[..., None]) * (0.9 + 0.15 * fine[..., None])
    color = lerp(color, np.asarray(tint) * 1.35, smooth_step(wear, 0.65, 0.9) * 0.3)
    rough = 0.45 + 0.2 * fine + 0.15 * smooth_step(wear, 0.6, 0.9)
    return _write(out, name, color, rough, rings * 0.3 + fine * 0.2, 1.0)


def make_marble(out, name="marble", seed=121):
    """White Carrara-like marble for bistro table tops."""
    a = noise(seed, 2.2)
    veins = np.abs(np.sin((a * 3 + noise(seed + 1, 1.8) * 2) * math.pi))
    v = 1 - smooth_step(veins, 0.0, 0.06)
    cloud = noise(seed + 2, 2.6)
    color = lerp((0.92, 0.91, 0.88), (0.78, 0.78, 0.78), cloud * 0.5)
    color = lerp(color, (0.40, 0.41, 0.44), v * 0.8)
    rough = 0.18 + 0.1 * v
    return _write(out, name, color, rough, v * 0.1, 0.5)


def make_sidewalk(out, name="sidewalk", seed=131):
    """Broom-finished concrete sidewalk with ground-in dirt and old chewing gum spots."""
    grain = noise(seed, 0.4)
    broom = noise(seed + 1, 0.8, stretch=(1.0, 0.05))
    blotch = noise(seed + 2, 2.8)
    gum = smooth_step(noise(seed + 3, 0.15), 0.93, 0.95)
    color = lerp((0.58, 0.57, 0.54), (0.34, 0.33, 0.31), smooth_step(blotch, 0.4, 0.9) * 0.6)
    color = color * (0.9 + 0.15 * grain[..., None] + 0.05 * broom[..., None])
    color = lerp(color, (0.16, 0.16, 0.17), gum * 0.8)
    rough = 0.9 - 0.1 * gum
    return _write(out, name, color, rough, grain * 0.5 + broom * 0.3 + gum * 0.2, 1.6)


def make_asphalt(out, name="asphalt", seed=141):
    """Worn asphalt: aggregate showing through, darker oily wheel paths, tar-sealed cracks."""
    grain = noise(seed, 0.3)
    agg = smooth_step(grain, 0.6, 0.75)
    blotch = noise(seed + 1, 2.6)
    crack = 1 - smooth_step(np.abs(noise(seed + 2, 2.0) - 0.5), 0.0, 0.012)
    color = lerp((0.20, 0.20, 0.21), (0.42, 0.41, 0.39), agg * 0.6)
    color = lerp(color, (0.09, 0.09, 0.10), smooth_step(blotch, 0.55, 0.9) * 0.5)
    color = lerp(color, (0.04, 0.04, 0.045), crack)
    rough = 0.92 - 0.25 * crack
    return _write(out, name, color, rough, agg * 0.6 - crack * 0.5, 2.4)


def make_stone(out, name="rubble", seed=151):
    """Rubble-stone cellar wall: irregular stones in lime mortar (a cellar's foundation)."""
    u, v = _grid()
    pts = np.random.default_rng(seed).uniform(0, 1, (40, 2))
    d1 = np.full(u.shape, 9.0)
    d2 = np.full(u.shape, 9.0)
    for px, py in pts:
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                d = np.sqrt((u - px - ox) ** 2 + (v - py - oy) ** 2)
                d2 = np.minimum(d2, np.maximum(d1, d))
                d1 = np.minimum(d1, d)
    edge = d2 - d1
    joint = 1 - smooth_step(edge, 0.008, 0.03)
    grain = noise(seed + 1, 0.7)
    color = lerp(lerp((0.44, 0.41, 0.37), (0.30, 0.29, 0.28), noise(seed + 2, 2.0)), (0.58, 0.56, 0.5), joint)
    color = color * (0.85 + 0.2 * grain[..., None])
    rough = 0.9
    return _write(out, name, color, rough * np.ones_like(u), (1 - joint) * 0.8 + grain * 0.2, 3.0)


def make_chalk(out, name="chalkboard", seed=161):
    """Slate chalkboard with smeared chalk dust."""
    smear = noise(seed, 2.2, stretch=(1.0, 0.4))
    grain = noise(seed + 1, 0.5)
    color = lerp((0.06, 0.07, 0.07), (0.22, 0.23, 0.22), smooth_step(smear, 0.5, 0.95) * 0.6) * (0.9 + 0.2 * grain[..., None])
    return _write(out, name, color, 0.85 + 0.1 * grain, grain * 0.2, 0.6)


# --------------------------------------------------------------------------- street (tools/build_street_kit.py)
def make_flag(out, name="flag", seed=171, ruin=0.0):
    """One 5 x 5 ft broom-finished sidewalk flag with its scored joint at the tile edge (map at tile=1.524).
    ruin adds hairline cracks with grime and moss in them, and darker weathering."""
    u, v = _grid()
    e = np.minimum(np.minimum(u, 1 - u), np.minimum(v, 1 - v)) * 1524   # mm to the joint
    joint = 1 - smooth_step(e, 3.0, 7.0)
    grain = noise(seed, 0.4)
    broom = noise(seed + 1, 0.8, stretch=(1.0, 0.05))
    blotch = noise(seed + 2, 2.8)
    gum = smooth_step(noise(seed + 3, 0.15), 0.93, 0.95)
    color = lerp((0.60, 0.59, 0.56), (0.38, 0.37, 0.35), smooth_step(blotch, 0.4, 0.9) * (0.5 + 0.4 * ruin))
    color = color * (0.9 + 0.14 * grain[..., None] + 0.05 * broom[..., None])
    color = lerp(color, (0.17, 0.17, 0.18), gum * 0.8 * (1 - ruin))
    height = grain * 0.5 + broom * 0.3 - joint
    if ruin:
        crack = 1 - smooth_step(np.abs(noise(seed + 4, 2.0) - 0.5), 0.0, 0.006 + 0.004 * ruin)
        crack = np.maximum(crack, 1 - smooth_step(np.abs(noise(seed + 5, 1.9) - 0.5), 0.0, 0.004))
        color = lerp(color, (0.10, 0.10, 0.08), crack * 0.9)
        moss = smooth_step(noise(seed + 6, 2.2), 0.45, 0.7) * np.maximum(joint, crack)
        color = lerp(color, (0.16, 0.24, 0.07), moss * ruin * 0.85)
        color = lerp(color, (0.22, 0.20, 0.16), smooth_step(noise(seed + 7, 2.6), 0.5, 0.9) * 0.45 * ruin)
        height = height - crack * 0.6
    color = lerp(color, (0.20, 0.19, 0.18), joint * 0.85)
    rough = 0.9 - 0.1 * gum + 0.05 * joint
    return _write(out, name, color, rough, height, 1.8)


def make_asphalt_ruined(out, name="asphalt_ruined", seed=181):
    """Asphalt after 30 years: alligator cracking with weeds and moss coming up through it, faded and grey."""
    u, v = _grid()
    grain = noise(seed, 0.3)
    agg = smooth_step(grain, 0.55, 0.7)
    pts = np.random.default_rng(seed).uniform(0, 1, (70, 2))
    d1 = np.full(u.shape, 9.0)
    d2 = np.full(u.shape, 9.0)
    for px, py in pts:
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                d = np.sqrt((u - px - ox) ** 2 + (v - py - oy) ** 2)
                d2 = np.minimum(d2, np.maximum(d1, d))
                d1 = np.minimum(d1, d)
    alligator = (1 - smooth_step(d2 - d1, 0.0, 0.006)) * smooth_step(noise(seed + 1, 2.6), 0.4, 0.6)
    long_ = 1 - smooth_step(np.abs(noise(seed + 2, 2.0) - 0.5), 0.0, 0.01)
    crack = np.maximum(alligator, long_)
    green = smooth_step(noise(seed + 3, 1.6), 0.35, 0.6) * crack
    color = lerp((0.30, 0.30, 0.29), (0.45, 0.44, 0.41), agg * 0.6)
    color = lerp(color, (0.17, 0.17, 0.16), smooth_step(noise(seed + 4, 2.6), 0.5, 0.9) * 0.5)
    color = lerp(color, (0.05, 0.05, 0.04), crack * 0.85)
    color = lerp(color, (0.17, 0.28, 0.06), green)
    rough = 0.95 - 0.1 * crack
    return _write(out, name, color, rough, agg * 0.5 - crack * 0.7, 2.4)


def make_granite(out, name="granite", seed=191):
    """Grey speckled granite (curbs)."""
    a, b = noise(seed, 0.2), noise(seed + 1, 0.5)
    fleck = smooth_step(a, 0.62, 0.66)
    color = lerp((0.52, 0.52, 0.53), (0.68, 0.67, 0.66), b)
    color = lerp(color, (0.12, 0.12, 0.13), fleck * 0.8)
    color = lerp(color, (0.22, 0.21, 0.19), smooth_step(noise(seed + 2, 2.6), 0.55, 0.9) * 0.5)
    return _write(out, name, color, 0.75 - 0.15 * fleck, b * 0.4 + fleck * 0.2, 1.0)


def make_soil(out, name="soil", seed=201, wet=0.0):
    """Dug soil with stones; wet darkens it toward mud."""
    a, b, c = noise(seed, 0.5), noise(seed + 1, 2.2), noise(seed + 2, 0.25)
    stones = smooth_step(c, 0.72, 0.78)
    color = lerp((0.30, 0.22, 0.15), (0.17, 0.12, 0.08), b)
    color = color * (0.85 + 0.3 * a[..., None])
    color = lerp(color, (0.45, 0.42, 0.38), stones * 0.8)
    color = color * (1 - 0.45 * wet)
    rough = np.clip(0.95 - 0.55 * wet * smooth_step(b, 0.4, 0.7), 0.2, 1)
    return _write(out, name, color, rough, a * 0.5 + stones * 0.5, 2.6)


def make_diamond_plate(out, name="diamond", seed=211):
    """Steel diamond plate (cellar doors, road plates): raised lugs in a herringbone, 4 x 4 per tile (tile 0.12)."""
    u, v = _grid()
    lugs = np.zeros_like(u)
    for k, ang in ((0, 0.785), (1, -0.785)):
        cu = np.mod(u * 4 + k * 0.5, 1.0) - 0.5
        cv = np.mod(v * 4 + k * 0.5, 1.0) - 0.5
        if k:
            cu, cv = np.mod(u * 4 + 0.5, 1.0) - 0.5, np.mod(v * 4, 1.0) - 0.5
        else:
            cu, cv = np.mod(u * 4, 1.0) - 0.5, np.mod(v * 4 + 0.5, 1.0) - 0.5
        ru = cu * np.cos(ang) + cv * np.sin(ang)
        rv = -cu * np.sin(ang) + cv * np.cos(ang)
        lugs = np.maximum(lugs, 1 - smooth_step((ru / 0.32) ** 2 + (rv / 0.07) ** 2, 0.6, 1.0))
    grime = noise(seed, 2.4)
    color = lerp((0.40, 0.41, 0.42), (0.16, 0.16, 0.16), smooth_step(grime, 0.45, 0.9) * 0.7)
    color = lerp(color, (0.55, 0.56, 0.57), lugs * 0.4)
    rough = 0.55 - 0.2 * lugs + 0.2 * smooth_step(grime, 0.5, 0.9)
    return _write(out, name, color, rough, lugs, 3.0)


def make_domes(out, name="domes", seed=221):
    """Detectable-warning truncated domes, dark red, on a 2 x 2 grid per tile (tile 0.1: domes at 50 mm)."""
    u, v = _grid()
    d = np.sqrt((np.mod(u * 2, 1.0) - 0.5) ** 2 + (np.mod(v * 2, 1.0) - 0.5) ** 2)
    dome = 1 - smooth_step(d, 0.22, 0.3)
    color = lerp((0.38, 0.08, 0.05), (0.50, 0.12, 0.07), dome)
    color = lerp(color, (0.12, 0.08, 0.06), smooth_step(noise(seed, 2.4), 0.55, 0.9) * 0.4)
    return _write(out, name, color, 0.6 * np.ones_like(u), dome, 4.0)


def make_gate(out, name="gate", seed=231):
    """A roll-down shutter: horizontal corrugations (8 per tile, tile 0.6), galvanized, tagged with grime."""
    u, v = _grid()
    rib = 0.5 + 0.5 * np.cos(v * 8 * 2 * math.pi)
    grime = noise(seed, 2.2, stretch=(1.0, 0.3))
    color = lerp((0.50, 0.51, 0.52), (0.22, 0.22, 0.21), smooth_step(grime, 0.45, 0.9) * 0.7) * (0.85 + 0.2 * rib[..., None])
    return _write(out, name, color, 0.5 + 0.2 * smooth_step(grime, 0.5, 0.9), rib, 2.0)


# --------------------------------------------------------------------------- bark (tools/build_nature_kit.py)
def _cells(seed, n, size=SIZE, warp=0.0, stretch=(1.0, 1.0)):
    """Tiling Voronoi on the torus: for each pixel, the index of its nearest of n seeded points, the distance to it
    and to the second nearest (cell edges are where they meet). warp bends the edges with tiling noise; stretch
    (x, y) < 1 elongates the cells along that axis."""
    rng = np.random.default_rng(seed)
    pts = rng.random((n, 2))
    u, v = _grid(size)
    if warp:
        u = u + warp * (noise(seed + 1, 2.4, size=size) - 0.5)
        v = v + warp * (noise(seed + 2, 2.4, size=size) - 0.5)
    d1 = np.full(u.shape, 9.0)
    d2 = np.full(u.shape, 9.0)
    idx = np.zeros(u.shape, int)
    for i, (px, py) in enumerate(pts):
        dx = (np.mod(u - px + 0.5, 1.0) - 0.5) * stretch[0]
        dy = (np.mod(v - py + 0.5, 1.0) - 0.5) * stretch[1]
        d = np.sqrt(dx * dx + dy * dy)
        closer = d < d1
        d2 = np.where(closer, d1, np.minimum(d2, d))
        idx = np.where(closer, i, idx)
        d1 = np.where(closer, d, d1)
    return idx, d1, d2


def make_bark(out, kind, name=None, seed=241):
    """Bark of a tree species, tiling, the branch's length along the texture's y (v) and its girth along x (u).
    plane: London plane, flaking away in patches of cream, olive and grey-brown (camouflage).
    ailanthus: tree-of-heaven, smooth grey with pale, shallow diamond fissures.
    maple: silver maple, grey, in long narrow plates that curl away at their ends.
    sumac: staghorn sumac, smooth grey-brown with horizontal lenticels.
    dead: a dead tree's wood, bark gone, weathered silver-grey, checked along the grain."""
    name = name or f"bark_{kind}"
    grain = noise(seed, 0.8, stretch=(0.25, 1.0))
    blotch = noise(seed + 1, 2.6)
    if kind == "plane":
        idx, d1, d2 = _cells(seed + 3, 34, warp=0.08, stretch=(1.0, 0.75))
        rng = np.random.default_rng(seed + 4)
        pal = np.array([(0.62, 0.60, 0.48), (0.73, 0.70, 0.55), (0.50, 0.50, 0.38), (0.42, 0.40, 0.31),
                        (0.56, 0.53, 0.42), (0.80, 0.77, 0.62), (0.47, 0.45, 0.36)])
        cell = pal[rng.integers(0, len(pal), 34)][idx]
        level = rng.random(34)[idx]                          # each flake sits at its own depth
        edge = 1 - smooth_step(d2 - d1, 0.0, 0.012)          # the lip where a flake has come away
        color = cell * (0.88 + 0.2 * grain[..., None]) * (0.9 + 0.15 * blotch[..., None])
        color = lerp(color, (0.30, 0.28, 0.22), edge * 0.55)
        height = level * 0.6 + grain * 0.25 - edge * 0.3
        rough = 0.75 + 0.15 * grain - 0.1 * level
        return _write(out, name, color, rough, height, 2.0)
    if kind == "ailanthus":
        net = noise(seed + 5, 3.6, stretch=(0.3, 1.0))
        lines = 1 - smooth_step(np.abs(np.sin(net * 6 * math.pi)), 0.05, 0.3)   # pale shallow fissures in a loose net
        color = lerp((0.43, 0.42, 0.39), (0.36, 0.35, 0.33), blotch) * (0.92 + 0.12 * grain[..., None])
        color = lerp(color, (0.70, 0.66, 0.57), lines * 0.75)
        height = 0.6 - lines * 0.45 + grain * 0.15
        return _write(out, name, color, 0.7 + 0.15 * lines, height, 1.6)
    if kind == "maple":
        idx, d1, d2 = _cells(seed + 6, 26, warp=0.05, stretch=(1.0, 0.22))   # plates long along the branch
        rng = np.random.default_rng(seed + 7)
        level = rng.random(26)[idx]
        furrow = 1 - smooth_step(d2 - d1, 0.0, 0.03)
        lift = smooth_step(d1, 0.05, 0.16) * level           # plate ends curl away from the trunk
        color = lerp((0.47, 0.46, 0.44), (0.36, 0.35, 0.34), blotch * 0.7 + level * 0.3) * (0.9 + 0.15 * grain[..., None])
        color = lerp(color, (0.16, 0.15, 0.14), furrow * 0.8)
        color = lerp(color, (0.58, 0.56, 0.52), lift * 0.35)
        height = 0.7 - furrow * 0.6 + lift * 0.3 + grain * 0.1
        return _write(out, name, color, 0.85 - 0.1 * lift, height, 2.6)
    if kind == "sumac":
        dots = noise(seed + 8, 2.0, stretch=(1.0, 0.12))     # lenticels: short pale dashes across the stem
        lo, hi = np.percentile(dots, [96.5, 98.5])
        lent = smooth_step(dots, lo, hi)
        color = lerp((0.36, 0.30, 0.25), (0.29, 0.25, 0.21), blotch) * (0.92 + 0.12 * grain[..., None])
        color = lerp(color, (0.62, 0.55, 0.44), lent * 0.8)
        return _write(out, name, color, 0.6 + 0.2 * grain, 0.5 + lent * 0.3 + grain * 0.2, 1.2)
    if kind == "dead":
        checks = noise(seed + 9, 3.4, stretch=(0.08, 1.0))
        crack = 1 - smooth_step(np.abs(np.sin(checks * 4 * math.pi)), 0.0, 0.14)
        bark = smooth_step(noise(seed + 10, 2.4), 0.68, 0.74)  # a few patches of bark still on
        color = lerp((0.58, 0.56, 0.52), (0.45, 0.43, 0.40), blotch) * (0.85 + 0.25 * grain[..., None])
        color = lerp(color, (0.16, 0.14, 0.12), crack * 0.85)
        color = lerp(color, (0.27, 0.23, 0.19), bark * 0.9)
        height = 0.6 + grain * 0.3 - crack * 0.5 + bark * 0.2
        return _write(out, name, color, 0.9 - 0.05 * grain, height, 2.2)
    raise ValueError(kind)
