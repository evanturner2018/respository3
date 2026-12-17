# respository3: kitbash pipeline

A phone-first pipeline for kitbashing 3D parts that end up in Unreal Engine.

**Viewer:** https://evanturner2018.github.io/respository3/ (opens in Safari on iPhone)

## How it fits together

```
tools/  (Blender Python, runs in the cloud)  →  site/kit/<kit>/*.glb + thumbs + kit.json
site/   (static three.js viewer)              →  GitHub Pages, redeployed on every push to main
phone   download .glb → arrange in Nomad → export .glb → hand back to Claude
```

## Layout

| Path | What it is |
| --- | --- |
| `site/index.html`, `site/app/` | Placement editor: add parts, move/turn/tilt/scale/crop/lock them, undo, import kits, export the scene as one .glb |
| `site/kit/index.json` | List of kits shown in the sidebar |
| `site/kit/scifi/` | Sci-fi sample kit: one `.glb` per part, `thumbs/`, `kit.json` manifest |
| `site/kit/alley/` | Used-future alley kit: 40 parts, shared grime `textures/`, three looks |
| `site/kit/street/` | Street corner kit for the café corner: ground in the café's frame, street furniture, work zone |
| `site/kit/masonry/` | Brick-up kit: a brick and 4 m wall bays built brick by brick from data, with Damaged and Ruined states |
| `site/kit/terrain/` | Ground tiles (hillside, river bank, cliff with scree), 32 m square, from ImmSim's ground generator; solid and diggable (one `.vol` per tile) |
| `site/kit/nature/` | Trees, ivy and ground plants grown from species data: bark segments, and leaves placed as instanced copies of a few modelled leaf shapes; a gallery scene |
| `site/vendor/three/` | three.js r170, vendored so the site has no CDN dependency |
| `tools/build_scifi_kit.py`, `tools/build_alley_kit.py` | Regenerate the kits (`pip install bpy`, then run them) |
| `tools/build_masonry_kit.py`, `tools/masonry_layout.py`, `tools/data/masonry.json` | The masonry kit: data, brick layout and the check that it tiles exactly |
| `tools/build_terrain_kit.py`, `tools/generate_ground.py`, `tools/data/terrain.json` | The terrain kit: ground intent per tile, the game's offline ground generator (needs `fastscapelib==0.3.0`, scipy), and the bake of its ground layers |
| `tools/build_nature_kit.py`, `tools/nature_layout.py`, `tools/data/nature.json` | The nature kit: species and part data, the growth layout and its checks, and the mesh build (needs numpy) |
| `tools/kitlib.py`, `tools/textures.py` | Shared kit-building code and seamless procedural textures |
| `.github/workflows/pages.yml` | Deploys `site/` to GitHub Pages |
| `tests/` | Phone-size browser tests (`e2e.py`) and a builder for Fab-style import fixtures |

## Using the editor (phone)

- **Add:** tap a part in the bottom tray. It lands near the centre of the view, clear of other parts.
- **Select:** tap a placed part (orange box). **Move:** drag it, and it snaps to the grid.
- **Tabs** in the selection panel:
  - **Move:** step along X / Z, up / down, **Center** (back to the middle of the grid), duplicate, delete.
  - **Rotate:** turn, tilt X, tilt Z (both directions), **Center** (back to the original orientation).
  - **Scale:** width (X), height (Y) and depth (Z) separately, or all together, plus reset.
  - **Handles:** on-part touch handles. **Move** (arrows), **Gyro** (rings to rotate), **Stretch** (cubes to scale
    along one axis, centre cube for all). Off by default. Dragging empty space still orbits.
  - **Crop:** **Start crop** puts a grid-aligned box around the part. Move each face with the coloured dots
    or the −/+ buttons, then **Apply crop**. Everything outside is really cut away (also in the exported .glb),
    the pivot moves to the bottom centre of the piece, and cropped parts snap by their edges so they tile.
    **Uncrop** restores the original. Cut openings are left open (no cap faces).
  - **Snap:** move grid (0.5 / 0.25 / 0.1 m / off), turn step (90 / 45 / 15 / 5°), scale step. Remembered on the device.
  - **Dig** (terrain tiles only): tap the ground to dig a hole 1, 2, 4 or 8 m wide, and tap inside it to go deeper.
    Dragging still orbits. Only the 8 m chunks you change are saved, with the scene and in the export.
    **Reset ground** puts the tile back as built. Needs iOS 16.4 or later.
- **▾ / ▴** in the top bar hides or shows the tray and tools for a full-screen view (handles still work).
- **🔒 Lock** (next to Done) turns a part into background: viewport taps go straight through it.
- **☰ → Objects** lists every part with its size (tiny ones in yellow). Tap a name to select it and zoom to it;
  tap 🔒/🔓 to lock or unlock it.
- **Undo** in the top bar. The scene autosaves on the device.
- **Export:** builds `kitbash_scene.glb` (metres, Y-up, shared materials), then opens the share sheet,
  so you can send it to Claude or save it to Files. The layout is embedded, so it can be rebuilt exactly.
  Instanced leaves are written out as plain geometry, so Unreal can import them.

## Kits

- **Sci-fi** (sample): 18 modular parts, plain PBR.
- **Alley** (used future): 40 parts for a lived-in back alley: walls (shutter front, lit window, back door,
  vents), ground, drains, puddles, manholes, hanging and wall cables, pipes, ducts, AC units, junction boxes,
  fire escape, ladder, neon signs with made-up glyphs, a glass ad, lamps, bulb strings, dumpster, trash, crates,
  boxes, burn barrel, power cells, vending machine, noodle stall, awning, dishes, antennas, kiosk.
  Cables and bulb strings hang from their top, so raise them with Move → Up.
- **Masonry** (brick up): a brick, a plain wall bay, a window bay (stone sill and lintel), and the window bay
  Damaged and Ruined. Every brick is modelled (44 triangles, every edge bevelled), textured as porous clay in sandy
  mortar, and laid with a little seeded noise like a bricklayer's hand, all from `tools/data/masonry.json`: a 250 x 125 x 75 mm
  module. The wall is solid brick, 240 mm thick and brick on both faces: two wythes in running bond tied by a header
  course every 5th course (common bond), so a 4 x 3 m bay is 16 bricks by 40 courses per face and bays tile side by
  side and stack (every 10 courses). Openings are a joint wider than the grid, so jambs are bare brick ends.
  `python3 tools/masonry_layout.py` proves it (no gaps or overlaps, noise inside half a joint). Mortar is parts too.
  Damaged and Ruined are seeded: missing, loose and fallen bricks, a broken top, anything cut off from the ground falls,
  and mortar next to a lost brick breaks on a grid of small cells (along the joint and through its depth), keeping only
  what a standing brick still backs; it stays chipped on the wall, comes away stuck to a fallen brick, or
  falls as irregular crumbs.
  Back-face bricks fall behind the wall, front-face ones in front. Pivot is the wall's bottom centre. Looks: *Dry* and *Rain-soaked*.
- **Terrain**: three 32 m ground tiles from ImmSim's ground generator: hillside with gullies, river bank, and cliff
  with scree. The game's ground layers are baked into one texture per tile, and stones, boulders and driftwood are
  placed by the same masks. Each tile is solid ground, built from `tools/data/terrain.json` in 25 cm cells:
  topsoil, clay subsoil and weathered rock over limestone, shale and sandstone beds, with a subway tube under the cliff.
  Holes cut through the beds, rubble falls into them, and holes and tunnels are shaded darker the more shut in they are.
  Looks: *Dry* and *After rain*.
- **Nature** (trees and plants): 17 parts grown from `tools/data/nature.json`: London plane (15 and 45 years),
  tree-of-heaven (1, 6 and 25 years), silver maple (40 years) and a log fallen from one, staghorn sumac, ostrich fern,
  crack weeds, meadow grass, cattails, cushion moss, leaf litter, Boston ivy for the two masonry bays, and a fiddle-leaf
  fig in its pot. Each plant is a composite like the brick walls: bark segments along branches that all reach the
  ground through their parents, thinning toward the tips and bending the way the species does (zig-zag plane twigs,
  maple limbs that sweep down and then up), and leaves set by the species' rule, sized to published heights, spreads
  and trunk widths for its age. Each species has 6 modelled leaf shapes with its outline (lobes, teeth or leaflets),
  fold, droop and curl, and every leaf on a plant is an instanced copy of one of them. `python3 tools/nature_layout.py`
  checks it. Each ivy part is built in its bay's frame: place it on the masonry bay at the same position and turn.
  There are no shadows in the viewer, so leaves and twigs are shaded by how open they are to the sky.
  ☰ → Scenes → *Nature gallery* lays everything out. Looks: *Summer*, *Autumn* and *Bare (branches only)*.
  The part files use `EXT_mesh_gpu_instancing`, which Unreal's glTF importer doesn't read: bring plants into Unreal
  through the viewer's Export, which writes every leaf out as plain geometry.
- **Street corner** (for the café corner place): sidewalks, the corner with its ramps, the avenue and side street,
  a water-service dig (as dug, flooded, silted up) with its pump hoses, street furniture, a work zone, neighbour
  ground floors, and 30-year versions of the paving and the tree. Ground parts are modelled in the café's frame and
  carry `pivot_at`; flush parts (grates, covers, cellar doors) pivot at their top. Looks: *Lit*, *Power off*, *X-ray*.
- **Café corner** and **Café services**: a corner café, inside and out, laid out by function from
  `tools/data/cafe_corner.json`: 160 hand-modelled parts and one part per pipe, drain and circuit. Its three
  states (as left, 10 years, 30 years) load from ☰ → Scenes; tap a part to read why it's there.
  Services looks: *Plain* and *Traced* (each service in its own colour).
- **Looks** (☰ → Look): the alley comes as *Grimy*, *Rain-slick neon* or *Chrome & glass*. A look restyles every
  part of the kit at once, is saved with the scene (and undoable), and is what the export carries.
- **Lighting** (☰ → Day / Night): night is dark with neon-coloured reflections, for judging the neon looks.
  It's only for viewing; exports don't include it.

## Importing models (Fab and others)

☰ → **Import models…** accepts a Fab download (.zip) or loose .glb / .gltf / .fbx / .obj files.
In Fab, choose the **glTF** format if offered (FBX works too). USD isn't supported.

- Each model becomes a part in a new kit that is **stored only on this device** (browser storage). ☰ → **Remove** deletes it.
- Only LOD0 is kept. If a zip has the same asset in several formats, glTF is preferred.
- Units: glTF is metres; FBX units come from the file itself (Unreal/Fab FBX are centimetres). Files without
  unit info (OBJ) share one guess per pack: if any model is over 50 units across, all are treated as centimetres.
  Pivots go to bottom centre. Textures are capped at 2048 px.
- If a placed part is still 100x off, Scale tab → **Units ÷100 / ×100**.
- FBX/OBJ textures that aren't linked are matched by name (`_BaseColor`, `_Normal`, `_Roughness`, `_Metallic`, `_AO`).
- Limits: 400 MB per picked file, 200 MB per file inside a zip, 600 MB unpacked, 60 models.

## Tests

```
pip install playwright bpy           # Chrome must be installed (or set CHROME=/path/to/chrome)
python3 tests/make_fixtures.py       # once: builds Fab-style zips for the import tests
python3 tests/e2e.py                 # all scenarios at 390 x 844 with touch; or name some: e2e.py crop lock
```

## Local preview

```
cd site && python3 -m http.server 8000   # then open http://localhost:8000
```

## Rebuild the kit

```
pip install bpy
python3 tools/build_scifi_kit.py            # ~15 s on CPU, includes thumbnails
```
