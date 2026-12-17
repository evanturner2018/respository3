"""Procedural, seamlessly tiling grime textures for kits (numpy + Pillow).

Everything is built from periodic noise (filtered in the frequency domain), so every map tiles
without seams. Each `make_*` writes base colour, roughness and normal maps and returns their paths.
"""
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
