"""Freeze evaluated product surfaces into an independently editable layered study."""

import json
import sys
from math import cos, sin
from math import radians as rad
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

assert bpy.app.background and bpy.data.filepath
args = json.loads(Path(sys.argv[-1]).read_text(encoding="utf-8"))
dest = Path(args["out"])
target_file = dest / "layers.blend"
assert not target_file.exists() and Path(bpy.data.filepath).name == "source.blend"
dest.mkdir(exist_ok=True, parents=True)
bpy.context.preferences.filepaths.file_preview_type = "NONE"
sc = bpy.context.scene
config = args["config"]
title = args["title"]
detail_notes = config.get("notes", "分层沿各部件的展示路径展开。请检查相互遮挡、比例和间距。")
if bpy.data.libraries or any(
    im.source == "FILE" and im.filepath and not im.packed_file for im in bpy.data.images
):
    raise ValueError("请将工程中的外部数据本地化并打包后重新登记")
sc.frame_set(config.get("frame", 1))
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
snapshots = []
seen = set()
for idx, layer in enumerate(config["groups"]):
    group_items = []
    for ident in layer["parts"]:
        collection = bpy.data.collections.get(ident)
        ob = sc.objects.get(ident)
        if collection:
            members = list(collection.all_objects)
        elif ob:
            members = [ob, *ob.children_recursive]
        else:
            raise ValueError("部件不存在 " + ident)
        for obj in members:
            if (
                obj.type not in {"MESH", "CURVE", "FONT", "SURFACE"}
                or obj.hide_render
                or obj.name in seen
            ):
                continue
            seen.add(obj.name)
            ev = obj.evaluated_get(dg)
            mesh = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)
            if not mesh.polygons:
                continue
            mesh.transform(ev.matrix_world)
            mesh.update()
            group_items.append((obj.name, mesh))
    if not group_items:
        raise ValueError("无可拆解表面 " + layer["name"])
    snapshots.append(group_items)
# Work only in the isolated background process. Save to a new file below.
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)
for collection in list(bpy.data.collections):
    bpy.data.collections.remove(collection)
for text_block in list(bpy.data.texts):
    bpy.data.texts.remove(text_block)
for material in bpy.data.materials:
    material.animation_data_clear()
    if material.node_tree:
        material.node_tree.animation_data_clear()
sc.animation_data_clear()
sc.world = bpy.data.worlds.new("Neutral")
sc.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.12, 0.16, 0.22, 1)
sc.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.48
sc.render.engine = "CYCLES"
sc.render.fps_base = 1
sc.render.film_transparent = False
sc.render.pixel_aspect_x = sc.render.pixel_aspect_y = 1
sc.render.use_border = False
sc.render.use_motion_blur = False
sc.cycles.use_denoising = True
sc.cycles.max_bounces = 5
sc.timeline_markers.clear()
sc.frame_start = 1
sc.frame_end = 96
sc.render.fps = 24
sc.render.filepath = "//output/layer_"
sc.name = "ASSEMBLY  /  " + title
sc.render.resolution_x = 4096
sc.render.resolution_y = 3072
sc.render.resolution_percentage = 100
sc.cycles.samples = 96
sc.cycles.use_adaptive_sampling = True
sc.cycles.adaptive_threshold = 0.008
sc.render.use_file_extension = True
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGB"
sc.render.image_settings.color_depth = "8"
sc.render.use_compositing = False
sc.render.use_sequencer = False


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


roots = {}
shifts = {}
stats = {"config": config}
col = group("Layers")
for i, (items, layer) in enumerate(zip(snapshots, config["groups"])):
    root = put(bpy.data.objects.new("Root", None), f"{i + 1:02}  /  {layer['name']}")
    root.empty_display_size = 0.08
    roots[i] = root
    for name, mesh in items:
        put(bpy.data.objects.new(name, mesh), "M · " + name, root)
    shifts[i] = Vector((0, 0, 0))


def locate_compositions():
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    points = []
    offsets = []
    for index, root in roots.items():
        for o in root.children_recursive:
            if o.type not in ("FONT", "MESH", "CURVE", "SURFACE") or o.hide_render:
                continue
            ev = o.evaluated_get(deps)
            for c in ev.bound_box:
                points.append(tuple(ev.matrix_world @ Vector(c)))
                offsets.append(tuple(shifts[index]))
    return np.asarray(points), np.asarray(offsets)


def camera_for_view(kind):
    cam = bpy.data.cameras.new(kind)
    ob = put(bpy.data.objects.new(kind, cam), kind)
    cam.clip_start = max(0.00001, span * 0.0001)
    cam.clip_end = max(100.0, span * 40)
    cam.dof.use_dof = False
    return ob


def frame_all(yaw0, yaw1, elev0, elev1, light_size):
    global col
    col = group("00  ·  Camera and fill")
    points, offsets = locate_compositions()

    def pose(t):
        return points + t * offsets

    assert np.isfinite(points).all() and points.size
    b = camera_for_view("Assembly camera")
    b.rotation_mode = "QUATERNION"
    b.data.type = "ORTHO"
    sc.camera = b
    poses = []
    for n in range(96):
        x = n / 95
        t = x * x * (3 - 2 * x)
        yaw = rad(yaw0 * (1 - x) + yaw1 * x)
        el = rad(elev0 * (1 - t) + elev1 * t)
        direction = Vector((sin(yaw) * cos(el), -cos(yaw) * cos(el), sin(el)))
        ori = (-direction).to_track_quat("-Z", "Y")
        xyz = pose(t) @ np.array(ori.to_matrix())
        lo = xyz.min(axis=0)
        hi = xyz.max(axis=0)
        center = (lo + hi) * 0.5
        width = max((hi - lo)[0], (hi - lo)[1] * 4 / 3)
        poses.append((ori, direction, center, width, t))
    # Smooth the camera target across changes of the projected silhouette.
    framing = np.array([[*pose[2], pose[3]] for pose in poses])
    smooth = np.pad(framing, ((7, 7), (0, 0)), mode="edge")
    min_margin = 1
    for n, (ori, direction, mid, width, t) in enumerate(poses):
        for idx, vec in shifts.items():
            if vec.length > 0:
                roots[idx].location = vec * t
                roots[idx].keyframe_insert(data_path="location", frame=n + 1)
        target = smooth[n : n + 15].mean(axis=0)
        extent = np.abs(pose(t) @ np.array(ori.to_matrix()) - target[:3]).max(axis=0)
        scale = max(target[3] * 1.14, max(extent[0], extent[1] * 4 / 3) * 2.22)
        b.location = ori @ Vector(target[:3]) + direction * light_size * 5
        b.rotation_quaternion = ori
        b.data.ortho_scale = scale
        b.keyframe_insert(data_path="location", frame=n + 1)
        b.keyframe_insert(data_path="rotation_quaternion", frame=n + 1)
        b.data.keyframe_insert(data_path="ortho_scale", frame=n + 1)
        diff = pose(t) @ np.array(ori.to_matrix()) - target[:3]
        min_margin = min(
            min_margin, 0.5 - max(abs(diff[:, 0]).max(), abs(diff[:, 1]).max() * 4 / 3) / scale
        )
    print("FRAMING", min_margin, flush=True)
    assert min_margin > 0.033, min_margin
    stats["minimum_design_margin"] = min_margin
    stats["layers"] = {
        str(i): dict(
            name=r.name,
            offset=list(shifts[i]),
            surfaces=len(
                [q for q in r.children_recursive if q.type in ("FONT", "CURVE", "MESH", "SURFACE")]
            ),
        )
        for i, r in roots.items()
    }
    stats["surfaces"] = sum(p["surfaces"] for p in stats["layers"].values())
    for name, vec, energy, color in [
        ("Key", (-1.3, -1.25, 1.7), 64, (1, 0.86, 0.72)),
        ("Rim", (-0.2, 1.4, 0.9), 50, (0.84, 0.93, 1)),
        ("Fill", (1.5, -1, 0.65), 28, (0.62, 0.78, 1)),
        ("Edge", (0.5, 0.8, 1.65), 24, (1, 1, 1)),
    ]:
        light(
            name,
            focus + Vector(vec) * light_size,
            focus,
            light_size**2 * energy,
            1.1 * light_size,
            color,
        )
    sc.timeline_markers.new("01   /   ASSEMBLED", frame=1)
    sc.timeline_markers.new("02   /   SEPARATION", frame=48)
    sc.timeline_markers.new("03   /   LAYERS", frame=96)


def detail_view(location, target, lens=64):
    o = camera_for_view("Macro camera")
    o.data.lens = lens
    o.location = location
    o.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    o.data.dof.use_dof = True
    o.data.dof.focus_distance = (Vector(target) - Vector(location)).length
    o.data.dof.aperture_fstop = 13
    o["focus"] = list(target)


base_points, _ = locate_compositions()
base_size = np.ptp(base_points, axis=0)
for i, layer in enumerate(config["groups"]):
    height = max(base_size[2] * 0.66, base_size.max() * 0.23)
    shifts[i] = Vector(layer.get("offset", [0, 0, i * height]))
points, offsets = locate_compositions()
bounds = np.vstack([points, points + offsets])
span = max(0.01, float(np.linalg.norm(np.ptp(bounds, axis=0))))
focus = Vector((bounds.min(0) + bounds.max(0)) * 0.5)
frame_all(*config.get("angles", [20, 36, 24, 19]), span)
sc.frame_set(96)
region = roots[config.get("detail", len(roots) - 1)]
corners = np.array(
    [tuple(obj.matrix_world @ Vector(c)) for obj in region.children for c in obj.bound_box]
)
at = Vector((corners.min(0) + corners.max(0)) * 0.5)
distance = max(float(np.linalg.norm(np.ptp(corners, axis=0))) * 2.1, span * 0.08)
detail_view(at + Vector((0.46, -0.8, 0.43)).normalized() * distance, at, 55)
sc.frame_set(96)
for area in bpy.context.screen.areas if bpy.context.screen else []:
    if area.type == "VIEW_3D":
        area.spaces.active.region_3d.view_perspective = "CAMERA"
        area.spaces.active.overlay.show_overlays = False
doc = bpy.data.texts.new("00 · 使用说明")
doc.write(
    "分层观察  /  "
    + title
    + "\n\n第 1 帧为装配状态，第 96 帧为展开状态。拖动时间轴查看变化。\n相机 Assembly camera 为全景，Macro camera 是第 96 帧的局部检查机位。\n\n"
)
for k, entry in stats["layers"].items():
    doc.write(entry["name"] + "   /   " + str(entry["surfaces"]) + " 个几何对象\n")
doc.write(
    "\n" + detail_notes + "\n独立说明性副本。运动是展示路径，不表示装配操作顺序或实物结构已验证。\n"
)
stats["title"] = title
stats["notes"] = detail_notes
stats["source_sha256"] = args["source_sha256"]
stats["project"] = args["project"]
stats["frame_count"] = 96
stats["fps"] = 24
stats["blender"] = bpy.app.version_string
(dest / "parts.json").write_text(
    json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
)
bpy.ops.wm.save_as_mainfile(filepath=str(target_file), compress=True)
print("LAYERS SAVED", target_file, flush=True)
