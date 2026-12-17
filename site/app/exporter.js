// Scene export: the placed parts as one .glb, with the editable layout stored in glTF extras.
import * as THREE from "three";
import { GLTFExporter } from "three/addons/exporters/GLTFExporter.js";

export async function exportSceneGlb(editor, name = "kitbash_scene") {
  const group = editor.root.clone(true); // shares geometry/materials, so the file stays small
  group.name = name;
  group.userData = { kitbashScene: editor.serialize() };
  const baked = flattenInstances(group);
  try {
    const buffer = await new GLTFExporter().parseAsync(group, { binary: true, onlyVisible: true });
    return new File([buffer], `${name}.glb`, { type: "model/gltf-binary" });
  } finally {
    baked.forEach((g) => g.dispose());
  }
}

/**
 * Instanced meshes (a tree's leaves) go out as plain geometry, because Unreal's glTF importer doesn't read
 * EXT_mesh_gpu_instancing. Returns the geometries made, to free once the file is written.
 */
function flattenInstances(root) {
  const found = [];
  root.traverse((o) => { if (o.isInstancedMesh) found.push(o); });
  return found.map((im) => {
    const mesh = THREE.Object3D.prototype.copy.call(new THREE.Mesh(bakeInstances(im), im.material), im, false);
    im.parent.add(mesh);
    im.removeFromParent();
    return mesh.geometry;
  });
}

/** One geometry with every copy of `im` moved into place; each copy's tint multiplies its vertex colours. */
function bakeInstances(im) {
  const g = im.geometry, n = im.count, vc = g.attributes.position.count;
  const attrs = { ...g.attributes };
  if (im.instanceColor && !attrs.color) attrs.color = new THREE.BufferAttribute(new Float32Array(vc * 3).fill(1), 3);
  const m = new THREE.Matrix4(), nm = new THREE.Matrix3(), v = new THREE.Vector3(), c = new THREE.Color();
  const out = new THREE.BufferGeometry();
  for (const [name, a] of Object.entries(attrs)) {
    const s = a.itemSize, arr = new Float32Array(n * vc * s);
    for (let i = 0; i < n; i++) {
      im.getMatrixAt(i, m);
      nm.getNormalMatrix(m);
      const tint = im.instanceColor ? (im.getColorAt(i, c), c.toArray()) : [1, 1, 1];
      for (let k = 0, o = i * vc * s; k < vc; k++, o += s) {
        if (name === "position") v.fromBufferAttribute(a, k).applyMatrix4(m).toArray(arr, o);
        else if (name === "normal") v.fromBufferAttribute(a, k).applyNormalMatrix(nm).toArray(arr, o);
        else for (let j = 0; j < s; j++) arr[o + j] = a.getComponent(k, j) * (name === "color" && j < 3 ? tint[j] : 1);
      }
    }
    out.setAttribute(name, new THREE.BufferAttribute(arr, s));
  }
  if (g.index) {
    const ic = g.index.count, idx = new Uint32Array(n * ic);
    for (let i = 0; i < n; i++) for (let k = 0; k < ic; k++) idx[i * ic + k] = g.index.getX(k) + i * vc;
    out.setIndex(new THREE.BufferAttribute(idx, 1));
  }
  return out;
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
