// Kits in the sidebar, the parts tray, importing kits and removing them.
import { loadKitIndex, loadKit, getKit, forgetKit, getLook, setLook } from "../kits.js";
import { saveLocalKit, deleteLocalKit } from "../localkits.js";
import { importFiles } from "../importer.js";
import { toast, fail } from "../feedback.js";
import * as store from "../store.js";

const $ = (id) => document.getElementById(id);
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

export function initLibrary(app) {
  const { editor, viewport } = app;
  let index = [];   // kit entries: built-in, then device-only
  let current = null;
  let examples = []; // every built-in kit's ready-made scenes, shown whichever kit is selected (live ones under Live)

  function renderKits() {
    const list = $("kitList");
    list.replaceChildren();
    for (const entry of index) {
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.className = "kit";
      b.setAttribute("aria-current", String(entry.id === current?.id));
      b.innerHTML = `<img alt=""><span><span class="name"></span><small></small></span>`;
      b.querySelector(".name").textContent = entry.label;
      b.querySelector("small").textContent = entry.note || "";
      const kit = getKit(entry.id);
      if (kit?.parts[0]) b.querySelector("img").src = kit.base + kit.parts[0].thumb;
      b.onclick = () => select(entry.id).then(() => app.sidebar.close()).catch(fail);
      li.appendChild(b);
      if (entry.local) {
        const rm = document.createElement("button");
        rm.className = "btn kit-remove";
        rm.textContent = "Remove";
        rm.onclick = () => remove(entry, rm).catch(fail);
        li.appendChild(rm);
      }
      list.appendChild(li);
    }
  }

  /** The current kit's looks (style presets), if it has any. */
  function renderLooks() {
    const looks = current?.looks || [];
    $("lookBox").hidden = looks.length < 2;
    const seg = $("lookSeg");
    seg.replaceChildren();
    const active = getLook(current?.id);
    for (const look of looks) {
      const b = document.createElement("button");
      b.textContent = look.label;
      b.setAttribute("aria-pressed", String(look.id === active));
      b.onclick = () => {
        setLook(current.id, look.id);
        editor.commit(); // an undo step, and saved with the scene
        renderLooks();
      };
      seg.appendChild(b);
    }
  }

  /** Ready-made scenes every built-in kit lists in kit.json "scenes" (e.g. a generated place in each of its states). */
  async function loadExamples() {
    const kits = await Promise.all(index.filter((e) => !e.local).map((e) => loadKit(e).catch(() => null)));
    examples = kits.flatMap((kit) => (kit?.scenes || []).map((s) => ({ ...s, kit: kit.id, base: kit.base })));
    renderKits(); // every manifest is in now, so each kit shows its thumbnail
    $("sceneList").replaceChildren();
    $("liveList").replaceChildren();
    for (const s of examples) {
      const b = document.createElement("button");
      b.className = "btn scene";
      b.dataset.scene = s.id;
      b.innerHTML = `<span></span><small></small>`;
      b.querySelector("span").textContent = s.label;
      b.querySelector("small").textContent = s.note || "";
      b.onclick = () => openScene(s).catch(fail);
      $(s.live ? "liveList" : "sceneList").appendChild(b);
    }
    $("sceneBox").hidden = !examples.some((s) => !s.live);
  }

  async function openScene(s) {
    app.sidebar.close();
    await select(s.kit); // the tray, title and looks follow the place
    toast(`Loading ${s.label}…`, { ms: 60000 });
    const res = await fetch(s.base + s.file);
    if (!res.ok) throw new Error(`Couldn't load scene "${s.label}" (${res.status})`);
    const layout = await res.json();
    if (s.looks) layout.looks = { ...layout.looks, ...s.looks }; // another view of the same layout
    await loadKitsFor(layout);
    app.residents.clear();
    const errors = await editor.load(layout);
    editor.commit(); // an undo step: Undo brings back the scene that was there
    if (s.live) {                       // its residents live at the bottom, and the drawer opens on Live
      await app.residents.load(s.base + s.live);
      app.sidebar.showTab("live");
    }
    const place = editor.objects.filter((o) => o.userData.kit === s.kit); // the place itself, not the streets around it
    app.frame(place.length ? place : undefined);
    if (errors.length) toast(`${errors.length} part(s) couldn't load: ${errors[0]}`, { error: true });
    else toast(`Loaded ${s.label}: ${plural(editor.objects.length, "part")}. Undo brings your scene back.`);
  }

  /** Loads every kit a saved layout uses, so its parts can be placed. Missing kits are skipped. */
  async function loadKitsFor(layout) {
    for (const id of new Set((layout?.objects || []).map((o) => o.kit))) {
      const entry = index.find((k) => k.id === id);
      if (entry) await loadKit(entry).catch(() => {});
    }
    renderKits();
  }

  function renderTray() {
    const tray = $("tray");
    tray.replaceChildren();
    for (const part of current.parts) {
      const b = document.createElement("button");
      b.className = "part";
      b.dataset.part = part.id;
      b.innerHTML = `<img alt="" loading="lazy"><span></span>`;
      b.querySelector("img").src = current.base + part.thumb;
      b.querySelector("span").textContent = part.label;
      b.onclick = () => editor.add(current.id, part.id).catch(fail);
      tray.appendChild(b);
    }
    tray.scrollLeft = 0;
  }

  async function select(id) {
    const entry = index.find((k) => k.id === id) || index[0];
    current = await loadKit(entry);
    store.save("kit", entry.id);
    $("kitTitle").textContent = entry.label + (entry.local ? " · On this device" : entry.note ? ` · ${entry.note}` : "");
    renderKits();
    renderLooks();
    renderTray();
  }

  async function refreshIndex() { index = await loadKitIndex(); }

  // ---- import (Fab zips, .glb/.gltf/.fbx/.obj)
  async function runImport(files) {
    app.sidebar.close();
    const result = await importFiles(files, { renderer: viewport.renderer, environment: viewport.scene.environment, onProgress: toast });
    toast("Saving to this device…");
    const kit = await saveLocalKit(result);
    await refreshIndex();
    await select(kit.id);
    const notes = result.notes.length ? ` Note: ${result.notes.join(" ")}` : "";
    toast(`Imported ${plural(result.parts.length, "part")} into "${kit.label}".${notes}`, { ms: notes ? 9000 : 3500 });
  }
  $("importInput").onchange = (e) => {
    const files = [...e.target.files];
    e.target.value = ""; // so the same file can be picked again
    if (files.length) runImport(files).catch(fail);
  };

  async function remove(entry, btn) {
    if (btn.dataset.armed !== "1") { // two taps, so a stray tap can't delete a kit
      btn.dataset.armed = "1";
      btn.textContent = "Tap to confirm";
      setTimeout(() => { btn.dataset.armed = ""; btn.textContent = "Remove"; }, 3000);
      return;
    }
    const placed = editor.removeWhere((o) => o.userData.kit === entry.id);
    editor.resetHistory(); // older undo steps would bring back parts of a kit that no longer exists
    await deleteLocalKit(entry.id);
    await forgetKit(entry.id);
    await refreshIndex();
    if (current?.id === entry.id) await select(index[0].id);
    else renderKits();
    toast(`Removed "${entry.label}"${placed ? ` and its ${plural(placed, "placed part")}` : ""}.`);
  }

  return {
    sceneChanged: renderLooks, // undo can change the look
    /** Loads the kit list and the last-used kit (falling back to the first if it's gone). */
    async init() {
      await refreshIndex();
      if (!index.length) throw new Error("No kits listed in kit/index.json");
      try {
        await select(store.load("kit", index[0].id));
      } catch (e) {
        fail(e);
        await select(index[0].id);
      }
      await loadExamples();
    },
    loadKitsFor,
    /** Opens the example scene a link names (?scene=<id>), over the restored scene so Undo brings that back. */
    async openLinked() {
      const id = new URLSearchParams(location.search).get("scene");
      if (!id) return;
      history.replaceState(null, "", location.pathname); // so a reload keeps later edits instead of reopening it
      const s = examples.find((e) => e.id === id);
      if (s) await openScene(s);
      else toast(`There's no example scene "${id}".`, { error: true });
    },
  };
}
