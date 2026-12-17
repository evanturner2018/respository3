"""Shared kit-building code for tools/build_*_kit.py (Blender's Python module: pip install bpy).

A kit script defines its materials and parts, then calls `run(...)`:

    MATERIALS = {"hull": mat((0.5, 0.53, 0.57), metal=0.85, rough=0.38), ...}
    PARTS = [("wall_panel", "Wall panel", "walls", builder_fn), ...]
    run("scifi", "Sci-fi starter kit", MATERIALS, PARTS)

A builder gets a bmesh and adds geometry with the helpers below, naming materials by key.
Conventions (see CLAUDE.md): metres, Blender Z-up (glTF export converts to Y-up), pivot at the
part's bottom centre, front faces -Y in Blender (+Z in three.js), modular sizes on a 0.5 m grid.
"""
import argparse
import json
import math
import os
import random
import sys

import bpy  # must be imported before bmesh / mathutils when using the pip module
import bmesh
from mathutils import Matrix, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_M = {}  # material key -> slot index, for the kit being built


# --------------------------------------------------------------------------- materials
def mat(color, metal=0.0, rough=0.5, emit=None, strength=0.0, alpha=1.0, base_tex=None, rough_tex=None, normal_tex=None):
    """A material spec. Textures are image paths (tiling, mapped by the part's UVs)."""
    return dict(color=color, metal=metal, rough=rough, emit=emit, strength=strength, alpha=alpha,
                base_tex=base_tex, rough_tex=rough_tex, normal_tex=normal_tex)


def make_materials(prefix, specs):
    _M.clear()
    _M.update({k: i for i, k in enumerate(specs)})
    out = {}
    for key, s in specs.items():
        m = bpy.data.materials.new(f"{prefix}_{key}")
        m.use_nodes = True
        nt = m.node_tree
        b = nt.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*s["color"], 1)
        b.inputs["Metallic"].default_value = s["metal"]
        b.inputs["Roughness"].default_value = s["rough"]
        if s["emit"]:
            b.inputs["Emission Color"].default_value = (*s["emit"], 1)
            b.inputs["Emission Strength"].default_value = s["strength"]
        if s["alpha"] < 1:
            b.inputs["Alpha"].default_value = s["alpha"]
            if hasattr(m, "surface_render_method"):
                m.surface_render_method = "BLENDED"
            else:
                m.blend_method = "BLEND"
        for path, socket, data in ((s["base_tex"], "Base Color", False), (s["rough_tex"], "Roughness", True)):
            if path:
                t = nt.nodes.new("ShaderNodeTexImage")
                t.image = bpy.data.images.load(path, check_existing=True)
                if data:
                    t.image.colorspace_settings.name = "Non-Color"
                nt.links.new(t.outputs[0], b.inputs[socket])
        if s["normal_tex"]:
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = bpy.data.images.load(s["normal_tex"], check_existing=True)
            t.image.colorspace_settings.name = "Non-Color"
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nt.links.new(t.outputs[0], nm.inputs["Color"])
            nt.links.new(nm.outputs[0], b.inputs["Normal"])
        out[key] = m
    return out


# --------------------------------------------------------------------------- geometry helpers
def _tag(verts, m):
    for f in {f for v in verts for f in v.link_faces}:
        f.material_index = _M[m]


def rx(deg):
    return Matrix.Rotation(math.radians(deg), 3, "X")


def ry(deg):
    return Matrix.Rotation(math.radians(deg), 3, "Y")


def rz(deg):
    return Matrix.Rotation(math.radians(deg), 3, "Z")


def box(bm, size, center, m, rot=None):
    """Box of `size` (x, y, z) centred at `center`, optionally rotated (3x3 Matrix) about its centre."""
    vs = bmesh.ops.create_cube(bm, size=1.0)["verts"]
    bmesh.ops.scale(bm, vec=Vector(size), verts=vs)
    if rot is not None:
        bmesh.ops.rotate(bm, cent=Vector(), matrix=rot, verts=vs)
    bmesh.ops.translate(bm, vec=Vector(center), verts=vs)
    _tag(vs, m)
    return vs


def cyl(bm, r, depth, center, m, axis="Z", segs=24, r2=None):
    """Cylinder (or cone with r2) along Z, X, Y or a rotation Matrix."""
    vs = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                               radius1=r, radius2=r if r2 is None else r2, depth=depth)["verts"]
    rot = {"X": Matrix.Rotation(math.pi / 2, 3, "Y"), "Y": Matrix.Rotation(math.pi / 2, 3, "X")}.get(axis) \
        if isinstance(axis, str) else axis
    if rot is not None:
        bmesh.ops.rotate(bm, cent=Vector(), matrix=rot, verts=vs)
    bmesh.ops.translate(bm, vec=Vector(center), verts=vs)
    _tag(vs, m)
    return vs


def rod(bm, p1, p2, r, m, segs=8):
    """Cylinder between two points."""
    p1, p2 = Vector(p1), Vector(p2)
    d = p2 - p1
    rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_matrix()
    return cyl(bm, r, d.length, (p1 + p2) / 2, m, axis=rot, segs=segs)


def sweep_tube(bm, pts, tangents, r, m, segs=20, caps=True):
    """Tube through points with given tangent directions."""
    rings = []
    for p, t in zip(pts, tangents):
        q = Vector((0, 0, 1)).rotation_difference(Vector(t).normalized()).to_matrix()
        rings.append([bm.verts.new(Vector(p) + q @ Vector((r * math.cos(a), r * math.sin(a), 0)))
                      for a in [2 * math.pi * i / segs for i in range(segs)]])
    for a, b in zip(rings, rings[1:]):
        for i in range(segs):
            bm.faces.new((a[i], a[(i + 1) % segs], b[(i + 1) % segs], b[i])).material_index = _M[m]
    if caps:
        bm.faces.new(list(reversed(rings[0]))).material_index = _M[m]
        bm.faces.new(rings[-1]).material_index = _M[m]
    bmesh.ops.recalc_face_normals(bm, faces=list({f for v in sum(rings, []) for f in v.link_faces}))


def path_tube(bm, pts, r, m, segs=10):
    """Tube along a polyline (tangents worked out from neighbouring points)."""
    pts = [Vector(p) for p in pts]
    tans = [(pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized() for i in range(len(pts))]
    sweep_tube(bm, pts, tans, r, m, segs=segs)


def sag_points(p1, p2, sag, n=16):
    """Points of a hanging cable from p1 to p2 that dips `sag` metres in the middle."""
    p1, p2 = Vector(p1), Vector(p2)
    return [p1.lerp(p2, t) - Vector((0, 0, sag * 4 * t * (1 - t))) for t in [i / n for i in range(n + 1)]]


def lump(bm, radius, center, m, squash=(1, 1, 1), rough=0.18, seed=0, subdiv=2):
    """A lumpy blob (bags, rubble): icosphere with random bumps, squashed per axis."""
    rng = random.Random(seed)
    vs = bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=radius)["verts"]
    for v in vs:
        v.co *= 1 + rough * (rng.random() - 0.5) * 2
        v.co = Vector((v.co.x * squash[0], v.co.y * squash[1], v.co.z * squash[2]))
    bmesh.ops.translate(bm, vec=Vector(center), verts=vs)
    _tag(vs, m)
    return vs


def ring(bm, radius, thickness, center, m, axis="Y", segs=32, tube_segs=8):
    """A torus (neon rings, hoops), lying across `axis`."""
    pts, tans = [], []
    for i in range(segs + 1):
        a = 2 * math.pi * i / segs
        pts.append(Vector((radius * math.cos(a), 0, radius * math.sin(a))))
        tans.append(Vector((-math.sin(a), 0, math.cos(a))))
    rot = {"Y": Matrix.Identity(3), "Z": Matrix.Rotation(math.pi / 2, 3, "X"), "X": Matrix.Rotation(math.pi / 2, 3, "Z")}[axis]
    pts = [rot @ p + Vector(center) for p in pts]
    tans = [rot @ t for t in tans]
    sweep_tube(bm, pts, tans, thickness, m, segs=tube_segs, caps=False)


# --------------------------------------------------------------------------- build / export
def build_part(pid, builder, mats, bevel=0.008, uv="smart", recenter=False):
    bm = bmesh.new()
    builder(bm)
    if recenter:  # pivot = bottom centre of whatever the builder made
        lo = Vector((min(v.co[i] for v in bm.verts) for i in range(3)))
        hi = Vector((max(v.co[i] for v in bm.verts) for i in range(3)))
        bmesh.ops.translate(bm, vec=Vector((-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z)), verts=bm.verts)
    me = bpy.data.meshes.new(pid)
    bm.to_mesh(me)
    bm.free()
    for m in mats.values():
        me.materials.append(m)
    ob = bpy.data.objects.new(pid, me)
    bpy.context.scene.collection.objects.link(ob)
    for p in me.polygons:
        p.use_smooth = True
    if "cn" in me.attributes:  # per-vertex normals a builder set (layer "cn"): crisp faces, softly shaded bevels
        me.normals_split_custom_set_from_vertices([tuple(d.vector) for d in me.attributes["cn"].data])
        me.attributes.remove(me.attributes["cn"])
    if bevel:
        mod = ob.modifiers.new("bevel", "BEVEL")
        mod.width = bevel
        mod.segments = 2
        mod.limit_method = "ANGLE"
        mod.angle_limit = math.radians(40)
        mod.harden_normals = True
        mod.use_clamp_overlap = True
        dg = bpy.context.evaluated_depsgraph_get()
        new = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
        ob.modifiers.clear()
        ob.data = new
        new.name = pid
        bpy.data.meshes.remove(me)

    # UVs: "smart" unwraps islands; "cube" projects at a fixed 1 texture tile per 2 m so tiling textures
    # have the same density on every part (and in Unreal); "own" keeps the UVs the builder wrote.
    if uv == "own":
        return ob
    bpy.context.view_layer.objects.active = ob
    for o in bpy.context.scene.objects:
        o.select_set(o is ob)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    if uv == "cube":
        bpy.ops.uv.cube_project(cube_size=2.0, correct_aspect=False, scale_to_bounds=False)
    else:
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")
    return ob


def tri_count(ob):
    ob.data.calc_loop_triangles()
    return len(ob.data.loop_triangles)


def export_part(ob, out, pid, fmt="glb"):
    """Writes one part. "glb" is a single self-contained file. "gltf" writes <pid>.gltf + <pid>.bin and puts
    images in a shared textures/ folder, so a textured kit stores each texture once instead of once per part.
    Returns the file name."""
    for o in bpy.context.scene.objects:
        o.select_set(o is ob)
    name = f"{pid}.{fmt}"
    kw = dict(export_format="GLB") if fmt == "glb" else dict(export_format="GLTF_SEPARATE", export_texture_dir="textures")
    bpy.ops.export_scene.gltf(filepath=os.path.join(out, name), use_selection=True, export_yup=True,
                              export_apply=True, export_materials="EXPORT", export_image_format="AUTO", **kw)
    return name


def setup_render():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 24
    sc.cycles.use_denoising = True
    sc.render.resolution_x = sc.render.resolution_y = 256
    sc.render.film_transparent = True
    sc.view_settings.view_transform = "AgX"
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.35, 0.4, 0.5, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
    sc.world = world
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 3.5
    sun.data.angle = math.radians(8)
    sun.rotation_euler = (math.radians(50), math.radians(10), math.radians(-35))
    sc.collection.objects.link(sun)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.lens = 50
    sc.collection.objects.link(cam)
    sc.camera = cam
    return cam


def render_thumb(ob, cam, path):
    for o in bpy.context.scene.objects:
        if o.type == "MESH":
            o.hide_render = o is not ob
    bb = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    lo = Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb)))
    hi = Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb)))
    center, radius = (lo + hi) / 2, (hi - lo).length / 2
    direction = Vector((0.75, -1.25, 0.7)).normalized()
    dist = radius / math.sin(cam.data.angle / 2)
    cam.location = center + direction * dist
    cam.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


def run(kit_id, label, materials, parts, extra=None, bevel=0.008, uv="smart", fmt="glb", recenter=False):
    """Builds every part to site/kit/<kit_id>/ (one file each, see export_part; thumbnails; kit.json)."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "site", "kit", kit_id))
    ap.add_argument("--no-thumbs", action="store_true")
    ap.add_argument("--only", nargs="*", help="rebuild just these parts (kit.json is left alone)")
    args = ap.parse_args(sys.argv[1:])

    bpy.ops.wm.read_factory_settings(use_empty=True)
    os.makedirs(os.path.join(args.out, "thumbs"), exist_ok=True)
    mats = make_materials(kit_id, materials)
    cam = None if args.no_thumbs else setup_render()

    manifest = {"kit": kit_id, "label": label, "units": "metres", "grid": 0.5,
                "pivot": "bottom-centre", "front": "+Z (three.js) / -Y (Blender)", **(extra or {}), "parts": []}
    for spec in parts:
        pid, plabel, cat, fn = spec[:4]
        opts = spec[4] if len(spec) > 4 else {}
        if args.only and pid not in args.only:
            continue
        ob = build_part(pid, fn, mats, bevel=opts.get("bevel", bevel), uv=opts.get("uv", uv), recenter=recenter)
        file = export_part(ob, args.out, pid, fmt)
        d = ob.dimensions
        entry = {"id": pid, "label": plabel, "category": cat, "file": file, "thumb": f"thumbs/{pid}.png",
                 "size": [round(d.x, 3), round(d.z, 3), round(d.y, 3)],  # three.js axes (Y up), metres
                 "tris": tri_count(ob), **opts.get("manifest", {})}   # e.g. the terrain's "volume"
        if cam:
            render_thumb(ob, cam, os.path.join(args.out, "thumbs", pid + ".png"))
        manifest["parts"].append(entry)
        ob.hide_render = True
        print(f"built {pid}: {entry['tris']} tris, size {entry['size']}", flush=True)

    if not args.only:
        with open(os.path.join(args.out, "kit.json"), "w") as f:
            json.dump(manifest, f, indent=2)
