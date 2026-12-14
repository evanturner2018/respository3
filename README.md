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
| `site/index.html` | The viewer: tap a part to view it, orbit with touch, download its .glb |
| `site/kit/scifi/` | Sci-fi test kit: one `.glb` per part, `thumbs/`, `kit.json` manifest |
| `site/vendor/three/` | three.js r170, vendored so the site has no CDN dependency |
| `tools/build_scifi_kit.py` | Regenerates the sci-fi kit (`pip install bpy`, then run it) |
| `.github/workflows/pages.yml` | Deploys `site/` to GitHub Pages |

## Local preview

```
cd site && python3 -m http.server 8000   # then open http://localhost:8000
```

## Rebuild the kit

```
pip install bpy
python3 tools/build_scifi_kit.py            # ~15 s on CPU, includes thumbnails
```
