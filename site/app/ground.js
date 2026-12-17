// Diggable solid ground (DESIGN.md section 11). A kit part with a `volume` in kit.json is a block of samples
// `cell` metres apart: an int8 signed distance to the surface (positive = solid, `unit` metres a step) and a
// material byte (0 = air, else 1 + its row in the kit's `solid.materials`). The kit ships the recipe's result,
// the base. A placed part keeps its own copy, digs into it, re-meshes only the chunks a dig touched and saves
// only the chunks that differ from the base: the layout's `v`, { "x<cx>y<cy>z<cz>": base64(zlib(distances,
// then materials, of the chunk's own samples, x fastest, then y, then z)) }.
import * as THREE from "three";
import { findPart, getKit, sharedMaterial } from "./kits.js";
import { clipGeometry } from "./crop.js";

const bases = new Map();      // "kit/part" -> Promise<{ d, m, top }>
const states = new WeakMap(); // a placed part's model -> its live volume
const textures = new THREE.TextureLoader();

export const hasVolume = (kitId, partId) => !!findPart(kitId, partId)?.volume;
export const isSolid = (model) => !!model && states.has(model);

// ---------------------------------------------------------------- bytes
const inflate = async (stream) =>
  new Uint8Array(await new Response(stream.pipeThrough(new DecompressionStream("deflate"))).arrayBuffer());
const deflate = async (bytes) =>
  new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer());
function toBase64(bytes) {
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}
const fromBase64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));

function loadBase(kit, part) {
  const key = kit.id + "/" + part.id;
  if (!bases.has(key)) {
    const job = (async () => {
      if (typeof DecompressionStream !== "function") throw new Error("Digging needs a newer browser (iOS 16.4 or later).");
      const res = await fetch(kit.base + part.volume.file);
      if (!res.ok) throw new Error(`Couldn't load ${part.label}'s ground (${res.status})`);
      const bytes = await inflate(res.body);
      const [nx, ny, nz] = part.volume.dims, n = nx * ny * nz;
      if (bytes.length !== 2 * n) throw new Error(`${part.label}: the ground file is damaged`);
      const d = new Int8Array(bytes.buffer, 0, n), m = bytes.subarray(n);
      // the highest solid sample of each column: air above it is open sky, air below it is a tunnel
      const top = new Int16Array(nx * nz).fill(-1);
      for (let z = 0; z < nz; z++) for (let y = 0; y < ny; y++) {
        const row = nx * (y + ny * z);
        for (let x = 0; x < nx; x++) if (d[row + x] > 0) top[x + nx * z] = y;
      }
      return { d, m, top };
    })();
    job.catch(() => bases.delete(key));
    bases.set(key, job);
  }
  return bases.get(key);
}

/** The vertex colours hold how much light reaches each spot (from 0.12 shut in to 1 under open sky). The viewer
 *  has no shadows, so without them the inside of a tunnel would be lit like open ground. They darken the colour,
 *  so all diffuse light; this dims the reflections by them too. */
function shadeHoles(shader) {
  shader.fragmentShader = shader.fragmentShader.replace("#include <aomap_fragment>", `#include <aomap_fragment>
#ifdef USE_COLOR
	reflectedLight.directSpecular *= vColor.r;
	reflectedLight.indirectSpecular *= vColor.r;
#endif`);
}

/** Slot 0 is the tile's baked ground, then one material per material byte. */
function materialsFor(kit, part, model) {
  let top = null;
  model.traverse((o) => { if (o.isMesh && o.material?.name === part.volume.top) top = o.material; });
  const tex = (file, srgb) => {
    const t = textures.load(kit.base + file);
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    if (srgb) t.colorSpace = THREE.SRGBColorSpace;
    return t;
  };
  const baked = top ? sharedMaterial(kit.id, top.name + "#solid", () => Object.assign(top.clone(), { vertexColors: true, onBeforeCompile: shadeHoles }))
    : new THREE.MeshStandardMaterial({ color: 0x6b6250, roughness: 1, vertexColors: true, onBeforeCompile: shadeHoles });
  return [baked, ...kit.solid.materials.map((row) => sharedMaterial(kit.id, row.name, () => new THREE.MeshStandardMaterial({
    name: row.name, map: tex(row.map, true), normalMap: tex(row.normalMap), roughness: row.roughness, vertexColors: true,
    onBeforeCompile: shadeHoles,
  })))];
}

// ---------------------------------------------------------------- chunks
const key = (cx, cy, cz) => `x${cx}y${cy}z${cz}`;
/** The samples a chunk saves: its 32 per axis, and the last chunk also the block's last sample. */
const own = (c, C, n) => [c * C, c === (n - 1) / C - 1 ? n : (c + 1) * C];

function forChunks(st, fn) {
  for (let cz = 0; cz < st.cn[2]; cz++) for (let cy = 0; cy < st.cn[1]; cy++) for (let cx = 0; cx < st.cn[0]; cx++) fn(cx, cy, cz);
}

function blockOf(st, cx, cy, cz) {
  const { nx, ny, nz, C } = st;
  const [x0, x1] = own(cx, C, nx), [y0, y1] = own(cy, C, ny), [z0, z1] = own(cz, C, nz);
  return { x0, x1, y0, y1, z0, z1, size: (x1 - x0) * (y1 - y0) * (z1 - z0) };
}

/** A chunk's own samples as bytes (distances, then materials), or null when they match the base. */
function chunkBytes(st, cx, cy, cz) {
  const { nx, ny, d, m, base } = st;
  const b = blockOf(st, cx, cy, cz);
  const out = new Uint8Array(2 * b.size);
  let k = 0, differs = false;
  for (let z = b.z0; z < b.z1; z++) for (let y = b.y0; y < b.y1; y++) for (let x = b.x0; x < b.x1; x++, k++) {
    const i = x + nx * (y + ny * z);
    out[k] = d[i] & 255;
    out[b.size + k] = m[i];
    if (d[i] !== base.d[i] || m[i] !== base.m[i]) differs = true;
  }
  return differs ? out : null;
}

async function applyChunk(st, name, text) {
  const hit = /^x(\d+)y(\d+)z(\d+)$/.exec(name);
  if (!hit || typeof text !== "string") return false;
  const [cx, cy, cz] = hit.slice(1).map(Number);
  if (cx >= st.cn[0] || cy >= st.cn[1] || cz >= st.cn[2]) return false;
  const b = blockOf(st, cx, cy, cz);
  const bytes = await inflate(new Blob([fromBase64(text)]).stream());
  if (bytes.length !== 2 * b.size) return false;
  const { nx, ny, d, m } = st;
  let k = 0;
  for (let z = b.z0; z < b.z1; z++) for (let y = b.y0; y < b.y1; y++) for (let x = b.x0; x < b.x1; x++, k++) {
    const i = x + nx * (y + ny * z);
    d[i] = (bytes[k] << 24) >> 24;
    m[i] = bytes[b.size + k];
  }
  st.saved.set(name, text);
  return true;
}

// ---------------------------------------------------------------- surface nets
// Each cell with both solid and air corners gets one vertex, at the mean of the crossings on its edges; each
// edge between a solid and an air sample gets a quad joining the four cells around it, in the solid sample's
// material. Untouched, upward-looking faces of the natural surface where the ground has cover (soil, scree…)
// take the tile's baked ground texture (slot 0); everything else, bare rock included, takes its material's
// tiling texture, projected along the face's main axis.
const EDGES = [[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]];

/** How open a surface point is to the sky: the share of five rays (along the normal and tilted around it) that
 *  reach open sky (air above the ground as built) or leave the block within 12 m. Air in a dug hole or a tunnel
 *  isn't sky, so holes and tunnels come out darker than open ground (the viewer has no shadows). */
function openness(st, px, py, pz, n0, n1, n2) {
  const { nx, ny, nz, cell, d, origin: [ox, oy, oz] } = st, top = st.base.top;
  let t0 = n2, t1 = 0, t2 = -n0; // a tangent: n x up, or n x x when n is near vertical
  if (Math.abs(n1) > 0.9) { t0 = 0; t1 = n2; t2 = -n1; }
  const tl = Math.hypot(t0, t1, t2) || 1;
  t0 /= tl; t1 /= tl; t2 /= tl;
  const b0 = n1 * t2 - n2 * t1, b1 = n2 * t0 - n0 * t2, b2 = n0 * t1 - n1 * t0;
  let free = 0;
  for (let r = 0; r < 5; r++) {
    const k = r === 0 ? 0 : 0.9, a = r === 1 ? 1 : r === 2 ? -1 : 0, b = r === 3 ? 1 : r === 4 ? -1 : 0;
    let dx = n0 + k * (a * t0 + b * b0), dy = n1 + k * (a * t1 + b * b1), dz = n2 + k * (a * t2 + b * b2);
    const l = Math.hypot(dx, dy, dz);
    dx /= l; dy /= l; dz /= l;
    for (let step = 1; step <= 16; step++) {
      const s = 0.75 * step - 0.25;
      const x = Math.round((px + dx * s - ox) / cell), y = Math.round((py + dy * s - oy) / cell), z = Math.round((pz + dz * s - oz) / cell);
      if (x < 0 || y < 0 || z < 0 || x >= nx || y >= ny || z >= nz || y > top[x + nx * z]) { free++; break; }
      if (d[x + nx * (y + ny * z)] > 0) break;
    }
  }
  return free / 5;
}

let scratch = null;

function meshChunk(st, cx, cy, cz) {
  const { nx, ny, nz, C, d, m, base, cell, origin: [ox, oy, oz], repeat } = st;
  const sy = nx, sz = nx * ny, W = C + 1, WW = W * W;
  const x0 = cx * C, y0 = cy * C, z0 = cz * C;
  if (!scratch || scratch.W !== W) {
    scratch = { W, cellPos: new Float32Array(W * WW * 3), cellNrm: new Float32Array(W * WW * 3),
      has: new Uint8Array(W * WW), out: new Int32Array(W * WW * 4), open: new Int16Array(W * WW), c: new Float32Array(8) };
  }
  const { cellPos, cellNrm, has, out, open, c } = scratch;
  has.fill(0);
  out.fill(-1);
  open.fill(-1);
  // pass 1: a vertex in every cell the surface passes through (cells x0-1 .. x0+C-1, so quads can reach back)
  for (let k = 0; k < W; k++) {
    const z = z0 - 1 + k;
    if (z < 0 || z > nz - 2) continue;
    for (let j = 0; j < W; j++) {
      const y = y0 - 1 + j;
      if (y < 0 || y > ny - 2) continue;
      for (let i = 0; i < W; i++) {
        const x = x0 - 1 + i;
        if (x < 0 || x > nx - 2) continue;
        const p = x + sy * y + sz * z;
        c[0] = d[p]; c[1] = d[p + 1]; c[2] = d[p + sy]; c[3] = d[p + 1 + sy];
        c[4] = d[p + sz]; c[5] = d[p + 1 + sz]; c[6] = d[p + sy + sz]; c[7] = d[p + 1 + sy + sz];
        let solid = 0;
        for (let q = 0; q < 8; q++) if (c[q] > 0) solid++;
        if (solid === 0 || solid === 8) continue;
        let u = 0, v = 0, w = 0, n = 0;
        for (const [a, b] of EDGES) {
          if ((c[a] > 0) === (c[b] > 0)) continue;
          const t = c[a] / (c[a] - c[b]);
          u += (a & 1) + ((b & 1) - (a & 1)) * t;
          v += ((a >> 1) & 1) + (((b >> 1) & 1) - ((a >> 1) & 1)) * t;
          w += (a >> 2) + ((b >> 2) - (a >> 2)) * t;
          n++;
        }
        u /= n; v /= n; w /= n;
        // the outward normal: minus the gradient of the cell's trilinear distance at the vertex
        const gx = (1 - v) * (1 - w) * (c[1] - c[0]) + v * (1 - w) * (c[3] - c[2]) + (1 - v) * w * (c[5] - c[4]) + v * w * (c[7] - c[6]);
        const gy = (1 - u) * (1 - w) * (c[2] - c[0]) + u * (1 - w) * (c[3] - c[1]) + (1 - u) * w * (c[6] - c[4]) + u * w * (c[7] - c[5]);
        const gz = (1 - u) * (1 - v) * (c[4] - c[0]) + u * (1 - v) * (c[5] - c[1]) + (1 - u) * v * (c[6] - c[2]) + u * v * (c[7] - c[3]);
        const len = Math.hypot(gx, gy, gz) || 1;
        const li = i + W * j + WW * k;
        has[li] = 1;
        cellPos[li * 3] = ox + (x + u) * cell; cellPos[li * 3 + 1] = oy + (y + v) * cell; cellPos[li * 3 + 2] = oz + (z + w) * cell;
        cellNrm[li * 3] = -gx / len; cellNrm[li * 3 + 1] = -gy / len; cellNrm[li * 3 + 2] = -gz / len;
      }
    }
  }
  // pass 2: a quad for every solid/air edge that starts at one of this chunk's samples
  const pos = [], nrm = [], uv = [], col = [], groups = st.mats.map(() => []);
  const vertex = (li, kind) => {
    const slot = li * 4 + kind;
    if (out[slot] >= 0) return out[slot];
    const px = cellPos[li * 3], py = cellPos[li * 3 + 1], pz = cellPos[li * 3 + 2];
    const n0 = cellNrm[li * 3], n1 = cellNrm[li * 3 + 1], n2 = cellNrm[li * 3 + 2];
    pos.push(px, py, pz);
    nrm.push(n0, n1, n2);
    if (open[li] < 0) open[li] = Math.round(255 * (0.12 + 0.88 * openness(st, px, py, pz, n0, n1, n2)));
    col.push(open[li], open[li], open[li]);
    if (kind === 0) uv.push((px - ox) / st.span[0], (pz - oz) / st.span[2]);   // the baked tile texture
    else if (kind === 1) uv.push(pz / repeat, py / repeat);                       // faces looking along x
    else if (kind === 2) uv.push(px / repeat, pz / repeat);                       // along y
    else uv.push(px / repeat, py / repeat);                                       // along z
    return (out[slot] = pos.length / 3 - 1);
  };
  const cellAt = (x, y, z) => {
    if (x < 0 || y < 0 || z < 0 || x > nx - 2 || y > ny - 2 || z > nz - 2) return -1;
    const li = (x - x0 + 1) + W * (y - y0 + 1) + WW * (z - z0 + 1);
    return has[li] ? li : -1;
  };
  const quad = (p, off, axis, x, y, z, solidFirst) => {
    // the four cells around the edge, counter-clockwise seen from +axis
    let q;
    if (axis === 0) q = [cellAt(x, y - 1, z - 1), cellAt(x, y, z - 1), cellAt(x, y, z), cellAt(x, y - 1, z)];
    else if (axis === 1) q = [cellAt(x - 1, y, z - 1), cellAt(x - 1, y, z), cellAt(x, y, z), cellAt(x, y, z - 1)];
    else q = [cellAt(x - 1, y - 1, z), cellAt(x, y - 1, z), cellAt(x, y, z), cellAt(x - 1, y, z)];
    if (q[0] < 0 || q[1] < 0 || q[2] < 0 || q[3] < 0) return;
    const sIdx = solidFirst ? p : p + off, aIdx = solidFirst ? p + off : p;
    // face normal from the diagonals, pointing out of the solid
    const P = (li, k) => cellPos[li * 3 + k];
    const ax = P(q[2], 0) - P(q[0], 0), ay = P(q[2], 1) - P(q[0], 1), az = P(q[2], 2) - P(q[0], 2);
    const bx = P(q[3], 0) - P(q[1], 0), by = P(q[3], 1) - P(q[1], 1), bz = P(q[3], 2) - P(q[1], 2);
    const sign = solidFirst ? 1 : -1;
    const fx = (ay * bz - az * by) * sign, fy = (az * bx - ax * bz) * sign, fz = (ax * by - ay * bx) * sign;
    const fl = Math.hypot(fx, fy, fz) || 1;
    const ac = aIdx % sz, column = (ac % nx) + nx * Math.floor(aIdx / sz);
    // the recipe's own surface: this crossing was there as built and has moved less than a cell, under open sky
    const natural = base.d[sIdx] > 0 && base.d[aIdx] <= 0 && m[sIdx] === base.m[sIdx] && Math.abs(d[sIdx] - base.d[sIdx]) <= 32 &&
      Math.abs(d[aIdx] - base.d[aIdx]) <= 32 && Math.floor(ac / nx) > base.top[column];
    let kind, slot;
    if (natural && fy / fl >= 0.5 && st.cover[m[sIdx]]) { kind = 0; slot = 0; }
    else {
      const X = Math.abs(fx), Y = Math.abs(fy), Z = Math.abs(fz);
      kind = X >= Y && X >= Z ? 1 : Y >= Z ? 2 : 3;
      slot = Math.min(m[sIdx] || 1, st.mats.length - 1);
    }
    const [a, b, cc, e] = q.map((li) => vertex(li, kind));
    if (solidFirst) groups[slot].push(a, b, cc, a, cc, e);
    else groups[slot].push(a, cc, b, a, e, cc);
  };
  const xe = Math.min(x0 + C, nx), ye = Math.min(y0 + C, ny), ze = Math.min(z0 + C, nz);
  for (let z = z0; z < ze; z++) for (let y = y0; y < ye; y++) for (let x = x0; x < xe; x++) {
    const p = x + sy * y + sz * z, s = d[p] > 0;
    if (x + 1 < nx && (d[p + 1] > 0) !== s) quad(p, 1, 0, x, y, z, s);
    if (y + 1 < ny && (d[p + sy] > 0) !== s) quad(p, sy, 1, x, y, z, s);
    if (z + 1 < nz && (d[p + sz] > 0) !== s) quad(p, sz, 2, x, y, z, s);
  }
  if (!pos.length) return null;
  let geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute("normal", new THREE.Float32BufferAttribute(nrm, 3));
  geo.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
  geo.setAttribute("color", new THREE.BufferAttribute(Uint8Array.from(col), 3, true));
  const index = [];
  groups.forEach((g, slot) => {
    if (!g.length) return;
    geo.addGroup(index.length, g.length, slot);
    for (const i of g) index.push(i);
  });
  geo.setIndex(index);
  if (st.planes?.length) {
    const cut = clipGeometry(geo, st.planes);
    geo.dispose();
    geo = cut;
    if (!geo.attributes.position.count) { geo.dispose(); return null; }
  }
  geo.computeBoundingBox();
  geo.computeBoundingSphere();
  geo.userData.owned = true; // made for this placed part: freed when it goes (see dispose.js)
  return geo;
}

function remesh(st, cx, cy, cz) {
  const name = key(cx, cy, cz);
  const old = st.meshes.get(name);
  const geo = meshChunk(st, cx, cy, cz);
  if (old) { old.geometry.dispose(); old.removeFromParent(); st.meshes.delete(name); }
  if (!geo) return;
  const mesh = new THREE.Mesh(geo, st.mats);
  mesh.name = "ground_" + name;
  st.group.add(mesh);
  st.meshes.set(name, mesh);
}

// ---------------------------------------------------------------- loose rubble
// Stones and driftwood (the materials in volume.loose) rest on the ground. When digging takes the ground from
// under one, it drops onto what is left below it. Where they lie follows from the ground alone, so the layout
// saves nothing for them.
const piecesCache = new WeakMap(); // shared kit geometry -> its separate pieces

/** The separate pieces of a merged rubble mesh: vertices joined by triangles or by sharing a position. */
function piecesOf(geometry) {
  if (piecesCache.has(geometry)) return piecesCache.get(geometry);
  const pos = geometry.attributes.position, n = pos.count, idx = geometry.index.array;
  const parent = Int32Array.from({ length: n }, (_, i) => i);
  const find = (a) => { while (parent[a] !== a) a = parent[a] = parent[parent[a]]; return a; };
  const join = (a, b) => { a = find(a); b = find(b); if (a !== b) parent[a] = b; };
  for (let i = 0; i < idx.length; i += 3) { join(idx[i], idx[i + 1]); join(idx[i], idx[i + 2]); }
  const at = new Map(); // vertices split for UVs or normals still belong to the same piece
  for (let i = 0; i < n; i++) {
    const k = `${pos.getX(i).toFixed(4)},${pos.getY(i).toFixed(4)},${pos.getZ(i).toFixed(4)}`;
    if (at.has(k)) join(i, at.get(k)); else at.set(k, i);
  }
  const byRoot = new Map();
  for (let i = 0; i < n; i++) {
    const r = find(i);
    if (!byRoot.has(r)) byRoot.set(r, { verts: [], min: [Infinity, Infinity, Infinity], max: [-Infinity, -Infinity, -Infinity] });
    const p = byRoot.get(r);
    p.verts.push(i);
    for (let a = 0; a < 3; a++) {
      const v = pos.getComponent(i, a);
      p.min[a] = Math.min(p.min[a], v); p.max[a] = Math.max(p.max[a], v);
    }
  }
  const pieces = [...byRoot.values()];
  piecesCache.set(geometry, pieces);
  return pieces;
}

function findLoose(st, model, vol) {
  st.loose = [];
  if (st.planes?.length) return; // a cropped part's rubble is cut up: it stays where it is
  const names = new Set(vol.loose || []), same = new THREE.Matrix4();
  model.updateMatrixWorld(true);
  const toModel = model.matrixWorld.clone().invert();
  model.traverse((o) => {
    if (!o.isMesh || !o.geometry.index || !names.has(o.material?.name)) return;
    if (!toModel.clone().multiply(o.matrixWorld).equals(same)) return; // only meshes in the model's own space
    st.loose.push({ mesh: o, shared: o.geometry, pieces: piecesOf(o.geometry), drop: null });
  });
}

/** Height of the ground's surface below `y` in the sample column nearest (x, z), in distances `d`. */
function groundBelow(st, d, x, z, y) {
  const { nx, ny, nz, cell, origin: [ox, oy, oz] } = st;
  const ix = Math.round((x - ox) / cell), iz = Math.round((z - oz) / cell);
  let iy = Math.min(ny - 2, Math.floor((y - oy) / cell));
  if (ix < 0 || iz < 0 || ix >= nx || iz >= nz || iy < 0) return -Infinity;
  const col = ix + nx * ny * iz;
  if (d[col + nx * (iy + 1)] > 0) return y; // in the ground already
  for (; iy >= 0; iy--) {
    const a = d[col + nx * iy];
    if (a > 0) return oy + (iy + a / (a - d[col + nx * (iy + 1)])) * cell;
  }
  return -Infinity;
}

/** Drops every piece of rubble whose ground was dug away onto the ground left below it. */
function settle(st) {
  for (const L of st.loose) {
    let pos = null;
    L.pieces.forEach((p, k) => {
      const fallen = L.drop?.[k] || 0, h = p.max[1] - p.min[1], bottom = p.min[1] - fallen;
      const cx = (p.min[0] + p.max[0]) / 2, cz = (p.min[2] + p.max[2]) / 2;
      const dx = (p.max[0] - p.min[0]) * 0.3, dz = (p.max[2] - p.min[2]) * 0.3;
      const feet = [[cx, cz], [cx - dx, cz], [cx + dx, cz], [cx, cz - dz], [cx, cz + dz]];
      const under = (d, y) => Math.max(...feet.map(([x, z]) => groundBelow(st, d, x, z, y)));
      const ground = under(st.d, bottom + 0.3 * h);
      // falls only where digging took its ground: pieces the recipe left a little proud stay put
      if (ground > bottom - 0.1 || ground === -Infinity || under(st.base.d, p.min[1] + 0.3 * h) < p.min[1] - 0.1) return;
      const fall = bottom - ground + 0.15 * h; // settles a little into the ground it lands on
      if (!pos) {
        if (L.mesh.geometry === L.shared) { L.mesh.geometry = L.shared.clone(); L.mesh.geometry.userData.owned = true; }
        pos = L.mesh.geometry.attributes.position;
        L.drop ??= new Float32Array(L.pieces.length);
      }
      for (const v of p.verts) pos.setY(v, pos.getY(v) - fall);
      L.drop[k] = fallen + fall;
    });
    if (pos) {
      pos.needsUpdate = true;
      L.mesh.geometry.computeBoundingBox();
      L.mesh.geometry.computeBoundingSphere();
    }
  }
}

// ---------------------------------------------------------------- the API the editor uses
/**
 * Turns a freshly instantiated terrain part into solid ground: its glTF ground (top and skirt) is replaced by
 * meshes of the volume, with the saved chunks `v` applied. `planes` (crop, in the model's space) are kept for
 * re-meshing; the caller clips the first meshes itself, as it does for any part.
 */
export async function makeSolid(model, kitId, partId, v, planes) {
  const kit = getKit(kitId), part = findPart(kitId, partId);
  const vol = part?.volume, s = kit?.solid;
  if (!vol || !s) return false;
  const base = await loadBase(kit, part);
  const [nx, ny, nz] = vol.dims, C = s.chunk;
  const st = {
    nx, ny, nz, C, cell: s.cell, unit: s.unit, repeat: s.repeat_m, origin: vol.origin,
    span: [(nx - 1) * s.cell, (ny - 1) * s.cell, (nz - 1) * s.cell],
    cn: [(nx - 1) / C, (ny - 1) / C, (nz - 1) / C], base, d: base.d.slice(), m: base.m.slice(),
    mats: materialsFor(kit, part, model), group: new THREE.Group(), meshes: new Map(), saved: new Map(),
    planes: planes || null, cover: Uint8Array.from([0, ...s.materials.map((row) => (row.cover ? 1 : 0))]),
  };
  if (v && typeof v === "object") {
    for (const [name, text] of Object.entries(v)) {
      if (!(await applyChunk(st, name, text))) console.warn(`Skipped a saved ground chunk (${name}) that doesn't fit.`);
    }
  }
  const replaced = new Set(vol.replaces || [vol.top]);
  const gone = [];
  model.traverse((o) => { if (o.isMesh && replaced.has(o.material?.name)) gone.push(o); });
  gone.forEach((o) => o.removeFromParent()); // shared kit geometry: nothing to free
  st.group.name = "solid_ground";
  model.add(st.group);
  forChunks(st, (cx, cy, cz) => remesh(st, cx, cy, cz));
  findLoose(st, model, vol);
  if (st.saved.size) settle(st);
  states.set(model, st);
  return true;
}

/** The chunk meshes, for aiming a dig. */
export const meshesOf = (model) => states.get(model)?.group || null;

/** Changed chunks, for the layout (`v`), or undefined when the ground is as built. */
export function savedChunks(model) {
  const st = states.get(model);
  return st?.saved.size ? Object.fromEntries(st.saved) : undefined;
}

/** How much of the ground differs from the recipe: changed chunks and their size in the saved layout. */
export function digStats(model) {
  const st = states.get(model);
  let bytes = 0;
  st?.saved.forEach((t) => { bytes += t.length; });
  return { chunks: st?.saved.size || 0, bytes, total: st ? st.cn[0] * st.cn[1] * st.cn[2] : 0 };
}

async function resave(st, cxs, cys, czs) {
  const jobs = [];
  for (let cz = czs[0]; cz <= czs[1]; cz++) for (let cy = cys[0]; cy <= cys[1]; cy++) for (let cx = cxs[0]; cx <= cxs[1]; cx++) {
    const bytes = chunkBytes(st, cx, cy, cz);
    jobs.push([key(cx, cy, cz), bytes && deflate(bytes)]);
  }
  const done = await Promise.all(jobs.map(async ([name, packed]) => [name, packed && toBase64(await packed)]));
  for (const [name, text] of done) { // all at once, so a save never sees half a dig
    if (text) st.saved.set(name, text);
    else st.saved.delete(name);
  }
}

/**
 * Digs a sphere out of the ground: `center` and `radius` in the model's own space (metres). The bottom layer of
 * samples is never dug, so a hole can't open the block's floor. Resolves to the number of samples changed.
 */
export async function dig(model, center, radius) {
  const st = states.get(model);
  if (!st || !(radius > 0)) return 0;
  const { nx, ny, nz, C, cell, unit, d, m, origin: [ox, oy, oz] } = st;
  const reach = radius + 128 * unit; // a sample further from the centre than this can't change
  const range = (v, o, n, min) => [Math.max(min, Math.floor((v - reach - o) / cell)), Math.min(n - 1, Math.ceil((v + reach - o) / cell))];
  const [xa, xb] = range(center.x, ox, nx, 0), [ya, yb] = range(center.y, oy, ny, 1), [za, zb] = range(center.z, oz, nz, 0);
  const lo = [Infinity, Infinity, Infinity], hi = [-1, -1, -1];
  let changed = 0;
  for (let z = za; z <= zb; z++) for (let y = ya; y <= yb; y++) for (let x = xa; x <= xb; x++) {
    const dist = Math.hypot(ox + x * cell - center.x, oy + y * cell - center.y, oz + z * cell - center.z) - radius;
    const steps = Math.round(dist / unit);
    const q = dist > 0 ? Math.min(127, Math.max(1, steps)) : Math.max(-127, Math.min(0, steps));
    const i = x + nx * (y + ny * z);
    if (q >= d[i]) continue;
    d[i] = q;
    if (q <= 0) m[i] = 0;
    changed++;
    lo[0] = Math.min(lo[0], x); lo[1] = Math.min(lo[1], y); lo[2] = Math.min(lo[2], z);
    hi[0] = Math.max(hi[0], x); hi[1] = Math.max(hi[1], y); hi[2] = Math.max(hi[2], z);
  }
  if (!changed) return 0;
  // re-mesh the chunks whose cells use a changed sample (cells reach one sample back into the chunk before)
  const span = (a) => [Math.max(0, Math.ceil(lo[a] / C) - 1), Math.min(st.cn[a] - 1, Math.floor((hi[a] + 1) / C))];
  const [sx, sy, sz] = [span(0), span(1), span(2)];
  for (let cz = sz[0]; cz <= sz[1]; cz++) for (let cy = sy[0]; cy <= sy[1]; cy++) for (let cx = sx[0]; cx <= sx[1]; cx++) remesh(st, cx, cy, cz);
  // save the chunks that own a changed sample
  const owner = (a, n) => [Math.min(Math.floor(lo[a] / C), st.cn[a] - 1), Math.min(Math.floor(hi[a] / C), st.cn[a] - 1)];
  await resave(st, owner(0, nx), owner(1, ny), owner(2, nz));
  settle(st);
  return changed;
}

/** Puts the ground back as the recipe built it. Resolves to true if anything changed. */
export async function resetDigs(model) {
  const st = states.get(model);
  if (!st?.saved.size) return false;
  st.d.set(st.base.d);
  st.m.set(st.base.m);
  st.saved.clear();
  forChunks(st, (cx, cy, cz) => remesh(st, cx, cy, cz));
  for (const L of st.loose) { // rubble back where it was built
    if (L.mesh.geometry !== L.shared) { L.mesh.geometry.dispose(); L.mesh.geometry = L.shared; }
    L.drop = null;
  }
  return true;
}
