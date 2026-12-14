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
| `site/vendor/three/` | three.js r170, vendored so the site has no CDN dependency |
| `tools/build_scifi_kit.py` | Regenerates the sci-fi kit (`pip install bpy`, then run it) |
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
- **▾ / ▴** in the top bar hides or shows the tray and tools for a full-screen view (handles still work).
- **🔒 Lock** (next to Done) turns a part into background: viewport taps go straight through it.
- **☰ → Objects** lists every part with its size (tiny ones in yellow). Tap a name to select it and zoom to it;
  tap 🔒/🔓 to lock or unlock it.
- **Undo** in the top bar. The scene autosaves on the device.
- **Export:** builds `kitbash_scene.glb` (metres, Y-up, shared materials), then opens the share sheet,
  so you can send it to Claude or save it to Files. The layout is embedded, so it can be rebuilt exactly.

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
