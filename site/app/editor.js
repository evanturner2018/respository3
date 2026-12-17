// Placement editor: placed parts, selection, touch dragging on the grid, transforms, undo.
import * as THREE from "three";
import { instantiate, findPart, looksInUse, applyLooks, prefetch } from "./kits.js";
import { clipObject, planesFromArrays, boxPlanes } from "./crop.js";
import { disposeOwnedGeometry } from "./dispose.js";
import * as ground from "./ground.js";
import { toast, fail } from "./feedback.js";

const TAP_SLOP = 8; // px a finger may move and still count as a tap
const round = (v, n = 4) => Math.round(v * 10 ** n) / 10 ** n;
const clampScale = (v) => Math.min(1000, Math.max(0.001, round(v, 4)));

export class Editor {
  /**
   * `gizmo` (TransformControls) and `crop` (CropTool) must be created *before* the editor, so their
   * pointerdown runs first: when a finger lands on one of their handles the editor leaves the gesture alone.
   * `onChange()` fires after every committed edit; `onSelection(obj)` when the selection or its transform changes.
   */
  #queue = Promise.resolve();

  constructor({ scene, camera, canvas, controls, gizmo, crop, onChange, onSelection }) {
    Object.assign(this, { scene, camera, canvas, controls, gizmo, crop, onChange, onSelection });
    this.root = new THREE.Group();
    this.root.name = "kitbash_scene";
    scene.add(this.root);
    this.selected = null;
    this.snap = 0.5;          // metres, 0 = off
    this.gizmoMode = "off";   // off | translate | rotate | scale
    this.digMode = false;     // taps on selected solid ground dig instead of selecting (the Dig tab)
    this.digRadius = 1;       // metres
    this.history = [];
    this.counter = 0;
    this.helper = new THREE.BoxHelper(undefined, 0xf28a2e);
    this.helper.visible = false;
    scene.add(this.helper);
    if (gizmo) {
      scene.add(gizmo.getHelper());
      gizmo.size = matchMedia("(pointer: coarse)").matches ? 1.35 : 1;
      gizmo.addEventListener("dragging-changed", (e) => {
        if (this.controls) this.controls.enabled = !e.value;
        if (!e.value) this.commit();
      });
      gizmo.addEventListener("objectChange", () => {
        const s = this.selected;
        if (s) for (const a of ["x", "y", "z"]) s.scale[a] = clampScale(s.scale[a]);
        if (s && this.gizmoMode === "translate" && this.#isCropped(s)) this.#snapEdges(s, ["x", "y", "z"]);
        this.#changed();
      });
    }
    this.ray = new THREE.Raycaster();
    this.pointers = new Map();
    this.drag = null;
    // must be registered before OrbitControls so we can disable it for object drags
    canvas.addEventListener("pointerdown", (e) => this.#down(e));
    window.addEventListener("pointermove", (e) => this.#move(e));
    window.addEventListener("pointerup", (e) => this.#up(e));
    window.addEventListener("pointercancel", (e) => this.#up(e, true));
  }

  get objects() { return this.root.children; }

  /** Async edits run one at a time, so e.g. Undo can't interleave with a part still loading. */
  #run(fn) {
    const p = this.#queue.then(fn);
    this.#queue = p.catch(() => {});
    return p;
  }

  // ---------------------------------------------------------------- adding / removing
  add(kitId, partId, placement) { return this.#run(() => this.#add(kitId, partId, placement)); }

  async #add(kitId, partId, { position, quaternion, scale, crop, offset, locked, id, why, v } = {}, { select = true, commit = true } = {}) {
    const model = await instantiate(kitId, partId);
    const solid = await this.#makeSolid(model, kitId, partId, v, crop);
    if (crop?.length) clipObject(model, planesFromArrays(crop));
    if (offset) model.position.fromArray(offset);
    const obj = new THREE.Group();
    obj.add(model);
    obj.name = `${partId}_${++this.counter}`;
    obj.userData = { kit: kitId, part: partId, label: findPart(kitId, partId)?.label || partId,
      crop: crop?.length ? crop : undefined, offset: offset || undefined, locked: locked || undefined,
      id: id || undefined, why: why || undefined, // a generated scene's record id and the reason it's there
      v: solid ? undefined : v || undefined }; // digs kept as they came when the ground can't go solid here
    if (position) obj.position.fromArray(position);
    else obj.position.copy(this.#spawnPoint());
    if (quaternion) obj.quaternion.fromArray(quaternion);
    if (Array.isArray(scale)) obj.scale.fromArray(scale);
    else if (scale) obj.scale.setScalar(scale);
    this.root.add(obj);
    if (!position) { this.#findFreeSpot(obj); this.#keepInView(obj); }
    if (select) this.select(obj);
    if (commit) this.commit();
    return obj;
  }

  #solidWarned = false;

  /** Terrain parts with a volume become solid, diggable ground (ground.js). Resolves to whether it did. */
  async #makeSolid(model, kitId, partId, v, crop) {
    if (!ground.hasVolume(kitId, partId)) return false;
    try {
      return await ground.makeSolid(model, kitId, partId, v, crop?.length ? planesFromArrays(crop) : null);
    } catch (e) {
      if (!this.#solidWarned) toast(`The ground stays plain here, so it can't be dug: ${e.message || e}`, { error: true });
      this.#solidWarned = true;
      return false;
    }
  }

  isSolid(obj) { return ground.isSolid(obj?.children[0]); }
  digStats(obj) { return ground.digStats(obj?.children[0]); }
  #digs(obj) { return ground.isSolid(obj.children[0]) ? ground.savedChunks(obj.children[0]) : obj.userData.v; }

  #spawnPoint() {
    const t = this.controls.target;
    return new THREE.Vector3(this.#snapV(t.x), 0, this.#snapV(t.z));
  }

  /** Nudges a new part along +X until its footprint doesn't overlap another part. */
  #findFreeSpot(obj) {
    const step = this.snap || 0.5;
    const others = this.objects.filter((o) => o !== obj).map((o) => new THREE.Box3().setFromObject(o).expandByScalar(-0.01));
    const box = new THREE.Box3();
    for (let i = 0; i < 60; i++) {
      box.setFromObject(obj).expandByScalar(-0.01);
      if (!others.some((b) => b.intersectsBox(box))) return;
      obj.position.x = round(obj.position.x + step, 3);
    }
  }

  /** Pans the camera (keeping its angle and distance) if a new part landed off screen. */
  #keepInView(obj) {
    const c = new THREE.Box3().setFromObject(obj).getCenter(new THREE.Vector3());
    const ndc = c.clone().project(this.camera);
    if (Math.abs(ndc.x) < 0.8 && Math.abs(ndc.y) < 0.6 && ndc.z < 1) return;
    const delta = new THREE.Vector3(c.x, this.controls.target.y, c.z).sub(this.controls.target);
    this.controls.target.add(delta);
    this.camera.position.add(delta);
    this.controls.update();
  }

  #detach(obj) {
    obj.removeFromParent();
    disposeOwnedGeometry(obj);
  }

  remove() {
    if (!this.selected) return;
    const s = this.selected;
    this.select(null);
    this.#detach(s);
    this.commit();
  }

  /** Removes every part matching `test` (e.g. all parts of a deleted kit). Returns how many. */
  removeWhere(test) {
    const gone = this.objects.filter(test);
    if (gone.includes(this.selected)) this.select(null);
    gone.forEach((o) => this.#detach(o));
    if (gone.length) this.commit();
    return gone.length;
  }

  duplicate() {
    return this.#run(async () => {
      const s = this.selected;
      if (!s) return;
      const step = this.snap || 0.5;
      const size = new THREE.Box3().setFromObject(s).getSize(new THREE.Vector3());
      const shift = Math.max(step, Math.ceil(size.x / step) * step);
      await this.#add(s.userData.kit, s.userData.part, {
        position: s.position.clone().add(new THREE.Vector3(shift, 0, 0)).toArray(),
        quaternion: s.quaternion.toArray(),
        scale: s.scale.toArray(),
        crop: s.userData.crop, offset: s.userData.offset, v: this.#digs(s),
      });
    });
  }

  clear({ commit = true } = {}) {
    this.select(null);
    [...this.objects].forEach((o) => this.#detach(o));
    this.counter = 0;
    if (commit) this.commit();
  }

  // ---------------------------------------------------------------- selection / transforms
  select(obj) {
    this.selected = obj;
    this.helper.visible = !!obj;
    if (obj) { this.helper.setFromObject(obj); }
    this.#syncGizmo();
    this.onSelection?.(obj);
  }

  // ---------------------------------------------------------------- touch handles (gizmo)
  setGizmoMode(mode) {
    this.gizmoMode = mode;
    this.#syncGizmo();
  }

  refreshGizmo() { this.#syncGizmo(); }

  /** Keeps the handles' snapping in step with the Snap tab. */
  setGizmoSnaps({ rotStep, scaleStep }) {
    if (!this.gizmo) return;
    this.gizmo.setTranslationSnap(this.snap || null);
    this.gizmo.setRotationSnap(rotStep ? THREE.MathUtils.degToRad(rotStep) : null);
    this.gizmo.setScaleSnap(scaleStep || null);
  }

  #syncGizmo() {
    const g = this.gizmo;
    if (!g) return;
    if (this.selected && this.gizmoMode !== "off" && !this.crop?.active && !this.digMode) {
      g.setTranslationSnap(this.#isCropped(this.selected) ? null : this.snap || null);
      g.setMode(this.gizmoMode);
      g.setSpace(this.gizmoMode === "translate" ? "world" : "local");
      g.attach(this.selected);
    } else {
      g.detach();
    }
  }

  #changed() {
    if (this.selected) this.helper.setFromObject(this.selected);
    this.onSelection?.(this.selected);
  }

  rotate(axis, degrees) {
    const s = this.selected;
    if (!s) return;
    const v = { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] }[axis];
    const q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(...v), THREE.MathUtils.degToRad(degrees));
    s.quaternion.premultiply(q).normalize();
    this.#changed();
    this.commit();
  }

  /** Scales along the part's own axis ("x" width, "y" height, "z" depth) or "all" three. */
  scaleBy(axis, delta) {
    const s = this.selected;
    if (!s) return;
    for (const a of axis === "all" ? ["x", "y", "z"] : [axis]) s.scale[a] = clampScale(s.scale[a] + delta);
    this.#changed();
    this.commit();
  }

  /** Multiplies all three axes, e.g. ×0.01 to fix a part that came in as centimetres. */
  multiplyScale(factor) {
    const s = this.selected;
    if (!s) return;
    for (const a of ["x", "y", "z"]) s.scale[a] = clampScale(s.scale[a] * factor);
    this.#changed();
    this.commit();
  }

  /** Moves along a world axis by one grid step (0.1 m when snapping is off). */
  nudge(axis, direction) {
    const s = this.selected;
    if (!s) return;
    const step = this.snap || 0.1;
    s.position[axis] = round(s.position[axis] + direction * step, 3);
    if (axis === "y") s.position.y = Math.max(-10, s.position.y);
    this.#changed();
    this.commit();
  }

  /** Puts the selected part back on the current grid (cropped parts: by their edges). */
  snapToGrid() {
    const s = this.selected;
    if (!s || !this.snap) return;
    if (this.#isCropped(s)) this.#snapEdges(s, ["x", "y", "z"]);
    else s.position.set(this.#snapV(s.position.x), this.#snapV(s.position.y), this.#snapV(s.position.z));
    this.#changed();
    this.commit();
  }

  // ---------------------------------------------------------------- cropping
  #isCropped(o) { return !!o?.userData.crop; }

  /** Moves a part so its world-box minimum corner sits on grid lines (keeps cropped pieces tiling). */
  #snapEdges(o, axes) {
    if (!this.snap) return;
    const min = new THREE.Box3().setFromObject(o).min;
    for (const a of axes) o.position[a] = round(o.position[a] + this.#snapV(min[a]) - min[a], 4);
  }

  /** Rebuilds a part's model with the given crop and moves its pivot to the piece's bottom centre. */
  async #rebuild(s, crop) {
    const model = s.children[0];
    const fresh = await instantiate(s.userData.kit, s.userData.part);
    await this.#makeSolid(fresh, s.userData.kit, s.userData.part, this.#digs(s), crop);
    if (crop?.length) clipObject(fresh, planesFromArrays(crop));
    const box = new THREE.Box3().setFromObject(fresh); // fresh is unparented: this is model space
    if (box.isEmpty()) throw new Error("Nothing is left inside the crop box.");
    const newOffset = crop?.length
      ? new THREE.Vector3(-(box.min.x + box.max.x) / 2, -box.min.y, -(box.min.z + box.max.z) / 2)
      : new THREE.Vector3();
    // keep the part where it is in the world while its pivot moves
    s.position.add(model.position.clone().sub(newOffset).multiply(s.scale).applyQuaternion(s.quaternion));
    fresh.position.copy(newOffset);
    this.#detach(model);
    s.add(fresh);
    s.userData.crop = crop?.length ? crop : undefined;
    s.userData.offset = crop?.length ? newOffset.toArray().map((v) => round(v, 5)) : undefined;
    this.#changed();
    this.commit();
  }

  /** Cuts the selected part to a world-space box (adds to any earlier crop). */
  applyCrop(worldBox) {
    return this.#run(async () => {
      const s = this.selected;
      if (!s) return;
      const model = s.children[0];
      model.updateMatrixWorld(true);
      const toModel = model.matrixWorld.clone().invert();
      const planes = boxPlanes(worldBox).map((p) => p.applyMatrix4(toModel))
        .map((p) => [...p.normal.toArray(), p.constant].map((v) => round(v, 6)));
      await this.#rebuild(s, [...(s.userData.crop || []), ...planes]);
    });
  }

  removeCrop() {
    return this.#run(async () => {
      if (this.#isCropped(this.selected)) await this.#rebuild(this.selected, null);
    });
  }

  /** Locked parts become background: taps in the viewport go straight through them. */
  setLocked(obj, locked) {
    if (!obj) return;
    obj.userData.locked = locked || undefined;
    if (locked && this.selected === obj) this.select(null);
    this.commit();
  }

  // ---------------------------------------------------------------- digging (solid ground)
  /** Digs a hole where a tap lands on the selected part's solid ground. Returns false if it missed. */
  #digAt(e) {
    const s = this.selected, model = s?.children[0], target = ground.meshesOf(model);
    if (!target) return false;
    this.ray.setFromCamera(this.#ndc(e), this.camera);
    const hit = this.ray.intersectObject(target, true)[0];
    if (!hit) return false;
    model.updateMatrixWorld(true);
    const local = model.worldToLocal(hit.point.clone());
    const scale = (Math.abs(s.scale.x) + Math.abs(s.scale.y) + Math.abs(s.scale.z)) / 3 || 1;
    this.#run(async () => {
      if (await ground.dig(model, local, this.digRadius / scale)) { this.#changed(); this.commit(); }
    }).catch(fail);
    return true;
  }

  /** Puts the selected ground back as built. */
  resetDigs() {
    return this.#run(async () => {
      const s = this.selected;
      if (s && await ground.resetDigs(s.children[0])) { this.#changed(); this.commit(); }
    });
  }

  /** Back to the middle of the grid, standing on the ground. */
  centerPosition() {
    const s = this.selected;
    if (!s) return;
    s.position.set(0, 0, 0);
    if (this.#isCropped(s)) this.#snapEdges(s, ["x", "z"]);
    this.#changed();
    this.commit();
  }

  resetRotation() {
    if (!this.selected) return;
    this.selected.quaternion.identity();
    this.#changed();
    this.commit();
  }

  resetScale() {
    if (!this.selected) return;
    this.selected.scale.setScalar(1);
    this.#changed();
    this.commit();
  }

  #snapV(v) { return this.snap ? round(Math.round(v / this.snap) * this.snap, 3) : round(v, 3); }

  // ---------------------------------------------------------------- pointer handling
  #ndc(e) {
    const r = this.canvas.getBoundingClientRect();
    return new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  }

  #pick(e) {
    this.ray.setFromCamera(this.#ndc(e), this.camera);
    for (const hit of this.ray.intersectObjects(this.objects.filter((o) => !o.userData.locked), true)) {
      let o = hit.object;
      while (o && o.parent !== this.root) o = o.parent;
      if (o) return o;
    }
    return null;
  }

  #planePoint(e, y) {
    this.ray.setFromCamera(this.#ndc(e), this.camera);
    const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), -y);
    return this.ray.ray.intersectPlane(plane, new THREE.Vector3());
  }

  #down(e) {
    const onHandle = !!this.gizmo?.dragging || !!this.crop?.dragging; // they saw this pointer first
    this.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, t: performance.now(), onHandle });
    if (this.pointers.size > 1) { this.#endDrag(true); return; }
    if (onHandle || this.crop?.active) return;
    const s = this.selected;
    if (s && !(this.digMode && this.isSolid(s)) && this.#pick(e) === s) {
      const p = this.#planePoint(e, s.position.y);
      if (p) {
        this.drag = { id: e.pointerId, offset: s.position.clone().sub(p), start: s.position.clone() };
        this.controls.enabled = false;
      }
    }
  }

  #move(e) {
    if (!this.drag || e.pointerId !== this.drag.id || !this.selected) return;
    const s = this.selected;
    const p = this.#planePoint(e, s.position.y);
    if (!p) return;
    p.add(this.drag.offset);
    if (this.#isCropped(s)) {
      s.position.x = p.x; s.position.z = p.z;
      this.#snapEdges(s, ["x", "z"]);
    } else {
      s.position.x = this.#snapV(p.x);
      s.position.z = this.#snapV(p.z);
    }
    this.#changed();
  }

  #endDrag(cancel) {
    if (!this.drag) return;
    if (!this.selected) { this.drag = null; this.controls.enabled = true; return; }
    const moved = !this.drag.start.equals(this.selected.position);
    if (cancel) this.selected.position.copy(this.drag.start);
    this.drag = null;
    this.controls.enabled = true;
    this.#changed();
    if (moved && !cancel) this.commit();
  }

  #up(e, cancelled) {
    const start = this.pointers.get(e.pointerId);
    this.pointers.delete(e.pointerId);
    if (this.drag && e.pointerId === this.drag.id) { this.#endDrag(cancelled); return; }
    if (!start || start.onHandle || cancelled || this.pointers.size) return;
    const tap = Math.hypot(e.clientX - start.x, e.clientY - start.y) < TAP_SLOP && performance.now() - start.t < 600;
    if (!tap || e.target !== this.canvas) return;
    if (this.digMode && this.#digAt(e)) return;
    this.select(this.#pick(e));
  }

  // ---------------------------------------------------------------- save / load / undo
  serialize() {
    const looks = looksInUse();
    return {
      format: "kitbash-scene", version: 1, units: "metres", up: "+Y",
      ...(Object.keys(looks).length ? { looks } : {}),
      objects: this.objects.map((o) => ({
        kit: o.userData.kit, part: o.userData.part,
        p: o.position.toArray().map((v) => round(v)),
        q: o.quaternion.toArray().map((v) => round(v, 6)),
        // a single number when uniform (v1 layouts), otherwise [x, y, z] along the part's own axes
        s: o.scale.x === o.scale.y && o.scale.y === o.scale.z
          ? round(o.scale.x, 4) : o.scale.toArray().map((v) => round(v, 4)),
        ...(o.userData.crop ? { c: o.userData.crop, o: o.userData.offset } : {}),
        ...(o.userData.locked ? { l: 1 } : {}),
        ...(o.userData.id ? { id: o.userData.id } : {}),
        ...(o.userData.why ? { why: o.userData.why } : {}),
        ...(this.#digs(o) ? { v: this.#digs(o) } : {}),
      })),
    };
  }

  /** Replaces the scene with a saved layout. Resolves to a list of parts that couldn't be loaded. */
  load(data) { return this.#run(() => this.#load(data)); }

  async #load(data) {
    this.clear({ commit: false });
    applyLooks(data?.looks && typeof data.looks === "object" ? data.looks : {});
    const list = Array.isArray(data?.objects) ? data.objects : [];
    await prefetch(list); // fetch every distinct part in parallel; the adds below then use the cache
    const errors = [];
    for (const o of list) {
      try {
        const text = (v) => (typeof v === "string" ? v : undefined);
        await this.#add(o.kit, o.part, { position: o.p, quaternion: o.q, scale: o.s, crop: o.c, offset: o.o, locked: !!o.l,
          id: text(o.id), why: text(o.why), v: o.v },
          { select: false, commit: false });
      } catch (e) { errors.push(e.message); }
    }
    this.onChange?.();
    return errors;
  }

  commit() {
    const state = JSON.stringify(this.serialize());
    if (this.history[this.history.length - 1] !== state) {
      this.history.push(state);
      if (this.history.length > 100) this.history.shift();
    }
    this.onChange?.();
  }

  get canUndo() { return this.history.length > 1; }

  /** Forgets undo steps (e.g. after deleting a kit that older steps refer to). */
  resetHistory() {
    this.history = [];
    this.commit();
  }

  undo() {
    return this.#run(async () => {
      if (!this.canUndo) return;
      const index = this.selected ? this.objects.indexOf(this.selected) : -1;
      this.history.pop();
      await this.#load(JSON.parse(this.history[this.history.length - 1]));
      if (index >= 0 && this.objects[index]) this.select(this.objects[index]); // keep working on the same part
    });
  }
}
