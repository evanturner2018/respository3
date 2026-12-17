# Notes for Claude

Phone-first kitbash pipeline. The owner works mostly from an iPhone, so keep everything usable
in mobile Safari and keep changes small and reliable. Prototype stage: prefer simple over clever.

## Conventions
- Units are metres. Blender is Z-up; glTF/three.js is Y-up (the glTF exporter converts).
- Part pivot = bottom centre. Front faces -Y in Blender, which is +Z in three.js.
- Modular sizes snap to a 0.5 m grid; walls are 2 m wide x 3 m tall.
- Materials are named `<kit>_<name>` and shared by name across a kit's parts in the viewer.
  Sci-fi: plain PBR (`scifi_hull`, `scifi_dark`, `scifi_accent`, `scifi_glow`, `scifi_glass`).
  Alley: tiling procedural grime textures (concrete, ground, worn paint, rust, metal) + neon/glass/wet materials.
  Masonry: composite parts (ImmSim's recipe + deltas model): `tools/data/masonry.json` holds the brick, material numbers and
  bays; `tools/masonry_layout.py` lays bricks out in integer mm and checks the bay tiles exactly. Solid common bond: front (`s`) and back (`b`)
  wythes plus header (`h`) courses, no backing. Brick ids are `<bay>/c<course><s|b|h><slot>`.
  Street: ground parts (sidewalks, corner, roads, trench, hose) in the café's frame (`place_frame`, see build_cafe_kit.py);
  real-size tiling textures (`tile=`: sidewalk flag 1.524 m, asphalt 3 m); `street_glow_*` go dark with Power off.
  Terrain: tiles from ImmSim's own ground generator (`tools/generate_ground.py`, a copy of the game repo's; keep them in step)
  run on `tools/data/terrain.json` (the generator's intent format, centimetres). M_Ground's layers (sediment, mud, soil,
  grass, rock, scree) are baked from its masks into one texture per tile (`terrain_<tile>`); rock faces get ledges in the
  mesh. The bands in `layers` approximate M_Ground's; final ground looks are judged in Unreal.
- A kit.json may carry `looks`: style presets the viewer applies to the kit's shared materials
  (`{id, label, materials: {"<name or prefix*>": {roughness, metalness, emissiveIntensity, opacity, envMapIntensity}}}`).
  The first look is the kit as built. Keep emission modest (about 1-2.5): the viewer has no bloom, so strong values clip to white.
- Every kit lives in `site/kit/<kit>/` with a `kit.json` manifest (`size` is [x, y, z] in three.js axes, metres).
  To add a kit, also list it in `site/kit/index.json`. It then shows up in the sidebar.
- Scene layout format (`kitbash-scene` v1): `{objects: [{kit, part, p: [x,y,z], q: [x,y,z,w], s}]}`, metres, Y-up.
  `s` is a number when uniform, else `[x, y, z]` along the part's own axes (width, height, depth).
  Cropped parts also carry `c` (clip planes `[nx, ny, nz, constant]` in the part model's own space, inside = positive)
  and `o` (model offset that puts the pivot at the cropped piece's bottom centre). `crop.js` re-cuts them on load.
  Locked parts carry `l: 1` (not pickable in the viewport; still exported). A layout may carry `looks: {kitId: lookId}`.
  The editor autosaves it in localStorage. Exported `.glb` scenes carry it in the root node's extras as `kitbashScene`,
  so a returned export can be rebuilt or edited exactly.

## Working rules
- `site/` is deployed as-is to GitHub Pages by `.github/workflows/pages.yml` on push to main. No build step.
- Viewer code (`site/app/`), one job per file:
  - `main.js` start-up and wiring; `viewport.js` renderer/scene/camera/framing; `store.js` localStorage (+ debounce);
    `feedback.js` toasts and the global error handler; `dispose.js` freeing GPU memory.
  - `editor.js` placed parts, selection, touch drag, transforms, crop/lock, layout save/load, undo. Async edits run
    one at a time through its internal queue.
  - `kits.js` kit index + manifests + cached models; `localkits.js` device-only kits in IndexedDB;
    `importer.js` picked files (Fab .zip, .glb/.gltf/.fbx/.obj) to normalised parts (metres, bottom-centre pivot,
    PBR, textures capped at 2048 px, LOD0 only). Imported kits never leave the device; their ids start `local_`.
  - `crop.js` geometry clipping + the crop box tool; `exporter.js` scene .glb + share sheet.
  - `ui/` DOM only: `library.js` (kits, tray, import), `sidebar.js` (drawer, objects list), `inspector.js`
    (selection tabs; buttons are data-driven via `data-act`), `toolbar.js` (top bar, export sheet).
  Pointer handler order matters: TransformControls (touch handles) and CropTool, then the Editor, then OrbitControls.
  Create them in that order (see main.js).
- Memory: geometry made for one placed part (crops) is marked `geometry.userData.owned` and freed when the part goes;
  anything loaded only for a moment (imports, thumbnails) goes through `disposeTree`.
- Security: `index.html` has a Content-Security-Policy that only allows this site's own files plus blob:/data:.
  It allows the inline import map by hash; if you edit the import map, update the hash (tests/e2e.py checks it).
  Never use `innerHTML` with text from files or kits; use `textContent`.
- three.js is vendored in `site/vendor/three/` (r170). Import it via the importmap in `index.html`; don't add CDN links.
- Kits are generated by `tools/build_<kit>_kit.py` with the `bpy` pip module (`import bpy` before `bmesh`/`mathutils`),
  on top of `tools/kitlib.py` (materials, geometry helpers, bevel/UV/export/thumbnails/kit.json) and `tools/textures.py`
  (seamless procedural textures). Regenerate kits from the scripts rather than editing model files by hand.
  Sci-fi parts are self-contained `.glb`; the alley kit is `.gltf` + `.bin` per part with one shared `textures/` folder
  (`run(..., fmt="gltf")`), so textures are stored once. `recenter=True` puts each pivot at the bottom centre.
- Lighting (Day/Night in the sidebar) is a viewing aid only and isn't exported.
- Before pushing viewer changes run `python3 tests/e2e.py` (phone-size browser tests; `tests/make_fixtures.py` once
  for the import fixtures). Add a scenario when you add a feature.
