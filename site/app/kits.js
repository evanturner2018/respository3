// Kit loading: the kit index, each kit's manifest, and cached part models.
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { listLocalKits, getLocalKit } from "./localkits.js";
import { disposeTree } from "./dispose.js";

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
// For built-in kits, swap in one shared material per name so exported scenes carry e.g. a single "scifi_hull".
// (Imported kits keep their own: names like "Material" mean different things in different files.)
const materialsByName = new Map();
function shareMaterials(root, kit) {
  if (kit.local) return root;
  root.traverse((o) => {
    if (!o.isMesh) return;
    const swap = (m) => {
      if (!m.name) return m;
      const key = kit.id + "/" + m.name;
      if (!materialsByName.has(key)) materialsByName.set(key, m);
      return materialsByName.get(key);
    };
    o.material = Array.isArray(o.material) ? o.material.map(swap) : swap(o.material);
  });
  return root;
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
