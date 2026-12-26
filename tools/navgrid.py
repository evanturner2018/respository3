"""Walkable ground for a place, from its scene's own geometry: a small Recast, so residents walk where a body fits.

Every placed part's triangles are sampled into voxels (CELL across, LAYER up). A voxel top is a spot to stand when
there is head room above it for the body, and, for a body wider than a cell, it isn't a one-cell gap between things
at body height (walls, furniture, railings: anything between knee and head above it). Spots join their eight
neighbours when the step between them is at most the body's step, so paths climb stairs, stoops and curbs and go
through doorways, but never through walls or furniture. The body is a kind's (`BODY` is a person's): a raccoon's
ground runs under tables and through gaps a person can't pass. Parts whose names match `open` (doors a person opens)
are left out of the voxels. Nothing here is authored per place: a new place, or an edited one, gets its walkable
ground from what is placed.

    python3 tools/navgrid.py site/kit/intersection/scenes/intersection.json [--png walk.png]

The viewer has no physics or navmesh; in Unreal the engine's navmesh, built from collision, takes this one's place.
"""
import fnmatch
import heapq
import json
import math
import os
import sys
from collections import deque

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KITS = os.path.join(REPO, "site", "kit")
CELL, LAYER = 0.2, 0.1               # voxel size across and up (m)
BODY = {"head_m": 1.8,               # head room over a spot
        "knee_m": 0.4,               # where an obstacle starts counting
        "step_m": 0.3,               # the highest step
        "gap_m": 0.4}                # the narrowest gap it passes (wider than a cell: one-cell gaps are shut)
SAMPLE = 0.09                        # spacing of the points sampled on a part's large triangles (under half a cell)
CLIMB = 1.0                          # a metre climbed costs this many metres more than a metre walked (stairs)
SLOPE_TOL = 0.2                      # how far the ground may lie off a straightened walk's line (half a stair's rise, and a layer)
DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]


# ------------------------------------------------------------------------------------------------ parts as points
def _accessor(g, bins, i):
    a = g["accessors"][i]
    bv = g["bufferViews"][a["bufferView"]]
    dtype = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8}[a["componentType"]]
    n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    return np.frombuffer(bins[bv["buffer"]], dtype=dtype, count=a["count"] * n, offset=off).reshape(-1, n)


def _node_matrix(nd):
    if "matrix" in nd:
        return np.array(nd["matrix"], dtype=np.float64).reshape(4, 4).T
    m = np.eye(4)
    x, y, z, w = nd.get("rotation", [0, 0, 0, 1])
    m[:3, :3] = _quat(x, y, z, w)
    m[:3, :3] *= np.array(nd.get("scale", [1, 1, 1]))
    m[:3, 3] = nd.get("translation", [0, 0, 0])
    return m


def _quat(x, y, z, w):
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


_GRIDS = {}


def _tri_grid(nu, nv):
    """Barycentric (u, v) points covering a triangle nu by nv steps along its two edges from the first corner."""
    if (nu, nv) not in _GRIDS:
        u, v = np.meshgrid(np.arange(nu + 1) / nu, np.arange(nv + 1) / nv, indexing="ij")
        keep = u + v <= 1 + 1e-9
        _GRIDS[nu, nv] = (u[keep], v[keep])
    return _GRIDS[nu, nv]


def sample_triangles(v, f):
    """Corners and centres of every triangle, plus a grid of points over the large ones."""
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    out = [v, (a + b + c) / 3]
    nu = np.ceil(np.linalg.norm(b - a, axis=1) / SAMPLE).astype(int)
    nv = np.ceil(np.linalg.norm(c - a, axis=1) / SAMPLE).astype(int)
    for t in np.nonzero((nu > 2) | (nv > 2))[0]:
        u, w = _tri_grid(max(nu[t], 1), max(nv[t], 1))
        out.append(a[t] + np.outer(u, b[t] - a[t]) + np.outer(w, c[t] - a[t]))
    return np.concatenate(out)


_POINTS = {}


def part_points(kit, part):
    """A part's surface as points in its own frame (cached), rounded and de-duplicated at 4 cm."""
    key = (kit, part)
    if key in _POINTS:
        return _POINTS[key]
    manifest = _manifest(kit)
    entry = manifest["parts"][part]
    path = os.path.join(KITS, kit, entry["file"])
    if path.endswith(".glb"):                                   # header, then a JSON chunk and a binary chunk
        data = open(path, "rb").read()
        n = int.from_bytes(data[12:16], "little")
        g = json.loads(data[20:20 + n])
        bins = [data[20 + n + 8:]]
    else:
        g = json.load(open(path))
        bins = [open(os.path.join(os.path.dirname(path), b["uri"]), "rb").read() for b in g["buffers"]]
    pts = []

    def visit(i, parent):
        nd = g["nodes"][i]
        m = parent @ _node_matrix(nd)
        if "mesh" in nd and "EXT_mesh_gpu_instancing" not in nd.get("extensions", {}):   # leaves: no obstacle
            for prim in g["meshes"][nd["mesh"]]["primitives"]:
                if prim.get("mode", 4) != 4:
                    continue
                v = _accessor(g, bins, prim["attributes"]["POSITION"]).astype(np.float64)
                f = (_accessor(g, bins, prim["indices"]).reshape(-1, 3) if "indices" in prim
                     else np.arange(len(v)).reshape(-1, 3))
                p = sample_triangles(v, f.astype(np.int64))
                pts.append(p @ m[:3, :3].T + m[:3, 3])
        for ch in nd.get("children", []):
            visit(ch, m)

    for root in g["scenes"][g.get("scene", 0)]["nodes"]:
        visit(root, np.eye(4))
    p = np.concatenate(pts) if pts else np.zeros((0, 3))
    q = np.round(p / 0.04).astype(np.int64) + (1 << 20)                # pack x, y, z into one key to de-duplicate
    q = np.unique((q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2])
    p = (np.stack([q >> 42, (q >> 21) & 0x1FFFFF, q & 0x1FFFFF], 1) - (1 << 20)).astype(np.float32) * 0.04
    _POINTS[key] = p
    return p


_MANIFESTS = {}


def _manifest(kit):
    if kit not in _MANIFESTS:
        m = json.load(open(os.path.join(KITS, kit, "kit.json")))
        m["parts"] = {p["id"]: p for p in m["parts"]}
        _MANIFESTS[kit] = m
    return _MANIFESTS[kit]


def part_size(kit, part):
    return _manifest(kit)["parts"][part]["size"]


def placed(obj, pts):
    """A part's points where the scene object puts them: scaled along its own axes, turned, moved."""
    s = obj.get("s", 1.0)
    s = np.array([s, s, s] if isinstance(s, (int, float)) else s, dtype=np.float32)
    return (pts * s) @ _quat(*obj["q"]).T.astype(np.float32) + np.array(obj["p"], dtype=np.float32)


# ------------------------------------------------------------------------------------------------ the grid
class Nav:
    """Spots a resident can stand on (nodes) and the steps between them, with shortest paths over them."""

    def __init__(self, scene, open_parts=(), skip_kits=(), keep_out=(), body=None):
        """keep_out: boxes ({"min": [x, y, z], "max": [x, y, z]}) filled as if solid, for ground that something
        will stand on later (a stack that grows), so no walk is planned through it. body: the walker's head room,
        knee, step and gap (BODY's keys; a person's by default)."""
        b = {**BODY, **(body or {})}
        self.head, self.knee, self.step, self.gap = b["head_m"], b["knee_m"], b["step_m"], b["gap_m"]
        objs = [o for o in scene["objects"] if o["kit"] not in skip_kits
                and not any(fnmatch.fnmatch(o["part"], pat) for pat in open_parts)]
        lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
        for o in objs:
            p = placed(o, part_points(o["kit"], o["part"]))
            if len(p):
                lo, hi = np.minimum(lo, p.min(0)), np.maximum(hi, p.max(0))
        self.origin = np.array([lo[0] - CELL, lo[1] - LAYER, lo[2] - CELL])
        size = np.array([CELL, LAYER, CELL])
        shape = tuple(int(n) for n in np.ceil((hi - self.origin) / size) + 2)
        occ = np.zeros(shape, dtype=bool)
        for o in objs:
            i = np.floor((placed(o, part_points(o["kit"], o["part"])) - self.origin) / size).astype(np.int64)
            occ[i[:, 0], i[:, 1], i[:, 2]] = True
        for box in keep_out:
            a = np.floor((np.array(box["min"]) - self.origin) / size).astype(int).clip(0, np.array(shape) - 1)
            b = np.floor((np.array(box["max"]) - self.origin) / size).astype(int).clip(0, np.array(shape) - 1)
            occ[a[0]:b[0] + 1, a[1]:b[1] + 1, a[2]:b[2] + 1] = True
        self.occ = occ
        self._walkable()
        self._edges()

    # -- where a body fits
    def _walkable(self):
        occ = self.occ
        nx, ny, nz = occ.shape
        H, K = round(self.head / LAYER), round(self.knee / LAYER)
        cs = np.zeros((nx, ny + 1 + H, nz), dtype=np.int32)
        cs[:, 1:ny + 1] = np.cumsum(occ, axis=1)
        cs[:, ny + 1:] = cs[:, ny:ny + 1]
        k = np.arange(ny)
        above = lambda a, b: cs[:, k + 1 + b] - cs[:, k + 1 + a]       # filled voxels in (k + a, k + b]
        top = occ.copy()
        top[:, :-1] &= ~occ[:, 1:]
        head_clear = above(0, H) == 0
        body = above(K, H) > 0                                           # something at body height in this column
        squeeze = np.zeros_like(body)                                    # a gap one cell wide is too narrow to pass
        if self.gap > CELL:
            squeeze[1:-1] |= body[:-2] & body[2:]
            squeeze[:, :, 1:-1] |= body[:, :, :-2] & body[:, :, 2:]
        self.walk = top & head_clear & ~squeeze
        self.idx = np.full(occ.shape, -1, dtype=np.int64)
        self.cells = np.argwhere(self.walk)                              # (x, k, z) per node
        self.idx[tuple(self.cells.T)] = np.arange(len(self.cells))
        self.pos = self.origin + (self.cells + [0.5, 1.0, 0.5]) * [CELL, LAYER, CELL]   # the top of each voxel

    def _neighbour(self, cells, dx, dz):
        """For each cell, the node in the column (dx, dz) away within a step of its height (the nearest), else -1."""
        nx, ny, nz = self.occ.shape
        S = round(self.step / LAYER)
        x, k, z = cells[:, 0] + dx, cells[:, 1], cells[:, 2] + dz
        inside = (x >= 0) & (x < nx) & (z >= 0) & (z < nz)
        found = np.full(len(cells), -1, dtype=np.int64)
        for dk in sorted(range(-S, S + 1), key=abs):
            kk = k + dk
            ok = inside & (kk >= 0) & (kk < ny) & (found < 0)
            found[ok] = self.idx[x[ok], kk[ok], z[ok]]
        return found

    def _edges(self):
        src, dst, w = [], [], []
        for dx, dz in DIRS:
            nb = self._neighbour(self.cells, dx, dz)
            ok = nb >= 0
            if dx and dz:                                                # no cutting a corner past a wall's end
                ok &= (self._neighbour(self.cells, dx, 0) >= 0) & (self._neighbour(self.cells, 0, dz) >= 0)
            a, b = np.nonzero(ok)[0], nb[ok]
            dy = np.abs(self.pos[b, 1] - self.pos[a, 1])
            src.append(a)
            dst.append(b)
            w.append(np.hypot(CELL * math.hypot(dx, dz), dy) + CLIMB * dy)
        src, dst, w = np.concatenate(src), np.concatenate(dst), np.concatenate(w)
        order = np.argsort(src, kind="stable")
        self.indptr = np.searchsorted(src[order], np.arange(len(self.cells) + 1)).tolist()
        self.nbrs, self.wts = dst[order].tolist(), w[order].tolist()
        self._trees = {}

    # -- queries
    def components(self):
        """Each node's connected piece of ground (0 is the largest)."""
        lab = [-1] * len(self.cells)
        sizes = []
        for s in range(len(lab)):
            if lab[s] >= 0:
                continue
            c, q, n = len(sizes), deque([s]), 0
            lab[s] = c
            while q:
                u = q.popleft()
                n += 1
                for j in range(self.indptr[u], self.indptr[u + 1]):
                    v = self.nbrs[j]
                    if lab[v] < 0:
                        lab[v] = c
                        q.append(v)
            sizes.append(n)
        rank = {c: r for r, c in enumerate(sorted(range(len(sizes)), key=lambda c: -sizes[c]))}
        return np.array([rank[c] for c in lab]), sorted(sizes, reverse=True)

    def clear_line(self, a, b, y):
        """Nothing solid between points a and b (x, z) at height y: no wall between an object and its spot."""
        n = max(2, int(math.dist(a, b) / (CELL / 3)) + 1)
        ky = int((y - self.origin[1]) / LAYER)
        for t in np.linspace(0, 1, n):
            ix = int((a[0] + (b[0] - a[0]) * t - self.origin[0]) / CELL)
            iz = int((a[1] + (b[1] - a[1]) * t - self.origin[2]) / CELL)
            if self.occ[ix, ky, iz]:
                return False
        return True

    def spot(self, p, reach=1.2, floor_tol=0.3, look=1.7, among=None):
        """The node a resident stands on to use something at p (its floor point): the nearest one on its floor, in
        reach, with nothing solid between it and p at head height, among the given nodes (a mask) if any. None when
        there's no such spot."""
        p = np.asarray(p, dtype=float)
        d = np.hypot(self.pos[:, 0] - p[0], self.pos[:, 2] - p[2])
        ok = (d <= reach) & (np.abs(self.pos[:, 1] - p[1]) <= floor_tol)
        if among is not None:
            ok &= among
        cand = np.nonzero(ok)[0]
        for n in cand[np.argsort(d[cand])]:
            if self.clear_line((self.pos[n, 0], self.pos[n, 2]), (p[0], p[2]), p[1] + look):
                return int(n)
        return None

    def tree(self, s):
        """Shortest walking distance (m) from node s to every node, and each node's step back toward s."""
        if s not in self._trees:
            dist = [math.inf] * len(self.cells)
            prev = [-1] * len(self.cells)
            dist[s] = 0.0
            heap = [(0.0, s)]
            ip, nb, wt = self.indptr, self.nbrs, self.wts
            while heap:
                d, u = heapq.heappop(heap)
                if d > dist[u]:
                    continue
                for j in range(ip[u], ip[u + 1]):
                    v, nd = nb[j], d + wt[j]
                    if nd < dist[v]:
                        dist[v], prev[v] = nd, u
                        heapq.heappush(heap, (nd, v))
            self._trees[s] = (dist, prev)
        return self._trees[s]

    def distance(self, a, b):
        return self.tree(a)[0][b]

    def path(self, a, b):
        """Node a to node b as world points, pulled straight where nothing is in the way."""
        dist, prev = self.tree(a)
        if math.isinf(dist[b]):
            return None
        nodes = [b]
        while nodes[-1] != a:
            nodes.append(prev[nodes[-1]])
        nodes.reverse()
        out, i = [nodes[0]], 0
        while i < len(nodes) - 1:
            j = len(nodes) - 1
            while j > i + 1 and not self._straight(nodes[i], nodes[j]):
                j = max(i + 1, i + (j - i) // 2) if j - i > 8 else j - 1
            out.append(nodes[j])
            i = j
        return [[round(float(v), 3) for v in self.pos[n]] for n in out]

    def _straight(self, a, b):
        """A straight walk from node a to node b crosses only walkable spots, each a step from the last, with the
        ground under it no further than SLOPE_TOL from the straight line's height (so a walk down a stair ends where
        the stair does, and a body moved along the line neither floats nor sinks)."""
        pa, pb = self.pos[a], self.pos[b]
        n = max(2, int(math.hypot(pb[0] - pa[0], pb[2] - pa[2]) / (CELL / 2)) + 1)
        ka, kb = int(self.cells[a, 1]), int(self.cells[b, 1])
        k = ka
        S, T = round(self.step / LAYER), round(SLOPE_TOL / LAYER)
        for t in np.linspace(0, 1, n)[1:]:
            ix = int((pa[0] + (pb[0] - pa[0]) * t - self.origin[0]) / CELL)
            iz = int((pa[2] + (pb[2] - pa[2]) * t - self.origin[2]) / CELL)
            col = self.idx[ix, max(0, k - S):k + S + 1, iz]
            hit = np.nonzero(col >= 0)[0]
            if not len(hit):
                return False
            k = max(0, k - S) + int(hit[np.argmin(np.abs(hit - (k - max(0, k - S))))])
            if abs(k - (ka + (kb - ka) * t)) > T:
                return False
        return abs(k - kb) <= 1

    def plan_png(self, path, marks=()):
        """A top view of the walkable ground, shaded by height, with marks [(x, z, (r, g, b))] on it."""
        from PIL import Image, ImageDraw
        nx, _, nz = self.occ.shape
        img = np.full((nz, nx, 3), 28, dtype=np.uint8)
        solid = self.occ.any(axis=1).T
        img[solid] = (70, 70, 76)
        y = self.pos[:, 1]
        t = (y - y.min()) / max(1e-6, y.max() - y.min())
        col = np.stack([90 + 150 * t, 200 - 60 * t, 120 + 100 * (1 - t)], 1).astype(np.uint8)
        order = np.argsort(y)                                            # upper floors drawn over lower ones
        img[self.cells[order, 2], self.cells[order, 0]] = col[order]
        im = Image.fromarray(img).resize((nx * 4, nz * 4), Image.NEAREST)
        d = ImageDraw.Draw(im)
        for x, z, rgb in marks:
            u, v = (x - self.origin[0]) / CELL * 4, (z - self.origin[2]) / CELL * 4
            d.ellipse([u - 6, v - 6, u + 6, v + 6], fill=rgb, outline=(0, 0, 0))
        im.save(path)


def main(argv):
    scene_path = argv[0]
    nav = Nav(json.load(open(scene_path)), open_parts=["door*", "*_door", "gate_rolling", "grass"])
    lab, sizes = nav.components()
    print(f"{len(nav.cells)} spots to stand, grid {nav.occ.shape}; connected pieces: {sizes[:8]}")
    if "--png" in argv:
        nav.plan_png(argv[argv.index("--png") + 1])


if __name__ == "__main__":
    main(sys.argv[1:])
