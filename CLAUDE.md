# Notes for Claude

Phone-first kitbash pipeline. The owner works mostly from an iPhone, so keep everything usable
in mobile Safari and keep changes small and reliable. Prototype stage: prefer simple over clever.

## Conventions
- Units are metres. Blender is Z-up; glTF/three.js is Y-up (the glTF exporter converts).
- Part pivot = bottom centre. Front faces -Y in Blender, which is +Z in three.js.
- Modular sizes snap to a 0.5 m grid; walls are 2 m wide x 3 m tall.
- Shared PBR materials (`scifi_hull`, `scifi_dark`, `scifi_accent`, `scifi_glow`, `scifi_glass`), no textures yet.
- Every kit lives in `site/kit/<kit>/` with a `kit.json` manifest (`size` is [x, y, z] in three.js axes, metres).
  To add a kit, also list it in `site/kit/index.json`. It then shows up in the sidebar.
- Scene layout format (`kitbash-scene` v1): `{objects: [{kit, part, p: [x,y,z], q: [x,y,z,w], s}]}`, metres, Y-up.
  `s` is a number when uniform, else `[x, y, z]` along the part's own axes (width, height, depth).
  Cropped parts also carry `c` (clip planes `[nx, ny, nz, constant]` in the part model's own space, inside = positive)
  and `o` (model offset that puts the pivot at the cropped piece's bottom centre). `crop.js` re-cuts them on load.
  Locked parts carry `l: 1` (not pickable in the viewport; still exported).
  The editor autosaves it in localStorage. Exported `.glb` scenes carry it in the root node's extras as `kitbashScene`,
  so a returned export can be rebuilt or edited exactly.

## Working rules
- `site/` is deployed as-is to GitHub Pages by `.github/workflows/pages.yml` on push to main. No build step.
- Viewer code: `site/app/main.js` (UI wiring), `editor.js` (placement, drag, undo), `kits.js` (loading), `exporter.js`.
  `importer.js` turns picked files (Fab .zip, .glb/.gltf/.fbx/.obj) into normalised parts (metres, bottom-centre
  pivot, PBR, textures capped at 2048 px, LOD0 only) saved as .glb in IndexedDB by `localkits.js`. Imported kits
  never leave the device. Kit ids starting `local_` are device-only.
  Pointer handler order matters: TransformControls (touch handles) and CropTool, then the Editor, then OrbitControls.
  Create them in that order.
- three.js is vendored in `site/vendor/three/` (r170). Import it via the importmap in `index.html`; don't add CDN links.
- Generate geometry with `tools/*.py` using the `bpy` pip module (`import bpy` before `bmesh`/`mathutils`).
  Regenerate kits from the script rather than editing `.glb` files by hand.
- Check viewer changes at phone size (390 x 844) before pushing.
