"""For a layered assembly, export the Blender camera and the motion of each group.
Runs in mesh_inspect.py with geometry evaluated at frame one. All time samples are exact frame data.
"""

import math

from mathutils import Matrix, Vector


def export_tracks(sc, test_frame, info, layers, report, objects_of, points):
    assert sc.frame_start == 1 and sc.frame_end == 96 and test_frame == 1
    assert info["triangles"] == layers["triangles"]
    assert info["objects"] == layers["surfaces"]
    anchors = []
    witness = []
    for part, entry in zip(report, layers["layers"].values()):
        anchor = sc.objects[part["id"]]
        assert part["triangles"] == entry["triangles"]
        group_objects = [o for o in objects_of(part["id"]) if o.name in points]
        assert len(group_objects) == entry["surfaces"]
        anchors.append((anchor, anchor.matrix_world.inverted()))
        # A column-major affine matrix should give each child's actual transform on every frame.
        witness.append([(o, o.matrix_world.copy()) for o in group_objects])
    tracks = []

    def compact(x):
        return [round(float(v), 8) for v in x]

    def record(mat):
        return compact([mat[r][c] for c in range(4) for r in range(3)])

    def error(x, y):
        return max(abs(a - b) for q, r in zip(x, y) for a, b in zip(q, r))

    max_error = 0.0
    max_camera = 0.0
    for n in range(1, 97):
        sc.frame_set(n)
        pos = []
        mid = Vector((0, 0, 0))
        for index, (o, inv) in enumerate(anchors):
            mat = o.matrix_world @ inv
            assert abs(mat.to_3x3().determinant() - 1) < 0.00001
            packed = record(mat)
            pos.append(packed)
            hydrated = Matrix([tuple(packed[j::3]) for j in range(3)] + [(0, 0, 0, 1)])
            v = report[index]
            mid += (hydrated @ ((Vector(v["minimum"]) + Vector(v["maximum"])) * 0.5)) / len(report)
            for item, home in witness[index]:
                max_error = max(max_error, error(hydrated @ home, item.matrix_world))
        cam = sc.camera
        assert cam.data.type == "ORTHO"
        basis = cam.matrix_world.to_3x3()
        fwd = basis.col[2]
        heading = math.atan2(fwd[0], -fwd[1])
        elevation = math.asin(fwd[2])
        shift = cam.matrix_world.translation
        target = shift - fwd.dot(shift - mid) * fwd
        width = cam.data.ortho_scale
        cx, sx = math.cos(heading), math.sin(heading)
        cy, sy = math.cos(elevation), math.sin(elevation)
        orientation = Matrix([(cx, sx, 0), (-sy * sx, sy * cx, cy), (cy * sx, -cy * cx, sy)])
        for corner in ((0.13, 0.37, 0.22), (0.7, -0.14, 0.55), (-0.6, 0.87, -0.48)):
            point = mid + Vector(corner)
            uv = orientation @ (point - target)
            expected = cam.matrix_world.inverted() @ point
            max_camera = max(
                max_camera, abs(uv[0] - expected[0]) / width, abs(uv[1] - expected[1]) / width
            )
        tracks.append(
            dict(
                m=pos, c=compact(target), u=round(heading, 8), v=round(elevation, 8), w=round(width, 8)
            )
        )
    assert max_error < 0.00003 and max_camera < 0.00002, (max_error, max_camera)
    info["tracks"] = tracks
    info["validation"] = dict(
        frames=len(tracks),
        transforms_checked=96 * info["objects"],
        largest_world_matrix_error=max_error,
        largest_camera_sample_error=max_camera,
    )
    print("SCENE MOTION", info["validation"])
