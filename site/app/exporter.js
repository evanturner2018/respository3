// Scene export: the placed parts as one .glb, with the editable layout stored in glTF extras.
import { GLTFExporter } from "three/addons/exporters/GLTFExporter.js";

export async function exportSceneGlb(editor, name = "kitbash_scene") {
  const group = editor.root.clone(true); // shares geometry/materials, so the file stays small
  group.name = name;
  group.userData = { kitbashScene: editor.serialize() };
  const buffer = await new GLTFExporter().parseAsync(group, { binary: true, onlyVisible: true });
  return new File([buffer], `${name}.glb`, { type: "model/gltf-binary" });
}

/** Must be called straight from a tap: iOS only opens the share sheet during a user gesture. */
export async function shareOrDownload(file) {
  if (navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file], title: file.name });
      return "shared";
    } catch (e) {
      if (e.name === "AbortError") return "cancelled";
      // fall through to a plain download
    }
  }
  const url = URL.createObjectURL(file);
  const a = Object.assign(document.createElement("a"), { href: url, download: file.name });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
  return "downloaded";
}
