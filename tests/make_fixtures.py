"""Builds Fab-style test downloads into tests/fixtures/ (pip install bpy).

  Rock_Mossy_glTF.zip   glTF + .bin with LOD0/LOD1, textures referenced, plus a .usdz we can't read
  Barrel_Old_FBX.zip    Unreal-style FBX (1 unit = 1 cm), textures NOT linked, named by Fab's suffixes
  Crate_Wood_OBJ.zip    OBJ + MTL + texture
  Construction_FBX.zip  a 20 cm bolt and a 6 m beam, FBX in cm (unit info in the file)
  Construction_OBJ.zip  the same as OBJ (no unit info): the small one comes first
"""
import bpy  # noqa: F401  (import before bmesh/mathutils)
import os
import random
import shutil
import tempfile
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parent / "fixtures"
WORK = Path(tempfile.mkdtemp())


def texture(path, kind, seed, size=256):
    rng = np.random.default_rng(seed)
    n = np.array(Image.fromarray((rng.random((size // 8, size // 8)) * 255).astype("uint8")).resize((size, size), Image.BICUBIC)) / 255.0
    img = {"base": np.stack([0.45 + 0.3 * n, 0.38 + 0.25 * n, 0.30 + 0.2 * n], -1),
           "normal": np.stack([0.5 + 0.15 * (n - 0.5), 0.5 + 0.15 * (np.roll(n, 3, 0) - 0.5), np.ones_like(n)], -1),
           "rough": np.stack([0.6 + 0.3 * n] * 3, -1)}[kind]
    Image.fromarray((np.clip(img, 0, 1) * 255).astype("uint8")).save(path)


def reset(cm=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if cm:
        bpy.context.scene.unit_settings.scale_length = 0.01


def material(name, base=None, normal=None, rough=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt, b = m.node_tree, m.node_tree.nodes["Principled BSDF"]
    for path, socket, data in ((base, "Base Color", False), (rough, "Roughness", True)):
        if path:
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = bpy.data.images.load(str(path))
            if data:
                t.image.colorspace_settings.name = "Non-Color"
            nt.links.new(t.outputs[0], b.inputs[socket])
    if normal:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(str(normal))
        t.image.colorspace_settings.name = "Non-Color"
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(t.outputs[0], nm.inputs["Color"])
        nt.links.new(nm.outputs[0], b.inputs["Normal"])
    return m


def unwrap():
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project()
    bpy.ops.object.mode_set(mode="OBJECT")


def rock(name, subdiv):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=subdiv, radius=0.6, location=(0, 0, 0.45))
    o = bpy.context.active_object
    o.name = name
    random.seed(1)
    for v in o.data.vertices:
        v.co *= 0.85 + 0.3 * random.random()
    o.scale = (1.3, 1, 0.75)
    bpy.ops.object.transform_apply(scale=True)
    unwrap()
    return o


def zipdir(name, src, extra=None):
    with zipfile.ZipFile(OUT / name, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(src.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(src))
        for arc, data in (extra or {}).items():
            z.writestr(arc, data)


def main():
    OUT.mkdir(exist_ok=True)
    # A: glTF with LODs
    a = WORK / "A"
    (a / "Rock_Mossy" / "gltf").mkdir(parents=True)
    tex = {k: a / f"Rock_Mossy_{n}" for k, n in (("base", "BaseColor.jpg"), ("normal", "Normal.png"), ("rough", "Roughness.jpg"))}
    for i, (k, p) in enumerate(tex.items()):
        texture(p, k, i + 1)
    for lod, sub in ((0, 4), (1, 2)):
        reset()
        o = rock(f"Rock_Mossy_LOD{lod}", sub)
        o.data.materials.append(material("MI_Rock_Mossy", tex["base"], tex["normal"], tex["rough"]))
        bpy.ops.export_scene.gltf(filepath=str(a / "Rock_Mossy" / "gltf" / f"Rock_Mossy_LOD{lod}.gltf"), export_format="GLTF_SEPARATE")
    for p in tex.values():
        p.unlink()
    zipdir("Rock_Mossy_glTF.zip", a, {"Rock_Mossy/Rock_Mossy.usdz": b"not really usd", "__MACOSX/._junk": b"x"})

    # B: Unreal-style FBX in cm, textures unlinked
    b = WORK / "B" / "Barrel_Old"
    b.mkdir(parents=True)
    for i, (k, n) in enumerate((("base", "BaseColor"), ("normal", "Normal"), ("rough", "Roughness"))):
        texture(b / f"Barrel_Old_{n}.png", k, 4 + i)
    reset(cm=True)
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=30, depth=90, location=(0, 0, 45))
    bpy.context.active_object.name = "Barrel_Old"
    unwrap()
    bpy.context.active_object.data.materials.append(material("M_Barrel"))
    bpy.ops.export_scene.fbx(filepath=str(b / "Barrel_Old.fbx"))
    zipdir("Barrel_Old_FBX.zip", WORK / "B")

    # C: OBJ + MTL
    c = WORK / "C"
    c.mkdir()
    texture(c / "Crate_Wood_basecolor.jpg", "base", 7)
    reset()
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))
    bpy.context.active_object.name = "Crate_Wood"
    bpy.context.active_object.data.materials.append(material("Crate_Wood_mat", c / "Crate_Wood_basecolor.jpg"))
    bpy.ops.wm.obj_export(filepath=str(c / "Crate_Wood.obj"), path_mode="STRIP")
    zipdir("Crate_Wood_OBJ.zip", c)

    # D/E: construction set in cm, FBX (unit info) and OBJ (none)
    def bolt():
        bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=2, depth=20, location=(0, 0, 10))

    def beam():
        bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 10))
        bpy.context.active_object.scale = (600, 20, 20)
        bpy.ops.object.transform_apply(scale=True)

    d, e = WORK / "D" / "Construction", WORK / "E"
    d.mkdir(parents=True)
    e.mkdir()
    for name, make in (("SM_Bolt", bolt), ("SM_Beam", beam)):
        reset(cm=True)
        make()
        bpy.context.active_object.name = name
        bpy.ops.export_scene.fbx(filepath=str(d / f"{name}.fbx"))
    for name, make in (("A_Bolt", bolt), ("B_Beam", beam)):
        reset(cm=True)
        make()
        bpy.context.active_object.name = name
        bpy.ops.wm.obj_export(filepath=str(e / f"{name}.obj"), export_materials=False)
    zipdir("Construction_FBX.zip", WORK / "D")
    zipdir("Construction_OBJ.zip", e)
    shutil.rmtree(WORK)
    print("fixtures:", sorted(p.name for p in OUT.glob("*.zip")))


if __name__ == "__main__":
    main()
