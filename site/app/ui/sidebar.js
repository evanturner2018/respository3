// The ☰ drawer: Build (kits, example scenes, scene actions and the list of placed objects: select, zoom to,
// lock/unlock) and Live (places with residents to watch).
import * as THREE from "three";
import { toast } from "../feedback.js";

const $ = (id) => document.getElementById(id);
const TINY = 0.05; // parts under 5 cm are flagged, they're easy to lose

export function initSidebar(app) {
  const { editor } = app;
  const isOpen = () => $("sidebar").classList.contains("open");

  function setOpen(open) {
    $("sidebar").classList.toggle("open", open);
    $("scrim").hidden = !open;
    if (open) renderObjects();
  }
  $("menuBtn").onclick = () => setOpen(true);
  $("scrim").onclick = () => setOpen(false);

  function showTab(name) {
    for (const b of $("drawerTabs").children) b.setAttribute("aria-selected", String(b.dataset.drawer === name));
    $("buildPanel").hidden = name !== "build";
    $("livePanel").hidden = name !== "live";
  }
  $("drawerTabs").onclick = (e) => { const b = e.target.closest("[data-drawer]"); if (b) showTab(b.dataset.drawer); };

  function renderObjects() {
    const list = $("objList");
    list.replaceChildren();
    const objs = editor.objects;
    $("objCount").textContent = objs.length ? `(${objs.length})` : "";
    $("objHint").hidden = !objs.length;
    const size = new THREE.Vector3();
    objs.forEach((o, i) => {
      const big = Math.max(...new THREE.Box3().setFromObject(o).getSize(size).toArray());
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.className = "obj" + (o.userData.locked ? " locked" : "") + (big < TINY ? " tiny" : "");
      b.setAttribute("aria-current", String(o === editor.selected));
      b.innerHTML = `<span class="n"></span><small></small>`;
      b.querySelector(".n").textContent = `${i + 1}. ${o.userData.label}`;
      if (o.userData.id) { // a generated scene's record id, so a part can be found from its record and back
        const id = document.createElement("small");
        id.className = "oid";
        id.textContent = o.userData.id;
        b.querySelector(".n").appendChild(id);
      }
      b.querySelector(":scope > small").textContent = big < 1 ? `${Math.round(big * 100) || "<1"} cm` : `${big.toFixed(1)} m`;
      b.onclick = () => { editor.select(o); app.frame(o, TINY); setOpen(false); };
      const lock = document.createElement("button");
      lock.className = "btn obj-lock";
      lock.textContent = o.userData.locked ? "🔒" : "🔓";
      lock.setAttribute("aria-label", o.userData.locked ? "Unlock" : "Lock");
      lock.onclick = () => editor.setLocked(o, !o.userData.locked);
      li.append(b, lock);
      list.appendChild(li);
    });
  }

  $("frameBtn").onclick = () => { app.frame(); setOpen(false); };

  // lighting is a viewing aid only: it isn't exported
  function setLighting(mode) {
    app.settings.lighting = mode;
    app.saveSettings();
    app.viewport.setLighting(mode);
    for (const b of $("lightSeg").children) b.setAttribute("aria-pressed", String(b.dataset.light === mode));
  }
  $("lightSeg").onclick = (e) => { const b = e.target.closest("[data-light]"); if (b) setLighting(b.dataset.light); };
  setLighting(app.settings.lighting);
  $("clearBtn").onclick = () => {
    if (!editor.objects.length) return;
    editor.clear();
    setOpen(false);
    toast("Scene cleared. Tap Undo to bring it back.");
  };

  return {
    close: () => setOpen(false),
    showTab,
    sceneChanged() { if (isOpen()) renderObjects(); },
    selectionChanged(obj) {
      [...$("objList").children].forEach((li, i) => li.firstChild.setAttribute("aria-current", String(editor.objects[i] === obj)));
    },
  };
}
