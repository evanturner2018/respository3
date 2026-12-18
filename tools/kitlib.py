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
_TILE = {}  # slot index -> metres per texture repeat (materials made with tile=...)


# --------------------------------------------------------------------------- materials
def mat(color, metal=0.0, rough=0.5, emit=None, strength=0.0, alpha=1.0, base_tex=None, rough_tex=None, normal_tex=None,
        cull=False, tile=None, vcol=False, vary=None):
    """A material spec. Textures are image paths (tiling, mapped by the part's UVs).
    cull=True makes it one-sided (backface culling, glTF doubleSided false): a ceiling built from down-facing faces
    then hides itself from above, so a cutaway room shows its inside.
    tile: metres per texture repeat for uv="cube" parts (a 1 in hex mosaic and a 2 m plaster texture on one part
    each get their real size); without it the part's cube size is used.
    vcol=True multiplies the base colour by the mesh's colour attribute VCOL (glTF COLOR_0), so one material can
    carry per-vertex tints (a leaf in the sun or deep in the crown). Every mesh using it must have that attribute.
    vary ("blend" or "turn"): how the viewer breaks up the texture's repeats, set by textures.py's @tiling makers
    and written to kit.json "vary"."""
    return dict(color=color, metal=metal, rough=rough, emit=emit, strength=strength, alpha=alpha,
                base_tex=base_tex, rough_tex=rough_tex, normal_tex=normal_tex, cull=cull, tile=tile, vcol=vcol,
                vary=vary)


VCOL = "Col"  # the colour attribute vcol materials read


def flat(tex):
    """Drops a texture set's normal map where the relief is too faint to see on a phone (saves kit size)."""
    return {k: v for k, v in tex.items() if k != "normal_tex"}


def make_materials(prefix, specs):
    _M.clear()
    _M.update({k: i for i, k in enumerate(specs)})
    _TILE.clear()
    _TILE.update({i: s["tile"] for i, s in enumerate(specs.values()) if s.get("tile")})
    out = {}
    for key, s in specs.items():
        m = bpy.data.materials.new(f"{prefix}_{key}")
        m.use_nodes = True
        nt = m.node_tree
        b = nt.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*s["color"], 1)
        b.inputs["Metallic"].default_value = s["metal"]
        b.inputs["Roughness"].default_value = s["rough"]
        m.use_backface_culling = bool(s.get("cull"))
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
        if s.get("vcol"):  # base colour (or texture) x the colour attribute: the glTF exporter writes it as COLOR_0
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
            mix.inputs[0].default_value = 1.0
            src = b.inputs["Base Color"].links[0].from_socket if b.inputs["Base Color"].is_linked else None
            if src is not None:
                nt.links.new(src, mix.inputs[6])
            else:
                mix.inputs[6].default_value = (*s["color"], 1)
            ca = nt.nodes.new("ShaderNodeVertexColor")
            ca.layer_name = VCOL
            nt.links.new(ca.outputs["Color"], mix.inputs[7])
            nt.links.new(mix.outputs[2], b.inputs["Base Color"])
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


def weld(bm, verts):
    """Joins boxes laid side by side (a wall or slab cut into blocks) into one closed mesh: the faces two boxes
    share are removed and the corners merged, so no seam, crack or flicker shows where they meet. Lay the boxes on
    one grid (every block cut at every cut line), so no box's corner falls along another's edge."""
    faces = {f for v in verts for f in v.link_faces}
    at = {}
    for f in faces:  # faces two blocks share sit at the same centre
        at.setdefault(tuple(round(c, 5) for c in f.calc_center_median()), []).append(f)
    bmesh.ops.delete(bm, geom=[f for fs in at.values() if len(fs) > 1 for f in fs], context="FACES_ONLY")
    bmesh.ops.remove_doubles(bm, verts=[v for v in verts if v.is_valid], dist=1e-5)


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


def ring_pts(rx_, ry_, z, n=24, p=2.0, cx=0.0, cy=0.0):
    """Points of a superellipse ring in the XY plane at height z (p=2 ellipse, larger p squarer corners)."""
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        c, s_ = math.cos(a), math.sin(a)
        out.append(Vector((cx + rx_ * math.copysign(abs(c) ** (2 / p), c), cy + ry_ * math.copysign(abs(s_) ** (2 / p), s_), z)))
    return out


def loft(bm, rings, m, cap_start=True, cap_end=True):
    """Skin consecutive closed rings (lists of points, same count, same winding) into a surface.
    Rings go upward with counter-clockwise winding (seen from above) for outward normals."""
    vr = [[bm.verts.new(p) for p in r] for r in rings]
    n = len(rings[0])
    faces = []
    for a, b in zip(vr, vr[1:]):
        for i in range(n):
            faces.append(bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i])))
    if cap_start:
        faces.append(bm.faces.new(list(reversed(vr[0]))))
    if cap_end:
        faces.append(bm.faces.new(vr[-1]))
    for f in faces:
        f.material_index = _M[m]
    return [v for r in vr for v in r]


def lathe(bm, profile, center, m, segs=24, cap_start=True, cap_end=True, squash=(1, 1)):
    """Solid of revolution about Z: profile is [(radius, z), ...] from bottom to top."""
    cx, cy, cz = center
    rings = [ring_pts(r * squash[0], r * squash[1], cz + z, segs, 2.0, cx, cy) for r, z in profile]
    return loft(bm, rings, m, cap_start, cap_end)


def drop_faces(bm, direction, min_dot=0.5, verts=None):
    """Deletes faces facing `direction` (e.g. (0, 0, 1) = up): cutaway sections show their inside."""
    d = Vector(direction).normalized()
    pool = {f for v in verts for f in v.link_faces} if verts is not None else set(bm.faces)
    bm.normal_update()
    dead = [f for f in pool if f.normal.dot(d) > min_dot]
    bmesh.ops.delete(bm, geom=dead, context="FACES")


# --------------------------------------------------------------------------- three.js-axes helpers
# Parts laid out by a place (a room, a street) are written in three.js axes (x right, y up, z toward the viewer =
# the part's front), so their numbers read the same as the place data, ports and surfaces. V() turns a point into
# Blender's Z-up axes; the capitalised helpers wrap the ones above in those axes.
def V(p):
    """three.js (x, y up, z front) to Blender (x, -z, y)."""
    return Vector((p[0], -p[2], p[1]))


def B(bm, xs, ys, zs, m, rot=None):
    """Axis-aligned box spanning the given ranges (any order)."""
    (x0, x1), (y0, y1), (z0, z1) = sorted(xs), sorted(ys), sorted(zs)
    return box(bm, (x1 - x0, z1 - z0, y1 - y0), V(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)), m, rot)


def Bc(bm, size, c, m, yaw=0.0, tilt=0.0, roll=0.0):
    """Box of size (w, h, d) centred at c, turned yaw degrees about Y, then tilted about its own X, rolled about Z."""
    rot = rz(yaw) @ Matrix.Rotation(math.radians(tilt), 3, "X") @ Matrix.Rotation(math.radians(roll), 3, "Y")
    return box(bm, (size[0], size[2], size[1]), V(c), m, rot)


def R(bm, a, b, r, m, segs=8):
    return rod(bm, V(a), V(b), r, m, segs)


def Cy(bm, r, h, base, m, segs=16, r2=None):
    """Upright cylinder (or cone) standing on base."""
    return cyl(bm, r, h, V((base[0], base[1] + h / 2, base[2])), m, segs=segs, r2=r2)


def Cx(bm, r, length, c, m, segs=12):
    return cyl(bm, r, length, V(c), m, axis="X", segs=segs)


def Cz(bm, r, length, c, m, segs=12):
    return cyl(bm, r, length, V(c), m, axis="Y", segs=segs)


def Tube(bm, pts, r, m, segs=8):
    path_tube(bm, [V(p) for p in pts], r, m, segs=segs)


def Lathe(bm, profile, base, m, segs=20, cap_start=True, cap_end=True, squash=(1, 1)):
    """Solid of revolution about the vertical through base: profile [(radius, height), ...] bottom to top."""
    return lathe(bm, profile, V(base), m, segs=segs, cap_start=cap_start, cap_end=cap_end, squash=squash)


def Ring(bm, radius, t, c, m, axis="y", segs=24):
    ring(bm, radius, t, V(c), m, axis={"y": "Z", "z": "Y", "x": "X"}[axis], segs=segs, tube_segs=6)


def Lump(bm, r, c, m, squash=(1, 1, 1), rough=0.18, seed=0, subdiv=2):
    return lump(bm, r, V(c), m, squash=(squash[0], squash[2], squash[1]), rough=rough, seed=seed, subdiv=subdiv)


GLYPH_STROKES = [((0, 4), (2, 4)), ((0, 2), (2, 2)), ((0, 0), (2, 0)), ((0, 0), (0, 4)), ((2, 0), (2, 4)),
                 ((1, 0), (1, 4)), ((0, 2), (0, 4)), ((2, 0), (2, 2)), ((0, 0), (0, 2)), ((2, 2), (2, 4)),
                 ((0, 4), (2, 2)), ((0, 0), (2, 2)), ((1, 2), (2, 4))]


def glyphs(bm, count, origin, cell, m, seed, depth=0.006, vertical=False, yaw=0.0):
    """Made-up characters (no real text or brands): strokes on a 3 x 5 grid, facing +z (turned by yaw about Y
    around origin). origin = (left x, bottom y, face z); vertical stacks them downward."""
    rng = random.Random(seed)
    t = cell * 0.35
    Y = rz(yaw)
    o = Vector(origin)
    for g in range(count):
        ox = (0 if vertical else g * cell * 3)
        oy = -(g * cell * 5.5 if vertical else 0)
        picks = rng.sample(GLYPH_STROKES, rng.randint(3, 5))
        if not any(a[0] == b[0] for a, b in picks):
            picks.append(((1, 0), (1, 4)))
        for (x0, y0), (x1, y1) in picks:
            a = (ox + x0 * cell, oy + y0 * cell)
            b = (ox + x1 * cell, oy + y1 * cell)
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            local = Vector(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0))
            box(bm, (length + t, depth, t), V(o) + Y @ V(local), m, rot=Y @ Matrix.Rotation(-math.radians(ang), 3, "Y"))


# --------------------------------------------------------------------------- instances
# A builder may also set `builder.instances` while it runs: small meshes (a tree's few leaf shapes) that each appear
# many times. The part's file stores each once, with a place, turn, size and tint per copy (glTF
# EXT_mesh_gpu_instancing), instead of every copy as plain geometry. One entry per mesh:
#   {"name": "leaf_plane_0", "build": fn(bm) making the mesh in its own frame (like a builder),
#    "copies": [(at, x_axis, y_axis, z_axis, size, (r, g, b)), ...]}   (Blender axes; the copy's axes unit and square)
# The tint multiplies the mesh's own colour attribute, so its materials must be vcol ones.
_SETS = {}  # part object name -> its built instance sets, until run() has written and pictured the part


def _instance_set(pid, g, mats):
    import numpy as np
    ob = build_part(f"{pid}.{g['name']}", g["build"], mats, bevel=0, uv="own")
    c = g["copies"]
    return {"ob": ob, "at": np.array([k[0] for k in c], float).reshape(-1, 3),
            "axes": np.array([k[1:4] for k in c], float).reshape(-1, 3, 3).transpose(0, 2, 1),  # columns x, y, z
            "size": np.array([k[4] for k in c], float), "tint": np.array([k[5] for k in c], float).reshape(-1, 3),
            "verts": np.array([v.co[:] for v in ob.data.vertices], float).reshape(-1, 3)}


def _copies(s):
    """Every vertex of every copy of an instance set, in the part's frame: (copies, vertices, 3)."""
    import numpy as np
    return s["at"][:, None, :] + s["size"][:, None, None] * np.einsum("nij,mj->nmi", s["axes"], s["verts"])


def _extent(points, sets):
    import numpy as np
    pts = [np.array(points, float).reshape(-1, 3)] + [_copies(s).reshape(-1, 3) for s in sets]
    pts = np.vstack(pts)
    return Vector(pts.min(0)), Vector(pts.max(0))


def _write_instances(path, sets):
    """Adds the copies to an exported .gltf: each instance mesh's node gets EXT_mesh_gpu_instancing (translation,
    rotation, scale and _COLOR_0 per copy, appended to the part's .bin). The extension has no fallback, so it is
    marked required (Khronos EXT_mesh_gpu_instancing README); the viewer's scene export writes copies out as plain
    geometry for tools without it (Unreal's glTF importer)."""
    import numpy as np
    with open(path) as f:
        g = json.load(f)
    bin_path = os.path.join(os.path.dirname(path), g["buffers"][0]["uri"])
    with open(bin_path, "rb") as f:
        blob = bytearray(f.read())

    def put(arr, kind):
        blob.extend(b"\0" * (-len(blob) % 4))
        a = np.ascontiguousarray(arr, dtype="<f4")
        g["bufferViews"].append({"buffer": 0, "byteLength": a.nbytes, "byteOffset": len(blob)})
        blob.extend(a.tobytes())
        g["accessors"].append({"bufferView": len(g["bufferViews"]) - 1, "componentType": 5126, "count": len(a),
                               "type": kind})
        return len(g["accessors"]) - 1
    C = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])   # Blender (Z up) to glTF (Y up): (x, y, z) -> (x, z, -y)
    nodes = {n.get("name"): n for n in g["nodes"]}
    for s in sets:
        R = np.einsum("ij,njk,lk->nil", C, s["axes"], C)
        q = [Matrix(r.tolist()).to_quaternion() for r in R]
        attrs = {"TRANSLATION": put(s["at"] @ C.T, "VEC3"),
                 "ROTATION": put([(k.x, k.y, k.z, k.w) for k in q], "VEC4"),
                 "SCALE": put(np.repeat(s["size"][:, None], 3, axis=1), "VEC3"),
                 "_COLOR_0": put(s["tint"], "VEC3")}
        nodes[s["ob"].name].setdefault("extensions", {})["EXT_mesh_gpu_instancing"] = {"attributes": attrs}
    for k in ("extensionsUsed", "extensionsRequired"):
        if "EXT_mesh_gpu_instancing" not in g.setdefault(k, []):
            g[k].append("EXT_mesh_gpu_instancing")
    g["buffers"][0]["byteLength"] = len(blob)
    with open(bin_path, "wb") as f:
        f.write(blob)
    with open(path, "w") as f:
        json.dump(g, f, indent="\t", separators=(",", ":"))


def _merged(name, sets, mats):
    """Every copy of a part's instance sets as one plain mesh object, tinted (for the part's thumbnail)."""
    import numpy as np
    verts, faces, mi, cols = [], [], [], []
    base = 0
    for s in sets:
        tm = s["ob"].data
        n, m = len(s["at"]), len(tm.vertices)
        verts.append(_copies(s).reshape(-1, 3))
        polys = [tuple(p.vertices) for p in tm.polygons]
        faces += [tuple(base + k * m + i for i in p) for k in range(n) for p in polys]
        mi += [p.material_index for p in tm.polygons] * n
        own = np.ones((m, 4))
        if VCOL in tm.color_attributes:
            tm.color_attributes[VCOL].data.foreach_get("color", own.reshape(-1))
        c = own[None, :, :].repeat(n, 0)
        c[:, :, :3] *= s["tint"][:, None, :]
        cols.append(c.reshape(-1, 4))
        base += n * m
    me = bpy.data.meshes.new(name)
    me.from_pydata(np.vstack(verts).tolist(), [], faces)
    for m_ in mats.values():
        me.materials.append(m_)
    me.polygons.foreach_set("material_index", mi)
    ca = me.color_attributes.new(VCOL, "FLOAT_COLOR", "POINT")
    ca.data.foreach_set("color", np.vstack(cols).reshape(-1))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _remove(ob):
    me = ob.data
    bpy.data.objects.remove(ob)
    bpy.data.meshes.remove(me)


# --------------------------------------------------------------------------- build / export
def build_part(pid, builder, mats, bevel=0.008, uv="smart", recenter=False, cube=2.0, crease=None):
    bm = bmesh.new()
    builder(bm)
    sets = [_instance_set(pid, g, mats) for g in getattr(builder, "instances", None) or []]
    shift = Vector()
    if recenter and sets:  # pivot = bottom centre of whatever the builder made, every copy of its instances too
        lo, hi = _extent([v.co[:] for v in bm.verts], sets)
        shift = Vector((-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z))
        bmesh.ops.translate(bm, vec=shift, verts=bm.verts)
        for s in sets:
            s["at"] = s["at"] + shift[:]
    elif recenter:  # pivot = bottom centre of whatever the builder made
        lo = Vector((min(v.co[i] for v in bm.verts) for i in range(3)))
        hi = Vector((max(v.co[i] for v in bm.verts) for i in range(3)))
        shift = Vector((-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z))
        bmesh.ops.translate(bm, vec=shift, verts=bm.verts)
    me = bpy.data.meshes.new(pid)
    bm.to_mesh(me)
    bm.free()
    for m in mats.values():
        me.materials.append(m)
    ob = bpy.data.objects.new(pid, me)
    ob["pivot_at"] = (-shift.x, -shift.z, shift.y)  # where the pivot sat in the builder's frame, three.js axes
    bpy.context.scene.collection.objects.link(ob)
    if sets:
        _SETS[ob.name] = sets
    for p in me.polygons:
        p.use_smooth = True
    if "cn" in me.attributes:  # per-vertex normals a builder set (layer "cn"): crisp faces, softly shaded bevels
        me.normals_split_custom_set_from_vertices([tuple(d.vector) for d in me.attributes["cn"].data])
        me.attributes.remove(me.attributes["cn"])
    elif crease and not bevel:  # nothing to harden the normals: faces meeting at more than `crease` degrees stay
        me.set_sharp_from_angle(angle=math.radians(crease))  # flat (a box's faces), gentler curves stay smooth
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
        bpy.ops.uv.cube_project(cube_size=1.0 if _TILE else cube, correct_aspect=False, scale_to_bounds=False)
    else:
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")
    if uv == "cube" and _TILE:  # projected at 1 repeat per metre: scale each face to its material's tile size
        data = ob.data.uv_layers.active.data
        for poly in ob.data.polygons:
            k = 1.0 / _TILE.get(poly.material_index, cube)
            for li in poly.loop_indices:
                data[li].uv = data[li].uv * k
    return ob


def tri_count(ob):
    ob.data.calc_loop_triangles()
    return len(ob.data.loop_triangles)


def export_part(ob, out, pid, fmt="glb", image_format="AUTO", sets=()):
    """Writes one part. "glb" is a single self-contained file. "gltf" writes <pid>.gltf + <pid>.bin and puts
    images in a shared textures/ folder, so a textured kit stores each texture once instead of once per part.
    sets: the part's instance sets (see builder.instances), written as instanced nodes ("gltf" only).
    Returns the file name."""
    keep = {ob} | {s["ob"] for s in sets}
    for o in bpy.context.scene.objects:
        o.select_set(o in keep)
    name = f"{pid}.{fmt}"
    kw = dict(export_format="GLB") if fmt == "glb" else dict(export_format="GLTF_SEPARATE", export_texture_dir="textures")
    bpy.ops.export_scene.gltf(filepath=os.path.join(out, name), use_selection=True, export_yup=True,
                              export_apply=True, export_materials="EXPORT", export_image_format=image_format, **kw)
    if sets:
        assert fmt == "gltf", "instances are written into .gltf parts only"
        _write_instances(os.path.join(out, name), sets)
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
    """Pictures one object, or a list of them together."""
    obs = ob if isinstance(ob, list) else [ob]
    for o in bpy.context.scene.objects:
        if o.type == "MESH":
            o.hide_render = o not in obs
    bb = [o.matrix_world @ Vector(c) for o in obs for c in o.bound_box]
    lo = Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb)))
    hi = Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb)))
    center, radius = (lo + hi) / 2, (hi - lo).length / 2
    direction = Vector((0.75, -1.25, 0.7)).normalized()
    dist = radius / math.sin(cam.data.angle / 2)
    cam.location = center + direction * dist
    cam.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    shrink_png(path)


def shrink_png(path):
    """Rewrites a thumbnail as a 256-colour PNG with its alpha: about an eighth of the size, no visible change."""
    from PIL import Image
    Image.open(path).quantize(colors=256, method=Image.Quantize.FASTOCTREE).save(path)


def run(kit_id, label, materials, parts, extra=None, bevel=0.008, uv="smart", fmt="glb", recenter=False,
        image_format="AUTO", crease=None):
    """Builds every part to site/kit/<kit_id>/ (one file each, see export_part; thumbnails; kit.json).
    image_format "JPEG" keeps the exporter's packed metallic-roughness maps small (AUTO writes them as PNG).
    crease (degrees): on parts built without a bevel, edges sharper than this shade flat. Without it every face is
    smooth-shaded, so a box's normals lean toward its corners and big flat faces shade unevenly."""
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
    vary = {f"{kit_id}_{k}": s["vary"] for k, s in materials.items() if s.get("vary")}
    if vary:  # materials whose repeats the viewer breaks up: "<kit>_<name>": "blend" or "turn"
        manifest["vary"] = vary
    for spec in parts:
        pid, plabel, cat, fn = spec[:4]
        opts = spec[4] if len(spec) > 4 else {}
        if args.only and pid not in args.only:
            continue
        ob = build_part(pid, fn, mats, bevel=opts.get("bevel", bevel), uv=opts.get("uv", uv),
                        recenter=opts.get("recenter", recenter), cube=opts.get("cube", 2.0),
                        crease=opts.get("crease", crease))
        sets = _SETS.pop(ob.name, [])
        file = export_part(ob, args.out, pid, fmt, image_format, sets)
        if sets:  # the part's size and triangles count every copy
            lo, hi = _extent([v.co[:] for v in ob.data.vertices], sets)
            d = hi - lo
        else:
            d = ob.dimensions
        entry = {"id": pid, "label": plabel, "category": cat, "file": file, "thumb": f"thumbs/{pid}.png",
                 "size": [round(d.x, 3), round(d.z, 3), round(d.y, 3)],  # three.js axes (Y up), metres
                 "tris": tri_count(ob) + sum(tri_count(s["ob"]) * len(s["at"]) for s in sets),
                 **opts.get("manifest", {})}   # e.g. the terrain's "volume"
        if sets:
            entry["instances"] = {"meshes": len(sets), "copies": sum(len(s["at"]) for s in sets)}
        pa = list(ob["pivot_at"])
        if opts.get("place_frame"):  # authored in a place's frame (room shells, service runs): it sits at pivot_at
            entry["pivot_at"] = [round(v, 4) for v in pa]
        elif abs(pa[0]) > 0.02 or abs(pa[2]) > 0.02 or opts.get("keep_origin"):  # the builder's origin (a pole's foot,
            entry["origin"] = [round(-v, 4) for v in pa]                       # an opening's middle), from the pivot
        meta = json.loads(json.dumps(opts.get("meta", {})))
        # ports [x, y, z] and surfaces [x0, x1, z0, z1, y] are written in the builder's frame (three.js axes):
        # move them to the part's pivot
        for name, v in meta.get("ports", {}).items():
            meta["ports"][name] = [round(v[0] - pa[0], 4), round(v[1] - pa[1], 4), round(v[2] - pa[2], 4)]
        for name, v in meta.get("surfaces", {}).items():
            meta["surfaces"][name] = [round(v[0] - pa[0], 4), round(v[1] - pa[0], 4), round(v[2] - pa[2], 4),
                                      round(v[3] - pa[2], 4), round(v[4] - pa[1], 4)]
        if opts.get("mount_auto"):  # wall-hung parts are modelled at their installed height: that's the mount
            meta["mount"] = round(pa[1], 4)
        entry.update(meta)
        if cam:
            shown = [ob] + ([_merged(pid + ".copies", sets, mats)] if sets else [])
            render_thumb(shown, cam, os.path.join(args.out, "thumbs", pid + ".png"))
            for o in shown[1:]:
                _remove(o)
        for s in sets:
            _remove(s["ob"])
        manifest["parts"].append(entry)
        ob.hide_render = True
        print(f"built {pid}: {entry['tris']} tris, size {entry['size']}", flush=True)

    if not args.only:
        with open(os.path.join(args.out, "kit.json"), "w") as f:
            json.dump(manifest, f, indent=2)
