// Freeing GPU memory. three.js keeps geometry, material and texture buffers on the GPU until dispose().

/** Disposes everything under `root`: geometries, materials and their textures. Use only on objects nobody shares. */
export function disposeTree(root) {
  const textures = new Set();
  root.traverse((o) => {
    o.geometry?.dispose();
    if (o.isInstancedMesh) o.dispose(); // its per-copy buffers
    for (const m of [o.material].flat().filter(Boolean)) {
      for (const v of Object.values(m)) if (v?.isTexture) textures.add(v);
      m.dispose();
    }
  });
  textures.forEach((t) => t.dispose());
}

/**
 * Disposes only what was made for this object: geometry made by cropping, and an instanced mesh's per-copy buffers
 * (each placed copy has its own). Shared kit geometry stays.
 */
export function disposeOwnedGeometry(root) {
  root.traverse((o) => {
    if (o.geometry?.userData.owned) o.geometry.dispose();
    if (o.isInstancedMesh) o.dispose();
  });
}
