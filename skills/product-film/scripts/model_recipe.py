"""Validate the declarative model description before Blender is launched."""

import math
import re


def require(test, message):
    if not test:
        raise ValueError("参数模型 · " + message)


def num(value, lo=-1e5, hi=1e5):
    require(
        type(value) in (float, int) and math.isfinite(value) and lo <= value <= hi,
        f"数字应在 {lo} 至 {hi} 之间",
    )
    return value


def vec(values, positive=False, n=3):
    require(isinstance(values, list) and len(values) == n, f"需要 {n} 个分量")
    for value in values:
        num(value, 1e-6 if positive else -1e5)


def fields(value, keys):
    require(isinstance(value, dict), "需要 JSON 对象")
    extra = set(value) - set(keys.split())
    require(not extra, "未知字段 " + ",".join(sorted(extra)))


def rgb(value):
    require(isinstance(value, str) and re.fullmatch("#[0-9a-fA-F]{6}", value), "需要 #RRGGBB 色号")


def validate_recipe(data, project):
    fields(data, "parts cameras details floor span scale power")
    for key in ("span", "scale", "power"):
        num(data.get(key, 1), 0.0001, 1000)
    if "floor" in data:
        rgb(data["floor"])
    expected = {part["id"] for part in project["model"]["parts"]}
    parts = data.get("parts")
    require(expected and isinstance(parts, dict) and set(parts) == expected, "部件编号需与项目完全一致")
    shots = project["shots"]
    cameras = data.get("cameras")
    require(
        shots
        and isinstance(cameras, dict)
        and set(cameras) == {s["camera"] for s in shots}
        and len(cameras) == len(shots),
        "每镜需要独立且同名的相机",
    )
    reserved = {"Stage", "Cameras", "Seamless floor", "Key", "Fill", "Rim", "Edge", "Wash"}
    names = expected | set(cameras)
    require(
        not (reserved & names)
        and len(names) == len(expected) + len(cameras)
        and all(
            s
            and len(s.encode("utf-8")) <= 55
            and not s.startswith("Detail.")
            and s + " focus" not in names
            for s in names
        ),
        "检查相机与部件名称的长度、重复或保留名称",
    )
    for ident, part in parts.items():
        fields(part, "origin shapes metal rough grain keys")
        if "origin" in part:
            vec(part["origin"])
        shapes = part.get("shapes")
        require(isinstance(shapes, list) and 1 <= len(shapes) <= 3000, ident + " 需有几何形体")
        for key in ("metal", "rough"):
            num(part.get(key, 0.5), 0, 1)
        if "grain" in part:
            require(type(part["grain"]) is bool, "grain 需要布尔值")
        for shape in shapes:
            fields(
                shape,
                "type name at rotate size bevel radius depth tube points rows color metal rough grain text",
            )
            typ = shape.get("type")
            require(
                typ in ("box", "cylinder", "ring", "sphere", "tube", "loft", "text"),
                ident + " 含不支持的形状",
            )
            for k in ("at", "rotate"):
                if k in shape:
                    vec(shape[k])
            if "name" in shape:
                require(isinstance(shape["name"], str), "形体名称应是文字")
            if "color" in shape:
                rgb(shape["color"])
            if "grain" in shape:
                require(type(shape["grain"]) is bool, "grain 需要布尔值")
            for k in ("metal", "rough"):
                num(shape.get(k, 0.5), 0, 1)
            num(shape.get("bevel", 0), 0)
            if typ == "box":
                vec(shape.get("size"), True)
            if typ in ("cylinder", "ring", "sphere", "tube"):
                num(shape.get("radius"), 1e-6)
            if typ == "cylinder":
                num(shape.get("depth"), 1e-6)
            if typ == "ring":
                num(shape.get("tube"), 1e-6, shape["radius"])
            if typ == "text":
                require(
                    isinstance(shape.get("text"), str) and 0 < len(shape["text"]) <= 200,
                    "文字内容缺失或过长",
                )
                num(shape.get("size"), 1e-6)
            if typ in ("tube", "loft"):
                values = shape.get("points" if typ == "tube" else "rows")
                require(
                    isinstance(values, list) and 2 <= len(values) <= 500, "路径或截面需有 2 至 500 行"
                )
                for row in values:
                    vec(row, n=3 if typ == "tube" else 4)
                    if typ == "loft":
                        w, h, _, r = row
                        num(r, 1e-6, min(w, h) / 2)
        keys = part.get("keys", [])
        require(isinstance(keys, list), "keys 需要数组")
        last = -1
        for key in keys:
            fields(key, "t move rotate")
            t = num(key.get("t"), 0, 1)
            require(t > last, "关键点 t 应递增")
            last = t
            for k in ("move", "rotate"):
                if k in key:
                    vec(key[k])
    details = data.get("details", [])
    require(isinstance(details, list) and len(details) <= 32, "最多 32 台细节相机")
    for camera in [*cameras.values(), *details]:
        fields(camera, "from to target endTarget lens aperture t label")
        vec(camera.get("from"))
        vec(camera.get("target"))
        for key in ("to", "endTarget"):
            if key in camera:
                vec(camera[key])
        require(camera["from"] != camera["target"], "相机不能与焦点重合")
        num(camera.get("lens", 55), 1, 1000)
        num(camera.get("aperture", 9), 0.1, 128)
        num(camera.get("t", 0), 0, 1)
        if "label" in camera:
            require(isinstance(camera["label"], str), "相机标签应是文字")
