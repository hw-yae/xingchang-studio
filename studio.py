"""Local Codex product studio. Server and CLI share revision and review rules."""

import argparse
import copy
import datetime
import hashlib
import json
import mimetypes
import os
import re
import secrets
import shutil
import sys
import threading
import urllib.request
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "skills" / "product-film" / "scripts"))
APP = "xingchang-studio"
VERSION = "0.1.0"
PORT = 8766
import pipeline as pl

read, write = pl.read, pl.write
STEPS = pl.STEPS
STORE = ROOT / "projects"
GUARD = threading.RLock()
JOBS = {}
NONCE = secrets.token_urlsafe()
MATERIALS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".gif",
    ".mp4",
    ".pdf",
    ".blend",
    ".obj",
    ".stl",
    ".fbx",
    ".gltf",
    ".glb",
    ".step",
    ".stp",
    ".iges",
    ".igs",
    ".dxf",
    ".txt",
    ".md",
    ".csv",
    ".json",
    ".svg",
    ".wav",
}


class Conflict(Exception):
    pass


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def must(ok, why):
    if not ok:
        raise ValueError(why)


def project_path(ref):
    must(isinstance(ref, str) and re.fullmatch("[a-z0-9][a-z0-9_-]{0,47}", ref), "项目编号无效")
    must(
        ref.lower()
        not in {
            "aux",
            "prn",
            "con",
            "nul",
            *("com" + str(i) for i in range(1, 10)),
            *("lpt" + str(i) for i in range(1, 10)),
        },
        "请换一个项目编号",
    )
    path = STORE / ref
    must(path.resolve().parent == STORE.resolve() and not path.is_symlink(), "路径越界")
    return path


@contextmanager
def lock():
    with GUARD:
        STORE.mkdir(exist_ok=True, parents=True)
        f = (STORE / ".write.lock").open("a+b")
        try:
            if os.name == "nt":
                import msvcrt

                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX)
            yield
        finally:
            f.close()


def blank(name, mode, goal):
    return {
        "brief": dict(
            name=name,
            mode=mode,
            goal=goal,
            audience="",
            scenario="",
            promise="",
            width=1280,
            height=720,
            fps=24,
            seconds=6,
        ),
        "research": [],
        "definition": dict(position="", choice="", limits="", checks=[]),
        "reference": [],
        "model": dict(parts=[], notes=""),
        "shots": [],
        "motion": dict(notes="", parameter="动作幅度", amount=1),
        "delivery": dict(notes="", review=""),
        "version": 1,
        "preset": "custom",
    }


def validate_structure(p):
    b = blank("", "", "")
    for s in STEPS:
        must(isinstance(p[s], type(b[s])), "节点格式无效")
        if isinstance(b[s], dict):
            must(p[s].keys() == b[s].keys(), "节点字段不全")
            for k, v in b[s].items():
                x = p[s][k]
                if type(v) == int:
                    must(type(x) in (int, float) and abs(x) <= 100000, "数字不合法")
                else:
                    must(isinstance(x, type(v)), "字段类型不匹配")
    must(0 < len(p["brief"]["name"].strip()) <= 100, "项目名应为 1 到 100 个字符")
    for rows, keys in [
        (p["research"], "id title url date fact interpretation"),
        (p["reference"], "id title url seen use rights"),
        (p["model"]["parts"], "id label spec color"),
        (p["definition"]["checks"], "id what evidence parts test"),
        (p["shots"], "id name view action shows camera frames key"),
    ]:
        must(len(rows) <= 500, "单个列表最多 500 项")
        for row in rows:
            must(isinstance(row, dict) and set(row) == set(keys.split()), "列表字段不完整")
            for k, v in row.items():
                must(type(v) == int if k in ["frames", "key"] else isinstance(v, str), "条目类型不正确")
    must(len(json.dumps(p, ensure_ascii=False)) < 400000, "节点内容过长")


def history(d):
    return read(d / "journal.json") if (d / "journal.json").exists() else []


def event(stage, message, by, typ="edit", **extra):
    return dict(stage=stage, message=message, time=now(), by=by, type=typ, **extra)


def make(name, mode, goal="", ref=None, by="本人"):
    must(mode in ["从想法开始", "从已有资料开始"], "入口无效")
    p = blank(name, mode, goal)
    validate_structure(p)
    d = project_path(ref or "project-" + secrets.token_hex(4))
    d.mkdir(parents=True, exist_ok=False)
    write(d / "project.json", p)
    write(d / "journal.json", [event("brief", "建立项目 · " + mode, by, "version", snapshot=p)])
    return d.name


def read_all(d):
    p = read(d / "project.json")
    validate_structure(p)
    h = history(d)
    prev = next((r["snapshot"] for r in reversed(h) if "snapshot" in r), None)
    if prev != p:
        changes = [s for s in STEPS if not prev or p[s] != prev[s]]
        h.append(
            event(
                changes[0] if changes else "model",
                "检测到项目文件在外部更新",
                "本地文件",
                "edit",
                snapshot=p,
            )
        )
        write(d / "journal.json", h)
    return p, h, pl.digest([p, len(h), h[-1].get("time")])


def issues(p):
    try:
        return pl.check(p)
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        return ["待补全项目字段 " + str(e)]


def frame_pin(d, p, raw):
    """Resolve an annotation against actual rendered media, never a caller-supplied file path."""
    must(isinstance(raw, dict) and type(raw.get("study")) is bool, "请指定画面版本和类型")
    take = next((t for t in takes(d, p) if t["id"] == raw.get("take")), None)
    must(take, "原画面版本不存在")
    t = take.get("study") if raw["study"] else take
    must(t, "找不到这个机构演示")
    medium = raw.get("medium")
    frame = raw.get("frame")
    must(
        medium in ("film", "preview", "board", "clay", "assembly") and type(frame) is int,
        "标注类型或帧号无效",
    )
    if medium == "assembly":
        must(
            not raw["study"] and t.get("layers") and 1 <= frame <= t["layers"]["frames"],
            "拆解版本或帧号无效",
        )
        t = {
            "shots": [dict(id="D01", frames=t["layers"]["frames"])],
            "assembly": t["layers"]["clip"],
            "fps": t["layers"]["fps"],
        }
    cursor = 0
    for shot in t["shots"]:
        if cursor < frame <= cursor + shot["frames"]:
            break
        cursor += shot["frames"]
    else:
        raise ValueError("标注不在影片时间内")
    if medium in ("board", "clay"):
        must(frame == cursor + shot["key"] and shot.get(medium), "标注不对应已渲染的分镜帧")
    else:
        must(t.get(medium), "该版本没有对应影片")
    x, y = raw.get("x"), raw.get("y")
    must(all(type(a) in (float, int) and 0 <= a <= 100 for a in (x, y)), "请在画面上选择有效位置")
    return dict(
        take=take["id"],
        study=raw["study"],
        medium=medium,
        frame=frame,
        shot=shot["id"],
        fps=t["fps"],
        x=round(x, 2),
        y=round(y, 2),
    )


def change(d, body, by="本人"):
    p, h, rev = read_all(d)
    if body.get("rev") != rev:
        raise Conflict("该项目在另一处有新修改。请先备份本地草稿并重新载入。")
    stage = body.get("stage")
    must(stage in STEPS, "节点不存在")
    msg = body.get("message", "").strip()
    kind = body["op"]
    old = copy.deepcopy(p)
    if kind == "edit":
        p[stage] = body["data"]
        validate_structure(p)
        must(old != p, "内容尚未改变")
        h.append(event(stage, msg or "保存了节点修改", by, snapshot=p))
    elif kind == "restore":
        must(type(body.get("index")) == int and 0 <= body["index"] < len(h), "记录编号无效")
        r = h[body["index"]]
        must("snapshot" in r, "该记录不含快照")
        p = copy.deepcopy(r["snapshot"])
        validate_structure(p)
        must(old != p, "已是此版本")
        stage = next((s for s in STEPS if old[s] != p[s]), "model")
        h.append(
            event(
                stage,
                "恢复记录 #" + str(int(body["index"]) + 1) + "，保留后续记录",
                by,
                "restore",
                snapshot=p,
            )
        )
    elif kind in ("bind", "recipe"):
        must(by == "Codex", "请通过本地命令行登记核对过的场景")
        scene = Path(body["file"]).resolve()
        recipe = kind == "recipe"
        suffix = ".json" if recipe else ".blend"
        must(scene.is_file() and scene.suffix.lower() == suffix, "需要 " + suffix + " 文件")
        if recipe:
            must(scene.stat().st_size <= 8 * 1024**2, "参数文件过大")
            pl.validate_recipe(read(scene), p)
        ident = pl.checksum(scene)
        folder = d / "scenes"
        folder.mkdir(exist_ok=True)
        must(folder.resolve().parent == d.resolve(), "场景路径无效")
        out = folder / (ident + suffix)
        if not out.exists():
            with scene.open("rb") as src, out.open("xb") as target:
                shutil.copyfileobj(src, target)
        must(not out.is_symlink() and pl.checksum(out) == ident, "登记副本不完整，请检查文件")
        p.update(
            preset="recipe" if recipe else "custom",
            scene=ident,
            version=p["version"] + 1,
            bound_controls=pl.author_controls(p),
        )
        h.append(
            event(
                "model",
                msg or ("登记参数模型 " if recipe else "登记独立 Blender 场景 ") + scene.name,
                by,
                "version",
                snapshot=p,
            )
        )
    elif kind == "newtake":
        must(by == "Codex", "仅在更新场景后使用")
        p["version"] += 1
        h.append(event(stage, msg or "建立新的场景版本", by, "version", snapshot=p))
    elif kind == "review":
        must(by == "Codex" and msg, "需要核查说明")
        h.append(event(stage, msg, by, "note", checked=STEPS[STEPS.index(stage) :]))
    elif kind in ("request", "approve", "done", "note"):
        if kind == "approve":
            must(by == "本人", "只有用户可以在工作台确认")
            must(not stage_issues(p, d, stage), "节点内容不完整，暂不能确认")
            must(stage_status(p, h, d)[stage] != "待修改", "请先处理当前节点的修改单")
        else:
            must(0 < len(msg) <= 8000, "请填写说明")
        more = {}
        if kind == "request" and "pin" in body:
            more["pin"] = frame_pin(d, p, body["pin"])
        if kind == "done":
            must(type(body.get("index")) == int, "需要修改单序号")
            n = int(body["index"])
            must(
                by == "Codex"
                and 0 <= n < len(h)
                and h[n]["type"] == "request"
                and not any(r.get("reply") == n for r in h),
                "修改单不存在或已经处理",
            )
            more["reply"] = n
            stage = h[n]["stage"]
        h.append(event(stage, msg or "确认本节点", by, kind, **more))
    else:
        raise ValueError("操作无效")
    if p != old:
        write(d / "project.json", p)
    write(d / "journal.json", h)


def clone_project(d, rev, name):
    p, h, current = read_all(d)
    if rev != current:
        raise Conflict("项目已发生修改，请刷新后再复制")
    source = pl.author_scene(d, p) if p.get("scene") else None
    if source:
        must(
            source.is_file() and not source.is_symlink() and pl.checksum(source) == p["scene"],
            "登记的文件有变化，请先核对来源",
        )
    p["brief"]["name"] = name.strip()
    validate_structure(p)
    dest = project_path("project-" + secrets.token_hex(4))
    dest.mkdir(exist_ok=False)
    if source:
        (dest / "scenes").mkdir()
        shutil.copyfile(source, dest / "scenes" / source.name)
    p["delivery"] = dict(notes="", review="")
    write(dest / "project.json", p)
    write(
        dest / "journal.json",
        [
            event(
                "brief",
                "从 " + d.name + " 的参数创建独立项目。请重核简报与资料，按需生成新的画面。",
                "本人",
                "version",
                snapshot=p,
            )
        ],
    )
    return dest


def stage_issues(p, d, s):
    v = p[s]
    if s == "brief" and (
        v["mode"] not in ("从想法开始", "从已有资料开始")
        or not (1 <= v["fps"] <= 120 and 0 < v["seconds"] <= 600)
        or any(
            type(v[k]) != int or v[k] <= 0 or v[k] > 8192 or k != "fps" and v[k] % 2
            for k in ["width", "height", "fps"]
        )
    ):
        return True
    if s == "shots" and (
        any(not 1 <= q["key"] <= q["frames"] for q in v)
        or abs(sum(q["frames"] for q in v) - p["brief"]["seconds"] * p["brief"]["fps"]) > 1e-5
    ):
        return True
    if s == "model" and any(not re.fullmatch("#[0-9A-Fa-f]{6}", q["color"]) for q in v["parts"]):
        return True
    if s in ("definition", "model", "shots", "reference", "research"):
        rows = v if isinstance(v, list) else v["checks" if s == "definition" else "parts"]
        if len({q["id"] for q in rows}) != len(rows) or any(
            not re.fullmatch("[A-Za-z0-9_-]+", q["id"]) for q in rows
        ):
            return True
    if s == "definition" and any(e.startswith(("缺失证据", "缺失部件")) for e in issues(p)):
        return True
    if s == "shots" and any(e.startswith("需求与镜头") for e in issues(p)):
        return True
    if isinstance(v, list):
        if not v:
            return True
        if any(not str(x).strip() for row in v for x in row.values()):
            return True
    else:
        if any(not x if isinstance(x, list) else not str(x).strip() for x in v.values()):
            return True
    if s == "motion" and not (d / "renders" / pl.key(p) / "preview.mp4").exists():
        return True
    if s == "delivery" and (issues(p) or not (d / "renders" / pl.key(p) / "film-check.json").exists()):
        return True
    if s == "definition" and any(
        not r["test"].strip() or not r["what"].strip() or not r["parts"].strip() or not r["id"].strip()
        for r in v["checks"]
    ):
        return True
    if s == "model" and not (d / "renders" / pl.key(p) / "scene.json").exists():
        return True
    return False


def save_asset(d, name, content, rev, stage, by):
    p, h, current = read_all(d)
    if rev != current:
        raise Conflict("资料已更新，请刷新后重试。")
    must(stage in STEPS and 0 < len(content) <= 128 * 1024 * 1024, "空文件或超过 128 MB")
    ext = Path(name).suffix.lower()
    must(ext in MATERIALS and len(name) <= 200, "不支持的文件类型")
    folder = d / "inputs"
    folder.mkdir(exist_ok=True)
    must(folder.resolve().parent == d.resolve(), "素材路径无效")
    fname = hashlib.sha256(content).hexdigest()[:24] + ext
    target = folder / fname
    must(not target.exists(), "已有相同内容的素材")
    with target.open("xb") as f:
        f.write(content)
    h.append(event(stage, "导入 " + name, by, "upload", asset=name, file=fname))
    write(d / "journal.json", h)


def assets(d, h):
    out = []
    for r in h:
        if r["type"] == "upload" and (d / "inputs" / r["file"]).is_file():
            out.append(
                {
                    "name": r["asset"],
                    "url": "/files/" + d.name + "/inputs/" + r["file"],
                    "stage": r["stage"],
                }
            )
    return out


def take_files(sub, base, spec):
    def link(n):
        return base + n if (sub / n).is_file() else ""

    v = {
        "id": sub.name,
        "source": link("source.blend"),
        "spec": link("spec.json"),
        "orbit": base + "inspect." if link("inspect.json") and link("inspect.bin") else "",
        "detail": [link("detail/%06d.png" % j) for j in range(1, 1 + len(pl.detail_names(sub)))],
        "detailNames": pl.detail_names(sub),
        "preview": link("preview.mp4"),
        "film": link("film.mp4"),
        "check": link("film-check.json"),
        "shots": [],
        "version": spec["version"],
        "seconds": spec["brief"]["seconds"],
        "fps": spec["brief"]["fps"],
        "name": spec["brief"]["name"],
        "hero": link("hero/%06d.png" % spec["hero"]) if spec.get("hero") else "",
        "purpose": spec["motion"]["notes"],
        "limit": spec["definition"]["limits"],
    }
    v["orthos"] = [link("views/%06d.png" % k) for k in range(1, 4)]
    cursor = 0
    for s in spec["shots"]:
        k = f"{cursor + s['key']:06}.png"
        v["shots"].append(
            dict(
                s, board=link("board/" + k), clay=link("clay/" + k), start=cursor / spec["brief"]["fps"]
            )
        )
        cursor += s["frames"]
    return v


def takes(d, p):
    versions = []
    for sub in sorted((d / "renders").glob("*"), key=lambda x: x.stat().st_mtime, reverse=True):
        if not (sub / "spec.json").is_file() or not re.fullmatch("[a-f0-9]{14}", sub.name):
            continue
        spec = read(sub / "spec.json")
        base = "/files/" + d.name + "/renders/" + sub.name + "/"
        current = sub.name == pl.key(p)
        v = take_files(sub, base, p if current else spec)
        v["current"] = current
        if current and v["check"]:
            v["storyboard"] = "/files/" + d.name + "/storyboard.html"
        if (sub / "study" / "spec.json").is_file():
            data = read(sub / "study" / "spec.json")
            if data.get("parentTake") == sub.name and (sub / "study" / "source.blend").is_file():
                v["study"] = take_files(sub / "study", base + "study/", data)
                v["study"]["current"] = current
        pack = sub / "layers"
        if (pack / "checked.json").is_file() and all(
            (pack / f).is_file()
            for f in ("layers.blend", "exploded.png", "detail.png", "assembly.mp4", "audit.json")
        ):
            detail = read(pack / "audit.json")
            where = base + "layers/"
            v["layers"] = dict(
                title=detail["title"],
                notes=detail["notes"],
                surfaces=detail["surfaces"],
                triangles=detail["triangles"],
                frames=detail["frame_count"],
                fps=detail["fps"],
                parts=[row["name"] for row in detail["layers"].values()],
                orbit=(where + "inspect.")
                if all((pack / k).is_file() for k in ("inspect.json", "inspect.bin"))
                else "",
                source=where + "layers.blend",
                poster=where + "exploded.png",
                closeup=where + "detail.png",
                clip=where + "assembly.mp4",
                audit=where + "audit.json",
            )
        versions.append(v)
    return sorted(versions, key=lambda v: not v["current"])


def stage_status(p, h, d):
    status = {s: "待补充" if stage_issues(p, d, s) else "待确认" for s in STEPS}
    responses = {e.get("reply") for e in h}
    for i, e in enumerate(h):
        s = e["stage"]
        kind = e["type"]
        if kind in ("edit", "restore", "upload", "version") and i:
            for affected in STEPS[STEPS.index(s) :]:
                if status[affected] != "待补充":
                    status[affected] = "需复核"
        if kind in ("done", "note") and e.get("checked"):
            for t in e["checked"]:
                if status[t] == "需复核":
                    status[t] = "待确认"
        if kind == "approve" and status[s] != "待补充":
            status[s] = "已确认"
        if kind == "request":
            for t in STEPS[STEPS.index(s) :]:
                if status[t] != "待补充":
                    status[t] = "需复核"
    for i, e in enumerate(h):
        if e["type"] == "request" and i not in responses:
            status[e["stage"]] = "待修改"
    return status


def reel_file(kind, cut):
    folder = cut.get("folder", "")
    must(re.fullmatch("[0-9a-f]{14}", folder) and kind in ("full", "short"), "合集标识无效")
    return ROOT / "deliveries" / "showcase" / folder / (kind + ".mp4")


def state(ref=None):
    projects = []
    for f in sorted(STORE.glob("*/project.json")):
        d = project_path(f.parent.name)
        b = read(f)["brief"]
        projects.append(dict(id=d.name, name=b["name"], mode=b["mode"]))
    projects.sort(key=lambda item: item["name"].casefold())
    show = ROOT / "deliveries" / "showcase"
    reels = {}
    if (show / "index.json").is_file():
        reels = {
            kind: value
            for kind, value in read(show / "index.json").items()
            if kind in ("short", "full") and reel_file(kind, value).is_file()
        }
    result = {
        "app": APP,
        "version": VERSION,
        "projects": projects,
        "token": NONCE,
        "takes": [],
        "showcase": "short" in reels,
        "extended": "full" in reels,
        "reels": reels,
    }
    if not projects:
        return result
    d = project_path(ref or projects[0]["id"])
    p, h, rev = read_all(d)
    log = []
    last = None
    for e in h:
        entry = {k: v for k, v in e.items() if k != "snapshot"}
        if "snapshot" in e:
            obj = e["snapshot"]
            if last:
                delta = []
                for s in STEPS:
                    if last[s] == obj[s]:
                        continue
                    if isinstance(obj[s], dict):
                        for k, v in obj[s].items():
                            if last[s][k] != v:
                                delta.append({"stage": s, "key": k, "before": last[s][k], "after": v})
                    else:
                        delta.append({"stage": s, "key": s, "before": last[s], "after": obj[s]})
                entry["delta"] = delta
            last = obj
        entry["restore"] = "snapshot" in e
        if entry["restore"]:
            entry["take"] = pl.key(e["snapshot"])
        log.append(entry)
    job = JOBS.get(d.name, {}).copy()
    if not job.get("active"):
        running = pl.HOME / ".work" / d.name / pl.key(p) / "active.json"
        if running.is_file():
            active = read(running)
            if pl.alive(active["pid"]):
                job = {"active": True, "take": pl.key(p), "label": active["stage"]}
    if job.get("active"):
        folder = pl.HOME / ".work" / d.name / job["take"]
        for mode, n in [("film", "成片"), ("preview", "动态预演")]:
            if job.get("label") == n:
                job["frames"] = len(list((folder / mode).glob("??????.png")))
    return dict(
        result,
        id=d.name,
        rev=rev,
        project=p,
        log=log,
        assets=assets(d, h),
        takes=takes(d, p),
        status=stage_status(p, h, d),
        errors=issues(p),
        job=job,
    )


def record_output(d, take, stage, message):
    with lock():
        events = history(d)
        events.append(event(stage, message + " · " + take, "Blender", "render", take=take))
        write(d / "journal.json", events)


def record_render(d, path, until):
    stage, label = {
        "geometry": ("model", "几何检查"),
        "views": ("reference", "正投影"),
        "clay": ("model", "白模"),
        "board": ("shots", "分镜"),
        "preview": ("motion", "预演"),
        "film": ("delivery", "成片"),
    }[until]
    record_output(d, path.name, stage, "完成或复用" + label)


def start_job(d, body):
    p, h, rev = read_all(d)
    if rev != body.get("rev"):
        raise Conflict("内容已更新，请刷新确认当前参数")
    until = body["until"]
    must(until in ("views", "clay", "board", "preview", "film"), "渲染阶段无效")
    must(not state(d.name)["job"].get("active"), "该项目已在处理中")
    must(not any(x.get("active") for x in JOBS.values()), "已有渲染任务正在执行")
    must(not issues(p), " / ".join(issues(p)))
    must(
        p.get("scene") and pl.author_scene(d, p).is_file(),
        "请先由 Codex 建模或核对已有场景，再登记 Blender 工程或参数模型",
    )
    must(
        p["brief"]["width"] * p["brief"]["height"] <= 3840 * 2160
        and sum(s["frames"] for s in p["shots"]) <= 3600,
        "本地工作台单次最多 4K 或 3600 帧",
    )
    job = JOBS[d.name] = {"active": True, "take": pl.key(p), "label": "准备中"}

    def launch():
        try:
            path = pl.produce(d, until, lambda label: job.update(label=label), expected=job["take"])
            job.update(label="已生成 · " + until)
            record_render(d, path, until)
        except Exception as e:
            job.update(label="渲染失败", error=str(e)[-900:])
        finally:
            job["active"] = False

    threading.Thread(target=launch, daemon=False).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def headers_for(self, n, kind, status=200, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(n))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
        )
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def reply(self, data, code=200):
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.headers_for(len(raw), "application/json; charset=utf-8", code)
        self.wfile.write(raw)

    def serve_file(self, path, download=False):
        must(path.is_file(), "文件不存在")
        n = path.stat().st_size
        fmt = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if fmt.startswith("text/"):
            fmt += "; charset=utf-8"
        opts = {"Accept-Ranges": "bytes"}
        if path.name == "inspect.bin":
            opts["Content-Encoding"] = "gzip"
        if download:
            label = path.name
            if path.name == "source.blend":
                part = path.parent.name == "study"
                take = path.parent.parent if part else path.parent
                label = (
                    take.parent.parent.name + "-" + take.name + ("-study" if part else "") + ".blend"
                )
            elif path.name == "layers.blend" and path.parent.name == "layers":
                take = path.parent.parent
                label = take.parent.parent.name + "-" + take.name + "-layers.blend"
            elif path.parent.name == "inputs":
                label = next(
                    (q["asset"] for q in history(path.parent.parent) if q.get("file") == path.name),
                    path.name,
                )
                label = re.sub(r"[\\/\x00-\x1f]", "_", label)
            opts["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote(label)
            fmt = "application/octet-stream"
        start = 0
        end = n - 1
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if m:
            start = int(m[1])
            end = min(n - 1, int(m[2])) if m[2] else n - 1
            if not 0 <= start <= end:
                self.send_error(416)
                return
            opts["Content-Range"] = f"bytes {start}-{end}/{n}"
        self.headers_for(end + 1 - start, fmt, 206 if m else 200, opts)
        with path.open("rb") as f:
            f.seek(start)
            while start <= end:
                b = f.read(min(131072, end + 1 - start))
                if not b:
                    break
                self.wfile.write(b)
                start += len(b)

    def do_GET(self):
        try:
            url = urlsplit(self.path)
            path = unquote(url.path)
            must(self.headers.get("Host") == self.server.local, "请使用本机地址")
            if path == "/api/info":
                return self.reply(dict(app=APP, version=VERSION, instance=pl.digest(str(ROOT))))
            if path == "/api/state":
                with lock():
                    data = state(parse_qs(url.query).get("id", [None])[0])
                return self.reply(data)
            if path in ["/", "/app.js", "/style.css", "/orbit.js"]:
                return self.serve_file(ROOT / "web" / ("index.html" if path == "/" else path[1:]))
            if path in ("/full.mp4", "/showcase.mp4"):
                kind = "full" if path == "/full.mp4" else "short"
                index = read(ROOT / "deliveries" / "showcase" / "index.json")
                return self.serve_file(reel_file(kind, index[kind]))
            if path.startswith("/files/"):
                rel = path.split("/")[2:]
                if len(rel) == 2 and rel[1] == "storyboard.html":
                    import handoff

                    d = project_path(rel[0])
                    with lock():
                        p = read_all(d)[0]
                    out = d / "renders" / pl.key(p)
                    must((out / "film-check.json").is_file(), "当前版本还没有成片")
                    m = (
                        read(out / "study" / "spec.json")
                        if (out / "study" / "film-check.json").is_file()
                        else None
                    )
                    data = handoff.sheet(d, p, out, m, markup=True).encode()
                    self.headers_for(len(data), "text/html; charset=utf-8")
                    self.wfile.write(data)
                    return
                must(
                    len(rel) >= 3
                    and rel[1] in ("inputs", "renders")
                    and all(re.fullmatch(r"[a-zA-Z0-9_.-]+", x) and not x.startswith(".") for x in rel),
                    "路径无效",
                )
                d = project_path(rel[0])
                f = d.joinpath(*rel[1:]).resolve()
                must(
                    f.is_relative_to(d) and (f.suffix.lower() in MATERIALS or f.name == "inspect.bin"),
                    "不可读取",
                )
                return self.serve_file(
                    f,
                    f.suffix.lower()
                    not in (".png", ".mp4", ".webp", ".jpg", ".jpeg", ".gif", ".json", ".bin"),
                )
            self.send_error(404)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as e:
            self.reply({"error": str(e)}, 400)

    def do_POST(self):
        try:
            url = urlsplit(self.path)
            must(
                self.headers.get("Host") == self.server.local
                and self.headers.get("Origin") == "http://" + self.server.local
                and self.headers.get("X-Studio") == NONCE,
                "仅接受本机工作台的写入",
            )
            n = int(self.headers.get("Content-Length", 0))
            must(0 < n <= (134217728 if url.path == "/api/import" else 2000000), "请求大小无效")
            raw = self.rfile.read(n)
            must(len(raw) == n, "上传中断")
            with lock():
                if url.path == "/api/import":
                    q = parse_qs(url.query)
                    d = project_path(q["id"][0])
                    save_asset(d, q["name"][0], raw, q["rev"][0], q["stage"][0], "本人")
                else:
                    must(url.path == "/api/change", "接口不存在")
                    b = json.loads(raw)
                    if b["op"] == "create":
                        d = project_path(make(b["name"].strip(), b["mode"], b["goal"]))
                    elif b["op"] == "clone":
                        d = clone_project(project_path(b["id"]), b.get("rev"), b["name"])
                    else:
                        d = project_path(b["id"])
                        must(not JOBS.get(d.name, {}).get("active"), "请等待当前项目完成渲染")
                        if b["op"] == "render":
                            start_job(d, b)
                        else:
                            change(d, b)
                data = state(d.name)
            self.reply(data)
        except Conflict as e:
            self.reply({"error": str(e)}, 409)
        except Exception as e:
            self.reply({"error": str(e)}, 400)


def doctor():
    print("形场", VERSION, "·", sys.version.split()[0])
    print("目录", ROOT)
    print("工作台", "Python 可用" if sys.version_info >= (3, 11) else "请安装 Python 3.11 或更新版")
    try:
        print("Blender", pl.exe())
    except ValueError as e:
        print(e)
    for name in ("ffmpeg", "ffprobe"):
        print(name, shutil.which(name) or "未找到，请将工具目录加入 PATH")
    print("渲染设备", os.environ.get("STUDIO_DEVICE", "AUTO"))
    print("这里只检查文件位置。渲染时会另行验证工程和视频。")


def serve(port, launch=False):
    url = f"http://127.0.0.1:{port}/"
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        if launch:
            try:
                client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with client.open(url + "api/info", timeout=2) as r:
                    info = json.load(r)
                if info.get("app") == APP and info.get("instance") == pl.digest(str(ROOT)):
                    print("此目录的工作台已启动", url, flush=True)
                    webbrowser.open(url)
                    return
            except (OSError, ValueError, AttributeError):
                pass
        raise ValueError(f"无法监听 {port} 端口。请改用 studio.py serve --port 其他端口号")
    with server:
        server.local = "127.0.0.1:" + str(server.server_address[1])
        url = "http://" + server.local + "/"
        print("产品工作台", url, flush=True)
        if launch:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def cli():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        nargs="?",
        default="serve",
        choices=[
            "serve",
            "doctor",
            "status",
            "inbox",
            "new",
            "edit",
            "recipe",
            "bind",
            "newtake",
            "done",
            "note",
            "review",
            "import",
            "render",
        ],
    )
    parser.add_argument("id", nargs="?")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--open", action="store_true", help="启动时在系统浏览器打开本地地址")
    parser.add_argument("--name")
    parser.add_argument("--existing", action="store_true")
    parser.add_argument("--file", type=Path)
    parser.add_argument("--message", default="")
    parser.add_argument("--stage", choices=STEPS, default="brief")
    parser.add_argument(
        "--until", choices=["geometry", "views", "clay", "board", "preview", "film"], default="preview"
    )
    parser.add_argument("--rev")
    parser.add_argument("--index", type=int)
    a = parser.parse_args()
    if a.command == "serve":
        serve(a.port, a.open)
    elif a.command == "doctor":
        doctor()
    elif a.command == "render":
        d = project_path(a.id)
        path = pl.produce(d, a.until)
        record_render(d, path, a.until)
        print(path)
    else:
        with lock():
            if a.command == "inbox":
                rows = []
                for file in sorted(STORE.glob("*/project.json")):
                    d = project_path(file.parent.name)
                    p, h, rev = read_all(d)
                    replies = {e.get("reply") for e in h}
                    rows.extend(
                        dict(
                            project=d.name,
                            name=p["brief"]["name"],
                            rev=rev,
                            index=i,
                            stage=e["stage"],
                            message=e["message"],
                            **({"pin": e["pin"]} if e.get("pin") else {}),
                        )
                        for i, e in enumerate(h)
                        if e["type"] == "request" and i not in replies
                    )
                print(json.dumps(rows, ensure_ascii=False, indent=2))
                return
            if a.command == "new":
                ref = make(
                    a.name or a.id or "新项目",
                    "从已有资料开始" if a.existing else "从想法开始",
                    a.message,
                    a.id,
                    "Codex",
                )
                print(ref)
                return
            if a.command in ("edit", "recipe", "bind", "import") and not a.file:
                parser.error("此命令需要 --file")
            if a.command == "import":
                save_asset(
                    project_path(a.id), a.file.name, a.file.read_bytes(), a.rev, a.stage, "Codex"
                )
            elif a.command != "status":
                change(
                    project_path(a.id),
                    dict(
                        rev=a.rev,
                        stage=a.stage,
                        op=a.command,
                        message=a.message,
                        index=a.index,
                        file=a.file,
                        data=read(a.file) if a.file and a.command == "edit" else None,
                    ),
                    "Codex",
                )
            v = state(a.id)
            if not v.get("id"):
                print("暂无项目")
                return
            replies = {e.get("reply") for e in v["log"]}
            print(
                json.dumps(
                    dict(
                        project=v["id"],
                        rev=v["rev"],
                        status=v["status"],
                        errors=v["errors"],
                        takes=[t["id"] for t in v["takes"] if t["current"]],
                        requests=[
                            (i, e["stage"], e["message"])
                            for i, e in enumerate(v["log"])
                            if e["type"] == "request" and i not in replies
                        ],
                        assets=v["assets"],
                    ),
                    ensure_ascii=False,
                    indent=2,
                )
            )


if __name__ == "__main__":
    try:
        cli()
    except (ValueError, Conflict, OSError, RuntimeError) as exc:
        sys.exit(str(exc))
