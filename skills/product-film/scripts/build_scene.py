"""Create an editable Cycles scene from a validated, non-executable JSON recipe."""

import json
import sys
from math import cos, pi, sin
from math import radians as rad
from pathlib import Path

import bpy
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1 :]
recipe_file, spec, destination = args
recipe = json.loads(Path(recipe_file).read_text(encoding="utf-8-sig"))
if not bpy.app.background or bpy.data.filepath or Path(destination).exists():
    raise RuntimeError("Use a new destination and --background --factory-startup")
project = json.loads(Path(spec).read_text(encoding="utf-8"))
brief, shots, model = project["brief"], project["shots"], project["model"]
amount = project["motion"]["amount"]
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.unit_settings.system = "METRIC"
sc.unit_settings.scale_length = recipe.get("scale", 1.0)
sc.name = brief["name"]
sc.render.engine = "CYCLES"
sc.render.resolution_x, sc.render.resolution_y = brief["width"], brief["height"]
sc.render.resolution_percentage = 100
sc.render.fps = brief["fps"]
sc.frame_start = 1
ends = []
for s in shots:
    ends.append((ends[-1] if ends else 0) + s["frames"])
last = ends[-1]
sc.frame_end = last
sc.cycles.samples = 48
sc.cycles.max_bounces = 5
sc.cycles.diffuse_bounces = 2
sc.cycles.glossy_bounces = 3
sc.cycles.use_denoising = True
if hasattr(bpy.context.preferences.filepaths, "file_preview_type"):
    bpy.context.preferences.filepaths.file_preview_type = "NONE"
sc.render.filepath = "//output/frame_"
sc.world = bpy.data.worlds.new("Ambient")
sc.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.18, 0.25, 0.36, 1)
sc.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.28
sc.view_settings.look = "AgX - Medium High Contrast"
sc.view_settings.exposure = -0.28


def group(name):
    c = bpy.data.collections.new(name)
    sc.collection.children.link(c)
    return c


def put(o, name, p=None):
    o.name = name
    o.parent = p
    for c in list(o.users_collection):
        c.objects.unlink(o)
    col.objects.link(o)
    return o


def color(h):
    vals = [int(h[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in vals) + (1,)


def mat(name, h, metal=0, rough=0.4, grain=False):
    m = bpy.data.materials.new(name)
    m.diffuse_color = color(h)
    tree = m.node_tree
    bs = tree.nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value = color(h)
    bs.inputs["Roughness"].default_value = rough
    bs.inputs["Metallic"].default_value = metal
    if grain:
        noise = tree.nodes.new("ShaderNodeTexNoise")
        noise.location = (-640, -200)
        noise.inputs["Scale"].default_value = 180
        noise.inputs["Detail"].default_value = 2
        bump = tree.nodes.new("ShaderNodeBump")
        bump.location = (-350, -180)
        bump.inputs["Strength"].default_value = 0.16
        bump.inputs["Distance"].default_value = 0.0014
        tree.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        tree.links.new(bump.outputs["Normal"], bs.inputs["Normal"])
    return m


def empty(name, xyz, p=None):
    o = bpy.data.objects.new(name, None)
    o.empty_display_type = "PLAIN_AXES"
    o.empty_display_size = 0.22
    o.location = xyz
    return put(o, name, p)


def finish(o, name, m, b, p=None):
    put(o, name, p)
    o.data.materials.append(m)
    for f in o.data.polygons:
        f.use_smooth = True
    if b:
        bev = o.modifiers.new("Edge radius", "BEVEL")
        bev.width = b
        bev.segments = 5
        bev.harden_normals = True
        o.modifiers.new("Surface normals", "WEIGHTED_NORMAL")
    return o


X = (0, pi / 2, 0)
Y = (pi / 2, 0, 0)
Z = (0, 0, 0)


def cyl(name, xyz, r, d, m, b=0.01, p=None, axis=Z, segments=96):
    n = segments
    v = [
        (r * cos(2 * pi * i / n), r * sin(2 * pi * i / n), z) for z in (-d / 2, d / 2) for i in range(n)
    ]
    f = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    f.extend([tuple(reversed(range(n))), tuple(range(n, 2 * n))])
    o = mesh(name, v, f, m, b, p)
    o.location = xyz
    o.rotation_euler = axis
    if not b:
        o.data.polygons[-1].use_smooth = False
        o.data.polygons[-2].use_smooth = False
    return o


def ring(name, xyz, r, t, m, p=None, axis=Z):
    v = []
    f = []
    N = 96
    M = 12
    for i in range(N):
        a = i * pi * 2 / N
        for j in range(M):
            b = j * pi * 2 / M
            v.append(((r + t * cos(b)) * cos(a), (r + t * cos(b)) * sin(a), t * sin(b)))
            ii = (i + 1) % N
            jj = (j + 1) % M
            f.append((i * M + j, ii * M + j, ii * M + jj, i * M + jj))
    o = mesh(name, v, f, m, 0, p)
    o.location = xyz
    o.rotation_euler = axis
    return o


def box(name, xyz, size, m, b, p=None, angle=0):
    x, y, z = [s / 2 for s in size]
    v = [(u, v, t) for t in (-z, z) for u, v in [(-x, -y), (x, -y), (x, y), (-x, y)]]
    f = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    o = mesh(name, v, f, m, b, p)
    o.location = xyz
    o.rotation_euler.z = angle
    return o


def mesh(name, v, f, m, b, p=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(v, [], f)
    me.update()
    return finish(bpy.data.objects.new(name, me), name, m, b, p)


def animate(o, key, values):
    for frame, value in values:
        setattr(o, key, value)
        o.keyframe_insert(data_path=key, frame=frame)


def light(name, xyz, aim, power, size, rgb, shape="DISK", depth=None, p=None):
    d = bpy.data.lights.new(name, "AREA")
    d.energy = power
    d.shape = shape
    d.size = size
    if depth:
        d.size_y = depth
    d.color = rgb
    o = put(bpy.data.objects.new(name, d), name, p)
    o.location = xyz
    o.rotation_euler = (Vector(aim) - Vector(xyz)).to_track_quat("-Z", "Y").to_euler()
    return o


def cam(s, start, end, lens_mm, pos1, pos2, tar1, tar2, aperture):
    label = s["camera"]
    d = bpy.data.cameras.new(label)
    d.lens = lens_mm
    d.dof.use_dof = True
    d.dof.aperture_fstop = aperture
    o = put(bpy.data.objects.new(label, d), label)
    tgt = empty(label + " focus", tar1)
    co = o.constraints.new("TRACK_TO")
    co.target = tgt
    co.track_axis = "TRACK_NEGATIVE_Z"
    co.up_axis = "UP_Y"
    d.dof.focus_object = tgt
    animate(o, "location", [(start, pos1), (end, pos2)])
    animate(tgt, "location", [(start, tar1), (end, tar2)])
    sc.timeline_markers.new(s["id"], frame=start).camera = o
    return o


def text(body, loc, size, m, p=None, rot=Z):
    d = bpy.data.curves.new(body, "FONT")
    d.body = body
    d.align_x = "CENTER"
    d.align_y = "CENTER"
    d.size = size
    d.resolution_u = 5
    d.extrude = 0.0009
    d.materials.append(m)
    o = put(bpy.data.objects.new(body, d), body, p)
    o.rotation_euler = rot
    o.location = loc
    return o


def tube(name, pts, r, m, p=None, cyclic=False, smooth=True):
    d = bpy.data.curves.new(name, "CURVE")
    d.dimensions = "3D"
    d.resolution_u = 12
    d.bevel_depth = r
    d.bevel_resolution = 4
    d.use_fill_caps = True
    spl = d.splines.new("BEZIER" if smooth else "POLY")
    if smooth:
        spl.bezier_points.add(len(pts) - 1)
        for bp, pt in zip(spl.bezier_points, pts):
            bp.co = pt
            bp.handle_left_type = bp.handle_right_type = "AUTO"
    else:
        spl.points.add(len(pts) - 1)
        for bp, pt in zip(spl.points, pts):
            bp.co = (*pt, 1)
    spl.use_cyclic_u = cyclic
    d.materials.append(m)
    return put(bpy.data.objects.new(name, d), name, p)


def rounded(w, h, z, r, n=6):
    for i, (x, y) in enumerate([(1, 1), (-1, 1), (-1, -1), (1, -1)]):
        for j in range(n + 1):
            t = pi * 0.5 * (i + j / n)
            yield (x * (w / 2 - r) + r * cos(t), y * (h / 2 - r) + r * sin(t), z)


def loft(name, loc, rows, m, p=None):
    v = []
    f = []
    for j, row in enumerate(rows):
        pts = list(rounded(*row))
        n = len(pts)
        v.extend(pts)
        if j:
            for i in range(n):
                k = (i + 1) % n
                f.append(((j - 1) * n + i, (j - 1) * n + k, j * n + k, j * n + i))
    f.extend([tuple(reversed(range(n))), tuple(range(len(v) - n, len(v)))])
    o = mesh(name, v, f, m, 0, p)
    o.location = loc
    o.data.polygons[-1].use_smooth = False
    o.data.polygons[-2].use_smooth = False
    return o


def stage(size, h, key=1):
    global col
    col = group("Stage")
    floor = mat("Studio floor", h, 0.14, 0.52, True)
    box("Seamless floor", (0, 0, -0.054), (size * 100, size * 100, 0.108), floor, 0.008)

    def soft(name, xyz, aim, power, span, col, tall):
        return light(
            name,
            Vector(xyz) * size,
            Vector(aim) * size,
            power * size * size * key,
            span * size,
            col,
            "RECTANGLE",
            size * tall,
        )

    soft("Key", (-1.3, -1.2, 1.9), (0, 0, 0.3), 54, 1.6, (1, 0.85, 0.7), 1.3)
    soft("Fill", (1.7, -0.65, 1.6), (0, 0, 0.35), 28, 1.2, (0.65, 0.83, 1), 1.5)
    soft("Rim", (-0.4, 1.25, 1.45), (0, 0, 0.4), 66, 1.4, (0.92, 0.97, 1), 0.38)
    soft("Edge", (1.4, 1.5, 0.82), (0, 0, 0.34), 34, 0.55, (0.46, 0.76, 1), 1.4)
    soft("Wash", (-2, 2.4, 2), (-2, 2.2, 0), 48, 2.2, (0.43, 0.62, 1), 1.8)


def shoot(cuts):
    global col
    col = group("Cameras")
    for i, (lens, from_, to, target, target2, aperture) in enumerate(cuts):
        o = cam(
            shots[i],
            1 if i == 0 else ends[i - 1] + 1,
            ends[i],
            lens,
            from_,
            to,
            target,
            target2,
            aperture,
        )
        if not i:
            sc.camera = o


palette = {p["id"]: p["color"] for p in model["parts"]}


def part(id):
    global col
    col = group(id)
    return empty(id, Z)


def detail_cam(idx, xyz, target, lens=65, fstop=7, frame=1):
    label = "Detail.%02d" % idx
    d = bpy.data.cameras.new(label)
    d.lens = lens
    o = put(bpy.data.objects.new(label, d), label)
    o.location = xyz
    o.rotation_euler = (Vector(target) - Vector(xyz)).to_track_quat("-Z", "Y").to_euler()
    d.dof.use_dof = True
    d.dof.focus_distance = (Vector(target) - Vector(xyz)).length
    d.dof.aperture_fstop = fstop
    o["sample_frame"] = int(frame)
    return o


def build_part(ident, item):
    root = part(ident)
    origin = Vector(item.get("origin", Z))
    root.location = origin
    mats = {}
    for i, shape in enumerate(item["shapes"], 1):
        name = shape.get("name") or f"{ident}.{i:03d}"
        typ = shape["type"]
        props = (
            shape.get("color", palette[ident]),
            shape.get("metal", item.get("metal", 0)),
            shape.get("rough", item.get("rough", 0.38)),
            shape.get("grain", item.get("grain", False)),
        )
        if props not in mats:
            mats[props] = mat(ident + " material", *props)
        m = mats[props]
        pos = shape.get("at", Z)
        edge = shape.get("bevel", 0)
        if typ == "box":
            obj = box(name, pos, shape["size"], m, edge, root)
        elif typ == "cylinder":
            obj = cyl(name, pos, shape["radius"], shape["depth"], m, edge, root)
        elif typ == "ring":
            obj = ring(name, pos, shape["radius"], shape["tube"], m, root)
        elif typ == "loft":
            obj = loft(name, pos, shape["rows"], m, root)
        elif typ == "tube":
            obj = tube(name, shape["points"], shape["radius"], m, root)
            obj.location = pos
        elif typ == "text":
            obj = text(shape["text"], pos, shape["size"], m, root)
            obj.name = name
        elif typ == "sphere":
            bpy.ops.mesh.primitive_uv_sphere_add(
                segments=64, ring_count=32, radius=shape["radius"], location=pos
            )
            obj = finish(bpy.context.object, name, m, 0, root)
        else:
            raise ValueError("未知形体 " + typ)
        obj.rotation_euler = [rad(a) for a in shape.get("rotate", Z)]
    for key in item.get("keys", []):
        frame = 1 + round((last - 1) * key["t"])
        root.location = origin + Vector(key.get("move", Z)) * amount
        root.rotation_euler = [rad(angle * amount) for angle in key.get("rotate", Z)]
        root.keyframe_insert(data_path="location", frame=frame)
        root.keyframe_insert(data_path="rotation_euler", frame=frame)


for ident, item in recipe["parts"].items():
    build_part(ident, item)
stage(recipe.get("span", 4), recipe.get("floor", "#172330"), recipe.get("power", 1))
cuts = []
for shot in shots:
    camera = recipe["cameras"][shot["camera"]]
    cuts.append(
        (
            camera.get("lens", 55),
            camera["from"],
            camera.get("to", camera["from"]),
            camera["target"],
            camera.get("endTarget", camera["target"]),
            camera.get("aperture", 9),
        )
    )
shoot(cuts)
for index, camera in enumerate(recipe.get("details", []), 1):
    obj = detail_cam(
        index,
        camera["from"],
        camera["target"],
        camera.get("lens", 65),
        camera.get("aperture", 7),
        1 + round(camera.get("t", 0) * (last - 1)),
    )
    obj["label"] = camera.get("label", "细节 %02d" % index)

sc.frame_set(1)
for area in bpy.context.screen.areas if bpy.context.screen else []:
    if area.type == "VIEW_3D":
        area.spaces.active.region_3d.view_perspective = "CAMERA"
        area.spaces.active.overlay.show_overlays = False
bpy.context.view_layer.update()
bpy.ops.wm.save_as_mainfile(filepath=str(destination), compress=True)
