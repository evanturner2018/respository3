// Import models from files the user picks: a Fab download (.zip), or loose .glb / .gltf / .fbx / .obj files.
// Everything happens in this browser tab. Each model becomes a normalised part (metres, bottom-centre pivot,
// PBR materials, textures capped at 2048 px) stored as a .glb, so imported kits load like the built-in ones.
import * as THREE from "three";
import { unzipSync } from "three/addons/libs/fflate.module.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { FBXLoader } from "three/addons/loaders/FBXLoader.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { MTLLoader } from "three/addons/loaders/MTLLoader.js";
import { TGALoader } from "three/addons/loaders/TGALoader.js";
import { GLTFExporter } from "three/addons/exporters/GLTFExporter.js";
import { disposeTree } from "./dispose.js";

const MB = 1024 * 1024;
export const LIMITS = { input: 400 * MB, file: 200 * MB, total: 600 * MB, entries: 5000, parts: 60, texture: 2048 };
const FORMAT_RANK = { glb: 0, gltf: 1, fbx: 2, obj: 3 }; // preferred first when an asset comes in several formats
const UNSUPPORTED = /\.(usdz?|blend|max|ma|mb|c4d|uasset|umap|3ds|dae|stl|ply)$/i;

const ext = (p) => p.slice(p.lastIndexOf(".") + 1).toLowerCase();
const base = (p) => p.slice(p.lastIndexOf("/") + 1);
const dir = (p) => (p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "");
const stem = (p) => base(p).replace(/\.[^.]+$/, "");
const lodOf = (p) => Number(/_?LOD(\d+)$/i.exec(stem(p))?.[1] ?? 0);
const pretty = (s) => s.replace(/_?LOD\d+$/i, "").replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim()
  .replace(/^./, (c) => c.toUpperCase()) || "Part";
const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || "part";

/** Reads the picked files (expanding zips) into { path -> Uint8Array }. */
async function collectFiles(fileList, notes) {
  const files = new Map();
  let total = 0;
  const add = (path, data) => {
    if (/(^|\/)(__MACOSX\/|\.)/.test(path)) return; // macOS metadata and hidden files
    total += data.byteLength;
    if (total > LIMITS.total) throw new Error("That's more than 600 MB once unpacked. Try a smaller download or a lower quality tier.");
    files.set(path, data);
  };
  for (const f of fileList) {
    if (f.size > LIMITS.input) throw new Error(`${f.name} is over 400 MB, which is too big to open on a phone.`);
    const data = new Uint8Array(await f.arrayBuffer());
    if (ext(f.name) !== "zip") { add(f.name, data); continue; }
    let skippedBig = 0, count = 0;
    const entries = unzipSync(data, {
      filter: (e) => {
        if (++count > LIMITS.entries) throw new Error(`${f.name} holds more than ${LIMITS.entries} files, which is too many to open here.`);
        if (e.name.endsWith("/")) return false;
        if (ext(e.name) === "zip") { notes.add("Zips inside the zip were skipped."); return false; }
        if (e.originalSize > LIMITS.file) { skippedBig++; return false; }
        return true;
      },
    });
    if (skippedBig) notes.add(`${skippedBig} file(s) over 200 MB were skipped.`);
    for (const [name, d] of Object.entries(entries)) add(name, d);
  }
  return files;
}

/** One model per asset: lowest LOD, then the best format. */
function pickModels(files, notes) {
  const groups = new Map();
  for (const path of files.keys()) {
    if (UNSUPPORTED.test(path)) { notes.add(`.${ext(path)} files aren't supported. In Fab, pick glTF (best) or FBX.`); continue; }
    if (!(ext(path) in FORMAT_RANK)) continue;
    // folders named after a format (fbx/, gltf/ …) don't make a different asset
    const folder = dir(path).split("/").filter((s) => !/^(fbx|gltf|glb|obj|usd|usdz|lods?)$/i.test(s)).join("/");
    const key = folder + "|" + stem(path).replace(/_?LOD\d+$/i, "").toLowerCase();
    (groups.get(key) || groups.set(key, []).get(key)).push(path);
  }
  const picks = [...groups.values()].map((paths) =>
    paths.sort((a, b) => lodOf(a) - lodOf(b) || FORMAT_RANK[ext(a)] - FORMAT_RANK[ext(b)])[0]);
  if (picks.length > LIMITS.parts) notes.add(`Only the first ${LIMITS.parts} models were imported.`);
  return picks.slice(0, LIMITS.parts);
}

/** A LoadingManager that serves files from the zip by name, and tracks pending loads. */
function makeManager(files, modelPath) {
  const urls = new Map();
  const byName = new Map();
  for (const p of files.keys()) {
    const n = base(p).toLowerCase();
    // prefer files next to the model when names collide
    if (!byName.has(n) || dir(p) === dir(modelPath)) byName.set(n, p);
  }
  const urlFor = (p) => {
    if (!urls.has(p)) urls.set(p, URL.createObjectURL(new Blob([files.get(p)])));
    return urls.get(p);
  };
  const manager = new THREE.LoadingManager();
  // Every reference resolves to a file from the pick, or to nothing: an imported model can never make
  // this page fetch something from the network.
  manager.setURLModifier((url) => {
    if (/^(blob|data):/.test(url)) return url;
    let name = url.split(/[?#]/)[0];
    try { name = decodeURIComponent(name); } catch { /* keep it encoded */ }
    const hit = byName.get(base(name.replace(/\\/g, "/")).toLowerCase());
    return hit ? urlFor(hit) : "data:,";
  });
  manager.addHandler(/\.tga$/i, new TGALoader(manager));
  let pending = 0;
  manager.itemStart = ((orig) => (u) => { pending++; orig(u); })(manager.itemStart.bind(manager));
  manager.itemEnd = ((orig) => (u) => { pending--; orig(u); })(manager.itemEnd.bind(manager));
  manager.settled = async (timeout = 30000) => {
    const t0 = performance.now();
    await new Promise((r) => setTimeout(r, 0));
    while (pending > 0 && performance.now() - t0 < timeout) await new Promise((r) => setTimeout(r, 50));
  };
  manager.dispose = () => urls.forEach((u) => URL.revokeObjectURL(u));
  return { manager, urlFor };
}

async function loadModel(files, path) {
  const { manager, urlFor } = makeManager(files, path);
  const data = files.get(path);
  const text = () => new TextDecoder().decode(data);
  let root;
  try {
    switch (ext(path)) {
      case "glb":
      case "gltf": {
        const gltf = await new GLTFLoader(manager).parseAsync(ext(path) === "glb" ? data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength) : text(), "");
        root = gltf.scene;
        root.userData.unitsKnown = true; // glTF is metres by definition
        break;
      }
      case "fbx": {
        root = new FBXLoader(manager).parse(data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength), "");
        // FBXLoader reads UnitScaleFactor (centimetres per unit) but doesn't apply it, so Unreal/Fab FBX
        // (1 unit = 1 cm) would load 100x too big. Apply it here.
        const cmPerUnit = Number(root.userData.unitScaleFactor);
        if (cmPerUnit > 0) { root.scale.multiplyScalar(cmPerUnit / 100); root.userData.unitsKnown = true; }
        break;
      }
      case "obj": {
        const src = text();
        const loader = new OBJLoader(manager);
        const mtl = /^mtllib\s+(.+)$/m.exec(src)?.[1]?.trim();
        const mtlPath = mtl && [...files.keys()].find((p) => base(p).toLowerCase() === base(mtl).toLowerCase());
        if (mtlPath) {
          const materials = new MTLLoader(manager).parse(new TextDecoder().decode(files.get(mtlPath)), "");
          materials.preload();
          loader.setMaterials(materials);
        }
        root = loader.parse(src);
        break;
      }
    }
    await manager.settled();
    return { root, urlFor, manager };
  } catch (e) {
    manager.dispose();
    throw new Error(`Couldn't read ${base(path)}: ${e.message || e}`);
  }
}

// ---------------------------------------------------------------- clean-up
const TEX_SUFFIX = [
  ["map", /(base_?colou?r|albedo|diffuse|_col(or)?|_bc)$/i, true],
  ["normalMap", /(normal(gl|dx)?|_nrm|_n)$/i, false],
  ["roughnessMap", /(roughness|_rough|_r)$/i, false],
  ["metalnessMap", /(metal(lic|ness)?|_m)$/i, false],
  ["aoMap", /(ambient_?occlusion|occlusion|_ao)$/i, false],
];
const IMAGE = /\.(jpe?g|png|webp|tga)$/i;

/** FBX/OBJ often leave textures unlinked; match them by Fab's name_suffix convention. */
function textureFallback(files, modelPath, urlFor, manager) {
  const name = stem(modelPath).replace(/_?LOD\d+$/i, "").toLowerCase();
  const near = [...files.keys()].filter((p) => IMAGE.test(p) && dir(p).startsWith(dir(modelPath)));
  const mine = near.filter((p) => stem(p).toLowerCase().includes(name));
  const pool = mine.length ? mine : near;
  const found = {};
  for (const [slot, re, srgb] of TEX_SUFFIX) {
    const p = pool.filter((q) => re.test(stem(q))).sort((a, b) => a.length - b.length)[0];
    if (!p) continue;
    const tex = (/\.tga$/i.test(p) ? new TGALoader(manager) : new THREE.TextureLoader(manager)).load(urlFor(p));
    if (srgb) tex.colorSpace = THREE.SRGBColorSpace;
    tex.flipY = !/\.tga$/i.test(p);
    found[slot] = tex;
  }
  return found;
}

function toStandard(m, fallback) {
  if (m.isMeshStandardMaterial) return m;
  const s = new THREE.MeshStandardMaterial({
    name: m.name, color: m.color?.clone() ?? new THREE.Color(1, 1, 1), map: m.map ?? null,
    normalMap: m.normalMap ?? null, aoMap: m.aoMap ?? null, alphaMap: m.alphaMap ?? null,
    emissive: m.emissive?.clone() ?? new THREE.Color(0), emissiveMap: m.emissiveMap ?? null,
    emissiveIntensity: m.emissiveIntensity ?? 1,
    transparent: m.transparent, opacity: m.opacity, side: m.side, alphaTest: m.alphaTest,
    vertexColors: m.vertexColors, roughness: 0.8, metalness: 0,
  });
  if (m.shininess !== undefined) s.roughness = THREE.MathUtils.clamp(1 - Math.sqrt(m.shininess / 100), 0.2, 1);
  for (const [slot, tex] of Object.entries(fallback)) {
    if (!s[slot]) {
      s[slot] = tex;
      if (slot === "map") s.color.set(1, 1, 1);
      if (slot === "roughnessMap") s.roughness = 1;
      if (slot === "metalnessMap") s.metalness = 1;
    }
  }
  return s;
}

function convert(m, fallback) {
  const s = toStandard(m, fallback);
  if (s !== m) m.dispose(); // textures moved to the new material, so only the old shell goes
  return s;
}

function cleanUp(root, fallback) {
  const drop = [];
  const names = new Set();
  root.traverse((o) => names.add(o.name));
  root.traverse((o) => {
    if (o.isLight || o.isCamera) drop.push(o);
    // keep only LOD0 when a model carries its LODs as siblings
    const m = /^(.*?)_?LOD([1-9]\d*)$/i.exec(o.name);
    const esc = m && m[1].replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    if (m && [...names].some((n) => new RegExp(`^${esc}_?LOD0$`, "i").test(n))) drop.push(o);
    if (o.isMesh) {
      o.material = Array.isArray(o.material) ? o.material.map((x) => convert(x, fallback)) : convert(o.material, fallback);
    }
  });
  drop.forEach((o) => o.removeFromParent());
}

const CM_GUESS = 50; // a file with no unit info whose model is over 50 units across is taken to be centimetres

const measure = (obj) => {
  obj.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(obj);
  return { box, size: box.getSize(new THREE.Vector3()) };
};

/**
 * Metres and a bottom-centre pivot. Units come from the file when it says (glTF, most FBX);
 * otherwise `unitScale` is the pack-wide guess (1 or 0.01).
 */
function normalise(root, unitScale) {
  const unitsKnown = !!root.userData.unitsKnown;
  let { box, size } = measure(root);
  if (box.isEmpty()) throw new Error("no visible geometry");
  const rawMax = Math.max(size.x, size.y, size.z);
  const applied = unitsKnown ? 1 : unitScale;
  if (applied !== 1) {
    root.scale.multiplyScalar(applied);
    ({ box, size } = measure(root));
  }
  const center = box.getCenter(new THREE.Vector3());
  root.position.sub(new THREE.Vector3(center.x, box.min.y, center.z));
  const wrap = new THREE.Group();
  wrap.add(root);
  return { wrap, size, unitsKnown, rawMax, applied };
}

/** Re-scales an already converted part (used when a later file in the pack shows it's in cm). */
async function rescalePart(part, factor, thumb, exporter) {
  const gltf = await new GLTFLoader().parseAsync(await part.glb.arrayBuffer(), "");
  const inner = new THREE.Group();
  inner.add(gltf.scene);
  inner.scale.setScalar(factor);
  const wrap = new THREE.Group();
  wrap.add(inner); // pivot stays bottom-centre: scaling about the origin keeps it there
  wrap.name = part.id;
  try {
    const glb = await exporter.parseAsync(wrap, { binary: true, maxTextureSize: LIMITS.texture });
    const { size } = measure(wrap);
    return { ...part, glb: new Blob([glb], { type: "model/gltf-binary" }), thumb: thumb.render(wrap),
      size: [size.x, size.y, size.z].map((v) => Math.round(v * 1000) / 1000) };
  } finally {
    disposeTree(wrap);
  }
}

function countTris(obj) {
  let n = 0;
  obj.traverse((o) => {
    if (!o.isMesh) return;
    const g = o.geometry;
    n += (g.index ? g.index.count : g.attributes.position.count) / 3;
  });
  return Math.round(n);
}

// ---------------------------------------------------------------- thumbnails (drawn with the app's renderer)
function makeThumbnailer(renderer, environment) {
  const size = 192;
  const rt = new THREE.WebGLRenderTarget(size, size, { colorSpace: THREE.SRGBColorSpace });
  const scene = new THREE.Scene();
  scene.environment = environment || null;
  const light = new THREE.DirectionalLight(0xffffff, 1.6);
  light.position.set(4, 8, 5);
  scene.add(light, new THREE.HemisphereLight(0xdde6ff, 0x30343c, 1.2));
  const cam = new THREE.PerspectiveCamera(35, 1, 0.01, 1000);
  const pixels = new Uint8Array(size * size * 4);
  const canvas = Object.assign(document.createElement("canvas"), { width: size, height: size });
  const ctx = canvas.getContext("2d");
  const render = (obj) => {
    scene.add(obj);
    const box = new THREE.Box3().setFromObject(obj);
    const c = box.getCenter(new THREE.Vector3());
    const r = Math.max(box.getSize(new THREE.Vector3()).length() / 2, 0.01);
    const d = r / Math.sin(THREE.MathUtils.degToRad(cam.fov / 2));
    cam.position.copy(c).add(new THREE.Vector3(0.6, 0.5, 0.75).normalize().multiplyScalar(d));
    cam.near = d / 100; cam.far = d * 10;
    cam.lookAt(c);
    cam.updateProjectionMatrix();
    const prev = renderer.getRenderTarget();
    const prevClear = renderer.getClearAlpha();
    renderer.setRenderTarget(rt);
    renderer.setClearColor(0x000000, 0);
    renderer.clear();
    renderer.render(scene, cam);
    renderer.readRenderTargetPixels(rt, 0, 0, size, size, pixels);
    renderer.setRenderTarget(prev);
    renderer.setClearAlpha(prevClear);
    scene.remove(obj);
    const img = ctx.createImageData(size, size);
    for (let y = 0; y < size; y++) img.data.set(pixels.subarray((size - 1 - y) * size * 4, (size - y) * size * 4), y * size * 4);
    ctx.putImageData(img, 0, 0);
    return canvas.toDataURL("image/png");
  };
  return { render, dispose: () => rt.dispose() };
}

// ---------------------------------------------------------------- entry point
/**
 * @returns {Promise<{label, parts: [{id, label, glb: Blob, thumb, size, tris, source}], notes: string[]}>}
 */
export async function importFiles(fileList, { renderer, environment, onProgress = () => {} }) {
  const notes = new Set();
  const list = [...fileList];
  if (!list.length) throw new Error("No files picked.");
  onProgress("Reading files…");
  await new Promise((r) => setTimeout(r, 30)); // let the progress message paint
  const files = await collectFiles(list, notes);
  const models = pickModels(files, notes);
  if (!models.length) {
    throw new Error([...notes][0] || "No .glb, .gltf, .fbx or .obj models found. In Fab, download the glTF (best) or FBX format.");
  }
  const thumb = makeThumbnailer(renderer, environment);
  const exporter = new GLTFExporter();
  const parts = [];
  const used = new Set();
  // Files without unit info share one guess for the whole pack: a set is authored in one unit, so if
  // any of them is clearly centimetres (a 6 m beam = 600 units), the small ones (a 20 cm bolt = 20 units) are too.
  let packScale = 1;
  for (const [i, path] of models.entries()) {
    onProgress(`Converting ${i + 1} of ${models.length}: ${base(path)}`);
    let loaded;
    try {
      loaded = await loadModel(files, path);
      const fallback = ["fbx", "obj"].includes(ext(path)) ? textureFallback(files, path, loaded.urlFor, loaded.manager) : {};
      cleanUp(loaded.root, fallback);
      await loaded.manager.settled();
      if (!loaded.root.userData.unitsKnown && packScale === 1 && measure(loaded.root).size.toArray().some((v) => v > CM_GUESS)) {
        packScale = 0.01;
      }
      const { wrap, size, unitsKnown, applied } = normalise(loaded.root, packScale);
      const label = pretty(stem(path));
      let id = slug(label);
      while (used.has(id)) id += "_";
      used.add(id);
      wrap.name = id;
      const glb = await exporter.parseAsync(wrap, { binary: true, maxTextureSize: LIMITS.texture });
      parts.push({
        id, label, glb: new Blob([glb], { type: "model/gltf-binary" }), thumb: thumb.render(wrap),
        size: [size.x, size.y, size.z].map((v) => Math.round(v * 1000) / 1000), tris: countTris(wrap), source: path,
        guessed: !unitsKnown, applied,
      });
    } catch (e) {
      notes.add(e.message || String(e));
    } finally {
      if (loaded) {
        disposeTree(loaded.root); // its GPU copies were made for the thumbnail; the .glb has everything now
        loaded.manager.dispose();
      }
    }
  }
  try {
    if (packScale !== 1) {
      // parts converted before the pack turned out to be centimetres
      for (const [i, p] of parts.entries()) {
        if (p.guessed && p.applied === 1) {
          onProgress(`Fixing units: ${p.label}`);
          parts[i] = await rescalePart(p, packScale, thumb, exporter);
        }
      }
      notes.add("Files without unit info were taken to be centimetres and converted to metres.");
    }
  } finally {
    thumb.dispose();
  }
  for (const p of parts) { delete p.guessed; delete p.applied; }
  if (!parts.length) throw new Error([...notes].pop() || "Nothing could be imported.");
  const first = list[0].name.replace(/\.[^.]+$/, "");
  return { label: pretty(list.length === 1 ? first : "Imported"), parts, notes: [...notes] };
}
