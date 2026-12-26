"""Export the evaluated Blender surfaces for local orbit inspection, plus reproducible geometry checks."""

import gzip
import json
import sys
from pathlib import Path

import bpy
import numpy as np

root = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
layered = "--layers" in sys.argv[sys.argv.index("--") + 2 :]
if layered:
    layers = json.loads((root / "audit.json").read_text(encoding="utf-8"))
    assert Path(bpy.data.filepath).resolve() == root / "layers.blend"
    p = dict(
        hero=1,
        shots=[dict(frames=layers["frame_count"])],
        model=dict(
            parts=[
                dict(id=v["name"], label=v["name"].split("  /")[0]) for v in layers["layers"].values()
            ]
        ),
    )
else:
    p = json.loads((root / "spec.json").read_text(encoding="utf-8"))
sc = bpy.context.scene
shots = p["shots"]
ends = np.cumsum([s["frames"] for s in shots]).tolist()
test_frame = p.get("hero", ends[-1])
sc.frame_set(test_frame)
dg = bpy.context.evaluated_depsgraph_get()
parts = p["model"]["parts"]


def objects_of(pid):
    col = bpy.data.collections.get(pid)
    if col:
        return list(col.all_objects)
    parent = sc.objects.get(pid)
    return [parent] + list(parent.children_recursive) if parent else []


def rgb(m):
    if m is None:
        return (0.6, 0.6, 0.6, 0.1)
    c = m.diffuse_color[:3]
    metal = m.metallic
    node = m.node_tree.nodes.get("Principled BSDF") if m.node_tree else None
    if node:
        metal = node.inputs["Metallic"].default_value
        em = node.inputs["Emission Strength"].default_value
        if em > 0:
            c = node.inputs["Emission Color"].default_value[:3]
    return tuple(float(min(1, max(0, v))) ** (1 / 2.2) for v in c) + (metal,)


seen = set()
batches = []
report = []
points = {}
for part in parts:
    n = 0
    tri = 0
    blocks = []
    for obj in objects_of(part["id"]):
        if obj.name in seen or obj.hide_render or obj.type not in ("MESH", "CURVE", "FONT", "SURFACE"):
            continue
        seen.add(obj.name)
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        try:
            if me is None or not me.polygons:
                continue
            me.calc_loop_triangles()
            xyz = np.empty(len(me.vertices) * 3, np.float32)
            me.vertices.foreach_get("co", xyz)
            xyz = xyz.reshape(-1, 3)
            matrix = np.array(ev.matrix_world, dtype=np.float32)
            world = xyz @ matrix[:3, :3].T + matrix[:3, 3]
            if not np.isfinite(world).all():
                raise ValueError("Non-finite coordinates " + obj.name)
            points[obj.name] = xyz.copy()
            norms = np.empty(len(me.corner_normals) * 3, np.float32)
            me.corner_normals.foreach_get("vector", norms)
            norms = norms.reshape(-1, 3) @ np.linalg.inv(matrix[:3, :3])
            norms /= np.maximum(0.000001, np.linalg.norm(norms, axis=1, keepdims=True))
            nt = len(me.loop_triangles)
            if not nt:
                continue
            vi = np.empty(nt * 3, np.int32)
            li = vi.copy()
            mi = np.empty(nt, np.int32)
            me.loop_triangles.foreach_get("vertices", vi)
            me.loop_triangles.foreach_get("loops", li)
            me.loop_triangles.foreach_get("material_index", mi)
            colors = np.array([rgb(m) for m in me.materials] or [rgb(None)], np.float32)
            data = np.zeros((nt * 3, 20), np.uint8)
            data[:, 0:12] = np.ascontiguousarray(world[vi], dtype="<f4").view(np.uint8)
            data[:, 12:15] = np.rint(norms[li] * 127).astype(np.int8).view(np.uint8)
            data[:, 16:20] = np.rint(
                np.repeat(colors[np.clip(mi, 0, len(colors) - 1)], 3, axis=0) * 255
            ).astype(np.uint8)
            blocks.append(data.tobytes())
            n += 1
            tri += nt
        finally:
            ev.to_mesh_clear()
    if not tri:
        raise ValueError("Empty part " + part["id"])
    data = b"".join(blocks)
    coords = np.frombuffer(data, dtype="<f4").reshape(-1, 5)[:, :3]
    report.append(
        dict(
            id=part["id"],
            label=part["label"],
            objects=n,
            triangles=tri,
            minimum=coords.min(0).tolist(),
            maximum=coords.max(0).tolist(),
        )
    )
    batches.append(data)
# Full-product shots are tested in camera space using the rigid component transforms.
framing = []
for j in [] if layered else range(len(shots)):
    first = ends[j - 1] + 1 if j else 1
    for fr in (first, round((first + ends[j]) / 2), ends[j]):
        sc.frame_set(fr)
        cam = sc.camera.evaluated_get(dg)
        pr = np.array(
            cam.calc_matrix_camera(dg, x=sc.render.resolution_x, y=sc.render.resolution_y)
            @ cam.matrix_world.inverted(),
            np.float32,
        )
        lo = np.array([1.0, 1.0])
        hi = np.array([0.0, 0.0])
        for name, pts in points.items():
            tw = pr @ np.array(sc.objects[name].evaluated_get(dg).matrix_world, np.float32)
            projected = pts @ tw[:, :3].T + tw[:, 3]
            xy = projected[:, :2] / projected[:, 3:4] * 0.5 + 0.5
            lo = np.minimum(lo, xy.min(0))
            hi = np.maximum(hi, xy.max(0))
        framing.append(
            dict(
                frame=fr,
                camera=cam.name,
                minimum=lo.tolist(),
                maximum=hi.tolist(),
                inside=bool((lo >= 0).all() and (hi <= 1).all()),
            )
        )
# A repeatable transform sample for each part. It is not a mechanical simulation.
motion = {}
if not layered:
    samples = sorted({1, *ends, *[(ends[i - 1] if i else 0) + s["key"] for i, s in enumerate(shots)]})
    motion = {"frames": samples, "parts": {}}
    for part in parts:
        members = [obj for obj in objects_of(part["id"]) if obj.name in points]
        if not members:
            raise ValueError("部件没有可检查的表面 " + part["id"])
        motion["parts"][part["id"]] = {"objects": len(members), "changed": []}
    initial = {}
    for fr in samples:
        sc.frame_set(fr)
        for part in parts:
            info = motion["parts"][part["id"]]
            changed = 0
            for obj in objects_of(part["id"]):
                if obj.name not in points:
                    continue
                mat = np.array(obj.evaluated_get(dg).matrix_world)
                origin = initial.setdefault(obj.name, mat)
                changed += int(np.max(np.abs(mat - origin)) > 1e-5)
            info["changed"].append(changed)
info = dict(
    frame=test_frame,
    parts=report,
    triangles=sum(r["triangles"] for r in report),
    objects=sum(r["objects"] for r in report),
    framing=framing,
    motion=motion,
    blender=bpy.app.version_string,
)
if layered:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from layer_tracks import export_tracks

    export_tracks(sc, test_frame, info, layers, report, objects_of, points)
cache = root / "inspect.bin"
with gzip.open(cache.with_suffix(".tmp"), "wb", compresslevel=4) as f:
    for block in batches:
        f.write(block)
cache.with_suffix(".tmp").replace(cache)
(root / "inspect.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
print("INSPECTION", info["objects"], info["triangles"], motion, [v["inside"] for v in framing])
