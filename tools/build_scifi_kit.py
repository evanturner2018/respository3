"""Build the sci-fi starter kit with Blender's Python module.

Run:  python3 tools/build_scifi_kit.py            (needs: pip install bpy)
      python3 tools/build_scifi_kit.py --no-thumbs

Outputs (relative to repo root):
  site/kit/scifi/<part>.glb        one glTF binary per part
  site/kit/scifi/thumbs/<part>.png 256px transparent thumbnails (Cycles, CPU)
  site/kit/scifi/kit.json          manifest read by the viewer

Conventions (see CLAUDE.md):
  * metres, Blender Z-up; glTF export converts to Y-up (Unreal imports at the right size)
  * pivot = bottom centre of the part, front faces -Y in Blender (+Z in three.js)
  * sizes snap to a 0.5 m grid where it makes sense; walls are 2 m wide x 3 m tall
"""
import argparse
import json
import math
import os
import sys

import bpy  # must be imported before bmesh / mathutils when using the pip module
import bmesh
from mathutils import Matrix, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# --------------------------------------------------------------------------- materials
MATS = {
    # name: (base colour, metallic, roughness, emission colour, emission strength)
    "hull":   ((0.50, 0.53, 0.57), 0.85, 0.38, None, 0),
    "dark":   ((0.06, 0.065, 0.075), 0.70, 0.55, None, 0),
    "accent": ((0.95, 0.38, 0.05), 0.15, 0.45, None, 0),
    "glow":   ((0.05, 0.55, 0.80), 0.0, 0.30, (0.15, 0.85, 1.0), 6.0),
    "glass":  ((0.02, 0.05, 0.08), 0.0, 0.05, None, 0),
}
MAT_ORDER = list(MATS)
M = {n: i for i, n in enumerate(MAT_ORDER)}


def make_materials():
    out = {}
    for name, (col, met, rough, ecol, estr) in MATS.items():
        m = bpy.data.materials.new("scifi_" + name)
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*col, 1)
        b.inputs["Metallic"].default_value = met
        b.inputs["Roughness"].default_value = rough
        if ecol:
            b.inputs["Emission Color"].default_value = (*ecol, 1)
            b.inputs["Emission Strength"].default_value = estr
        out[name] = m
    return out


# --------------------------------------------------------------------------- geometry helpers
def _tag(bm, verts, mat):
    faces = {f for v in verts for f in v.link_faces}
    for f in faces:
        f.material_index = M[mat]


def box(bm, size, center, mat, rot=None):
    """Axis-aligned box (size xyz) centred at `center`, optional rotation (Matrix 3x3)."""
    res = bmesh.ops.create_cube(bm, size=1.0)
    vs = res["verts"]
    bmesh.ops.scale(bm, vec=Vector(size), verts=vs)
    if rot is not None:
        bmesh.ops.rotate(bm, cent=Vector((0, 0, 0)), matrix=rot, verts=vs)
    bmesh.ops.translate(bm, vec=Vector(center), verts=vs)
    _tag(bm, vs, mat)
    return vs


def cyl(bm, r, depth, center, mat, axis="Z", segs=24, r2=None):
    res = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                                radius1=r, radius2=r if r2 is None else r2, depth=depth)
    vs = res["verts"]
    if axis == "X":
        bmesh.ops.rotate(bm, cent=Vector(), matrix=Matrix.Rotation(math.pi / 2, 3, "Y"), verts=vs)
    elif axis == "Y":
        bmesh.ops.rotate(bm, cent=Vector(), matrix=Matrix.Rotation(math.pi / 2, 3, "X"), verts=vs)
    elif isinstance(axis, Matrix):
        bmesh.ops.rotate(bm, cent=Vector(), matrix=axis, verts=vs)
    bmesh.ops.translate(bm, vec=Vector(center), verts=vs)
    _tag(bm, vs, mat)
    return vs


def rod(bm, p1, p2, r, mat, segs=8):
    """Cylinder between two points."""
    p1, p2 = Vector(p1), Vector(p2)
    d = p2 - p1
    rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_matrix()
    return cyl(bm, r, d.length, (p1 + p2) / 2, mat, axis=rot, segs=segs)


def sweep_tube(bm, pts, tangents, r, mat, segs=20):
    """Tube along a polyline with given tangents (used for the elbow)."""
    rings = []
    for p, t in zip(pts, tangents):
        t = Vector(t).normalized()
        q = Vector((0, 0, 1)).rotation_difference(t).to_matrix()
        ring = [bm.verts.new(Vector(p) + q @ Vector((r * math.cos(a), r * math.sin(a), 0)))
                for a in [2 * math.pi * i / segs for i in range(segs)]]
        rings.append(ring)
    for a, b in zip(rings, rings[1:]):
        for i in range(segs):
            f = bm.faces.new((a[i], a[(i + 1) % segs], b[(i + 1) % segs], b[i]))
            f.material_index = M[mat]
    for ring, flip in ((rings[0], True), (rings[-1], False)):
        f = bm.faces.new(list(reversed(ring)) if flip else ring)
        f.material_index = M[mat]
    bmesh.ops.recalc_face_normals(bm, faces=list({f for v in sum(rings, []) for f in v.link_faces}))


def rx(deg):
    return Matrix.Rotation(math.radians(deg), 3, "X")


def rz(deg):
    return Matrix.Rotation(math.radians(deg), 3, "Z")


# --------------------------------------------------------------------------- parts
def wall_frame(bm):
    box(bm, (2, 0.25, 0.2), (0, 0, 2.9), "hull")
    box(bm, (2, 0.25, 0.25), (0, 0, 0.125), "hull")
    for x in (-0.925, 0.925):
        box(bm, (0.15, 0.25, 3), (x, 0, 1.5), "hull")


def p_wall_panel(bm):
    wall_frame(bm)
    box(bm, (1.7, 0.2, 2.6), (0, 0, 1.5), "dark")
    box(bm, (1.55, 0.23, 1.05), (0, 0, 0.9), "hull")
    box(bm, (1.55, 0.23, 1.05), (0, 0, 2.1), "hull")
    box(bm, (1.55, 0.235, 0.05), (0, 0, 1.5), "accent")
    for x in (-0.6, 0.6):
        box(bm, (0.25, 0.24, 0.04), (x, 0, 2.7), "glow")


def p_wall_vent(bm):
    wall_frame(bm)
    box(bm, (1.7, 0.14, 2.6), (0, 0, 1.5), "dark")
    box(bm, (1.7, 0.23, 0.5), (0, 0, 2.5), "hull")
    box(bm, (1.7, 0.23, 0.35), (0, 0, 0.42), "hull")
    z = 0.7
    while z < 2.2:
        box(bm, (1.6, 0.18, 0.035), (0, 0, z), "hull", rot=rx(35))
        z += 0.12
    box(bm, (0.04, 0.22, 1.6), (0, 0, 1.45), "dark")
    box(bm, (1.2, 0.235, 0.05), (0, 0, 2.62), "accent")


def p_wall_window(bm):
    wall_frame(bm)
    box(bm, (1.7, 0.2, 0.95), (0, 0, 0.6), "dark")
    box(bm, (1.7, 0.2, 0.55), (0, 0, 2.525), "dark")
    box(bm, (1.7, 0.04, 1.2), (0, 0, 1.65), "glass")
    box(bm, (0.08, 0.14, 1.2), (0, 0, 1.65), "hull")
    box(bm, (1.8, 0.32, 0.06), (0, 0, 1.05), "hull")
    box(bm, (1.7, 0.22, 0.06), (0, 0, 2.25), "hull")
    box(bm, (1.2, 0.21, 0.04), (0, 0, 0.6), "accent")


def p_door_frame(bm):
    for x in (-0.8, 0.8):
        box(bm, (0.4, 0.3, 3), (x, 0, 1.5), "hull")
        box(bm, (0.05, 0.31, 2.0), (x * 0.76, 0, 1.15), "glow")
    box(bm, (1.2, 0.3, 0.75), (0, 0, 2.625), "dark")
    for i in range(6):
        box(bm, (0.2, 0.32, 0.12), (-0.5 + i * 0.2, 0, 2.33), "accent" if i % 2 == 0 else "dark")
    box(bm, (1.2, 0.3, 0.04), (0, 0, 0.02), "dark")
    box(bm, (2.0, 0.34, 0.12), (0, 0, 2.94), "hull")


def p_floor_grate(bm):
    for y in (-0.95, 0.95):
        box(bm, (2, 0.1, 0.15), (0, y, 0.075), "hull")
    for x in (-0.95, 0.95):
        box(bm, (0.1, 1.8, 0.15), (x, 0, 0.075), "hull")
    box(bm, (1.8, 1.8, 0.03), (0, 0, 0.015), "dark")
    x = -0.8
    while x < 0.85:
        box(bm, (0.035, 1.8, 0.09), (x, 0, 0.085), "dark")
        x += 0.1
    box(bm, (1.8, 0.08, 0.11), (0, 0, 0.075), "hull")


def p_floor_plate(bm):
    box(bm, (2, 2, 0.1), (0, 0, 0.05), "hull")
    for sx in (-0.5, 0.5):
        for sy in (-0.5, 0.5):
            box(bm, (0.88, 0.88, 0.03), (sx, sy, 0.11), "hull")
            for bx in (-0.38, 0.38):
                for by in (-0.38, 0.38):
                    cyl(bm, 0.025, 0.03, (sx + bx, sy + by, 0.135), "dark", segs=8)
    box(bm, (0.08, 2, 0.02), (0, 0, 0.105), "dark")
    box(bm, (2, 0.08, 0.02), (0, 0, 0.105), "dark")


def p_pillar(bm):
    box(bm, (0.4, 0.4, 3), (0, 0, 1.5), "hull")
    box(bm, (0.5, 0.5, 0.3), (0, 0, 0.15), "dark")
    box(bm, (0.5, 0.5, 0.25), (0, 0, 2.875), "dark")
    for z in (0.9, 2.1):
        box(bm, (0.44, 0.44, 0.08), (0, 0, z), "accent")
    box(bm, (0.06, 0.41, 1.0), (0, 0, 1.5), "glow")
    box(bm, (0.41, 0.06, 1.0), (0, 0, 1.5), "glow")


def p_beam_i(bm):
    box(bm, (2, 0.2, 0.03), (0, 0, 0.015), "hull")
    box(bm, (2, 0.2, 0.03), (0, 0, 0.285), "hull")
    box(bm, (2, 0.03, 0.24), (0, 0, 0.15), "hull")
    for x in (-0.985, 0.985):
        box(bm, (0.03, 0.22, 0.3), (x, 0, 0.15), "dark")
    for x in (-0.5, 0, 0.5):
        box(bm, (0.02, 0.18, 0.24), (x, 0, 0.15), "dark")


def p_truss(bm):
    ys, zs = (-0.17, 0.17), (0.03, 0.37)
    for y in ys:
        for z in zs:
            rod(bm, (-1, y, z), (1, y, z), 0.03, "hull", segs=10)
    n = 4
    xs = [-1 + 2 * i / n for i in range(n + 1)]
    for i in range(n):
        a, b = xs[i], xs[i + 1]
        for y in ys:  # side faces
            rod(bm, (a, y, zs[i % 2]), (b, y, zs[(i + 1) % 2]), 0.018, "dark")
        for z in zs:  # top/bottom faces
            rod(bm, (a, ys[i % 2], z), (b, ys[(i + 1) % 2], z), 0.018, "dark")
    for x in (-0.98, 0.98):
        box(bm, (0.04, 0.42, 0.42), (x, 0, 0.2), "accent")


PIPE_R, PIPE_Z = 0.15, 0.2


def p_pipe_straight(bm):
    cyl(bm, PIPE_R, 2, (0, 0, PIPE_Z), "hull", axis="X")
    for x in (-0.97, 0.97):
        cyl(bm, 0.2, 0.06, (x, 0, PIPE_Z), "dark", axis="X")
    for x in (-0.45, 0.45):
        cyl(bm, 0.16, 0.06, (x, 0, PIPE_Z), "accent", axis="X")
        box(bm, (0.1, 0.36, 0.06), (x, 0, 0.03), "dark")


def p_pipe_elbow(bm):
    c, R, steps = Vector((-0.5, 0.5, PIPE_Z)), 0.5, 16
    pts, tans = [], []
    for i in range(steps + 1):
        th = math.radians(-90 + 90 * i / steps)
        pts.append(c + Vector((R * math.cos(th), R * math.sin(th), 0)))
        tans.append(Vector((-math.sin(th), math.cos(th), 0)))
    sweep_tube(bm, pts, tans, PIPE_R, "hull")
    cyl(bm, 0.2, 0.06, pts[0] + Vector((0.03, 0, 0)), "dark", axis="X")
    cyl(bm, 0.2, 0.06, pts[-1] - Vector((0, 0.03, 0)), "dark", axis="Y")
    cyl(bm, 0.16, 0.06, pts[steps // 2], "accent", axis=rz(45) @ Matrix.Rotation(math.pi / 2, 3, "Y"))


def p_crate(bm):
    box(bm, (0.9, 0.9, 0.9), (0, 0, 0.5), "hull")
    t = 0.1
    for a in (-0.45, 0.45):
        for b in (-0.45, 0.45):
            box(bm, (1, t, t), (0, a, 0.5 + b), "dark")
            box(bm, (t, 1, t), (a, 0, 0.5 + b), "dark")
            box(bm, (t, t, 1), (a, b, 0.5), "dark")
    box(bm, (0.5, 0.92, 0.1), (0, 0, 0.72), "accent")
    box(bm, (0.92, 0.5, 0.1), (0, 0, 0.72), "accent")


def p_canister(bm):
    cyl(bm, 0.28, 0.8, (0, 0, 0.45), "hull")
    for z in (0.08, 0.45, 0.82):
        cyl(bm, 0.3, 0.06, (0, 0, z), "dark")
    cyl(bm, 0.285, 0.18, (0, 0, 0.64), "accent")
    cyl(bm, 0.2, 0.08, (0, 0, 0.89), "dark")
    cyl(bm, 0.06, 0.06, (0.1, 0, 0.95), "glow", segs=12)


def p_console(bm):
    box(bm, (1.0, 0.6, 0.8), (0, 0.05, 0.4), "dark")
    box(bm, (1.02, 0.62, 0.06), (0, 0.05, 0.03), "accent")
    box(bm, (1.0, 0.5, 0.06), (0, -0.08, 0.86), "hull", rot=rx(-18))
    for i in range(4):
        box(bm, (0.08, 0.08, 0.03), (-0.3 + i * 0.2, -0.16, 0.86), "accent" if i % 2 else "glow", rot=rx(-18))
    box(bm, (0.95, 0.08, 0.6), (0, 0.22, 1.15), "hull", rot=rx(12))
    box(bm, (0.82, 0.02, 0.48), (0, 0.17, 1.16), "glow", rot=rx(12))


def p_greeble_box(bm):
    box(bm, (0.6, 0.4, 0.35), (0, 0, 0.175), "dark")
    box(bm, (0.62, 0.42, 0.05), (0, 0, 0.375), "hull")
    for i in range(5):
        box(bm, (0.04, 0.41, 0.2), (-0.2 + i * 0.07, 0, 0.18), "hull")
    for x in (0.12, 0.22):
        cyl(bm, 0.035, 0.08, (x, 0.05, 0.42), "accent", segs=12)
    box(bm, (0.1, 0.405, 0.04), (0.17, 0, 0.25), "glow")


def p_antenna(bm):
    box(bm, (0.6, 0.6, 0.2), (0, 0, 0.1), "dark")
    box(bm, (0.4, 0.4, 0.1), (0, 0, 0.25), "hull")
    cyl(bm, 0.05, 2.1, (0, 0, 1.35), "hull", segs=12)
    for z in (1.7, 2.05):
        cyl(bm, 0.02, 0.6, (0, 0, z), "dark", axis="X", segs=8)
    cyl(bm, 0.045, 0.1, (0, 0, 2.45), "glow", segs=12)
    dish_rot = rx(-60)
    cyl(bm, 0.38, 0.12, (0, -0.12, 1.15), "hull", axis=dish_rot, segs=24, r2=0.06)
    rod(bm, (0, -0.05, 1.1), (0, -0.3, 1.32), 0.012, "dark")


def p_light_strip(bm):
    box(bm, (2, 0.15, 0.08), (0, 0, 0.04), "dark")
    box(bm, (1.88, 0.08, 0.03), (0, 0, 0.09), "glow")
    for x in (-0.97, 0.97):
        box(bm, (0.06, 0.17, 0.11), (x, 0, 0.055), "hull")


def p_stairs(bm):
    for i in range(5):
        h = 0.2 * (i + 1)
        y = -0.8 + 0.4 * i
        box(bm, (1.8, 0.4, h), (0, y, h / 2), "hull")
        box(bm, (1.8, 0.05, 0.025), (0, y - 0.175, h + 0.0125), "accent")
    for x in (-0.95, 0.95):
        box(bm, (0.1, 2.0, 1.0), (x, 0, 0.5), "dark")


PARTS = [
    # id, label, category, builder
    ("wall_panel", "Wall panel", "walls", p_wall_panel),
    ("wall_vent", "Wall vent", "walls", p_wall_vent),
    ("wall_window", "Wall window", "walls", p_wall_window),
    ("door_frame", "Door frame", "walls", p_door_frame),
    ("floor_grate", "Floor grate", "floors", p_floor_grate),
    ("floor_plate", "Floor plate", "floors", p_floor_plate),
    ("stairs", "Stairs", "floors", p_stairs),
    ("pillar", "Pillar", "structure", p_pillar),
    ("beam_i", "I-beam", "structure", p_beam_i),
    ("truss", "Truss", "structure", p_truss),
    ("pipe_straight", "Pipe", "pipes", p_pipe_straight),
    ("pipe_elbow", "Pipe elbow", "pipes", p_pipe_elbow),
    ("crate", "Crate", "props", p_crate),
    ("canister", "Canister", "props", p_canister),
    ("console", "Console", "props", p_console),
    ("greeble_box", "Greeble box", "greebles", p_greeble_box),
    ("antenna", "Antenna", "greebles", p_antenna),
    ("light_strip", "Light strip", "greebles", p_light_strip),
]


# --------------------------------------------------------------------------- build
def build_part(pid, builder, mats):
    bm = bmesh.new()
    builder(bm)
    me = bpy.data.meshes.new(pid)
    bm.to_mesh(me)
    bm.free()
    for name in MAT_ORDER:
        me.materials.append(mats[name])
    ob = bpy.data.objects.new(pid, me)
    bpy.context.scene.collection.objects.link(ob)

    bev = ob.modifiers.new("bevel", "BEVEL")
    bev.width = 0.008
    bev.segments = 2
    bev.limit_method = "ANGLE"
    bev.angle_limit = math.radians(40)
    bev.harden_normals = True
    bev.use_clamp_overlap = True
    for p in me.polygons:
        p.use_smooth = True

    dg = bpy.context.evaluated_depsgraph_get()
    new = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    ob.modifiers.clear()
    ob.data = new
    new.name = pid
    bpy.data.meshes.remove(me)

    # UVs for later texturing / Unreal lightmap generation
    bpy.context.view_layer.objects.active = ob
    for o in bpy.context.scene.objects:
        o.select_set(o is ob)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")
    return ob


def tri_count(ob):
    ob.data.calc_loop_triangles()
    return len(ob.data.loop_triangles)


def export_glb(ob, path):
    for o in bpy.context.scene.objects:
        o.select_set(o is ob)
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True,
                              export_yup=True, export_apply=True, export_materials="EXPORT")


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
    fov = cam.data.angle
    dist = radius / math.sin(fov / 2) * 1.0
    cam.location = center + direction * dist
    cam.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "site", "kit", "scifi"))
    ap.add_argument("--no-thumbs", action="store_true")
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args([a for a in sys.argv[1:]])

    bpy.ops.wm.read_factory_settings(use_empty=True)
    os.makedirs(os.path.join(args.out, "thumbs"), exist_ok=True)
    mats = make_materials()
    cam = None if args.no_thumbs else setup_render()

    manifest = {"kit": "scifi", "label": "Sci-fi starter kit", "units": "metres", "grid": 0.5,
                "pivot": "bottom-centre", "front": "+Z (three.js) / -Y (Blender)", "parts": []}
    for pid, label, cat, fn in PARTS:
        if args.only and pid not in args.only:
            continue
        ob = build_part(pid, fn, mats)
        export_glb(ob, os.path.join(args.out, pid + ".glb"))
        dims = ob.dimensions
        entry = {
            "id": pid, "label": label, "category": cat,
            "file": pid + ".glb", "thumb": "thumbs/" + pid + ".png",
            # three.js / glTF axes (Y up), metres
            "size": [round(dims.x, 3), round(dims.z, 3), round(dims.y, 3)],
            "tris": tri_count(ob),
        }
        if cam:
            render_thumb(ob, cam, os.path.join(args.out, "thumbs", pid + ".png"))
        manifest["parts"].append(entry)
        ob.hide_render = True
        print(f"built {pid}: {entry['tris']} tris, size {entry['size']}", flush=True)

    if not args.only:
        with open(os.path.join(args.out, "kit.json"), "w") as f:
            json.dump(manifest, f, indent=2)


if __name__ == "__main__":
    main()
