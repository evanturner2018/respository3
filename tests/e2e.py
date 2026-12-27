"""Phone-size browser tests for the kitbash editor.

    pip install playwright            # uses an installed Chrome; set CHROME=/path/to/chrome if needed
    python3 tests/make_fixtures.py    # optional: Fab-style zips for the import tests (needs: pip install bpy)
    python3 tests/e2e.py              # all scenarios
    python3 tests/e2e.py crop lock    # just some

Serves site/ on a local port, drives it at 390 x 844 with touch, and checks behaviour through
window.kitbash (editor state) plus a few screen-space taps and drags.
"""
import asyncio
import base64
import functools
import hashlib
import http.server
import math
import os
import re
import socketserver
import sys
import threading
import traceback
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
FIX = Path(__file__).resolve().parent / "fixtures"
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
ED = "window.kitbash.editor"


# ---------------------------------------------------------------- helpers
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve():
    handler = functools.partial(QuietHandler, directory=str(SITE))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/index.html"


async def open_app(browser, url, **ctx):
    context = await browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                        is_mobile=True, has_touch=True, accept_downloads=True, **ctx)
    page = await context.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.on("console", lambda m: page.errors.append(m.text) if m.type == "error" else None)
    await page.goto(url)
    await page.evaluate("window.kitbash.ready")
    return page


async def wait_for(page, expr, timeout=30000):
    """Polls a JS expression (page.wait_for_function would need eval, which the page's CSP rightly forbids)."""
    for _ in range(timeout // 50):
        if await page.evaluate(expr):
            return
        await page.wait_for_timeout(50)
    raise TimeoutError(f"timed out waiting for: {expr}")


async def add(page, part):
    await page.click(f'.part[data-part="{part}"]')
    await wait_for(page, f"{ED}.selected?.userData.part === '{part}'")


async def screen_of(page, expr):
    """Screen position of a world point given as a JS expression returning a Vector3."""
    return await page.evaluate(f"""(() => {{ const v = ({expr}).clone().project({ED}.camera);
      const r = {ED}.canvas.getBoundingClientRect();
      return [(v.x + 1) / 2 * r.width + r.left, (1 - v.y) / 2 * r.height + r.top]; }})()""")


async def drag(page, a, b, steps=12):
    await page.mouse.move(*a)
    await page.mouse.down()
    for i in range(1, steps + 1):
        await page.mouse.move(a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps)
        await page.wait_for_timeout(16)
    await page.mouse.up()
    await page.wait_for_timeout(150)


async def state(page):
    return await page.evaluate(f"{ED}.serialize().objects")


async def world_bounds(page):
    """The selected part's exact world bounds: every vertex, and every copy of an instanced mesh (leaves)."""
    return await page.evaluate(f"""(() => {{ const o = {ED}.selected; o.updateMatrixWorld(true);
      const mn = [1e9, 1e9, 1e9], mx = [-1e9, -1e9, -1e9], v = o.position.clone();
      o.traverse(m => {{ if (!m.isMesh) return; const p = m.geometry.attributes.position, w = m.matrixWorld.clone();
        for (let c = 0; c < (m.isInstancedMesh ? m.count : 1); c++) {{
          if (m.isInstancedMesh) {{ m.getMatrixAt(c, w); w.premultiply(m.matrixWorld); }}
          for (let i = 0; i < p.count; i++) {{ v.fromBufferAttribute(p, i).applyMatrix4(w);
            ['x','y','z'].forEach((k, j) => {{ mn[j] = Math.min(mn[j], v[k]); mx[j] = Math.max(mx[j], v[k]); }}); }} }} }});
      return {{ min: mn.map(x => +x.toFixed(3)), max: mx.map(x => +x.toFixed(3)) }}; }})()""")


async def undo(page):
    await page.click("#undoBtn")
    await page.wait_for_timeout(300)


async def export_glb(page, path):
    await page.click("#exportBtn")
    await page.wait_for_selector("#sheet:not([hidden])")
    async with page.expect_download() as dl:
        await page.click("#sheetGo")
    await (await dl.value).save_as(path)
    return path


def close(a, b, tol=1e-3):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


# ---------------------------------------------------------------- scenarios
async def t_editor(page):
    for part in ["floor_plate", "wall_panel", "crate", "pillar"]:
        await add(page, part)
    s = await state(page)
    assert [o["part"] for o in s] == ["floor_plate", "wall_panel", "crate", "pillar"]
    assert len({tuple(o["p"]) for o in s}) == 4, "new parts must not stack"
    # tap-select the crate, then drag it: snapped move, camera untouched
    await page.click("#doneBtn")
    xy = await screen_of(page, f"{ED}.objects[2].position.clone().setY(0.5)")
    await page.mouse.click(*xy)
    assert await page.evaluate(f"{ED}.selected?.userData.part") == "crate"
    cam = await page.evaluate(f"{ED}.camera.position.toArray()")
    before = await page.evaluate(f"{ED}.selected.position.x")
    await drag(page, xy, (xy[0] + 80, xy[1] + 30))
    after = await page.evaluate(f"{ED}.selected.position.toArray()")
    assert after[0] != before and abs(after[0] / 0.5 - round(after[0] / 0.5)) < 1e-6, after
    assert cam == await page.evaluate(f"{ED}.camera.position.toArray()"), "dragging a part must not orbit"
    await undo(page)
    assert (await state(page))[2]["p"][0] == before
    # export + autosave restore
    await export_glb(page, "/tmp/kitbash_e2e_scene.glb")
    assert os.path.getsize("/tmp/kitbash_e2e_scene.glb") > 10_000
    await page.reload()
    await page.evaluate("window.kitbash.ready")
    assert len(await state(page)) == 4


async def t_tabs(page):
    await add(page, "floor_plate")
    await add(page, "wall_panel")
    await page.click('[data-tab="move"]')
    await page.click('[data-act="nudge"][data-axis="x"][data-dir="-1"]')
    await page.click('[data-act="nudge"][data-axis="y"][data-dir="1"]')
    p = await page.evaluate(f"{ED}.selected.position.toArray()")
    await page.click('[data-tab="snap"]')
    await page.click('.seg[data-setting="snap"] button[data-val="0.1"]')
    await page.click('.seg[data-setting="scaleStep"] button[data-val="0.5"]')
    assert await page.evaluate(f"{ED}.snap") == 0.1
    await page.click('[data-tab="scale"]')
    await page.click('[data-act="scale"][data-axis="x"][data-dir="1"]')
    await page.click('[data-act="scale"][data-axis="y"][data-dir="-1"]')
    await page.click('[data-act="scale"][data-axis="all"][data-dir="1"]')
    assert (await state(page))[1]["s"] == [2, 1, 1.5]
    assert [await page.text_content(f"#scale{a}") for a in "XYZ"] == ["2.00", "1.00", "1.50"]
    await undo(page)
    assert (await state(page))[1]["s"] == [1.5, 0.5, 1]
    await page.click('[data-act="multiply"][data-factor="0.01"]')
    assert close((await state(page))[1]["s"], [0.015, 0.005, 0.01])
    await page.reload()
    await page.evaluate("window.kitbash.ready")
    assert await page.evaluate(f"{ED}.snap") == 0.1, "snap setting must persist"
    assert close((await state(page))[1]["s"], [0.015, 0.005, 0.01])
    assert close((await state(page))[1]["p"], p)


async def t_center(page):
    await add(page, "floor_plate")
    await add(page, "crate")
    for sel in ['[data-act="nudge"][data-axis="x"][data-dir="1"]', '[data-act="nudge"][data-axis="y"][data-dir="1"]']:
        await page.click('[data-tab="move"]')
        await page.click(sel)
    await page.click('[data-tab="rotate"]')
    await page.click('[data-act="rotate"][data-axis="y"][data-dir="1"]')
    await page.click('[data-act="resetRotation"]')
    await page.click('[data-tab="move"]')
    await page.click('[data-act="centerPosition"]')
    o = (await state(page))[1]
    assert o["p"] == [0, 0, 0] and o["q"] == [0, 0, 0, 1], o
    await undo(page)
    assert (await state(page))[1]["p"] != [0, 0, 0]


async def gizmo_mode(page, mode):
    """Pick a handle mode, then hide the panels so the whole viewport is free for dragging."""
    if await page.is_visible("#showPanels"):
        await page.click("#showPanels")
    await page.click(f'[data-gizmo="{mode}"]')
    await page.click("#panelsBtn")


async def t_handles(page):
    await add(page, "crate")
    await page.click('[data-tab="snap"]')
    await page.click('.seg[data-setting="rotStep"] button[data-val="15"]')
    await page.click('[data-tab="handles"]')
    cam = await page.evaluate(f"{ED}.camera.position.toArray()")
    size = f"""(() => {{ const g = {ED}.gizmo, c = {ED}.camera, w = {ED}.selected.position;
      return w.distanceTo(c.position) * Math.min(1.9 * Math.tan(Math.PI * c.fov / 360) / c.zoom, 7) * g.size / 4; }})()"""
    await gizmo_mode(page, "translate")
    s = await page.evaluate(size)
    a = await screen_of(page, f"{ED}.selected.position.clone().add({{x: {0.45 * s}, y: 0, z: 0}})")
    b = await screen_of(page, f"{ED}.selected.position.clone().add({{x: {1.6 * s}, y: 0, z: 0}})")
    await drag(page, a, b)
    x = await page.evaluate(f"{ED}.selected.position.x")
    assert x > 0 and await page.evaluate(f"!!{ED}.selected"), "arrow drag moves along X and keeps selection"
    await undo(page)
    assert await page.evaluate(f"{ED}.gizmo.object === {ED}.selected && !!{ED}.selected"), "undo keeps the part selected and handled"
    await gizmo_mode(page, "rotate")
    s = await page.evaluate(size)
    c45 = 0.5 * math.cos(math.radians(45)) * s
    a = await screen_of(page, f"{ED}.selected.position.clone().add({{x: {c45}, y: 0, z: {c45}}})")
    await drag(page, a, (a[0] + 60, a[1] + 60))
    yaw = await page.evaluate(f"""(() => {{ const e = {ED}.selected.rotation.clone().setFromQuaternion({ED}.selected.quaternion, 'YXZ');
      return Math.round(e.y * 180 / Math.PI); }})()""")
    assert yaw != 0 and yaw % 15 == 0, yaw
    await gizmo_mode(page, "scale")
    s = await page.evaluate(size)
    a = await screen_of(page, f"{ED}.selected.position.clone().add({{x: 0, y: {0.5 * s}, z: 0}})")
    await drag(page, a, (a[0], a[1] - 80))
    sy = await page.evaluate(f"{ED}.selected.scale.y")
    assert sy > 1 and abs(sy * 10 - round(sy * 10)) < 1e-6, sy
    assert cam == await page.evaluate(f"{ED}.camera.position.toArray()"), "handle drags must not orbit"
    await drag(page, (60, 200), (160, 230))
    assert cam != await page.evaluate(f"{ED}.camera.position.toArray()"), "empty-space drag orbits"


async def t_crop(page):
    await add(page, "wall_panel")
    assert await world_bounds(page) == {"min": [-1, 0, -0.125], "max": [1, 3, 0.125]}
    await page.click('[data-tab="crop"]')
    await page.click('[data-act="cropStart"]')
    assert [await page.text_content(f"#crop{a}") for a in "XYZ"] == ["2.00 m", "3.00 m", "1.00 m"], "box starts outside, on grid"
    for _ in range(2):
        await page.click('[data-act="cropFace"][data-axis="x"][data-side="max"][data-dir="-1"]')
        await page.click('[data-act="cropFace"][data-axis="y"][data-side="max"][data-dir="-1"]')
    # dragging a face dot
    dot = await screen_of(page, f"{ED}.crop.handles.find(h => h.userData.axis === 'x' && h.userData.side === 'min').position")
    cam = await page.evaluate(f"{ED}.camera.position.toArray()")
    await drag(page, dot, (dot[0] - 48, dot[1]), steps=8)
    assert await page.text_content("#cropX") == "1.50 m"
    assert cam == await page.evaluate(f"{ED}.camera.position.toArray()")
    await page.click('[data-act="cropApply"]')
    await wait_for(page, f"!!{ED}.selected?.userData.crop")
    b = await world_bounds(page)
    assert b == {"min": [-1, 0, -0.125], "max": [0, 2, 0.125]}, b
    assert (await state(page))[0]["p"] == [-0.5, 0, 0], "pivot moves to the piece's bottom centre"
    await page.click('[data-tab="move"]')
    await page.click('[data-act="duplicate"]')
    await wait_for(page, f"{ED}.objects.length === 2")
    assert await world_bounds(page) == {"min": [0, 0, -0.125], "max": [1, 2, 0.125]}, "copies tile on the grid"
    await undo(page)
    await undo(page)
    await page.evaluate(f"{ED}.select({ED}.objects[0])")
    assert await world_bounds(page) == {"min": [-1, 0, -0.125], "max": [1, 3, 0.125]}
    await page.click('[data-tab="crop"]')
    await page.click('[data-act="cropStart"]')
    for _ in range(2):
        await page.click('[data-act="cropFace"][data-axis="x"][data-side="max"][data-dir="-1"]')
    await page.click('[data-act="cropApply"]')
    await wait_for(page, f"!!{ED}.selected?.userData.crop")
    cropped = await world_bounds(page)
    await page.reload()
    await page.evaluate("window.kitbash.ready")
    await page.evaluate(f"{ED}.select({ED}.objects[0])")
    assert await world_bounds(page) == cropped, "crop survives reload"
    await page.click('[data-tab="crop"]')
    await page.click('[data-act="cropRemove"]')
    await wait_for(page, f"!{ED}.selected?.userData.crop")
    assert await world_bounds(page) == {"min": [-1, 0, -0.125], "max": [1, 3, 0.125]}


async def t_lock(page):
    for part in ["floor_plate", "crate", "greeble_box"]:
        await add(page, part)
    await page.click('[data-tab="scale"]')
    await page.click('[data-act="multiply"][data-factor="0.01"]')
    await page.click("#doneBtn")
    xy = await screen_of(page, f"{ED}.objects[0].position.clone().setY(0.1)")
    await page.mouse.click(*xy)
    assert await page.evaluate(f"{ED}.selected?.userData.part") == "floor_plate"
    await page.click("#lockBtn")
    assert await page.evaluate(f"{ED}.selected") is None
    await page.mouse.click(*xy)
    assert await page.evaluate(f"{ED}.selected?.userData.part ?? null") != "floor_plate", "locked parts can't be tapped"
    await page.click("#menuBtn")
    rows = await page.evaluate("[...document.querySelectorAll('#objList .obj')].map(b => b.className)")
    assert rows == ["obj locked", "obj", "obj tiny"], rows
    await page.click("#objList li:nth-child(3) .obj")
    assert await page.evaluate(f"{ED}.selected?.userData.part") == "greeble_box"
    await page.click("#menuBtn")
    await page.click("#objList li:nth-child(1) .obj-lock")
    assert not await page.evaluate(f"!!{ED}.objects[0].userData.locked")
    await page.click("#objList li:nth-child(1) .obj-lock")
    await page.reload()
    await page.evaluate("window.kitbash.ready")
    assert [o.get("l", 0) for o in await state(page)] == [1, 0, 0]


async def t_panels(page):
    await add(page, "crate")
    await page.click("#panelsBtn")
    assert not await page.is_visible("#bottom") and await page.is_visible("#showPanels")
    await page.reload()
    await page.evaluate("window.kitbash.ready")
    assert not await page.is_visible("#bottom"), "hidden panels are remembered"
    await page.click("#showPanels")
    assert await page.is_visible("#bottom")


async def import_zip(page, name):
    await page.evaluate("document.getElementById('toast').textContent = ''")
    await page.set_input_files("#importInput", str(FIX / name))
    await wait_for(page, "(t => t.textContent.startsWith('Imported') || t.classList.contains('error'))(document.getElementById('toast'))",
                   timeout=60000)
    msg = await page.text_content("#toast")
    assert msg.startswith("Imported"), msg
    return await page.evaluate("""(async () => { const id = localStorage.getItem('kitbash.kit').replaceAll('"', '');
      const db = await new Promise(r => { const q = indexedDB.open('kitbash', 1); q.onsuccess = () => r(q.result); });
      const k = await new Promise(r => { const q = db.transaction('kits').objectStore('kits').get(id); q.onsuccess = () => r(q.result); });
      return k.parts.map(p => [p.id, p.size, p.tris]); })()""")


async def t_import(page):
    if not (FIX / "Rock_Mossy_glTF.zip").exists():
        print("   (skipped: run tests/make_fixtures.py first)")
        return
    assert await import_zip(page, "Rock_Mossy_glTF.zip") == [["rock_mossy", [1.713, 1.023, 1.325], 1280]], "glTF, LOD0 only"
    assert (await import_zip(page, "Barrel_Old_FBX.zip"))[0][1] == [0.6, 0.9, 0.6], "cm FBX"
    assert (await import_zip(page, "Crate_Wood_OBJ.zip"))[0][1] == [1, 1, 1]
    assert sorted(p[1] for p in await import_zip(page, "Construction_FBX.zip")) == [[0.04, 0.2, 0.04], [6, 0.2, 0.2]]
    assert sorted(p[1] for p in await import_zip(page, "Construction_OBJ.zip")) == [[0.04, 0.2, 0.04], [6, 0.2, 0.2]], "pack-wide cm guess"
    for part in ["a_bolt", "b_beam"]:
        await add(page, part)
    await page.click("#menuBtn")
    names = await page.evaluate("[...document.querySelectorAll('.kit .name')].map(e => e.textContent)")
    built_in = [k["label"] for k in __import__("json").loads((SITE / "kit" / "index.json").read_text())["kits"]]
    assert names[:len(built_in)] == built_in and len(names) == len(built_in) + 5, names
    await page.reload()
    await page.evaluate("window.kitbash.ready")
    assert len(await state(page)) == 2, "scene with imported parts restores"
    await page.click("#menuBtn")
    btn = page.locator(".kit-remove").first
    await btn.click()
    await btn.click()
    await wait_for(page, "document.querySelectorAll('.kit-remove').length === 4")
    assert len(await state(page)) == 0, "removing a kit removes its placed parts"


async def t_looks(page):
    """Kit looks restyle shared materials, are an undo step, persist, and reach the exported file."""
    await page.click("#menuBtn")
    await page.click("#kitList li:nth-child(2) .kit")  # Alley
    await page.click("#menuBtn")
    assert await page.evaluate("[...document.querySelectorAll('#lookSeg button')].map(b => b.textContent)") == \
        ["Grimy", "Rain-slick neon", "Chrome & glass"]
    await page.mouse.click(375, 300)  # close the drawer
    await add(page, "vending")
    await add(page, "neon_sign")
    neon = f"""(() => {{ let v = null; {ED}.root.traverse(o => {{ for (const m of [o.material].flat())
      if (m?.name === 'alley_neon_cyan') v = m.emissiveIntensity; }}); return +v.toFixed(3); }})()"""
    base = await page.evaluate(neon)
    await page.click("#menuBtn")
    await page.click("#lookSeg button:nth-child(2)")
    await page.mouse.click(375, 300)
    assert await page.evaluate(neon) == 2 and await page.evaluate(f"{ED}.serialize().looks") == {"alley": "rain"}
    await undo(page)
    assert await page.evaluate(neon) == base and await page.evaluate(f"{ED}.serialize().looks") is None
    await page.click("#menuBtn")
    await page.click("#lookSeg button:nth-child(3)")
    await page.click('#lightSeg [data-light="night"]')
    await page.mouse.click(375, 300)
    await page.reload()
    await page.evaluate("window.kitbash.ready")
    assert await page.evaluate(neon) == 2.6, "look survives reload"
    await page.click("#menuBtn")
    assert await page.get_attribute('#lightSeg [data-light="night"]', "aria-pressed") == "true"
    await page.mouse.click(375, 300)
    path = await export_glb(page, "/tmp/kitbash_e2e_looks.glb")
    data = open(path, "rb").read()
    import json as _json, struct
    n = struct.unpack_from("<I", data, 12)[0]
    gltf = _json.loads(data[20:20 + n])
    mats = {m["name"]: m for m in gltf["materials"]}
    assert mats["alley_neon_cyan"]["extensions"]["KHR_materials_emissive_strength"]["emissiveStrength"] == 2.6


async def t_race(page):
    """Rapid taps: adds, undos and duplicates fired together must apply in order, without ghost parts."""
    await page.evaluate(f"""Promise.all([{ED}.add('scifi', 'crate'), {ED}.add('scifi', 'pillar'), {ED}.undo(),
                                         {ED}.duplicate(), {ED}.undo(), {ED}.undo()])""")
    assert await state(page) == [], await state(page)
    await page.evaluate(f"Promise.all([{ED}.add('scifi', 'crate'), {ED}.duplicate(), {ED}.duplicate()])")
    assert [o["part"] for o in await state(page)] == ["crate"] * 3
    assert await page.evaluate(f"{ED}.history.length") == 4


def check_csp():
    """The CSP in index.html allows the inline import map by hash; editing the map without updating it breaks the app."""
    html = (SITE / "index.html").read_text()
    body = re.search(r'<script type="importmap">(.*?)</script>', html, re.S).group(1)
    want = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
    assert f"'sha256-{want}'" in html, f"update the CSP hash in index.html to 'sha256-{want}'"


async def t_memory(page):
    """Undo/redo of cropped parts and re-imports must not pile up GPU geometry."""
    await add(page, "wall_panel")
    await page.click('[data-tab="crop"]')
    await page.click('[data-act="cropStart"]')
    await page.click('[data-act="cropFace"][data-axis="x"][data-side="max"][data-dir="-1"]')
    await page.click('[data-act="cropApply"]')
    await wait_for(page, f"!!{ED}.selected?.userData.crop")
    await page.wait_for_timeout(300)
    geos = "window.kitbash.renderer.info.memory.geometries"
    base = await page.evaluate(geos)
    for _ in range(4):
        await page.click('[data-tab="move"]')
        await page.click('[data-act="duplicate"]')
        await wait_for(page, f"{ED}.objects.length === 2")
        await page.wait_for_timeout(200)
        await undo(page)
        await page.evaluate(f"{ED}.select({ED}.objects[0])")
        await page.wait_for_timeout(200)
    after = await page.evaluate(geos)
    assert after <= base + 2, f"GPU geometries grew from {base} to {after}"
    if (FIX / "Rock_Mossy_glTF.zip").exists():
        before = await page.evaluate("window.kitbash.renderer.info.memory")
        for _ in range(2):
            await import_zip(page, "Rock_Mossy_glTF.zip")
        mem = await page.evaluate("window.kitbash.renderer.info.memory")
        assert mem["textures"] <= before["textures"] + 1, f"textures leaked by import: {before} -> {mem}"


async def t_masonry(page):
    """The brick-up kit: every part loads, a wall bay is 4 x 3 m and a storey bay 4 x 4.5 m, and the layout check
    passed for every bay when it was built (a parapet's has one more fact: its coping)."""
    kit = __import__("json").loads((SITE / "kit" / "masonry" / "kit.json").read_text())
    assert all(len(c["check"]) == 6 + ("coping" in c) for c in kit["composites"].values()), "layout check facts"
    await page.click("#menuBtn")
    await page.click("#kitList li:nth-child(3) .kit")  # Masonry
    for part in [p["id"] for p in kit["parts"]]:
        await add(page, part)
    assert [o["part"] for o in await state(page)] == [p["id"] for p in kit["parts"]]
    await page.evaluate(f"{ED}.select({ED}.objects.find(o => o.userData.part === 'bay_plain'))")
    b = await world_bounds(page)
    assert close([b["max"][0] - b["min"][0], b["max"][1] - b["min"][1]], [4, 3]), b
    await page.evaluate(f"{ED}.select({ED}.objects.find(o => o.userData.part === 'storey_4000'))")
    b = await world_bounds(page)
    assert close([b["max"][0] - b["min"][0], b["max"][1] - b["min"][1]], [4, 4.5]), b
    assert not page.errors, page.errors


async def t_terrain(page):
    """The terrain kit: every ground tile loads at 32 m square, with its baked ground and the shared water."""
    kit = __import__("json").loads((SITE / "kit" / "terrain" / "kit.json").read_text())
    await page.click("#menuBtn")
    await page.click("#kitList li:nth-child(4) .kit")  # Terrain
    await page.click("#menuBtn")
    assert await page.evaluate("[...document.querySelectorAll('#lookSeg button')].map(b => b.textContent)") == \
        [look["label"] for look in kit["looks"]]
    await page.mouse.click(375, 300)
    for part in [p["id"] for p in kit["parts"]]:
        await add(page, part)
        b = await world_bounds(page)
        assert close([b["max"][0] - b["min"][0], b["max"][2] - b["min"][2]], [32, 32], 0.01), (part, b)
    names = await page.evaluate(f"""(() => {{ const s = new Set(); {ED}.root.traverse(o => {{
      for (const m of [o.material].flat()) if (m?.name) s.add(m.name); }}); return [...s].sort(); }})()""")
    assert {"terrain_hillside", "terrain_riverbank", "terrain_cliff", "terrain_water", "terrain_stone_grey", "terrain_wood"} <= set(names), names
    assert not page.errors, page.errors


MAT = f"""(name => {{ let v = null; {ED}.root.traverse(o => {{ for (const m of [o.material].flat())
  if (m?.name === name) v = [m.color.getHexString(), m.emissiveIntensity, +m.opacity.toFixed(2)]; }}); return v; }})"""


async def t_scenes(page):
    """Example scenes: every kit's ready-made static scenes sit at the top of the drawer whichever kit is selected
    (places with residents are under Live instead). One tap
    loads a generated place with its record ids and reasons, the services kit opens in its first look (no glow), and
    Undo brings back the scene that was there. A listed view can set looks (services traced), and a link with
    ?scene=<id> opens one straight away."""
    import json
    kits = json.loads((SITE / "kit" / "index.json").read_text())["kits"]
    listed = [s for k in kits for s in json.loads((SITE / "kit" / k["manifest"]).read_text()).get("scenes", [])
              if not s.get("live")]
    kit = json.loads((SITE / "kit" / "cafe" / "kit.json").read_text())
    scene = json.loads((SITE / "kit" / "cafe" / kit["scenes"][0]["file"]).read_text())
    n = len(scene["objects"])
    await add(page, "crate")  # a scene of the user's own, from the first kit (not the café), to come back to
    await page.click("#menuBtn")
    assert await page.evaluate("[...document.querySelectorAll('#sceneList .scene span')].map(b => b.textContent)") == \
        [s["label"] for s in listed]
    await page.click("#sceneList .scene:nth-child(1)")
    await wait_for(page, f"{ED}.objects.length === {n}", 180000)
    keep = lambda o: (o["kit"], o["part"], o.get("id"), o.get("why"), bool(o.get("l")))
    assert [keep(o) for o in await state(page)] == [keep(o) for o in scene["objects"]]
    glow = await page.evaluate(f"""(() => {{ let g = -1; {ED}.root.traverse(o => {{ for (const m of [o.material].flat())
      if (m?.name?.startsWith('cafe_runs_')) g = Math.max(g, m.emissiveIntensity); }}); return g; }})()""")
    assert glow == 0, f"services kit should open in its Plain look, emissiveIntensity {glow}"
    assert (await page.evaluate(f"{MAT}('masonry_mortar')"))[2] == 1, "the brick walls open solid"
    i = next(i for i, o in enumerate(scene["objects"]) if o.get("why") and not o.get("l"))
    await page.evaluate(f"{ED}.select({ED}.objects[{i}])")
    assert await page.is_visible("#selWhy")
    assert await page.evaluate("document.getElementById('selWhy').textContent") == scene["objects"][i]["why"]
    await page.click("#menuBtn")
    assert await page.evaluate(f"document.querySelector('#objList li:nth-child({i + 1}) .oid').textContent") == \
        scene["objects"][i]["id"]
    await page.mouse.click(375, 300)  # the scrim, beside the drawer
    await undo(page)
    await wait_for(page, f"{ED}.objects.length === 1 && {ED}.objects[0].userData.part === 'crate'")

    # the services view: the same layout, its shell and paving see-through and every run lit in its service's colour
    view = next(s for s in listed if s.get("looks"))
    await page.click("#menuBtn")
    await page.click(f'#sceneList .scene[data-scene="{view["id"]}"]')
    await wait_for(page, f"{ED}.objects.length === {n}", 180000)
    assert (await page.evaluate(f"{ED}.serialize().looks")) == view["looks"]
    assert (await page.evaluate(f"{MAT}('cafe_runs_cold_copper')"))[:2] == ["141414", 1], "runs traced"
    assert (await page.evaluate(f"{MAT}('masonry_mortar')"))[2] == 0.06, "brick see-through"
    assert (await page.evaluate(f"{MAT}('cafe_rubble')"))[2] == 0.12, "shell see-through"
    await undo(page)
    await wait_for(page, f"{ED}.objects.length === 1")
    assert await page.evaluate(f"{ED}.serialize().looks") is None, "Undo puts the looks back too"

    # a link straight to an example: it opens over the restored scene, and the address drops it
    await page.wait_for_timeout(600)  # let the autosave land
    await page.goto(page.url.split("?")[0] + f"?scene={view['id']}")
    await page.evaluate("window.kitbash.ready")
    assert await page.evaluate(f"{ED}.objects.length") == n
    assert await page.evaluate("location.search") == ""
    await undo(page)
    await wait_for(page, f"{ED}.objects.length === 1 && {ED}.objects[0].userData.part === 'crate'")


async def t_intersection(page):
    """The biggest place, the four-way intersection with its five buildings: a link opens it with every record, framed
    whole, and the camera's far plane past its farthest corner, so no building is cut off."""
    import json
    n = len(json.loads((SITE / "kit" / "intersection" / "scenes" / "intersection.json").read_text())["objects"])
    await page.goto(page.url.split("?")[0] + "?scene=intersection")
    await page.evaluate("window.kitbash.ready")
    await wait_for(page, f"{ED}.objects.length === {n}", 180000)
    far, reach = await page.evaluate(f"""(() => {{ const ed = {ED}; ed.root.updateMatrixWorld(true); let reach = 0;
      ed.root.traverse(m => {{ if (!m.isMesh) return; if (!m.geometry.boundingBox) m.geometry.computeBoundingBox();
        const b = m.geometry.boundingBox.clone().applyMatrix4(m.matrixWorld), c = b.min.clone();
        for (const x of [b.min.x, b.max.x]) for (const y of [b.min.y, b.max.y]) for (const z of [b.min.z, b.max.z])
          reach = Math.max(reach, ed.camera.position.distanceTo(c.set(x, y, z))); }});
      return [ed.camera.far, reach]; }})()""")
    assert far >= reach, f"the far plane ({far:.0f} m) cuts the place off: its farthest corner is {reach:.0f} m away"


async def t_residents(page):
    """Residents live: the drawer's Live tab lists the places with residents, apart from the static scenes. One tap
    opens the intersection and plays: one capsule per resident, sized and coloured by its kind, each person lying in
    its bed at the start, its days worked out by life.js as the clock runs (the same run node gives for the data as
    written). Each resident is drawn in a bright colour of its own (its body, its row's dot, and the pole and flag with
    its name): the flags fly at one height above the place's highest point, each on a pole up from the top of its
    body, and where flags would cover each other on screen some fly on the other side or higher, so none do. Tapping a
    row frames the resident, not its pole. At a meal the resident sits on its tavern seat and its row says what it's
    doing and why, with a bar for
    each of its kind's needs; on a raid the raccoon's long body stands by the tavern's trash, facing the way it went.
    A piece they haul is shown by a stand-in where the run puts it, the placed part hidden but saved where it stands.
    New run starts everyone over from shuffled needs. The panel folds down to its top row and back up, the residents
    and their flags staying all the while. Residents are never saved with the scene, and leave with their place (Undo
    back to the scene before), stand-ins and all."""
    import json
    import subprocess
    kit = json.loads((SITE / "kit" / "residents" / "kit.json").read_text())
    s = kit["scenes"][0]
    objects = json.loads((SITE / "kit" / "residents" / s["file"]).read_text())["objects"]
    n = len(objects)
    RES = "window.kitbash.residents"
    press = "(id) => document.getElementById(id).click()"   # the place takes seconds a frame here: press in the page
    await add(page, "crate")  # a scene of the user's own to come back to
    await page.wait_for_timeout(600)  # let the autosave land
    await page.click("#menuBtn")
    assert await page.is_visible("#buildPanel") and not await page.is_visible("#livePanel")
    await page.click('#drawerTabs [data-drawer="live"]')
    assert await page.is_visible("#livePanel") and not await page.is_visible("#buildPanel")
    assert await page.evaluate("[...document.querySelectorAll('#liveList .scene span')].map(b => b.textContent)") == \
        [s["label"]]
    assert await page.evaluate("[...document.querySelectorAll('#sceneList .scene')].every(b => b.dataset.scene !== "
                               f"{json.dumps(s['id'])})"), "a live place isn't among the static scenes"
    await page.click("#liveList .scene")
    await wait_for(page, f"{ED}.objects.length === {n} && {RES}.loaded", 180000)
    assert await page.evaluate(f"{RES}.playing"), "it plays as it opens"
    await page.evaluate(f"{RES}.play(false)")
    assert await page.is_visible("#residents")
    assert await page.evaluate(f"{RES}.life.seed") == 0
    assert "as written" in await page.text_content("#resRun")
    assert (await page.evaluate(f"{ED}.serialize().looks")) == s["looks"]

    # at the start everyone asleep at home lies down; then the clock runs their lives to the end of the days, the
    # same days node lives from the same world file
    await page.evaluate(f"{RES}.setTime({RES}.data.start)")
    first = await page.evaluate(f"{RES}.data.residents.map(r => r.acts[0])")
    abed = [i for i, a in enumerate(first) if a[2] == "Sleeping" and a[0] == await page.evaluate(f"{RES}.data.start")]
    assert abed, "someone is asleep at the start"
    lying = await page.evaluate(f"{RES}.people.map(p => Math.abs(p.body.rotation.x - Math.PI / 2) < 1e-6)")
    assert all(lying[i] for i in abed), (lying, abed)
    await page.evaluate(f"{RES}.setTime({RES}.data.end)")
    days = await page.evaluate(f"{RES}.data")
    ran = json.loads(subprocess.run(["node", str(ROOT / "tools" / "life_run.mjs"),
                                     str(SITE / "kit" / "residents" / s["live"]), "0"],
                                    capture_output=True, text=True, check=True).stdout)["trace"]
    for a, b in zip(days["residents"], ran["residents"]):
        assert a["acts"] == b["acts"] and a["track"] == b["track"], f"{a['label']} lives other days in the viewer"
    rows = await page.evaluate("[...document.querySelectorAll('#resList .res b')].map(b => b.textContent)")
    assert rows == [r["label"] for r in days["residents"]]

    # each resident in a bright colour of its own, the same on its body, its pole, its flag and its row's dot; the
    # flags at one height above the place's highest point (or lifted clear of others), each pole from the top of its
    # body to its flag, and no two flags covering each other on screen
    import colorsys
    await page.evaluate(f"{RES}.setTime({days['start']} + 8 * 3600)")
    await page.evaluate(f"{RES}.tick({ED}.camera)")
    got = await page.evaluate(f"""(() => {{ const R = {RES}, ed = {ED}, cam = ed.camera;
      const top = (o) => {{ let y = -Infinity; o.updateWorldMatrix(true, true); o.traverse((m) => {{ if (!m.isMesh) return;
        if (!m.geometry.boundingBox) m.geometry.computeBoundingBox();
        y = Math.max(y, m.geometry.boundingBox.clone().applyMatrix4(m.matrixWorld).max.y); }}); return y; }};
      const place = Math.max(...ed.objects.filter((o) => o.userData.id?.startsWith(R.data.place + "/")).map(top));
      const tan = Math.tan(cam.fov * Math.PI / 360);
      const dots = [...document.querySelectorAll('#resList .res .dot')].map((d) => getComputedStyle(d).backgroundColor);
      return {{ place, sky: R.sky, dots, people: R.people.map((p) => {{
        const f = p.tag.getWorldPosition(p.tag.position.clone()), b = p.pole.getWorldPosition(p.pole.position.clone());
        const s = f.clone().project(cam), h = p.tag.scale.y / tan, w = p.tag.scale.x / (tan * cam.aspect);
        const x0 = s.x - p.tag.center.x * w;
        return {{ color: p.color, body: "#" + p.body.material.color.getHexString(),
          pole: "#" + p.pole.material.color.getHexString(), glow: p.body.material.emissiveIntensity,
          fixed: !p.tag.material.sizeAttenuation && !p.tag.material.depthTest, flag: f.y, lift: p.lift,
          bottom: b.y, length: p.pole.scale.y, body_top: top(p.body), rect: [x0, s.y - h, x0 + w, s.y],
          front: s.z < 1 }}; }}) }}; }})()""")
    people = got["people"]
    assert len({p["color"] for p in people}) == len(people), "each resident its own colour"
    for p, dot in zip(people, got["dots"]):
        r, g, b = (int(p["color"][i:i + 2], 16) / 255 for i in (1, 3, 5))
        _, sat, val = colorsys.rgb_to_hsv(r, g, b)
        assert sat >= 0.6 and val >= 0.9 and p["glow"] > 0, ("bright", p["color"])
        assert p["body"] == p["pole"] == p["color"], p
        assert dot == f"rgb({round(r * 255)}, {round(g * 255)}, {round(b * 255)})", (dot, p["color"])
        assert p["fixed"], "a flag is one size on screen and drawn over everything"
        assert abs(p["flag"] - (got["sky"] + p["lift"])) < 1e-3 and p["lift"] >= 0, p
        assert abs(p["bottom"] - p["body_top"]) < 0.05 and abs(p["bottom"] + p["length"] - p["flag"]) < 1e-3, p
    assert got["sky"] >= got["place"] + 5, ("the flags fly above the place", got["sky"], got["place"])
    assert any(p["lift"] == 0 for p in people)
    shown = [p["rect"] for p in people if p["front"]]
    for i, a in enumerate(shown):
        for b in shown[i + 1:]:
            assert not (a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]), ("flags overlap", a, b)
    # tapping a row frames that resident's body, not the pole up to its flag
    await page.evaluate("document.querySelector('#resList .res').click()")
    far = await page.evaluate(f"""(() => {{ const p = {RES}.people[0], c = p.body.getWorldPosition(p.body.position.clone());
      return [{ED}.camera.position.distanceTo({ED}.controls.target), {ED}.controls.target.distanceTo(c)]; }})()""")
    assert far[0] < 30 and far[1] < 1, far

    # a meal: halfway through it, the resident sits on the record its act names, and says so
    r = days["residents"][0]
    meal = next(a for a in r["acts"] if a[2].startswith("Eating"))
    t = (meal[0] + meal[1]) / 2 + 300
    await page.evaluate(f"{RES}.setTime({t})")
    await page.wait_for_timeout(300)
    seat = next(o for o in objects if o.get("id") == meal[3])
    got = await page.evaluate(f"(() => {{ const p = {RES}.people[0]; return [p.node.position.x, p.node.position.z,"
                              f" p.body.scale.y]; }})()")
    assert abs(got[0] - seat["p"][0]) < 0.01 and abs(got[1] - seat["p"][2]) < 0.01, (got, seat["p"])
    assert got[2] < 1, "seated"
    row = await page.evaluate("[...document.querySelectorAll('#resList .res')][0].innerText")
    assert meal[2] in row and meal[4][:40] in row, row
    bars = await page.evaluate("[...document.querySelectorAll('#resList .res')][0].querySelectorAll('.bar').length")
    assert bars == len(next(k for k in days["kinds"] if k["id"] == r["kind"])["needs"]), bars

    # the raccoon: a long, low body that lies along its heading, by the trash while it raids it
    i, c = next((i, c) for i, c in enumerate(days["residents"]) if c["kind"] == "raccoon")
    raid = next(a for a in c["acts"] if a[2].startswith("Raiding"))
    await page.evaluate(f"{RES}.setTime({(raid[0] + raid[1]) / 2})")
    await page.wait_for_timeout(300)
    bin_ = next(o for o in objects if o.get("id") == raid[3])
    got = await page.evaluate(f"(() => {{ const p = {RES}.people[{i}]; return [p.node.position.x, p.node.position.z,"
                              f" p.body.rotation.x, p.kind.long]; }})()")
    assert math.hypot(got[0] - bin_["p"][0], got[1] - bin_["p"][2]) < 2 and abs(got[2] - math.pi / 2) < 1e-6 and got[3], got
    bars = await page.evaluate(f"[...document.querySelectorAll('#resList .res')][{i}].querySelectorAll('.bar').length")
    assert bars == len(next(k for k in days["kinds"] if k["id"] == "raccoon")["needs"]), bars

    # a hauled piece: once wheeled off, a stand-in shows it where its keys put it and the placed part is hidden
    # (not drawn or picked) but still saved where it stands; before its first key, the placed part is back
    m = next(m for m in days["moves"] if "radiator" in m["id"])
    obj = f"{ED}.objects.find((o) => o.userData.id === {json.dumps(m['id'])})"
    hidden = f"(() => {{ let n = 0; {obj}.traverse((o) => {{ if (o.layers.test({ED}.ray.layers)) n++; }}); return n === 0; }})()"
    ghost = f"{RES}.moved.find((g) => g.obj === {obj}).ghost"
    await page.evaluate(f"{RES}.setTime({m['keys'][-1][0] + 60})")
    assert await page.evaluate(hidden), "the placed piece is hidden while it's away"
    got = await page.evaluate(f"[{ghost}.visible, {ghost}.position.x, {ghost}.position.y, {ghost}.position.z]")
    assert got[0] and all(abs(got[i] - m["keys"][-1][i]) < 0.01 for i in (1, 2, 3)), (got, m["keys"][-1])
    saved = await page.evaluate(f"{ED}.serialize().objects.find((o) => o.id === {json.dumps(m['id'])}).p")
    placed = next(o for o in objects if o.get("id") == m["id"])
    assert all(abs(a - b) < 1e-3 for a, b in zip(saved, placed["p"])), (saved, placed["p"])
    stock = await page.text_content("#resStock")
    assert all(st["label"] in stock for st in days["stocks"]), stock
    await page.evaluate(f"{RES}.setTime({days['start']})")
    assert not await page.evaluate(hidden) and not await page.evaluate(f"{ghost}.visible")
    await page.evaluate(f"{RES}.setTime({m['keys'][-1][0] + 60})")

    # play runs the clock on, pause stops it; nothing of the residents is in the saved scene
    await page.evaluate(press, "resPlay")
    await wait_for(page, f"{RES}.t > {m['keys'][-1][0] + 120}", 60000)
    await page.evaluate(press, "resPlay")
    assert not await page.evaluate(f"{RES}.playing")
    assert "resident" not in json.dumps(await page.evaluate(f"{ED}.serialize()"))

    # a new run: everyone starts over, from needs shuffled by its seed, and plays
    await page.evaluate(press, "resNew")
    seed = await page.evaluate(f"{RES}.life.seed")
    assert seed and await page.evaluate(f"{RES}.playing"), seed
    assert f"Run {seed}" in await page.text_content("#resRun")
    assert await page.evaluate(f"{RES}.t - {RES}.data.start") < 3600, "it starts at the beginning of the days"
    await page.evaluate(f"{RES}.play(false)")

    # the panel folds down to its top row and back up: the residents and their flags stay all the while
    await page.evaluate(f"{RES}.setTime({RES}.data.start + 8 * 3600)")
    flags = f"{RES}.loaded && {RES}.people.every((p) => p.tag.visible && p.pole.visible && p.tag.parent.parent)"
    await page.evaluate(press, "resFold")
    assert not await page.is_visible("#resList") and not await page.is_visible("#resTime")
    assert await page.is_visible("#resPlay") and await page.is_visible("#resFold")
    assert await page.evaluate(flags), "the flags stay with the panel folded"
    await page.evaluate(press, "resPlay")
    await wait_for(page, f"{RES}.t > {RES}.data.start + 8 * 3600 + 120", 60000)
    await page.evaluate(press, "resPlay")
    await page.evaluate(press, "resFold")
    assert await page.is_visible("#resList") and await page.is_visible("#resTime")
    assert await page.evaluate(flags)
    # Undo brings the user's scene back, and the residents leave with their place: stand-ins and flags too
    await page.evaluate(press, "undoBtn")
    await wait_for(page, f"{ED}.objects.length === 1 && !{RES}.loaded")
    assert await page.evaluate(f"{RES}.group.children.length + {RES}.moved.length") == 0
    assert not await page.is_visible("#residents")


GROUND_AT = f"""((x, z) => {{ const o = {ED}.selected, from = o.position.clone().set(x, 200, z);
  {ED}.ray.set(from, from.clone().set(0, -1, 0));
  const hit = {ED}.ray.intersectObject(o, true).find((h) => h.object.name.startsWith('ground_'));
  return hit ? hit.point : null; }})"""


async def t_dig(page):
    """Solid ground: a terrain tile goes solid from its volume file, taps in the Dig tab dig holes, and only the
    changed 8 m chunks are saved: in the layout, through undo, a reload and Duplicate. Reset ground puts it back."""
    await add(page, "crate")
    assert not await page.is_visible("#digTab"), "only solid ground has a Dig tab"
    await page.click("#menuBtn")
    await page.click("#kitList li:nth-child(4) .kit")  # Terrain
    await add(page, "cliff")
    await wait_for(page, f"{ED}.isSolid({ED}.selected)")
    names = set(await page.evaluate(f"""(() => {{ const s = new Set(); {ED}.selected.traverse(o => {{
      for (const m of [o.material].flat()) if (m?.name) s.add(m.name); }}); return [...s]; }})()"""))
    assert {"terrain_cliff", "terrain_topsoil", "terrain_limestone", "terrain_stone_grey"} <= names, names
    assert "terrain_strata" not in names, "the solid replaces the glTF's ground"
    await page.click("#menuBtn")
    await page.click("#frameBtn")
    await page.click('[data-tab="dig"]')
    await page.click('.seg[data-setting="digSize"] button[data-val="4"]')
    assert await page.text_content("#digInfo") == "Nothing dug yet"
    pos = await page.evaluate(f"{ED}.selected.position.toArray()")
    x, z = pos[0] - 6, pos[2] + 4          # low ground in front of the cliff, away from the subway
    y0 = (await page.evaluate(f"{GROUND_AT}({x}, {z})"))["y"]
    xy = await screen_of(page, f"{GROUND_AT}({x}, {z})")
    await page.mouse.click(*xy)
    await wait_for(page, f"!!{ED}.serialize().objects[1].v")
    s = await state(page)
    v1 = s[1]["v"]
    assert 1 <= len(v1) <= 8 and all(k.startswith("x") for k in v1), list(v1)
    assert s[1]["p"] == pos and await page.evaluate(f"{ED}.selected === {ED}.objects[1]"), "a dig tap neither moves nor selects"
    y1 = (await page.evaluate(f"{GROUND_AT}({x}, {z})"))["y"]
    assert 1.6 < y0 - y1 < 2.4, ("a 4 m hole is 2 m deep", y0, y1)
    assert " of 48 chunks" in await page.text_content("#digInfo")
    await page.evaluate(f"window.__v1 = JSON.stringify({ED}.serialize().objects[1].v)")
    await page.mouse.click(*xy)            # tap again: the hole grows
    await wait_for(page, f"JSON.stringify({ED}.serialize().objects[1].v) !== window.__v1")
    await undo(page)
    assert (await state(page))[1]["v"] == v1, "undo takes back one dig"
    await page.reload()
    await page.evaluate("window.kitbash.ready")
    assert (await state(page))[1]["v"] == v1, "digs survive a reload"
    await page.evaluate(f"{ED}.select({ED}.objects[1])")
    assert abs((await page.evaluate(f"{GROUND_AT}({x}, {z})"))["y"] - y1) < 1e-3
    await page.click('[data-tab="move"]')
    await page.click('[data-act="duplicate"]')
    await wait_for(page, f"{ED}.objects.length === 3 && {ED}.isSolid({ED}.objects[2])")
    assert (await state(page))[2]["v"] == v1, "a duplicate keeps the digs"
    await page.evaluate(f"{ED}.select({ED}.objects[1])")
    await page.click('[data-tab="dig"]')
    await page.click("#digResetBtn")
    await wait_for(page, f"!{ED}.serialize().objects[1].v")
    assert abs((await page.evaluate(f"{GROUND_AT}({x}, {z})"))["y"] - y0) < 1e-3, "Reset ground puts it back"
    await page.evaluate(f"{ED}.select({ED}.objects[0])")
    assert not await page.is_visible("#digTab") and await page.is_visible('[data-panel="move"]')
    assert not page.errors, page.errors


async def t_nature(page):
    """The nature kit: plants load at their built size with their sun-and-shade tints, every layout check passed
    when it was built, Bare hides the leaves and keeps the wood, and the gallery stands each ivy on its masonry bay."""
    import json
    kit = json.loads((SITE / "kit" / "nature" / "kit.json").read_text())
    scene = json.loads((SITE / "kit" / "nature" / kit["scenes"][0]["file"]).read_text())
    comp = kit["composites"]
    assert set(comp) == {p["id"] for p in kit["parts"]}, "a composite entry for every plant"
    assert all(any("within 15%" in f for f in c["check"]) for c in comp.values() if "height_m" in c), \
        "a tree is the size of its species at its age"
    await page.click("#menuBtn")
    await page.click("#kitList .kit:has(.name:text-is('Nature'))")
    await page.click("#menuBtn")
    assert await page.evaluate("[...document.querySelectorAll('#lookSeg button')].map(b => b.textContent)") == \
        [look["label"] for look in kit["looks"]]
    await page.mouse.click(375, 300)  # close the drawer
    for part in ["plane_15", "fern", "ivy_bay", "fig"]:  # a tree, a ground plant, the ivy and a potted plant
        await add(page, part)
        b = await world_bounds(page)
        size = next(p["size"] for p in kit["parts"] if p["id"] == part)
        assert close([b["max"][i] - b["min"][i] for i in range(3)], size, 0.02), (part, b, size)
    tints = await page.evaluate(f"""(() => {{ let n = 0; const bad = []; {ED}.root.traverse(o => {{ if (!o.isMesh) return; n++;
      if (!o.geometry.attributes.color || ![o.material].flat().every(m => m.vertexColors)
          || (o.isInstancedMesh && !o.instanceColor)) bad.push(o.name); }});
      return [n, bad]; }})()""")
    assert tints[0] >= 4 and not tints[1], f"meshes without their tints (leaves: each copy's too): {tints}"
    opacity = f"""(name => {{ let v = null; {ED}.root.traverse(o => {{ for (const m of [o.material].flat())
      if (m?.name === name) v = m.opacity; }}); return v; }})"""
    await page.click("#menuBtn")
    await page.click("#lookSeg button:text-is('Bare (branches only)')")
    await page.mouse.click(375, 300)
    assert await page.evaluate(f"{opacity}('nature_leaf_plane')") == 0, "Bare hides the leaves"
    assert await page.evaluate(f"{opacity}('nature_bark_plane')") == 1, "and keeps the bark"
    await undo(page)
    assert await page.evaluate(f"{opacity}('nature_leaf_plane')") == 1
    await page.click("#menuBtn")
    await page.click(f"#sceneList .scene:has(span:text-is('{kit['scenes'][0]['label']}'))")
    await wait_for(page, f"{ED}.objects.length === {len(scene['objects'])}", 240000)
    keep = lambda o: (o["kit"], o["part"], o.get("id"), o.get("why"))
    s = await state(page)
    assert [keep(o) for o in s] == [keep(o) for o in scene["objects"]]
    at = {(o["kit"], o["part"]): (o["p"], o["q"]) for o in s}
    for bay, ivy in (("bay_plain", "ivy_bay"), ("bay_window", "ivy_bay_window")):
        assert at[("masonry", bay)] == at[("nature", ivy)], f"{ivy} sits on {bay}"
    assert not page.errors, page.errors


async def t_leaves(page):
    """A tree's leaves are copies of a few leaf shapes (instanced), each copy with its own tint. A crop keeps the
    leaves whose centre is inside the box, whole, and an export writes every leaf out as plain geometry: Unreal's
    glTF importer doesn't read EXT_mesh_gpu_instancing."""
    import json
    import struct
    kit = json.loads((SITE / "kit" / "nature" / "kit.json").read_text())
    part = next(p for p in kit["parts"] if p["id"] == "plane_15")
    await page.click("#menuBtn")
    await page.click("#kitList .kit:has(.name:text-is('Nature'))")
    await page.mouse.click(375, 300)  # close the drawer
    await add(page, "plane_15")
    count = f"""(() => {{ let meshes = 0, copies = 0, tris = 0; {ED}.selected.traverse(o => {{ if (!o.isMesh) return;
      const n = (o.geometry.index ? o.geometry.index.count : o.geometry.attributes.position.count) / 3;
      if (o.isInstancedMesh) {{ meshes++; copies += o.count; }} tris += n * (o.isInstancedMesh ? o.count : 1); }});
      return {{ meshes, copies, tris }}; }})()"""
    whole = await page.evaluate(count)
    assert [whole["meshes"], whole["copies"]] == [part["instances"]["meshes"], part["instances"]["copies"]], \
        (whole, part["instances"])
    assert whole["tris"] == part["tris"], (whole, part["tris"])

    # crop the top of the crown off: the leaves above the box go, and the ones kept stay whole
    await page.click('[data-tab="crop"]')
    await page.click('[data-act="cropStart"]')
    for _ in range(8):
        await page.click('[data-act="cropFace"][data-axis="y"][data-side="max"][data-dir="-1"]')
    top = await page.evaluate(f"{ED}.crop.box.max.y")
    await page.click('[data-act="cropApply"]')
    await wait_for(page, f"!!{ED}.selected?.userData.crop")
    cropped = await page.evaluate(count)
    assert cropped["meshes"] and 0 < cropped["copies"] < whole["copies"], (cropped, whole)
    b = await world_bounds(page)
    assert top - 0.01 <= b["max"][1] <= top + 0.35, (b, top)  # a whole leaf can reach past the box by its length

    # the export: every leaf as plain geometry with its tint in COLOR_0, nothing instanced
    data = Path(await export_glb(page, "/tmp/kitbash_leaves.glb")).read_bytes()
    gltf = json.loads(data[20:20 + struct.unpack_from("<I", data, 12)[0]])
    assert "EXT_mesh_gpu_instancing" not in json.dumps(gltf), "an export Unreal can import carries no instancing"
    prims = [p for n in gltf["nodes"] if "mesh" in n for p in gltf["meshes"][n["mesh"]]["primitives"]]
    tris = sum(gltf["accessors"][p.get("indices", p["attributes"]["POSITION"])]["count"] // 3 for p in prims)
    assert tris == cropped["tris"], ("every leaf exported", tris, cropped["tris"])
    assert all("COLOR_0" in p["attributes"] for p in prims), "tints exported"


async def t_vary(page):
    """Tiling materials named in kit.json "vary" are drawn with their repeats broken up: the street's asphalt by
    blended random offsets, its sidewalk flags by random mirrors and tones, and both shaders compile."""
    logged = []
    page.on("console", lambda m: logged.append(m.text) if m.type == "error" else None)
    kit = __import__("json").loads((SITE / "kit" / "street" / "kit.json").read_text())
    assert kit["vary"]["street_asphalt"] == "blend" and kit["vary"]["street_sidewalk"] == "turn", kit.get("vary")
    await page.click("#menuBtn")
    await page.click("#kitList .kit:has(.name:text-is('Street corner'))")
    await page.mouse.click(375, 300)  # close the drawer
    await add(page, "road_side")
    await add(page, "side_sidewalk")
    await page.evaluate(f"{ED}.select(null)")
    await page.wait_for_timeout(500)
    found = f"""(() => {{ const v = {{}}; {ED}.root.traverse(o => {{ for (const m of [o.material].flat())
      if (m?.userData.vary) v[m.name] = m.userData.vary; }}); return v; }})()"""
    seen = await page.evaluate(found)
    assert seen["street_asphalt"] == "blend" and seen["street_sidewalk"] == "turn", seen
    assert all(kit["vary"][name] == mode for name, mode in seen.items()), seen
    keys = await page.evaluate("window.kitbash.renderer.info.programs.map(p => p.cacheKey).join(' ')")
    assert "vary1" in keys and "vary2" in keys, "both vary shaders built"
    bad = [t for t in logged if "Shader" in t or "WebGLProgram" in t]
    assert not bad, bad


SCENARIOS = {"editor": t_editor, "tabs": t_tabs, "center": t_center, "handles": t_handles,
             "crop": t_crop, "lock": t_lock, "panels": t_panels, "import": t_import, "memory": t_memory,
             "race": t_race, "looks": t_looks, "masonry": t_masonry,
             "terrain": t_terrain, "scenes": t_scenes, "intersection": t_intersection, "dig": t_dig,
             "nature": t_nature, "leaves": t_leaves, "vary": t_vary, "residents": t_residents}


async def main(names):
    check_csp()
    httpd, url = serve()
    failed = 0
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None,
                                          args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        for name in names:
            page = await open_app(browser, url)
            try:
                await SCENARIOS[name](page)
                errs = [e for e in page.errors if "favicon" not in e]
                assert not errs, f"page errors: {errs}"
                print(f"PASS {name}")
            except Exception:
                failed += 1
                print(f"FAIL {name}")
                traceback.print_exc()
                await page.screenshot(path=f"/tmp/kitbash_fail_{name}.png")
            await page.context.close()
        await browser.close()
    httpd.shutdown()
    print(f"\n{len(names) - failed}/{len(names)} passed")
    return failed


if __name__ == "__main__":
    picked = sys.argv[1:] or list(SCENARIOS)
    sys.exit(1 if asyncio.run(main(picked)) else 0)
