"""Natural ground for the terrain lab (DESIGN.md §11): authored intent in Data/Terrain.json
-> uplift + noise -> stream-power erosion and hillslope diffusion -> rivers and basins as base
levels -> thermal erosion -> heightmap, masks and routed streets per site.

Runs outside the editor on system Python (pinned packages in requirements.txt):
    python Tools/Terrain/generate_ground.py [Data/Terrain.json] [out_dir]
Writes, per site with a 'ground' key, into out_dir (default Saved/TerrainLab/Ground):
    <site>_height.png  16-bit, 0..65535 = ground.zmin..zmax (cm), Landscape vertex grid
    <site>_haw.png     16-bit height above water, -haw_range..+haw_range m
    <site>_masks.png   RGB8: R flow wetness, G deposition, B nearness to water
    <site>.json        origin, cell, size, z range, water levels, routed street centerlines
Deterministic: same JSON and seed give the same bytes.
"""
import json, os, sys, struct, zlib
import numpy as np
from scipy import ndimage, sparse
from scipy.sparse import csgraph
import fastscapelib as fs

# ---------- noise ----------
class Noise:
    def __init__(self, seed):
        r = np.random.default_rng(seed)
        p = r.permutation(256).astype(np.int64); self.p = np.concatenate([p, p])
        a = r.uniform(0, 2 * np.pi, 256); self.gx, self.gy = np.cos(a), np.sin(a)
    def g(self, x, y):
        xi = np.floor(x).astype(np.int64); yi = np.floor(y).astype(np.int64)
        xf = x - xi; yf = y - yi; xi &= 255; yi &= 255
        u = xf ** 3 * (xf * (xf * 6 - 15) + 10); v = yf ** 3 * (yf * (yf * 6 - 15) + 10)
        p = self.p
        def d(ix, iy, dx, dy):
            h = p[p[ix] + iy]; return self.gx[h] * dx + self.gy[h] * dy
        x1 = (xi + 1) & 255; y1 = (yi + 1) & 255
        a = d(xi, yi, xf, yf) + u * (d(x1, yi, xf - 1, yf) - d(xi, yi, xf, yf))
        b = d(xi, y1, xf, yf - 1) + u * (d(x1, y1, xf - 1, yf - 1) - d(xi, y1, xf, yf - 1))
        return (a + v * (b - a)) * 1.41
    def fbm(self, x, y, octaves=5):
        s, a, f = 0.0, 1.0, 1.0
        for o in range(octaves):
            s = s + a * self.g(x * f + 17.1 * o, y * f + 31.7 * o); a *= 0.5; f *= 2.0
        return s
    def ridged(self, x, y, octaves=5):
        s, w, f, amp, tot = 0.0, 1.0, 1.0, 1.0, 0.0
        for o in range(octaves):
            n = (1.0 - np.abs(self.g(x * f + 7.7 * o, y * f + 3.3 * o))) ** 2 * w
            w = np.clip(n * 2.0, 0, 1); s = s + n * amp; tot += amp; f *= 2.0; amp *= 0.5
        return s / tot

def poly_dist(px, py, pts):
    d = np.full(px.shape, np.inf); t_at = np.zeros(px.shape); acc = 0.0
    for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
        abx, aby = bx - ax, by - ay; L2 = abx * abx + aby * aby
        t = np.clip(((px - ax) * abx + (py - ay) * aby) / L2, 0, 1)
        dd = np.hypot(px - (ax + t * abx), py - (ay + t * aby))
        m = dd < d; d = np.where(m, dd, d); t_at = np.where(m, acc + t * np.sqrt(L2), t_at); acc += np.sqrt(L2)
    return d, t_at / acc

def inside(px, py, poly):
    poly = np.asarray(poly, float); c = np.zeros(px.shape, bool); n = len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        m = ((y1 > py) != (y2 > py)) & (px < (x2 - x1) * (py - y1) / (y2 - y1 + 1e-12) + x1)
        c ^= m
    return c

def meander(points, wavelength, amplitude, rng, ds):
    """Resample a control polyline and offset it sideways by a sine whose wavelength and
    amplitude wander, so bends differ in size (Langbein & Leopold's sine-generated curve, simplified)."""
    pts = np.asarray(points, float)
    seg = np.hypot(*np.diff(pts, axis=0).T); s = np.concatenate([[0], np.cumsum(seg)])
    ss = np.arange(0, s[-1], ds)
    x = np.interp(ss, s, pts[:, 0]); y = np.interp(ss, s, pts[:, 1])
    tx, ty = np.gradient(x), np.gradient(y); n = np.hypot(tx, ty); nx, ny = -ty / n, tx / n
    if amplitude <= 0: return np.stack([x, y], 1)
    k = max(4, int(s[-1] / wavelength * 3))
    knots = np.linspace(0, s[-1], k)
    wl = wavelength * np.interp(ss, knots, rng.uniform(0.7, 1.3, k))
    amp = amplitude * np.interp(ss, knots, rng.uniform(0.4, 1.0, k))
    phase = np.cumsum(2 * np.pi * ds / wl) + rng.uniform(0, 2 * np.pi)
    off = amp * np.sin(phase)
    return np.stack([x + nx * off, y + ny * off], 1)

def rasterize_line(line, X0, Y0, cell, shape):
    i = np.clip(np.round((line[:, 1] - Y0) / cell).astype(int), 0, shape[0] - 1)
    j = np.clip(np.round((line[:, 0] - X0) / cell).astype(int), 0, shape[1] - 1)
    m = np.zeros(shape, bool); m[i, j] = True; return m

# ---------- erosion ----------
def thermal(h, cell, talus_deg, iters=30, c=0.25):
    T = np.tan(np.radians(talus_deg)) * cell   # talus_deg may be an array: cliffs hold steeper
    for _ in range(iters):
        p = np.pad(h, 1, mode='edge')
        nb4 = [p[1:-1, :-2], p[1:-1, 2:], p[:-2, 1:-1], p[2:, 1:-1]]
        ex = [np.maximum(h - q - T, 0) for q in nb4]; tot = sum(ex) + 1e-12
        out = c * np.maximum.reduce(ex); f = [out * e / tot for e in ex]; h = h - out
        h[:, :-1] += f[0][:, 1:]; h[:, 1:] += f[1][:, :-1]; h[:-1, :] += f[2][1:, :]; h[1:, :] += f[3][:-1, :]
    return h

# ---------- street routing (light regrading: follow contours, cap the grade) ----------
def route(h, cell, start, goal, max_grade, grade_w, step=2, reach=4, turn=20, hairpin=4000.0):
    from math import gcd
    D = sorted(((di, dj) for di in range(-reach, reach + 1) for dj in range(-reach, reach + 1)
                if (di or dj) and gcd(abs(di), abs(dj)) == 1), key=lambda v: np.arctan2(*v))
    ang = np.degrees([np.arctan2(*v) for v in D]); nd = len(D)
    ny, nx = h.shape; oi, oj = start[0] % step, start[1] % step
    I, J = np.arange(oi, ny, step), np.arange(oj, nx, step); mi, mj = len(I), len(J)
    node = np.arange(mi * mj).reshape(mi, mj); hc = h[np.ix_(I, J)].ravel()
    rows, cols, w = [], [], []
    for d, (di, dj) in enumerate(D):
        sa = (slice(max(0, -di), mi - max(0, di)), slice(max(0, -dj), mj - max(0, dj)))
        sb = (slice(max(0, di), mi - max(0, -di) or None), slice(max(0, dj), mj - max(0, -dj) or None))
        a, b = node[sa].ravel(), node[sb].ravel()
        L = cell * step * np.hypot(di, dj)
        ia, ja = np.divmod(a, mj); ib, jb = np.divmod(b, mj)
        zm = h[(I[ia] + I[ib]) // 2, (J[ja] + J[jb]) // 2]
        g = np.maximum(np.abs(zm - hc[a]), np.abs(hc[b] - zm)) / (L / 2)
        ok = g <= max_grade; c = L * (1 + grade_w * (g[ok] / max_grade) ** 2)
        bend = np.abs((ang - ang[d] + 180) % 360 - 180)
        for e in np.nonzero((bend <= turn) | (bend >= 180 - turn))[0]:
            rows.append(a[ok] * nd + e); cols.append(b[ok] * nd + d); w.append(c + hairpin * (bend[e] > turn))
    n = mi * mj * nd
    M = sparse.csr_matrix((np.concatenate(w), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n))
    s0 = node[(start[0] - oi) // step, (start[1] - oj) // step] * nd + np.arange(nd)
    gn = node[int(np.clip(round((goal[0] - oi) / step), 0, mi - 1)), int(np.clip(round((goal[1] - oj) / step), 0, mj - 1))]
    dist, pred, _ = csgraph.dijkstra(M, indices=s0, return_predecessors=True, min_only=True)
    g0 = gn * nd + int(np.argmin(dist[gn * nd + np.arange(nd)]))
    if not np.isfinite(dist[g0]): return np.zeros((0, 2), int)
    path = [g0]
    while pred[path[-1]] >= 0: path.append(pred[path[-1]])
    nodes = np.array(path[::-1]) // nd
    return np.stack([I[nodes // mj], J[nodes % mj]], 1)

def smooth_line(pts, passes=6):
    p = pts.astype(float)
    for _ in range(passes):  # Chaikin corner cutting
        q = np.empty((2 * len(p) - 2, 2)); q[0::2] = 0.75 * p[:-1] + 0.25 * p[1:]; q[1::2] = 0.25 * p[:-1] + 0.75 * p[1:]
        p = np.vstack([p[:1], q, p[-1:]])
    return p

# ---------- png ----------
def png(path, a, bits):
    a = np.asarray(a)
    if a.ndim == 2: a = a[..., None]
    h, w, c = a.shape; dt = '>u2' if bits == 16 else np.uint8
    raw = b''.join(b'\x00' + a[i].astype(dt).tobytes() for i in range(h))
    ct = {1: 0, 3: 2, 4: 6}[c]
    ch = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    open(path, 'wb').write(b'\x89PNG\r\n\x1a\n' + ch(b'IHDR', struct.pack('>IIBBBBB', w, h, bits, ct, 0, 0, 0))
                           + ch(b'IDAT', zlib.compress(raw, 6)) + ch(b'IEND', b''))

# ---------- one site ----------
def site_ground(site, defaults, out_dir, slug):
    G = {**defaults, **site['ground']}; E = G['erosion']
    rng = np.random.default_rng(G['seed']); nz = Noise(G['seed'])
    cell = G['cell']; n = G['vertices']; cx, cy = G['center']
    X0 = cx - cell * (n - 1) / 2; Y0 = cy - cell * (n - 1) / 2
    Y, X = np.mgrid[0:n, 0:n].astype(float); X = X0 + X * cell; Y = Y0 + Y * cell
    wscale = G['warp_scale']
    Xw = X + G['warp'] * nz.fbm(X / wscale, Y / wscale, 4); Yw = Y + G['warp'] * nz.fbm(X / wscale + 5.2, Y / wscale + 1.3, 4)
    rough = nz.ridged(Xw / G['rough_scale'], Yw / G['rough_scale'], 5)        # 0..1 rocky ribs

    # authored target, cm above datum
    base = site.get('base', 0)
    T = np.full(X.shape, float(base))
    for pk in G.get('peaks', []):
        d = np.hypot(Xw - pk['at'][0], (Yw - pk['at'][1]) * pk.get('stretch', 1.0)) / pk['radius']
        T += pk['height'] * np.exp(-2.5 * d * d)
    for rd in G.get('ridges', []):
        d, t = poly_dist(Xw, Yw, rd['points'])
        prof = np.interp(t, np.linspace(0, 1, len(rd['heights'])), rd['heights'])
        T += prof * np.exp(-2.5 * (d / rd['width']) ** 2)
    T += G['relief_noise'] * (rough - 0.5) * np.clip((T - base) / 300.0, 0.2, 1)
    for pk in G.get('peaks', []):  # mountains: sharp ridged crests that grow with height
        if pk.get('rugged'):
            d = np.hypot(Xw - pk['at'][0], Yw - pk['at'][1]) / pk['radius']
            T += pk['rugged'] * (rough - 0.35) * np.exp(-1.5 * d * d)

    # cliffs: a fault lifts the ground on one side of a line; the face stays steep (hard rock)
    steep_rock = np.zeros(X.shape)
    for cf in G.get('cliffs', []):
        d, t = poly_dist(Xw, Yw, cf['points'])
        pts = np.asarray(cf['points'], float)
        # which side: sign of the cross product with the nearest segment direction
        sgn = np.zeros(X.shape); best = np.full(X.shape, np.inf)
        for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
            dd, _ = poly_dist(Xw, Yw, [(ax, ay), (bx, by)])
            m = dd < best; best = np.where(m, dd, best)
            sgn = np.where(m, np.sign((bx - ax) * (Yw - ay) - (by - ay) * (Xw - ax)), sgn)
        sd = sgn * d * (1 if cf.get('side', 'left') == 'left' else -1)   # > 0 on the raised side
        drop = cf['height'] * np.interp(t, np.linspace(0, 1, len(cf.get('profile', [1, 1]))), cf.get('profile', [1, 1]))
        face = cf.get('face', 300)
        u = np.clip(sd / face + 0.5, 0, 1)
        T += drop * u * u * (3 - 2 * u) * np.exp(-np.maximum(sd, 0) / cf.get('reach', 1e9))
        steep_rock = np.maximum(steep_rock, np.exp(-(sd / (face * 1.5)) ** 2) * (drop > 0))

    fixed = np.zeros(X.shape, bool)
    water = []
    for b in G.get('basins', []):  # lakes, harbors, swamps: low ground with a ragged edge
        edge_noise = b.get('ragged', 800) * nz.fbm(X / 3000 + 11, Y / 3000 + 7, 4)
        poly = np.asarray(b['points'], float)
        ins = inside(X, Y, poly); dedge = ndimage.distance_transform_edt(ins) * cell - ndimage.distance_transform_edt(~ins) * cell
        dedge = dedge + edge_noise
        # the polygon's edge is roughly the shore: the bank falls over slope_width, half each side
        w = np.clip(dedge / b['slope_width'] + 0.5, 0, 1); w = w * w * (3 - 2 * w)
        floor = b['floor'] + b.get('hummocks', 0) * np.maximum(nz.fbm(X / 1500 + 3, Y / 1500 + 9, 4), 0)
        T = T + (np.minimum(T, floor) - T) * w
        fixed |= dedge > b['slope_width'] * 0.5
        water.append({'level': b['level'], 'at': b.get('at', poly.mean(0).tolist()), 'swamp': b.get('swamp', False)})
    rivers = []
    for rv in G.get('rivers', []):
        line = meander(rv['points'], rv.get('wavelength', 6000), rv.get('amplitude', 0), rng, cell * 0.5)
        dist0, (ni, nj) = ndimage.distance_transform_edt(~rasterize_line(line, X0, Y0, cell, X.shape), return_indices=True)
        dmap = dist0 * cell + rv.get('ragged', 150) * nz.fbm(X / 1200 + 21, Y / 1200 + 4, 3)
        # rocky edge: small sharp outcrops along the waterline
        dmap = dmap - rv.get('rocky', 0) * np.maximum(nz.ridged(X / 700 + 2, Y / 700 + 5, 3) - 0.45, 0)
        # side of the channel each cell is on, and the channel's curvature there
        tx, ty = np.gradient(line[:, 0]), np.gradient(line[:, 1])
        kap = (tx * np.gradient(ty) - ty * np.gradient(tx)) / np.maximum((tx * tx + ty * ty) ** 1.5, 1e-9)
        li = np.clip(np.round((line[:, 1] - Y0) / cell).astype(int), 0, n - 1); lj = np.clip(np.round((line[:, 0] - X0) / cell).astype(int), 0, n - 1)
        kg = np.zeros(X.shape); kg[li, lj] = ndimage.gaussian_filter1d(kap, 40); kg = kg[ni, nj]
        txg = np.zeros(X.shape); tyg = np.zeros(X.shape); txg[li, lj] = tx; tyg[li, lj] = ty
        side = np.sign(txg[ni, nj] * (Y - (Y0 + ni * cell)) - tyg[ni, nj] * (X - (X0 + nj * cell)))
        outer = np.clip(-side * np.sign(kg) * np.minimum(np.abs(kg) * rv.get('wavelength', 6000) / 2, 1), -1, 1)  # +1 cut bank, -1 point bar
        outer = ndimage.gaussian_filter(outer, 6)  # no seams where the nearest centerline point jumps
        half = rv['width'] / 2 * (1 + rv.get('width_var', 0) * nz.fbm(X / 4000 + 31, Y / 4000 + 17, 2))
        u = np.clip(dmap / half, 0, 1.5)
        slope_b = rv.get('bank_slope', 0.35) * np.exp(np.log(rv.get('cut_bank', 1.0)) * np.maximum(outer, 0) + np.log(rv.get('point_bar', 1.0)) * np.maximum(-outer, 0))
        bed = rv['level'] - rv['depth'] * np.clip(1 - u * u, 0, 1) ** 0.7 + np.maximum(0, dmap - half) * slope_b
        steep_rock = np.maximum(steep_rock, np.clip(outer, 0, 1) * (slope_b > 1.0) * np.clip(1 - np.abs(dmap - half) / 600, 0, 1))
        fp = rv.get('floodplain', 0)
        if fp:  # flat-ish valley floor a little above the water
            flo = rv['level'] + 60 + np.maximum(0, dmap - half - fp) * 0.6
            k = 150.0; hh = np.clip(0.5 + 0.5 * (flo - T) / k, 0, 1); T = flo + (T - flo) * hh - k * hh * (1 - hh)
        k = 200.0; hh = np.clip(0.5 + 0.5 * (bed - T) / k, 0, 1); T = bed + (T - bed) * hh - k * hh * (1 - hh)
        fixed |= dmap < half * 0.8
        water.append({'level': rv['level'], 'at': line[len(line) // 2].tolist(), 'swamp': False})
        rivers.append(line)

    # stream power + diffusion: valleys branch and drain toward the fixed base levels
    h = T / 100.0                                   # metres
    T_m = h.copy()
    if E['steps'] > 0:
        status = {(int(i), int(j)): fs.NodeStatus.FIXED_VALUE for i, j in zip(*np.nonzero(fixed))}
        # site edges drain out only where no river or basin gives the site its own base level
        edge = fs.NodeStatus.FIXED_GRADIENT if fixed.any() else fs.NodeStatus.FIXED_VALUE
        grid = fs.RasterGrid([n, n], [E['sim_dx'], E['sim_dx']], edge, status)
        fg = fs.FlowGraph(grid, [fs.SingleFlowRouter(), fs.MSTSinkResolver()])
        hard = (0.6 + 0.8 * np.clip(0.5 + 0.5 * nz.fbm(Xw / 4000 + 9.1, Yw / 4000 + 4.4, 3), 0, 1)) * (1 - 0.8 * steep_rock)  # rock hardness
        spl = fs.SPLEroder(fg, k_coef=E['K'] * hard, area_exp=0.45, slope_exp=1.0)
        dif = fs.DiffusionADIEroder(grid, E['D'])
        h = h + rng.uniform(0, 0.02, h.shape)
        A = np.empty_like(h)
        for _ in range(E['steps']):
            fg.update_routes(h); fg.accumulate(A, 1.0)
            e1 = spl.erode(h, A, E['dt']); e2 = dif.erode(h - e1, E['dt'])
            h = h - e1 - e2
        # keep the authored broad shape; take only the drainage pattern erosion cut into it
        carved = h - T_m
        broad = ndimage.gaussian_filter(carved, E['broad'] / cell, mode='nearest')
        # flat land barely erodes; slopes keep their gullies
        steep = np.clip(np.hypot(*np.gradient(ndimage.gaussian_filter(T_m, 3), cell / 100)) / 0.08, 0.1, 1)
        cut = ndimage.gaussian_filter(np.clip(carved - broad, -E['max_cut'], 0.3), 1.5)  # no lone pillars between gullies
        h = T_m + E['carve'] * cut * steep * ~fixed + (h - T_m) * fixed
    h = thermal(h, cell / 100.0, E['talus'] + (E['cliff_talus'] - E['talus']) * steep_rock)
    h_cm = h * 100.0
    for lv in G.get('levees', []):  # city-built earthworks sit on top of the eroded ground
        d, _ = poly_dist(X, Y, lv['points'])
        top = site.get('base', 0) + lv['height']
        side = (lv['width'] - lv['crest']) / 2
        prof = top - np.clip(d - lv['crest'] / 2, 0, None) * (lv['height'] / side)
        h_cm = np.maximum(h_cm, prof)

    # each water level floods the low ground connected to its 'at' point; height above water
    # is measured to the nearest water body, so a lake behind a levee doesn't flood the city
    wet_any = np.zeros(X.shape, bool); haw = np.full(X.shape, np.inf); best = np.full(X.shape, np.inf)
    for w in water:
        lab, _ = ndimage.label(h_cm < w['level'])
        i = int(np.clip(round((w['at'][1] - Y0) / cell), 0, n - 1)); j = int(np.clip(round((w['at'][0] - X0) / cell), 0, n - 1))
        if not lab[i, j]: print(f"  {slug}: water at {w['at']} is above ground"); continue
        m = lab == lab[i, j]; wet_any |= m
        dist = ndimage.distance_transform_edt(~m) * cell
        closer = dist < best; best = np.where(closer, dist, best)
        haw = np.where(closer, h_cm - w['level'], haw)
    if wet_any.any():
        near = np.clip(1 - best / G['near_water'], 0, 1)
    else:
        near = np.zeros(X.shape); haw = h_cm - h_cm.min()
    # flow wetness: multiple-flow accumulation -> topographic wetness index
    grid2 = fs.RasterGrid([n, n], [cell / 100, cell / 100], fs.NodeStatus.FIXED_VALUE)
    fg2 = fs.FlowGraph(grid2, [fs.PFloodSinkResolver(), fs.MultiFlowRouter(1.1)])
    fg2.update_routes(h); Am = np.empty_like(h); fg2.accumulate(Am, 1.0)
    gy, gx = np.gradient(h, cell / 100); tanb = np.hypot(gx, gy)
    twi = np.log(Am / (cell / 100) / np.maximum(tanb, 1e-3))
    nrm = lambda a: np.clip((a - np.percentile(a, 2)) / (np.percentile(a, 98) - np.percentile(a, 2) + 1e-9), 0, 1)
    wet = np.maximum(nrm(ndimage.gaussian_filter(twi, 1.0)), near ** 2)

    # streets: route from 'from' to 'to' along the contours under the grade cap
    streets = []
    st = site.get('street')
    if st and st.get('route'):
        to_ij = lambda p: (int(round((p[1] - Y0) / cell)), int(round((p[0] - X0) / cell)))
        si, sj = to_ij(st['from']); gi, gj = to_ij(st['to'])
        hs = ndimage.gaussian_filter(h_cm, 2.0)
        path = route(hs, float(cell), (si, sj), (gi, gj), st['route']['max_grade'], st['route']['grade_weight'])
        if len(path):
            line = smooth_line(path)
            pts = np.stack([X0 + line[:, 1] * cell, Y0 + line[:, 0] * cell], 1)
            streets.append([[round(float(a)), round(float(b))] for a, b in pts])
        else:
            print(f'  {slug}: no street route under max_grade {st["route"]["max_grade"]}')

    zmin, zmax = float(np.floor(h_cm.min() - 10)), float(np.ceil(h_cm.max() + 10))
    png(f'{out_dir}/{slug}_height.png', np.round((h_cm - zmin) / (zmax - zmin) * 65535).astype(np.uint16), 16)
    R = G['haw_range'] * 100
    png(f'{out_dir}/{slug}_haw.png', np.round((np.clip(haw, -R, R) + R) / (2 * R) * 65535).astype(np.uint16), 16)
    # deposition: concave ground where water gathers (valley floors, foot of slopes)
    concave = np.maximum(ndimage.laplace(ndimage.gaussian_filter(h, 2.0)), 0)
    dep = nrm(ndimage.gaussian_filter(concave, 1.5)) * nrm(np.log(Am))
    masks = np.stack([wet, nrm(dep), near], -1)
    png(f'{out_dir}/{slug}_masks.png', np.round(masks * 255).astype(np.uint8), 8)
    meta = {'origin': [X0, Y0], 'cell': cell, 'vertices': n, 'zmin': zmin, 'zmax': zmax,
            'haw_range_m': G['haw_range'], 'water': [{'level': w['level'], 'swamp': w['swamp']} for w in water],
            'streets': streets, 'rivers': [[[round(float(a)), round(float(b))] for a, b in l[::20]] for l in rivers],
            'about': 'Row 0 of every PNG is the lowest Y (origin[1]); column 0 the lowest X. Height = zmin + v/65535*(zmax-zmin) cm.'}
    json.dump(meta, open(f'{out_dir}/{slug}.json', 'w'), indent=1)
    return wet_any, meta

def main():
    data_path = sys.argv[1] if len(sys.argv) > 1 else 'Data/Terrain.json'
    out_dir = sys.argv[2] if len(sys.argv) > 2 else 'Saved/TerrainLab/Ground'
    os.makedirs(out_dir, exist_ok=True)
    D = json.load(open(data_path))
    for k, site in enumerate(D['sites']):
        if 'ground' not in site: continue
        slug = site.get('slug', f'site{k}')
        wet, meta = site_ground(site, D['ground_defaults'], out_dir, slug)
        print(f'{slug}: {meta["vertices"]}^2, z {meta["zmin"]:.0f}..{meta["zmax"]:.0f} cm, water cells {int(wet.sum())}, streets {len(meta["streets"])}')

if __name__ == '__main__':
    main()
