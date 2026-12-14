// The ☰ drawer: scene actions and the list of placed objects (select, zoom to, lock/unlock).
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
      b.querySelector("small").textContent = big < 1 ? `${Math.round(big * 100) || "<1"} cm` : `${big.toFixed(1)} m`;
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
  $("clearBtn").onclick = () => {
    if (!editor.objects.length) return;
    editor.clear();
    setOpen(false);
    toast("Scene cleared. Tap Undo to bring it back.");
  };

  return {
    close: () => setOpen(false),
    sceneChanged() { if (isOpen()) renderObjects(); },
    selectionChanged(obj) {
      [...$("objList").children].forEach((li, i) => li.firstChild.setAttribute("aria-current", String(editor.objects[i] === obj)));
    },
  };
}
