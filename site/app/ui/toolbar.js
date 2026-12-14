// Top bar: scene summary, hide/show panels, Undo, Export (and the export sheet).
import { exportSceneGlb, shareOrDownload } from "../exporter.js";
import { toast, fail } from "../feedback.js";

const $ = (id) => document.getElementById(id);

export function initToolbar(app) {
  const { editor, settings } = app;

  // ---- hide the tray + selection panel for a full-screen viewport (handles still work)
  function setPanelsHidden(hidden) {
    settings.panelsHidden = hidden;
    app.saveSettings();
    document.body.classList.toggle("panels-hidden", hidden);
    $("showPanels").hidden = !hidden;
    $("panelsBtn").textContent = hidden ? "▴" : "▾";
    $("panelsBtn").setAttribute("aria-pressed", String(hidden));
    $("panelsBtn").setAttribute("aria-label", hidden ? "Show panels" : "Hide panels");
  }
  $("panelsBtn").onclick = () => setPanelsHidden(!settings.panelsHidden);
  $("showPanels").onclick = () => setPanelsHidden(false);
  setPanelsHidden(!!settings.panelsHidden);

  $("undoBtn").onclick = () => editor.undo().catch(fail);

  // ---- export: build the file first, then share it from a second tap (iOS needs a fresh tap for the share sheet)
  let file = null;
  const closeSheet = () => { $("sheet").hidden = true; file = null; };
  async function startExport() {
    app.sidebar.close();
    if (!editor.objects.length) return toast("Add some parts first.");
    editor.select(null);
    const n = editor.objects.length;
    file = await exportSceneGlb(editor);
    $("sheetText").textContent = `${file.name} is ready: ${n} part${n === 1 ? "" : "s"}, ` +
      `${Math.max(1, Math.round(file.size / 1024))} KB. Share it to Claude, or save it to Files.`;
    $("sheet").hidden = false;
  }
  $("exportBtn").onclick = () => startExport().catch(fail);
  $("exportBtn2").onclick = () => startExport().catch(fail);
  $("sheetCancel").onclick = closeSheet;
  $("sheetGo").onclick = () => {
    if (!file) return;
    shareOrDownload(file).then((how) => { if (how !== "cancelled") closeSheet(); }).catch(fail);
  };

  return {
    sceneChanged() {
      const n = editor.objects.length;
      $("sceneMeta").textContent = n ? `${n} part${n === 1 ? "" : "s"} in scene` : "Tap a part below to add it";
      $("undoBtn").disabled = !editor.canUndo;
      if (file) closeSheet(); // the scene changed, so that file is out of date
    },
  };
}
