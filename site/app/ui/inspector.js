// The selection panel: Move / Rotate / Scale / Handles / Crop / Snap tabs (plus Dig on solid ground), Lock and Done.
// Buttons declare what they do in data attributes (data-act, data-axis, data-dir …), so adding a control
// is one line of HTML plus, if it's new, one entry in `actions`.
import * as THREE from "three";
import { toast, fail } from "../feedback.js";

const $ = (id) => document.getElementById(id);
const AXES = ["x", "y", "z"];

export function initInspector(app) {
  const { editor, crop, settings } = app;

  // ---- settings (Snap tab, handle mode, current tab, hole width) — saved on the device
  function applySettings() {
    editor.snap = settings.snap;
    editor.digRadius = settings.digSize / 2;
    editor.setGizmoSnaps(settings);
    editor.setGizmoMode(settings.gizmo);
    for (const seg of document.querySelectorAll(".seg[data-setting]")) {
      for (const b of seg.children) b.setAttribute("aria-pressed", String(Number(b.dataset.val) === settings[seg.dataset.setting]));
    }
    for (const b of document.querySelectorAll("[data-gizmo]")) b.setAttribute("aria-pressed", String(b.dataset.gizmo === settings.gizmo));
    for (const el of document.querySelectorAll(".rotStepVal")) el.textContent = settings.rotStep + "°";
    syncTabs();
  }
  /** Shows the current tab. Only solid ground has a Dig tab; while it's open, taps on the ground dig. */
  function syncTabs() {
    const solid = editor.isSolid(editor.selected);
    const tab = settings.tab === "dig" && !solid ? "move" : settings.tab;
    $("digTab").hidden = !solid;
    for (const t of document.querySelectorAll("[data-tab]")) t.setAttribute("aria-selected", String(t.dataset.tab === tab));
    for (const p of document.querySelectorAll("[data-panel]")) p.hidden = p.dataset.panel !== tab;
    if (editor.digMode !== (tab === "dig")) { editor.digMode = tab === "dig"; editor.refreshGizmo(); }
  }
  function setSetting(key, value) {
    settings[key] = value;
    app.saveSettings();
    applySettings();
  }

  // ---- crop
  function endCrop() {
    if (!crop.active) return;
    crop.cancel();
    editor.refreshGizmo();
  }
  function renderCrop() {
    $("cropIdle").hidden = crop.active;
    $("cropEdit").hidden = !crop.active;
    $("cropRemoveBtn").disabled = !editor.selected?.userData.crop;
    if (!crop.active) return;
    const size = crop.box.getSize(new THREE.Vector3());
    for (const a of AXES) $("crop" + a.toUpperCase()).textContent = size[a].toFixed(2) + " m";
  }

  // ---- what the buttons do
  const actions = {
    nudge: ({ axis, dir }) => editor.nudge(axis, Number(dir)),
    centerPosition: () => editor.centerPosition(),
    duplicate: () => editor.duplicate(),
    delete: () => editor.remove(),
    rotate: ({ axis, dir }) => editor.rotate(axis, Number(dir) * settings.rotStep),
    resetRotation: () => editor.resetRotation(),
    scale: ({ axis, dir }) => editor.scaleBy(axis, Number(dir) * settings.scaleStep),
    multiply: ({ factor }) => editor.multiplyScale(Number(factor)),
    resetScale: () => editor.resetScale(),
    snapToGrid: () => (editor.snap ? editor.snapToGrid() : toast("Turn the move grid on first.")),
    cropStart: () => { crop.start(editor.selected, editor.snap || 0.1); editor.refreshGizmo(); },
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
    digReset: () => editor.resetDigs(),
  };

  $("inspector").addEventListener("click", (ev) => {
    const t = ev.target;
    const tab = t.closest("[data-tab]");
    if (tab) return setSetting("tab", tab.dataset.tab);
    const seg = t.closest(".seg[data-setting] button");
    if (seg) return setSetting(seg.parentElement.dataset.setting, Number(seg.dataset.val));
    const mode = t.closest("[data-gizmo]");
    if (mode) return setSetting("gizmo", mode.dataset.gizmo);
    const el = t.closest("[data-act]");
    if (el && actions[el.dataset.act]) Promise.resolve(actions[el.dataset.act](el.dataset)).catch(fail);
  });
  $("doneBtn").onclick = () => editor.select(null);
  $("selWhy").onclick = () => $("selWhy").classList.toggle("open"); // long reasons are clipped until tapped
  $("lockBtn").onclick = () => {
    const o = editor.selected;
    if (!o) return;
    const locking = !o.userData.locked;
    editor.setLocked(o, locking);
    if (locking) toast("Locked: it's background now. Unlock it from ☰ → Objects.");
    else update(o);
  };

  // ---- reflect the selection
  const deg = (r) => Math.round(THREE.MathUtils.radToDeg(r)) || 0;
  const cm = (m) => Math.round(m * 100);
  const fmt = (v) => (v < 0.1 ? v.toPrecision(2) : v.toFixed(2));
  const euler = new THREE.Euler();

  function update(obj) {
    if (crop.active && crop.target !== obj) endCrop();
    $("inspector").hidden = !obj;
    renderCrop();
    if (!obj) return;
    euler.setFromQuaternion(obj.quaternion, "YXZ");
    const p = obj.position;
    $("selName").textContent = obj.userData.label;
    $("selInfo").textContent = `${cm(p.x)}, ${cm(p.y)}, ${cm(p.z)} cm · turn ${deg(euler.y)}° tilt ${deg(euler.x)}°/${deg(euler.z)}°`;
    $("lockBtn").textContent = obj.userData.locked ? "🔓 Unlock" : "🔒 Lock";
    $("selWhy").hidden = !obj.userData.why;
    $("selWhy").textContent = obj.userData.why || "";
    $("selWhy").classList.remove("open");
    for (const a of AXES) $("scale" + a.toUpperCase()).textContent = fmt(obj.scale[a]);
    syncTabs();
    if (editor.isSolid(obj)) {
      const d = editor.digStats(obj);
      $("digInfo").textContent = d.chunks ? `${d.chunks} of ${d.total} chunks, ${Math.max(1, Math.round(d.bytes / 1024))} KB`
        : "Nothing dug yet";
      $("digResetBtn").disabled = !d.chunks;
    }
  }

  applySettings();
  return { selectionChanged: update, cropChanged: renderCrop };
}
