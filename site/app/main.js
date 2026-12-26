// Start-up: builds the viewport, the editing tools and the UI, then restores the last session.
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { TransformControls } from "three/addons/controls/TransformControls.js";
import { createViewport } from "./viewport.js";
import { Editor } from "./editor.js";
import { CropTool } from "./crop.js";
import { toast, fail } from "./feedback.js";
import * as store from "./store.js";
import { initLibrary } from "./ui/library.js";
import { initSidebar } from "./ui/sidebar.js";
import { initInspector } from "./ui/inspector.js";
import { initToolbar } from "./ui/toolbar.js";
import { Residents } from "./residents.js";
import { initResidents } from "./ui/residents.js";

const SCENE_KEY = "scene.v1";
const DEFAULTS = { snap: 0.5, rotStep: 90, scaleStep: 0.1, tab: "move", gizmo: "off", panelsHidden: false, lighting: "day",
  digSize: 2 };

/** Saved settings, keeping only known keys whose type matches the default. */
function loadSettings() {
  const saved = store.load("settings", {});
  const out = { ...DEFAULTS };
  for (const k of Object.keys(DEFAULTS)) if (typeof saved?.[k] === typeof DEFAULTS[k]) out[k] = saved[k];
  return out;
}

const canvas = document.getElementById("view");
const viewport = createViewport(canvas);
const { scene, camera } = viewport;
const settings = loadSettings();
const ui = {}; // filled in below; the tools only call into it after start-up

// Pointer handlers run in creation order: touch handles (gizmo, crop box) first, then the editor's
// tap/drag, then orbiting. Each earlier one can claim a gesture so the later ones ignore it.
const gizmo = new TransformControls(camera, canvas);
const crop = new CropTool({ scene, camera, canvas, onChange: () => ui.inspector?.cropChanged() });
const editor = new Editor({
  scene, camera, canvas, gizmo, crop,
  onChange: () => ui.sceneChanged?.(),
  onSelection: (obj) => ui.selectionChanged?.(obj),
});
const controls = new OrbitControls(camera, canvas);
controls.enableDamping = true;
controls.maxPolarAngle = Math.PI * 0.49; // stay above the ground
controls.target.set(0, 0.75, 0);
editor.controls = controls;
crop.controls = controls;

// Autosave shortly after edits, and right away when the page is hidden (iOS may close it then).
const autosave = store.debounce(() => store.save(SCENE_KEY, editor.serialize()), 400);
document.addEventListener("visibilitychange", () => { if (document.hidden) autosave.flush(); });
window.addEventListener("pagehide", () => autosave.flush());

// a scene's residents, played back; never saved or exported. They find the placed parts they move by record id, and
// their place's parts (its records' ids start with the place's) to fly their flags above.
const residents = new Residents(scene, (id) => editor.objects.find((o) => o.userData.id === id),
  (place) => editor.objects.filter((o) => o.userData.id?.startsWith(place + "/")));
const app = {
  viewport, controls, editor, crop, settings, residents,
  saveSettings: () => store.save("settings", settings),
  frame: (target = editor.root, minRadius) => viewport.frame(controls, target, minRadius),
};
app.sidebar = initSidebar(app);
app.library = initLibrary(app);
ui.inspector = initInspector(app);
ui.toolbar = initToolbar(app);
ui.residents = initResidents(app);
ui.sceneChanged = () => {
  // residents live in their place: when the scene no longer holds it (cleared, undone, replaced), they go too
  const place = residents.data?.place;
  if (place && !editor.objects.some((o) => o.userData.id?.startsWith(place + "/"))) residents.clear();
  ui.toolbar.sceneChanged(); app.sidebar.sceneChanged(); app.library.sceneChanged(); autosave();
};
ui.selectionChanged = (obj) => { ui.inspector.selectionChanged(obj); app.sidebar.selectionChanged(obj); };

viewport.start(() => { controls.update(); residents.tick(camera); ui.residents.update(); });

async function init() {
  await app.library.init();
  const saved = store.load(SCENE_KEY, null);
  if (saved?.objects?.length) {
    await app.library.loadKitsFor(saved);
    const errors = await editor.load(saved);
    if (errors.length) toast(`${errors.length} saved part(s) couldn't load: ${errors[0]}`, { error: true });
    app.frame();
  }
  editor.commit(); // base state for undo
  await app.library.openLinked().catch(fail);
}

// handles for tests and debugging in the browser console
window.kitbash = { editor, residents, renderer: viewport.renderer, ready: init().catch((e) => { fail(e); throw e; }) };
