// Freeing GPU memory. three.js keeps geometry, material and texture buffers on the GPU until dispose().

/** Disposes everything under `root`: geometries, materials and their textures. Use only on objects nobody shares. */
export function disposeTree(root) {
  const textures = new Set();
  root.traverse((o) => {
    o.geometry?.dispose();
    for (const m of [o.material].flat().filter(Boolean)) {
      for (const v of Object.values(m)) if (v?.isTexture) textures.add(v);
      m.dispose();
    }
  });
  textures.forEach((t) => t.dispose());
}

/** Disposes only geometry created for this object (e.g. by cropping); shared kit geometry stays. */
export function disposeOwnedGeometry(root) {
  root.traverse((o) => { if (o.geometry?.userData.owned) o.geometry.dispose(); });
}
