"""Read-only scene checks and batch rendering, executed inside background Blender."""

import json
import sys
from pathlib import Path

import bpy

job = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8-sig"))
scene = bpy.context.scene
cfg, shots = job["brief"], job["shots"]
out = Path(job["out"])
out.mkdir(exist_ok=True, parents=True)
issues = []
for part in job["parts"]:
    if part["id"] not in scene.objects and not any(
        c.name == part["id"] for c in scene.collection.children_recursive
    ):
        issues.append("部件缺失 " + part["id"])
for image in bpy.data.images:
    if image.source == "FILE" and not image.packed_file and image.filepath:
        if not Path(bpy.path.abspath(image.filepath, library=image.library)).is_file():
            issues.append("外部图像缺失 " + image.name)
for library in bpy.data.libraries:
    if not Path(bpy.path.abspath(library.filepath)).is_file():
        issues.append("外部库缺失 " + library.name)
total = sum(s["frames"] for s in shots)
if scene.frame_start != 1 or scene.frame_end != total:
    issues.append("时间线应为 1–%d" % total)
r = scene.render
if abs(r.fps / r.fps_base - cfg["fps"]) > 0.0001:
    issues.append("帧率与简报不一致")
if (r.resolution_x, r.resolution_y, r.resolution_percentage) != (cfg["width"], cfg["height"], 100):
    issues.append("输出尺寸或百分比与简报不一致")
start = 1
for s in shots:
    o = scene.objects.get(s["camera"])
    if not o or o.type != "CAMERA":
        issues.append("缺少相机 " + s["camera"])
    else:
        for fr in sorted({start, start + s["key"] - 1, start + s["frames"] - 1}):
            scene.frame_set(fr)
            if scene.camera != o:
                issues.append("%s 第 %s 帧活动相机不符" % (s["id"], fr))
    start += s["frames"]
if issues:
    raise ValueError(" / ".join(issues))
print("SCENE OK", len(scene.objects), total, flush=True)
if job["mode"] == "check":
    job["frames"] = []
    details = []
    for idx in range(1, 33):
        detail = scene.objects.get("Detail.%02d" % idx)
        if detail is None:
            break
        if detail.type != "CAMERA" or not 1 <= int(detail.get("sample_frame", 1)) <= total:
            raise ValueError("细节相机或采样帧无效 " + detail.name)
        details.append(str(detail.get("label") or "细节 %02d" % idx))
    (out / "cameras.json").write_text(json.dumps(details, ensure_ascii=False), encoding="utf-8")
r.resolution_x, r.resolution_y = job["size"]
r.resolution_percentage = 100
r.image_settings.file_format = "PNG"
r.image_settings.color_mode = "RGB"
r.image_settings.color_depth = "8"
r.image_settings.compression = 15
r.use_file_extension = True
r.use_compositing = False
r.use_sequencer = False
r.use_persistent_data = True
if scene.render.engine == "CYCLES":
    scene.cycles.samples = job["samples"]
    scene.cycles.use_denoising = True
    scene.cycles.device = "CPU"
    if hasattr(scene.cycles, "denoising_use_gpu"):
        scene.cycles.denoising_use_gpu = job.get("device") != "CPU"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    if job.get("device") != "CPU":
        for backend in ("OPTIX", "CUDA", "HIP", "METAL"):
            try:
                prefs.compute_device_type = backend
                devices = prefs.get_devices_for_type(backend)
                if not any(d.type == backend for d in devices):
                    continue
                for d in devices:
                    d.use = d.type == backend
                scene.cycles.device = "GPU"
                print("GPU", backend, flush=True)
                break
            except (TypeError, ValueError, RuntimeError):
                continue
if job["mode"] == "clay":
    m = bpy.data.materials.new("Review | clay")
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.57, 0.55, 0.51, 1)
    for layer in scene.view_layers:
        layer.material_override = m
if job["mode"] in ("detail", "views"):
    for marker in list(scene.timeline_markers):
        scene.timeline_markers.remove(marker)
if job["mode"] == "views":
    from mathutils import Quaternion, Vector

    scene.frame_set(job["view_frame"])
    deps = bpy.context.evaluated_depsgraph_get()
    pts = []
    for part in job["parts"]:
        name = part["id"]
        collection = bpy.data.collections.get(name)
        obj = scene.objects.get(name)
        members = list(collection.all_objects) if collection else [obj] + list(obj.children_recursive)
        for ob in members:
            if ob.type not in ("MESH", "CURVE", "FONT", "SURFACE") or ob.hide_render:
                continue
            ev = ob.evaluated_get(deps)
            pts.extend([ev.matrix_world @ Vector(c) for c in ev.bound_box])
    if not pts:
        raise RuntimeError("没有可投影的产品几何")
    lo = Vector([min(q[j] for q in pts) for j in range(3)])
    hi = Vector([max(q[j] for q in pts) for j in range(3)])
    dims = hi - lo
    center = (hi + lo) * 0.5
    stage = scene.objects.get("Seamless floor")
    if stage:
        stage.hide_render = True
    camera = bpy.data.cameras.new("Orthographic review")
    camera.type = "ORTHO"
    camera.dof.use_dof = False
    ob = bpy.data.objects.new("Orthographic review", camera)
    scene.collection.objects.link(ob)
    camera.clip_start = 0.001
    camera.clip_end = 100 * dims.length + 100
    ob.rotation_mode = "QUATERNION"
    scene.camera = ob
    scene.world = bpy.data.worlds.new("Paper")
    scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.45, 0.505, 0.57, 1)
    scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.63
    dirs = [Vector((0, -1, 0)), Vector((1, 0, 0)), Vector((0, 0, 1))]
for fr in job["frames"]:
    if job["mode"] == "views":
        direction = dirs[fr - 1]
        ob.location = center + direction * max(1, dims.length * 3)
        ob.rotation_quaternion = (
            (-direction).to_track_quat("-Z", "Y") if fr != 3 else Quaternion((1, 0, 0, 0))
        )
        u, v = (dims.x, dims.z) if fr == 1 else ((dims.y, dims.z) if fr == 2 else (dims.x, dims.y))
        camera.ortho_scale = max(u, v * r.resolution_x / r.resolution_y) * 1.127
    elif job["mode"] == "detail":
        cam = scene.objects["Detail.%02d" % fr]
        scene.frame_set(int(cam.get("sample_frame", 1)))
        scene.camera = cam
    else:
        scene.frame_set(fr)
    target = out / ("%06d.png" % fr)
    temp = target.with_suffix(".part.png")
    r.filepath = str(temp)
    bpy.ops.render.render(write_still=True)
    temp.replace(target)
    print("RENDERED", fr, flush=True)
