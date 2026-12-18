// Kit loading: the kit index, each kit's manifest, and cached part models.
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { listLocalKits, getLocalKit } from "./localkits.js";
import { disposeTree } from "./dispose.js";
import { vary } from "./vary.js";

const KIT_ROOT = "kit/";
const loader = new GLTFLoader();
const manifests = new Map(); // kitId -> manifest (with .base url)
const models = new Map();    // "kit/part" -> Promise<THREE.Object3D>

/** Built-in kits from kit/index.json, then kits imported on this device. */
export async function loadKitIndex() {
  const res = await fetch(KIT_ROOT + "index.json");
  if (!res.ok) throw new Error(`Couldn't load the kit list (${res.status})`);
  return [...(await res.json()).kits, ...(await listLocalKits())];
}

export async function loadKit(entry) {
  if (manifests.has(entry.id)) return manifests.get(entry.id);
  if (entry.local) {
    const stored = await getLocalKit(entry.id);
    if (!stored) throw new Error(`Kit "${entry.label}" is no longer on this device`);
    const kit = {
      id: entry.id, label: stored.label, local: true, base: "",
      parts: stored.parts.map((p) => ({ ...p, file: URL.createObjectURL(p.glb), glb: undefined })),
    };
    manifests.set(entry.id, kit);
    return kit;
  }
  const url = KIT_ROOT + entry.manifest;
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Couldn't load kit "${entry.label}" (${res.status})`);
  const kit = await res.json();
  kit.id = entry.id;
  kit.base = url.slice(0, url.lastIndexOf("/") + 1);
  manifests.set(entry.id, kit);
  return kit;
}

export function getKit(kitId) {
  return manifests.get(kitId);
}

/** Drops a kit from memory (after it's deleted from the device). Its parts must already be out of the scene. */
export async function forgetKit(kitId) {
  const kit = manifests.get(kitId);
  if (kit?.local) kit.parts.forEach((p) => URL.revokeObjectURL(p.file));
  manifests.delete(kitId);
  for (const [key, model] of models) {
    if (!key.startsWith(kitId + "/")) continue;
    models.delete(key);
    await model.then(disposeTree, () => {});
  }
}

export function findPart(kitId, partId) {
  return manifests.get(kitId)?.parts.find((p) => p.id === partId);
}

// Parts are separate files, so each arrives with its own copy of the kit's materials.
// For built-in kits, swap in one shared material per name so exported scenes carry e.g. a single "scifi_hull",
// and so a kit's look can restyle every placed part at once.
// (Imported kits keep their own: names like "Material" mean different things in different files.)
const materialsByName = new Map(); // "kit/material name" -> material
function shareMaterials(root, kit) {
  if (kit.local) return root;
  root.traverse((o) => {
    if (!o.isMesh) return;
    const swap = (m) => {
      if (!m.name) return m;
      const key = kit.id + "/" + m.name;
      if (!materialsByName.has(key)) {
        materialsByName.set(key, m);
        styleMaterial(kit, m);
        vary(m, kit.vary?.[m.name]); // break up a tiling texture's repeats (see vary.js)
      }
      return materialsByName.get(key);
    };
    o.material = Array.isArray(o.material) ? o.material.map(swap) : swap(o.material);
  });
  return root;
}

/** A kit's shared material by name: the one in use, else make()'s, registered so the kit's looks restyle it too. */
export function sharedMaterial(kitId, name, make) {
  const key = kitId + "/" + name;
  if (!materialsByName.has(key)) {
    const m = make();
    materialsByName.set(key, m);
    const kit = manifests.get(kitId);
    if (kit) styleMaterial(kit, m);
  }
  return materialsByName.get(key);
}

// ---------------------------------------------------------------- looks (style presets from kit.json "looks")
// A look overrides a few PBR values (and optionally the base colour, as "#rrggbb") on the kit's shared materials,
// matched by name ("prefix_*" matches any ending). The first look is the default, applied on load.
// Exports carry whichever look is active.
const LOOK_PROPS = ["roughness", "metalness", "emissiveIntensity", "opacity", "envMapIntensity"];
const activeLooks = new Map(); // kitId -> look id (only when not the first look, which is the default)

function styleMaterial(kit, m) {
  m.userData.base ??= Object.fromEntries(LOOK_PROPS.map((k) => [k, m[k]])
    .concat([["transparent", m.transparent], ["color", m.color?.getHex()]]));
  const base = m.userData.base;
  for (const k of LOOK_PROPS) m[k] = base[k];
  if (m.color) m.color.setHex(base.color);
  const look = kit.looks?.find((l) => l.id === (activeLooks.get(kit.id) ?? kit.looks[0].id));
  for (const [pattern, values] of Object.entries(look?.materials || {})) {
    const hit = pattern.endsWith("*") ? m.name.startsWith(pattern.slice(0, -1)) : m.name === pattern;
    if (!hit) continue;
    for (const k of LOOK_PROPS) if (typeof values[k] === "number") m[k] = values[k];
    if (m.color && typeof values.color === "string" && /^#[0-9a-f]{6}$/i.test(values.color)) m.color.set(values.color);
  }
  const transparent = base.transparent || m.opacity < 1;
  if (transparent !== m.transparent) { m.transparent = transparent; m.needsUpdate = true; }
}

/** Switches a kit's look; restyles every material of that kit already loaded. */
export function setLook(kitId, lookId) {
  const kit = manifests.get(kitId);
  if (!kit?.looks?.length) return;
  if (!lookId || lookId === kit.looks[0].id) activeLooks.delete(kitId);
  else if (kit.looks.some((l) => l.id === lookId)) activeLooks.set(kitId, lookId);
  for (const [key, m] of materialsByName) if (key.startsWith(kitId + "/")) styleMaterial(kit, m);
}

export function getLook(kitId) {
  const kit = manifests.get(kitId);
  return activeLooks.get(kitId) || kit?.looks?.[0]?.id || null;
}

/** Non-default looks, for saving in a layout: { kitId: lookId }. */
export function looksInUse() { return Object.fromEntries(activeLooks); }

/** Restores saved looks (kits not listed go back to their default). */
export function applyLooks(looks = {}) {
  for (const kitId of [...activeLooks.keys()]) if (!(kitId in looks)) setLook(kitId, null);
  for (const [kitId, lookId] of Object.entries(looks || {})) setLook(kitId, lookId);
}

/** Starts loading many parts at once (a saved scene), instead of one file after another. Never rejects. */
export function prefetch(refs) {
  return Promise.all(refs.map(({ kit, part }) => instantiate(kit, part).then(() => {}, () => {})));
}

/** Resolves to a fresh copy of the part's model (geometry and materials are shared). */
export async function instantiate(kitId, partId) {
  const kit = manifests.get(kitId);
  const part = findPart(kitId, partId);
  if (!kit || !part) throw new Error(`Unknown part ${kitId}/${partId}`);
  const key = kitId + "/" + partId;
  if (!models.has(key)) {
    models.set(key, loader.loadAsync(kit.base + part.file).then((g) => shareMaterials(g.scene, kit)));
  }
  try {
    return (await models.get(key)).clone(true);
  } catch (e) {
    models.delete(key);
    throw new Error(`Couldn't load ${part.label}: ${e.message || e}`);
  }
}
