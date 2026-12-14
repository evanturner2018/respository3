// App wiring: renderer, kits sidebar, parts tray, inspector, export.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { TransformControls } from "three/addons/controls/TransformControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { loadKitIndex, loadKit, forgetKit } from "./kits.js";
import { saveLocalKit, deleteLocalKit } from "./localkits.js";
import { importFiles } from "./importer.js";
import { Editor } from "./editor.js";
import { exportSceneGlb, shareOrDownload } from "./exporter.js";
import { CropTool } from "./crop.js";

const $ = (id) => document.getElementById(id);
const SAVE_KEY = "kitbash.scene.v1";
const KIT_KEY = "kitbash.kit";

// ---------------------------------------------------------------- feedback
let toastTimer;
function toast(msg, error = false, ms = error ? 7000 : 2500) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.toggle("error", error);
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), ms);
}
const fail = (e) => { console.error(e); toast(e?.message || String(e), true); };
window.addEventListener("error", (e) => fail(e.error || e.message));
window.addEventListener("unhandledrejection", (e) => fail(e.reason));

const storage = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode etc. */ } },
};

// ---------------------------------------------------------------- 3D setup (PBR settings close to Unreal's default look)
const canvas = $("view");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.localClippingEnabled = true; // crop preview

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x15181e);
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
scene.environmentIntensity = 0.9;
const sun = new THREE.DirectionalLight(0xffffff, 1.6);
sun.position.set(4, 8, 5);
scene.add(sun);
scene.add(new THREE.GridHelper(20, 40, 0x3a414d, 0x262b34)); // 0.5 m cells

const camera = new THREE.PerspectiveCamera(45, 1, 0.05, 500);
camera.position.set(6, 5, 8);

// Pointer handler order matters: touch handles (gizmo, crop box) first, then the editor's tap/drag, then orbiting.
const gizmo = new TransformControls(camera, canvas);
const crop = new CropTool({ scene, camera, canvas, onChange: () => updateCropPanel() });
const editor = new Editor({ scene, camera, canvas, controls: null, gizmo, crop, onChange: updateMeta, onSelect: updateInspector });
const controls = new OrbitControls(camera, canvas);
crop.controls = controls;
controls.enableDamping = true;
controls.maxPolarAngle = Math.PI * 0.49; // stay above the ground
controls.target.set(0, 0.75, 0);
editor.controls = controls;

function resize() {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(canvas);
resize();
renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, camera); });

function frameScene(target = editor.root, minRadius = 1) {
  const box = new THREE.Box3().setFromObject(target);
  if (box.isEmpty()) box.set(new THREE.Vector3(-1, 0, -1), new THREE.Vector3(1, 1.5, 1));
  const center = box.getCenter(new THREE.Vector3());
  const radius = Math.max(box.getSize(new THREE.Vector3()).length() / 2, minRadius);
  const vfov = THREE.MathUtils.degToRad(camera.fov);
  const hfov = 2 * Math.atan(Math.tan(vfov / 2) * camera.aspect);
  const dist = (radius / Math.sin(Math.min(vfov, hfov) / 2)) * 1.05;
  camera.near = Math.max(0.005, dist / 200);
  camera.updateProjectionMatrix();
  const dir = camera.position.clone().sub(controls.target).normalize();
  controls.target.copy(center);
  camera.position.copy(center).addScaledVector(dir, dist);
  controls.update();
}

// ---------------------------------------------------------------- sidebar + kits
let kitIndex = [];
let currentKit = null;

function setSidebar(open) {
  $("sidebar").classList.toggle("open", open);
  $("scrim").hidden = !open;
}
$("menuBtn").onclick = () => setSidebar(true);
$("scrim").onclick = () => setSidebar(false);

function renderKitList() {
  const list = $("kitList");
  list.replaceChildren();
  for (const entry of kitIndex) {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.className = "kit";
    b.setAttribute("aria-current", String(entry.id === currentKit?.id));
    b.innerHTML = `<img alt=""><span><span class="name"></span><small></small></span>`;
    b.querySelector(".name").textContent = entry.label;
    b.querySelector("small").textContent = entry.note || "";
    const k = kitIndexLoaded.get(entry.id);
    if (k?.parts[0]) b.querySelector("img").src = k.base + k.parts[0].thumb;
    b.onclick = () => selectKit(entry.id).then(() => setSidebar(false)).catch(fail);
    li.appendChild(b);
    if (entry.local) {
      const rm = document.createElement("button");
      rm.className = "btn kit-remove";
      rm.textContent = "Remove";
      rm.onclick = () => removeKit(entry, rm).catch(fail);
      li.appendChild(rm);
    }
    list.appendChild(li);
  }
}
const kitIndexLoaded = new Map();

async function selectKit(id) {
  const entry = kitIndex.find((k) => k.id === id) || kitIndex[0];
  currentKit = await loadKit(entry);
  kitIndexLoaded.set(entry.id, currentKit);
  storage.set(KIT_KEY, entry.id);
  $("kitTitle").textContent = entry.label + (entry.local ? " · On this device" : entry.note ? ` · ${entry.note}` : "");
  renderKitList();
  renderTray();
}

// ---------------------------------------------------------------- importing (Fab zips, .glb/.gltf/.fbx/.obj)
async function runImport(files) {
  setSidebar(false);
  const result = await importFiles(files, {
    renderer, environment: scene.environment,
    onProgress: (msg) => toast(msg),
  });
  toast("Saving to this device…");
  const kit = await saveLocalKit(result);
  kitIndex = await loadKitIndex();
  await selectKit(kit.id);
  const n = result.parts.length;
  const extra = result.notes.length ? ` Note: ${result.notes.join(" ")}` : "";
  toast(`Imported ${n} part${n === 1 ? "" : "s"} into "${kit.label}".${extra}`, false, result.notes.length ? 9000 : 3500);
}
$("importInput").onchange = (e) => {
  const files = [...e.target.files];
  e.target.value = ""; // allow picking the same file again
  if (files.length) runImport(files).catch(fail);
};

async function removeKit(entry, btn) {
  if (btn.dataset.armed !== "1") { // two taps, so a stray tap can't delete a kit
    btn.dataset.armed = "1";
    btn.textContent = "Tap to confirm";
    setTimeout(() => { btn.dataset.armed = ""; btn.textContent = "Remove"; }, 3000);
    return;
  }
  const inScene = editor.objects.filter((o) => o.userData.kit === entry.id);
  inScene.forEach((o) => o.removeFromParent());
  editor.select(null);
  await deleteLocalKit(entry.id);
  forgetKit(entry.id);
  kitIndexLoaded.delete(entry.id);
  kitIndex = await loadKitIndex();
  editor.history = []; // older undo steps would refer to the removed kit
  editor.commit();
  if (currentKit?.id === entry.id) await selectKit(kitIndex[0].id);
  else renderKitList();
  toast(`Removed "${entry.label}"${inScene.length ? ` and its ${inScene.length} placed part(s)` : ""}.`);
}

function renderTray() {
  const tray = $("tray");
  tray.replaceChildren();
  for (const part of currentKit.parts) {
    const b = document.createElement("button");
    b.className = "part";
    b.dataset.part = part.id;
    b.innerHTML = `<img alt="" loading="lazy"><span></span>`;
    b.querySelector("img").src = currentKit.base + part.thumb;
    b.querySelector("span").textContent = part.label;
    b.onclick = () => editor.add(currentKit.id, part.id).catch(fail);
    tray.appendChild(b);
  }
  tray.scrollLeft = 0;
}

// ---------------------------------------------------------------- inspector
// settings shown in the Snap tab, remembered on this device
const SETTINGS_KEY = "kitbash.settings";
const settings = { snap: 0.5, rotStep: 90, scaleStep: 0.1, tab: "move", gizmo: "off",
  ...JSON.parse(storage.get(SETTINGS_KEY) || "{}") };

function saveSettings() { storage.set(SETTINGS_KEY, JSON.stringify(settings)); }

function renderSettings() {
  editor.snap = settings.snap;
  editor.setGizmoSnaps(settings);
  editor.setGizmoMode(settings.gizmo);
  for (const seg of document.querySelectorAll(".seg[data-setting]")) {
    for (const b of seg.children) b.setAttribute("aria-pressed", String(Number(b.dataset.val) === settings[seg.dataset.setting]));
  }
  for (const b of document.querySelectorAll("[data-gizmo]")) b.setAttribute("aria-pressed", String(b.dataset.gizmo === settings.gizmo));
  for (const el of document.querySelectorAll(".rotStepVal")) el.textContent = settings.rotStep + "°";
  for (const t of document.querySelectorAll("[data-tab]")) t.setAttribute("aria-selected", String(t.dataset.tab === settings.tab));
  for (const p of document.querySelectorAll("[data-panel]")) p.hidden = p.dataset.panel !== settings.tab;
}

function updateInspector(obj) {
  if (crop.active && crop.target !== obj) endCrop();
  $("inspector").hidden = !obj;
  updateCropPanel();
  [...$("objList").children].forEach((li, i) => li.firstChild.setAttribute("aria-current", String(editor.objects[i] === obj)));
  if (!obj) return;
  const e = new THREE.Euler().setFromQuaternion(obj.quaternion, "YXZ");
  const deg = (r) => Math.round(THREE.MathUtils.radToDeg(r)) || 0;
  const cm = (m) => Math.round(m * 100);
  $("selName").textContent = obj.userData.label;
  $("lockBtn").textContent = obj.userData.locked ? "🔓 Unlock" : "🔒 Lock";

  $("selInfo").textContent =
    `${cm(obj.position.x)}, ${cm(obj.position.y)}, ${cm(obj.position.z)} cm · ` +
    `turn ${deg(e.y)}° tilt ${deg(e.x)}°/${deg(e.z)}°`;
  const fmt = (v) => (v < 0.1 ? v.toPrecision(2) : v.toFixed(2));
  $("scaleX").textContent = fmt(obj.scale.x);
  $("scaleY").textContent = fmt(obj.scale.y);
  $("scaleZ").textContent = fmt(obj.scale.z);
}

const actions = {
  nudge: ({ axis, dir }) => editor.nudge(axis, Number(dir)),
  rotate: ({ axis, dir }) => editor.rotate(axis, Number(dir) * settings.rotStep),
  scale: ({ axis, dir }) => editor.scaleBy(axis, Number(dir) * settings.scaleStep),
  resetRotation: () => editor.resetRotation(),
  centerPosition: () => editor.centerPosition(),
  resetScale: () => editor.resetScale(),
  multiply: ({ factor }) => editor.multiplyScale(Number(factor)),
  cropStart: () => {
    crop.start(editor.selected, editor.snap || 0.1);
    editor.refreshGizmo(); // handles hide while the crop box is up
  },
  cropFace: ({ axis, side, dir }) => crop.nudge(axis, side, Number(dir)),
  cropFit: () => crop.fitOutside(),
  cropCancel: () => endCrop(),
  cropApply: async () => {
    const box = crop.box.clone();
    endCrop();
    await editor.applyCrop(box);
    toast("Cropped. The cut is in the exported .glb too.");
  },
  cropRemove: () => editor.removeCrop(),
  snapToGrid: () => editor.objects.length && (editor.snap ? editor.snapToGrid() : toast("Turn the move grid on first.")),
  duplicate: () => editor.duplicate(),
  delete: () => editor.remove(),
};
$("inspector").addEventListener("click", (ev) => {
  const tab = ev.target.closest("[data-tab]");
  if (tab) { settings.tab = tab.dataset.tab; saveSettings(); renderSettings(); return; }
  const segBtn = ev.target.closest(".seg[data-setting] button");
  if (segBtn) {
    settings[segBtn.parentElement.dataset.setting] = Number(segBtn.dataset.val);
    saveSettings();
    renderSettings();
    return;
  }
  const gizmoBtn = ev.target.closest("[data-gizmo]");
  if (gizmoBtn) {
    settings.gizmo = gizmoBtn.dataset.gizmo;
    saveSettings();
    renderSettings();
    return;
  }
  const el = ev.target.closest("[data-act]");
  if (el) Promise.resolve(actions[el.dataset.act](el.dataset)).catch(fail);
});
$("doneBtn").onclick = () => editor.select(null);
renderSettings();

function endCrop() {
  if (!crop.active) return;
  crop.cancel();
  editor.refreshGizmo();
}

function updateCropPanel() {
  const on = crop.active;
  $("cropIdle").hidden = on;
  $("cropEdit").hidden = !on;
  $("cropRemoveBtn").disabled = !editor.selected?.userData.crop;
  if (!on) return;
  const size = crop.box.getSize(new THREE.Vector3());
  for (const a of ["x", "y", "z"]) $("crop" + a.toUpperCase()).textContent = size[a].toFixed(2) + " m";
}

// hide the tray + selection panel for a full-screen viewport (handles still work)
function setPanelsHidden(hidden) {
  settings.panelsHidden = hidden;
  saveSettings();
  document.body.classList.toggle("panels-hidden", hidden);
  $("showPanels").hidden = !hidden;
  $("panelsBtn").setAttribute("aria-pressed", String(hidden));
  $("panelsBtn").textContent = hidden ? "▴" : "▾";
  $("panelsBtn").setAttribute("aria-label", hidden ? "Show panels" : "Hide panels");
}
$("panelsBtn").onclick = () => setPanelsHidden(!settings.panelsHidden);
$("showPanels").onclick = () => setPanelsHidden(false);
setPanelsHidden(!!settings.panelsHidden);

// ---------------------------------------------------------------- objects list (sidebar) + lock
function renderObjectList() {
  const list = $("objList");
  list.replaceChildren();
  const objs = editor.objects;
  $("objCount").textContent = objs.length ? `(${objs.length})` : "";
  $("objHint").hidden = !objs.length;
  objs.forEach((o, i) => {
    const size = new THREE.Box3().setFromObject(o).getSize(new THREE.Vector3());
    const big = Math.max(size.x, size.y, size.z);
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.className = "obj" + (o.userData.locked ? " locked" : "") + (big < 0.05 ? " tiny" : "");
    b.setAttribute("aria-current", String(o === editor.selected));
    b.innerHTML = `<span class="n"></span><small></small>`;
    b.querySelector(".n").textContent = `${i + 1}. ${o.userData.label}`;
    b.querySelector("small").textContent = big < 1 ? `${Math.round(big * 100) || "<1"} cm` : `${big.toFixed(1)} m`;
    b.onclick = () => { editor.select(o); frameScene(o, 0.05); setSidebar(false); };
    const lock = document.createElement("button");
    lock.className = "btn obj-lock";
    lock.textContent = o.userData.locked ? "🔒" : "🔓";
    lock.setAttribute("aria-label", o.userData.locked ? "Unlock" : "Lock");
    lock.onclick = () => editor.setLocked(o, !o.userData.locked);
    li.append(b, lock);
    list.appendChild(li);
  });
}

$("lockBtn").onclick = () => {
  const o = editor.selected;
  if (!o) return;
  const locking = !o.userData.locked;
  editor.setLocked(o, locking);
  if (locking) toast("Locked: it's background now. Unlock it from ☰ → Objects.");
  else updateInspector(o);
};

// ---------------------------------------------------------------- scene meta, undo, autosave
function updateMeta() {
  renderObjectList();
  const n = editor.objects.length;
  $("sceneMeta").textContent = n ? `${n} part${n === 1 ? "" : "s"} in scene` : "Tap a part below to add it";
  $("undoBtn").disabled = !editor.canUndo;
  storage.set(SAVE_KEY, JSON.stringify(editor.serialize()));
}
$("undoBtn").onclick = () => editor.undo().catch(fail);
$("frameBtn").onclick = () => { frameScene(); setSidebar(false); };
$("clearBtn").onclick = () => {
  if (!editor.objects.length) return;
  editor.clear();
  setSidebar(false);
  toast("Scene cleared. Tap Undo to bring it back.");
};

// ---------------------------------------------------------------- export
let pendingFile = null;
async function startExport() {
  setSidebar(false);
  if (!editor.objects.length) { toast("Add some parts first."); return; }
  editor.select(null);
  pendingFile = await exportSceneGlb(editor);
  const kb = Math.max(1, Math.round(pendingFile.size / 1024));
  const n = editor.objects.length;
  $("sheetText").textContent = `${pendingFile.name} is ready: ${n} part${n === 1 ? "" : "s"}, ${kb} KB. ` +
    "Share it to Claude, or save it to Files.";
  $("sheet").hidden = false;
}
$("exportBtn").onclick = () => startExport().catch(fail);
$("exportBtn2").onclick = () => startExport().catch(fail);
$("sheetCancel").onclick = () => { $("sheet").hidden = true; };
$("sheetGo").onclick = () => {
  if (!pendingFile) return;
  shareOrDownload(pendingFile).then((how) => {
    if (how !== "cancelled") $("sheet").hidden = true;
  }).catch(fail);
};

// ---------------------------------------------------------------- start up
async function init() {
  kitIndex = await loadKitIndex();
  if (!kitIndex.length) throw new Error("No kits listed in kit/index.json");
  await selectKit(storage.get(KIT_KEY) || kitIndex[0].id);

  const saved = JSON.parse(storage.get(SAVE_KEY) || "null");
  if (saved?.objects?.length) {
    // load every kit the saved scene uses before placing its parts
    for (const id of new Set(saved.objects.map((o) => o.kit))) {
      const entry = kitIndex.find((k) => k.id === id);
      if (entry) kitIndexLoaded.set(id, await loadKit(entry));
    }
    const errors = await editor.load(saved);
    if (errors.length) toast(`Some saved parts couldn't load: ${errors[0]}`, true);
    frameScene();
  }
  editor.commit(); // base state for undo
  renderKitList();
}

window.kitbash = { editor, ready: init().catch((e) => { fail(e); throw e; }) };
