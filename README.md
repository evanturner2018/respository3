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
| `site/index.html`, `site/app/` | Placement editor: add parts, move/turn/tilt/scale them, undo, export the scene as one .glb |
| `site/kit/index.json` | List of kits shown in the sidebar |
| `site/kit/scifi/` | Sci-fi sample kit: one `.glb` per part, `thumbs/`, `kit.json` manifest |
| `site/vendor/three/` | three.js r170, vendored so the site has no CDN dependency |
| `tools/build_scifi_kit.py` | Regenerates the sci-fi kit (`pip install bpy`, then run it) |
| `.github/workflows/pages.yml` | Deploys `site/` to GitHub Pages |

## Using the editor (phone)

- **Add:** tap a part in the bottom tray. It lands near the centre of the view, clear of other parts.
- **Select:** tap a placed part (orange box). **Move:** drag it, and it snaps to the grid (0.5 m by default, set in ☰).
- **Turn / Tilt / Scale / Raise:** buttons in the panel. **Step** switches between 90°, 45° and 15°.
- **Undo** in the top bar. The scene autosaves on the device.
- **Export:** builds `kitbash_scene.glb` (metres, Y-up, shared materials), then opens the share sheet,
  so you can send it to Claude or save it to Files. The layout is embedded, so it can be rebuilt exactly.

## Local preview

```
cd site && python3 -m http.server 8000   # then open http://localhost:8000
```

## Rebuild the kit

```
pip install bpy
python3 tools/build_scifi_kit.py            # ~15 s on CPU, includes thumbnails
```
