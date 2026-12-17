// Cropping: really cutting a part's geometry with a box, plus the on-screen crop box tool.
import * as THREE from "three";

// ---------------------------------------------------------------- geometry clipping
const EPS = 1e-6;
const KEEP = ["position", "normal", "uv", "uv1", "color", "tangent"];

/**
 * Clips a BufferGeometry to the inside (distance >= 0) of every plane. Planes are in the geometry's own space.
 * Triangles crossing a plane are cut (attributes interpolated). Returns a new non-indexed geometry;
 * material groups are kept. Cut openings are left open.
 */
export function clipGeometry(geometry, planes) {
  const src = geometry.index ? geometry.toNonIndexed() : geometry;
  const names = KEEP.filter((n) => src.attributes[n]);
  const attrs = names.map((n) => src.attributes[n]);
  const out = names.map(() => []);
  const groupsIn = src.groups.length ? src.groups : [{ start: 0, count: src.attributes.position.count, materialIndex: 0 }];
  const groupsOut = [];
  const read = (i) => attrs.map((a) => {
    const v = [];
    for (let k = 0; k < a.itemSize; k++) v.push(a.array[i * a.itemSize + k] * 1); // plain numbers
    return v;
  });
  const lerp = (a, b, t) => a.map((va, ai) => va.map((x, k) => x + (b[ai][k] - x) * t));
  const pos = new THREE.Vector3();
  const dist = (vtx, plane) => plane.distanceToPoint(pos.fromArray(vtx[0]));
  let written = 0;

  for (const g of groupsIn) {
    const start = written;
    for (let i = g.start; i + 2 < g.start + g.count; i += 3) {
      let poly = [read(i), read(i + 1), read(i + 2)];
      for (const plane of planes) {
        if (!poly.length) break;
        const next = [];
        for (let k = 0; k < poly.length; k++) {
          const a = poly[k], b = poly[(k + 1) % poly.length];
          const da = dist(a, plane), db = dist(b, plane);
          if (da >= -EPS) next.push(a);
          if ((da >= -EPS) !== (db >= -EPS)) next.push(lerp(a, b, da / (da - db)));
        }
        poly = next;
      }
      for (let k = 1; k + 1 < poly.length; k++) {
        for (const v of [poly[0], poly[k], poly[k + 1]]) {
          v.forEach((vals, ai) => out[ai].push(...vals));
          written++;
        }
      }
    }
    if (written > start) groupsOut.push({ start, count: written - start, materialIndex: g.materialIndex ?? 0 });
  }

  const geo = new THREE.BufferGeometry();
  names.forEach((n, ai) => {
    const a = attrs[ai];
    const arr = new Float32Array(out[ai]);
    if (n === "normal") for (let k = 0; k < arr.length; k += 3) { // re-normalise after interpolation
      const l = Math.hypot(arr[k], arr[k + 1], arr[k + 2]) || 1;
      arr[k] /= l; arr[k + 1] /= l; arr[k + 2] /= l;
    }
    geo.setAttribute(n, new THREE.BufferAttribute(arr, a.itemSize, a.normalized));
  });
  if (geometry.groups.length) groupsOut.forEach((g) => geo.addGroup(g.start, g.count, g.materialIndex));
  geo.computeBoundingBox();
  geo.computeBoundingSphere();
  geo.userData.owned = true; // made for one placed part: freed when that part goes (see dispose.js)
  return geo;
}

/**
 * Clips every mesh under `root` by planes given in root's own space. Empty meshes are removed.
 * Instanced meshes (a tree's leaves) keep the copies whose centre is inside: each copy is a whole leaf.
 */
export function clipObject(root, planes) {
  root.updateMatrixWorld(true);
  const rootInv = root.matrixWorld.clone().invert();
  const empty = [];
  root.traverse((o) => {
    if (!o.isMesh) return;
    // planes from root space into this mesh's space
    const meshToRoot = rootInv.clone().multiply(o.matrixWorld);
    const rootToMesh = meshToRoot.clone().invert();
    const local = planes.map((p) => p.clone().applyMatrix4(rootToMesh));
    if (o.isInstancedMesh) keepInstances(o, local);
    else o.geometry = clipGeometry(o.geometry, local);
    if (!o.geometry.attributes.position.count || (o.isInstancedMesh && !o.count)) empty.push(o);
  });
  empty.forEach((o) => o.removeFromParent());
  return root;
}

/** Keeps the copies of an instanced mesh whose centre is inside every plane (planes in the mesh's space). */
function keepInstances(o, planes) {
  const g = o.geometry, m = new THREE.Matrix4(), p = new THREE.Vector3(), keep = [];
  if (!g.boundingSphere) g.computeBoundingSphere();
  for (let i = 0; i < o.count; i++) {
    o.getMatrixAt(i, m);
    p.copy(g.boundingSphere.center).applyMatrix4(m);
    if (planes.every((pl) => pl.distanceToPoint(p) >= -EPS)) keep.push(i);
  }
  const pick = (a) => {
    const arr = new a.array.constructor(keep.length * a.itemSize);
    keep.forEach((i, k) => arr.set(a.array.subarray(i * a.itemSize, (i + 1) * a.itemSize), k * a.itemSize));
    return new THREE.InstancedBufferAttribute(arr, a.itemSize, a.normalized);
  };
  o.instanceMatrix = pick(o.instanceMatrix); // this placed copy's own buffers (clone() copies them)
  if (o.instanceColor) o.instanceColor = pick(o.instanceColor);
  o.count = keep.length;
  // the exact box of what's left, so the cropped piece's pivot lands on its real bottom
  const box = new THREE.Box3(), pos = g.attributes.position;
  for (let i = 0; i < o.count; i++) {
    o.getMatrixAt(i, m);
    for (let k = 0; k < pos.count; k++) box.expandByPoint(p.fromBufferAttribute(pos, k).applyMatrix4(m));
  }
  o.boundingBox = box;
  o.boundingSphere = null;
}

export const planesFromArrays = (arr) => (arr || []).map(([x, y, z, c]) => new THREE.Plane(new THREE.Vector3(x, y, z), c));

/** The six inward-facing planes of a world-space box. */
export function boxPlanes(box) {
  return [
    new THREE.Plane(new THREE.Vector3(1, 0, 0), -box.min.x), new THREE.Plane(new THREE.Vector3(-1, 0, 0), box.max.x),
    new THREE.Plane(new THREE.Vector3(0, 1, 0), -box.min.y), new THREE.Plane(new THREE.Vector3(0, -1, 0), box.max.y),
    new THREE.Plane(new THREE.Vector3(0, 0, 1), -box.min.z), new THREE.Plane(new THREE.Vector3(0, 0, -1), box.max.z),
  ];
}

// ---------------------------------------------------------------- crop box tool
const AXES = ["x", "y", "z"];
const AXIS_COLOR = { x: 0xff6b6b, y: 0x7bd88f, z: 0x6cb6ff };

/**
 * The on-screen crop box. Create it before the Editor so its pointer handler runs first:
 * while a finger drags one of its face dots, `dragging` is true and the editor/orbit leave it alone.
 */
export class CropTool {
  constructor({ scene, camera, canvas, onChange }) {
    Object.assign(this, { scene, camera, canvas, onChange });
    this.active = false;
    this.dragging = false;
    this.controls = null;
    this.step = 0.5;
    this.box = new THREE.Box3();
    this.planes = boxPlanes(this.box);
    this.target = null;
    this.saved = new Map();

    this.group = new THREE.Group();
    this.group.visible = false;
    this.fill = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1),
      new THREE.MeshBasicMaterial({ color: 0xf28a2e, transparent: true, opacity: 0.08, depthWrite: false }));
    this.edges = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(1, 1, 1)),
      new THREE.LineBasicMaterial({ color: 0xf28a2e, depthTest: false, transparent: true }));
    this.edges.renderOrder = 10;
    this.group.add(this.fill, this.edges);
    this.handles = [];
    for (const axis of AXES) {
      for (const side of ["min", "max"]) {
        const h = new THREE.Mesh(new THREE.SphereGeometry(1, 16, 12),
          new THREE.MeshBasicMaterial({ color: AXIS_COLOR[axis], depthTest: false }));
        h.renderOrder = 11;
        h.userData = { axis, side };
        h.onBeforeRender = (r, s, cam) => { // constant on-screen size, big enough for a finger
          const d = h.getWorldPosition(new THREE.Vector3()).distanceTo(cam.position);
          h.scale.setScalar(d * 0.012);
          h.updateMatrixWorld();
        };
        this.handles.push(h);
        this.group.add(h);
      }
    }
    scene.add(this.group);

    this.ray = new THREE.Raycaster();
    canvas.addEventListener("pointerdown", (e) => this.#down(e));
    window.addEventListener("pointermove", (e) => this.#move(e));
    window.addEventListener("pointerup", () => this.#up());
    window.addEventListener("pointercancel", () => this.#up());
  }

  /** Starts cropping `obj`: the box starts just outside its bounds, on grid lines, so nothing is cut yet. */
  start(obj, step) {
    this.cancel();
    this.target = obj;
    this.step = step || 0.1;
    this.fitOutside();
    // live preview: clip this part's (cloned) materials with the box planes
    obj.traverse((o) => {
      if (!o.isMesh) return;
      this.saved.set(o, o.material);
      const clone = (m) => { const c = m.clone(); c.clippingPlanes = this.planes; return c; };
      o.material = Array.isArray(o.material) ? o.material.map(clone) : clone(o.material);
    });
    this.active = true;
    this.group.visible = true;
    this.#sync();
  }

  /** Ends cropping and puts the part's materials back. */
  cancel() {
    for (const [o, m] of this.saved) {
      (Array.isArray(o.material) ? o.material : [o.material]).forEach((c) => c.dispose());
      o.material = m;
    }
    this.saved.clear();
    this.target = null;
    this.active = false;
    this.dragging = false;
    this.group.visible = false;
    this.onChange?.();
  }

  /** Moves one face of the box by whole grid steps. */
  nudge(axis, side, dir) {
    const v = this.box[side][axis] + dir * this.step;
    this.#setFace(axis, side, v);
  }

  /** Back to the part's bounds rounded outward, so nothing is cut. */
  fitOutside() {
    if (!this.target) return;
    const b = new THREE.Box3().setFromObject(this.target);
    const s = this.step;
    const lo = (v) => Math.floor(v / s + 1e-6) * s, hi = (v) => Math.ceil(v / s - 1e-6) * s;
    this.box.set(new THREE.Vector3(lo(b.min.x), lo(b.min.y), lo(b.min.z)), new THREE.Vector3(hi(b.max.x), hi(b.max.y), hi(b.max.z)));
    for (const a of AXES) if (this.box.max[a] - this.box.min[a] < s - 1e-6) this.box.max[a] = this.box.min[a] + s;
    this.#sync();
  }

  #setFace(axis, side, v) {
    const s = this.step;
    v = Math.round(v / s) * s;
    if (side === "min") v = Math.min(v, this.box.max[axis] - s);
    else v = Math.max(v, this.box.min[axis] + s);
    this.box[side][axis] = Math.round(v * 1000) / 1000;
    this.#sync();
  }

  #sync() {
    const size = this.box.getSize(new THREE.Vector3());
    const c = this.box.getCenter(new THREE.Vector3());
    this.fill.position.copy(c); this.fill.scale.copy(size).max(new THREE.Vector3(1e-4, 1e-4, 1e-4));
    this.edges.position.copy(c); this.edges.scale.copy(this.fill.scale);
    for (const h of this.handles) {
      const { axis, side } = h.userData;
      h.position.copy(c);
      h.position[axis] = this.box[side][axis];
    }
    const fresh = boxPlanes(this.box);
    this.planes.forEach((p, i) => p.copy(fresh[i])); // materials hold these same Plane objects
    this.onChange?.();
  }

  // ---- dragging the face dots
  #ndc(e) {
    const r = this.canvas.getBoundingClientRect();
    return new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  }

  #down(e) {
    if (!this.active || this.dragging) return;
    this.ray.setFromCamera(this.#ndc(e), this.camera);
    // generous hit test: nearest dot within ~28 px of the finger
    let best = null, bestD = 28;
    const r = this.canvas.getBoundingClientRect();
    for (const h of this.handles) {
      const p = h.getWorldPosition(new THREE.Vector3()).project(this.camera);
      const sx = (p.x + 1) / 2 * r.width + r.left, sy = (1 - p.y) / 2 * r.height + r.top;
      const d = Math.hypot(sx - e.clientX, sy - e.clientY);
      if (d < bestD && p.z < 1) { best = h; bestD = d; }
    }
    if (!best) return;
    const { axis, side } = best.userData;
    const axisDir = new THREE.Vector3(); axisDir[axis] = 1;
    const origin = best.getWorldPosition(new THREE.Vector3());
    const camDir = this.camera.getWorldDirection(new THREE.Vector3());
    // drag plane: contains the axis and faces the camera as much as possible
    const n = axisDir.clone().cross(camDir).cross(axisDir).normalize();
    if (n.lengthSq() < 1e-6) return;
    this.drag = { id: e.pointerId, axis, side, plane: new THREE.Plane().setFromNormalAndCoplanarPoint(n, origin) };
    this.dragging = true;
    if (this.controls) this.controls.enabled = false;
  }

  #move(e) {
    if (!this.drag || e.pointerId !== this.drag.id) return;
    this.ray.setFromCamera(this.#ndc(e), this.camera);
    const hit = this.ray.ray.intersectPlane(this.drag.plane, new THREE.Vector3());
    if (hit) this.#setFace(this.drag.axis, this.drag.side, hit[this.drag.axis]);
  }

  #up() {
    if (!this.drag) return;
    this.drag = null;
    // keep `dragging` true until the editor has seen this pointerup, so it doesn't treat it as a tap
    setTimeout(() => { this.dragging = false; if (this.controls) this.controls.enabled = true; }, 0);
  }
}
