"""Verify every frame of an exploded-view scene before exporting the review and detail stills."""

import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

job = json.loads(Path(sys.argv[-1]).read_text(encoding="utf8"))
out = Path(job["out"])
sc = bpy.context.scene
info = json.loads((out / "parts.json").read_text(encoding="utf8"))
paths = Path(job["cache"])
paths.mkdir(exist_ok=True, parents=True)
proof = job["proof"]
still = job["still"]
final = job["final"]
assert (
    sc.camera.name == "Assembly camera"
    and sc.frame_end == 96
    and sc.frame_start == 1
    and sc.render.fps == 24
)
assert not bpy.data.libraries
assert not [im for im in bpy.data.images if im.source == "FILE" and im.filepath and not im.packed_file]
assert Path(bpy.data.filepath).resolve() == (out / "layers.blend").resolve()
assert info["source_sha256"] == job["source_sha256"]
assert not any(o.animation_data and o.animation_data.drivers for o in sc.objects)
sc.frame_set(1)
deps = bpy.context.evaluated_depsgraph_get()
corner = []
delta = []
triangles = 0
surfaces = 0
for q in info["layers"].values():
    r = sc.objects[q["name"]]
    objs = [
        o
        for o in r.children_recursive
        if o.type in ("MESH", "CURVE", "FONT", "SURFACE") and not o.hide_render
    ]
    assert len(objs) == q["surfaces"], (len(objs), q)
    surfaces += len(objs)
    count = 0
    for o in objs:
        x = o.evaluated_get(deps)
        me = x.to_mesh()
        try:
            if me and len(me.polygons):
                me.calc_loop_triangles()
                count += len(me.loop_triangles)
                verts = np.empty(len(me.vertices) * 3, dtype=np.float32)
                me.vertices.foreach_get("co", verts)
                transform = np.asarray(x.matrix_world, dtype=np.float32)
                corner.append(verts.reshape(-1, 3) @ transform[:3, :3].T + transform[:3, 3])
                delta.append(np.tile(np.asarray(q["offset"], np.float32), (len(me.vertices), 1)))
        finally:
            x.to_mesh_clear()

    assert count > 0
    triangles += count
    q["triangles"] = count
corner = np.vstack(corner)
delta = np.vstack(delta)
assert np.isfinite(corner).all() and corner.shape == delta.shape
info["projected_vertices"] = len(corner)
assert surfaces == info["surfaces"] and len(corner) >= surfaces * 3
margin = 1.0
err = 0
for f in range(1, 97):
    sc.frame_set(f)
    a = (f - 1) / 95
    t = a * a * (3 - 2 * a)
    cam = sc.camera
    assert cam.name == "Assembly camera"
    for p in info["layers"].values():
        d = (sc.objects[p["name"]].matrix_world.translation - t * Vector(p["offset"])).length
        err = max(err, d)
    projected = corner + t * delta
    local = (projected - np.asarray(cam.matrix_world.translation[:], np.float32)) @ np.asarray(
        cam.matrix_world.to_3x3(), np.float32
    )
    assert local[:, 2].max() < -cam.data.clip_start and local[:, 2].min() > -cam.data.clip_end
    m = 0.5 - max(abs(local[:, 0]).max(), abs(local[:, 1]).max() * 4 / 3) / cam.data.ortho_scale
    margin = min(margin, m)
assert err < 1e-5 and margin > 0.031, (err, margin)
info.update(
    wide_checked_frames=96, maximum_root_error=err, minimum_margin=float(margin), triangles=triangles
)
(out / "audit.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf8")
print("ASSEMBLY VERIFIED", info["project"], surfaces, triangles, err, margin, flush=True)
base = cam
r = sc.render
r.use_persistent_data = True
r.image_settings.compression = 18
sc.cycles.device = "CPU"
if hasattr(sc.cycles, "denoising_use_gpu"):
    sc.cycles.denoising_use_gpu = job.get("device") != "CPU"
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
            sc.cycles.device = "GPU"
            print("GPU", backend, flush=True)
            break
        except (TypeError, ValueError, RuntimeError):
            continue


def render(f, which, width, height, samples, dest):
    if dest.is_file():
        return
    sc.frame_set(f)
    sc.camera = which
    r.resolution_x = width
    r.resolution_y = height
    r.resolution_percentage = 100
    sc.cycles.samples = samples
    sc.cycles.adaptive_threshold = 0.009 if samples >= 64 else 0.024
    temp = dest.with_suffix(".work.png")
    r.filepath = str(temp)
    bpy.ops.render.render(write_still=True)
    temp.replace(dest)
    print("EXPORTED", f, dest.name, flush=True)


if proof:
    render(96, base, 960, 720, 8, out / "test.png")
    render(96, sc.objects["Macro camera"], 1024, 576, 10, out / "test-detail.png")
    render(1, base, 640, 480, 6, out / "test-home.png")
    render(49, base, 640, 480, 6, out / "test-mid.png")
if still:
    render(96, base, 4096, 3072, 96, out / "exploded.png")
    render(96, sc.objects["Macro camera"], 3840, 2160, 100, out / "detail.png")
if final:
    for fr in range(1, 97):
        render(fr, base, 1440, 1080, 20, paths / ("%06d.png" % fr))
print("ASSEMBLY COMPLETE")
