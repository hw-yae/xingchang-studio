"""Local production runner. Inputs: a project folder. Outputs: a new, versioned take."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = HERE.parents[2]
from model_recipe import validate_recipe

STEPS = ["brief", "research", "definition", "reference", "model", "shots", "motion", "delivery"]


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def write(p, obj):
    p = Path(p)
    tmp = p.with_name(p.name + ".tmp-" + str(os.getpid()))
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:14]


def key(p):
    # Parameter changes produce new takes. Narrative-only edits are tracked separately.
    return digest(
        [
            p.get("preset") if not p.get("scene") else p["scene"],
            p.get("version", 1),
            [p["brief"].get(k) for k in ("name", "width", "height", "fps", "seconds")],
            sorted((v.get("id"), v.get("color")) for v in p["model"]["parts"]),
            [[s.get(k) for k in ("camera", "frames", "key")] for s in p["shots"]],
            p["motion"].get("amount"),
        ]
    )


def author_controls(p):
    return digest([sorted((x["id"], x["color"]) for x in p["model"]["parts"]), p["motion"]["amount"]])


def check(p, strict=True):
    errors = []

    def test(ok, msg):
        if not ok:
            errors.append(msg)

    def fields(d, names, where):
        for k in names.split():
            test(isinstance(d.get(k), str) and d[k].strip(), where + " 缺少 " + k)

    def ids(rows, names, label):
        test(isinstance(rows, list) and len(rows) > 0, label + " 为空")
        out = set()
        for row in rows:
            fields(row, "id " + names, label)
            i = row.get("id", "")
            test(
                bool(re.fullmatch(r"[A-Za-z0-9_-]+", i)) and i not in out,
                label + " 编号无效或重复 " + str(i),
            )
            out.add(i)
        return out

    def links(s):
        return {v.strip() for v in s.replace("，", ",").split(",") if v.strip()}

    B = p["brief"]
    rows = p["shots"]
    D = p["definition"]
    fields(B, "name mode audience scenario goal promise", "简报")
    for k in ("width", "height", "fps"):
        v = B.get(k)
        test(
            type(v) == int and 0 < v <= 8192 and (k == "fps" or v % 2 == 0),
            k + " 应为正整数，宽高为偶数",
        )
    test(1 <= B["fps"] <= 120 and 0 < B["seconds"] <= 600, "帧率或时长超限")
    evidence = ids(p["research"], "title url date fact interpretation", "调研")
    fields(D, "position choice limits", "定义")
    req = ids(D["checks"], "what parts test", "需求")
    ids(p["reference"], "title url seen use rights", "参考")
    parts = ids(p["model"]["parts"], "label color spec", "部件")
    for part in p["model"]["parts"]:
        test(bool(re.fullmatch("#[0-9A-Fa-f]{6}", part["color"])), "色号无效 " + part["id"])
    for row in D["checks"]:
        test(links(row.get("evidence", "")) <= evidence, "缺失证据 " + row["id"])
        test(links(row["parts"]) <= parts, "缺失部件 " + row["id"])
    ids(rows, "name camera view action shows", "镜头")
    used = set()
    for row in rows:
        test(
            type(row["frames"]) == int and type(row["key"]) == int and 1 <= row["key"] <= row["frames"],
            "关键帧越界 " + row["id"],
        )
        used.update(links(row["shows"]))
    test(used == req, "需求与镜头未对应 " + ",".join(sorted(used ^ req)))
    test(abs(sum(x["frames"] for x in rows) - B["seconds"] * B["fps"]) < 1e-5, "总帧数与时长不一致")
    fields(p["motion"], "notes", "动画")
    if (
        strict
        and p.get("preset") == "custom"
        and p.get("bound_controls")
        and p["bound_controls"] != author_controls(p)
    ):
        errors.append("自定义工程的色号或动作已修改，请交给 Codex 更新场景并重新登记")
    if strict and p.get("preset") not in ("custom", "recipe"):
        errors.append("请登记参数文件或 Blender 工程")
    return errors


def author_scene(folder, p):
    ident = p.get("scene")
    if not ident or not re.fullmatch("[0-9a-f]{64}", ident):
        raise ValueError("请先用 studio.py bind 或 recipe 登记场景")
    return folder / "scenes" / (ident + (".json" if p["preset"] == "recipe" else ".blend"))


def checksum(f):
    with f.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def exe():
    explicit = os.environ.get("STUDIO_BLENDER")
    if explicit:
        path = Path(explicit.strip('"')).expanduser()
        if path.is_file():
            return str(path.resolve())
        raise ValueError("请检查 STUDIO_BLENDER，需指向 Blender 可执行文件")
    found = shutil.which("blender")
    if found:
        return found
    matches = []
    if os.name == "nt":
        import ctypes
        import string

        get_type = ctypes.windll.kernel32.GetDriveTypeW
        folders = (
            [Path(os.environ["ProgramFiles"]) / "Blender Foundation"]
            if os.environ.get("ProgramFiles")
            else []
        )
        for letter in string.ascii_uppercase:
            root = Path(letter + ":/")
            if get_type(str(root)) == 3:
                folders.append(root / "Blender Foundation")
        for directory in folders:
            matches.extend(directory.glob("Blender */blender.exe"))
    elif sys.platform == "darwin":
        matches.extend(Path("/Applications").glob("Blender*.app/Contents/MacOS/Blender"))

    def version(path):
        return tuple(map(int, re.findall(r"\d+", str(path))))

    for candidate in sorted(matches, key=version, reverse=True):
        if candidate.is_file():
            return str(candidate)
    raise ValueError("找不到 Blender。请设置 STUDIO_BLENDER，推荐 Blender 5.2")


def blender_command():
    return [exe(), "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1"]


def blender_env(work):
    env = os.environ.copy()
    private = work / "blender-user"
    for k, v in (
        ("RESOURCES", ""),
        ("CONFIG", "config"),
        ("EXTENSIONS", "extensions"),
        ("SCRIPTS", "scripts"),
        ("DATAFILES", "datafiles"),
    ):
        (private / v).mkdir(parents=True, exist_ok=True)
        env["BLENDER_USER_" + k] = str(private / v)
    env["OPTIX_CACHE_PATH"] = env["CYCLES_CACHE_PATH"] = str(private / "cache")
    (private / "cache").mkdir(exist_ok=True)
    return env


def detail_names(out):
    path = out / "scene.json"
    return read(path).get("details", []) if path.is_file() else []


def invoke(args, log, env=None):
    with log.open("wb") as f:
        rc = subprocess.run(
            list(map(str, args)), stdout=f, stderr=subprocess.STDOUT, env=env
        ).returncode
    if rc:
        raise RuntimeError(log.read_text("utf-8", errors="replace")[-1200:])


def inspect_movie(file, size, fps, total):
    result = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-count_frames",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name,width,height,r_frame_rate,nb_read_frames,duration,pix_fmt",
                "-of",
                "json",
                str(file),
            ]
        )
    )["streams"][0]
    if (
        [result["width"], result["height"]] != list(size)
        or Fraction(result["r_frame_rate"]) != fps
        or int(result["nb_read_frames"]) != total
        or abs(float(result["duration"]) - total / fps) > 0.001
        or result["codec_name"] != "h264"
    ):
        raise ValueError("视频核查未通过 " + str(result))
    subprocess.run(["ffmpeg", "-xerror", "-v", "error", "-i", str(file), "-f", "null", "-"], check=True)
    return result


def alive(pid):
    if os.name == "nt":
        import ctypes

        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x1000, False, int(pid))
        if not h:
            return False
        k.CloseHandle(ctypes.c_void_p(h))
        return True
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def produce(folder, until="film", progress=print, expected=None):
    path = Path(folder).resolve()
    p = read(path / "project.json")
    rev = key(p)
    if expected and rev != expected:
        raise ValueError("参数已更新，请复核后再启动")
    running = HOME / ".work" / path.name / rev / "active.json"
    running.parent.mkdir(parents=True, exist_ok=True)
    if running.is_file() and not alive(read(running)["pid"]):
        running.unlink()
    try:
        with running.open("x", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "stage": "准备中"}, f)
    except FileExistsError:
        raise ValueError("该版本正在其他进程中渲染")

    def announce(label):
        write(running, {"pid": os.getpid(), "stage": label})
        progress(label)

    try:
        return run_production(path, until, announce, p)
    finally:
        running.unlink(missing_ok=True)


def run_production(folder, until, progress, p, study_dir=None):
    path = Path(folder).resolve()
    errors = check(p)
    if until in ("preview", "film"):
        for tool in ("ffmpeg", "ffprobe"):
            if not shutil.which(tool):
                errors.append("需要将 " + tool + " 加入 PATH")
    if errors:
        raise ValueError(" / ".join(errors))
    original = author_scene(path, p)
    if original.is_symlink() or not original.is_file() or checksum(original) != p["scene"]:
        errors.append("登记的文件已变化或缺失，请核对后重新登记")
    if p["preset"] == "recipe" and not errors:
        validate_recipe(read(original), p)
    if errors:
        raise ValueError(" / ".join(errors))
    rev = key(p)
    out = study_dir if study_dir else path / "renders" / rev
    work = HOME / ".work" / path.name / (rev if not study_dir else out.name + "-" + rev)
    for d in (out, work):
        d.mkdir(parents=True, exist_ok=True)
    spec = out / "spec.json"
    if not spec.exists():
        write(spec, p)
    source = out / "source.blend"
    env = blender_env(work)
    base = blender_command()

    def msg(m):
        progress(m)
        sys.stdout.flush()

    if source.is_file() and (out / "scene-stamp.json").exists():
        if read(out / "scene-stamp.json").get("sha256") != checksum(source):
            raise ValueError("源场景有手工修改。请用 studio.py bind 登记新版本。")
    if not source.exists():
        msg("生成 Blender 工程")
        temp = work / ("build-" + str(time.time_ns()) + ".blend")
        if p["preset"] == "custom":
            shutil.copyfile(original, temp)
            if checksum(temp) != p["scene"]:
                raise ValueError("登记的文件已变化，请先核对")
        else:
            invoke(
                base + ["-P", HERE / "build_scene.py", "--", original, spec, temp],
                work / "build.log",
                env,
            )
        temp.replace(source)
    if not (out / "scene-stamp.json").exists():
        write(out / "scene-stamp.json", {"sha256": checksum(source)})
    B = p["brief"]
    shots = p["shots"]
    fps = B["fps"]
    total = sum(s["frames"] for s in shots)
    keys = []
    cursor = 0
    for s in shots:
        keys.append(cursor + s["key"])
        cursor += s["frames"]
    size = [B["width"], B["height"]]

    def scaled(width):
        return [max(2, 2 * round(v * min(1, width / size[0]) / 2)) for v in size]

    info = {
        "take": rev,
        "frames": total,
        "keys": keys,
        "requirements": [r["id"] for r in p["definition"]["checks"]],
    }

    def render(mode, where, frames, res, samples):
        where.mkdir(parents=True, exist_ok=True)
        todo = [n for n in frames if not (where / f"{n:06}.png").is_file()]
        if not todo and mode != "check":
            return
        job = {
            "brief": B,
            "shots": shots,
            "view_frame": 1,
            "parts": p["model"]["parts"],
            "mode": mode,
            "samples": samples,
            "size": res,
            "out": str(where),
            "frames": todo,
            "device": os.environ.get("STUDIO_DEVICE", "AUTO"),
        }
        write(work / "job.json", job)
        invoke(
            base + [source, "-P", HERE / "blender_batch.py", "--", work / "job.json"],
            work / (mode + ".log"),
            env,
        )
        if "SCENE OK" not in (work / (mode + ".log")).read_text("utf-8", errors="replace") or not all(
            (where / f"{n:06}.png").is_file() for n in frames
        ):
            raise RuntimeError(mode + " 场景检查或图片序列不完整")

    msg("校验部件、相机、帧段和贴图")
    render("check", work, [], size, 1)
    info["scene"] = next(
        l
        for l in (work / "check.log").read_text("utf-8", errors="replace").splitlines()
        if "SCENE OK" in l
    )
    info["details"] = read(work / "cameras.json")
    write(out / "scene.json", info)
    if not (out / "inspect.json").is_file() or not (out / "inspect.bin").is_file():
        msg("导出模型检查数据")
        invoke(base + [source, "-P", HERE / "mesh_inspect.py", "--", out], work / "inspect.log", env)
    if (out / "inspect.json").is_file():
        geom = read(out / "inspect.json")
        info["geometry"] = {k: geom[k] for k in ("objects", "triangles", "motion", "blender")}
        info["framing"] = geom["framing"]
    if until == "geometry":
        return out
    if until == "views":
        msg("输出正投影视图")
        render("views", out / "views", range(1, 4), [1920, 1280], 24)
        return out
    for mode, label, samples in [("clay", "白模", 5), ("board", "彩色分镜", 24)]:
        msg(label)
        render(mode, out / mode, keys, scaled(800 if mode == "clay" else 1280), samples)
        if until == mode:
            return out
    if until == "film" and info["details"]:
        msg("渲染独立细节图")
        render("detail", out / "detail", range(1, 1 + len(info["details"])), [2304, 1296], 36)
    if study_dir and until == "film":
        msg("机构海报")
        render("hero", out / "hero", [p["hero"]], [2304, 1296], 44)
    for mode, label, samples in [("preview", "动态预演", 4), ("film", "成片", 24)]:
        dest = out / (mode + ".mp4")
        step = 1 if mode == "film" or fps % 4 or total % 4 else 4
        if not dest.exists():
            msg(label)
            res = size if mode == "film" else scaled(576)
            frame_list = list(range(1, total + 1, step))
            d = work / mode
            render(mode, d, frame_list, res, samples)
            movie = work / (mode + ".mp4")
            args = [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "image2pipe",
                "-framerate",
                fps // step,
                "-vcodec",
                "png",
                "-i",
                "-",
                "-vf",
                "fps=" + str(fps),
                "-frames:v",
                total,
                "-c:v",
                "libx264",
                "-crf",
                "16",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "-an",
                movie,
            ]
            with subprocess.Popen(list(map(str, args)), stdin=subprocess.PIPE) as proc:
                for n in frame_list:
                    proc.stdin.write((d / f"{n:06}.png").read_bytes())
                proc.stdin.close()
                if proc.wait():
                    raise RuntimeError("FFmpeg 合成失败")
            inspect_movie(movie, res, fps, total)
            movie.replace(dest)
        info[mode] = inspect_movie(dest, size if mode == "film" else scaled(576), fps, total)
        write(out / (mode + "-check.json"), info)
        if until == mode:
            break
    msg("已核对视频帧数、时长、分辨率和解码")
    return out


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("project", type=Path)
    arg.add_argument(
        "--until", choices=["geometry", "views", "clay", "board", "preview", "film"], default="film"
    )
    a = arg.parse_args()
    print(produce(a.project, a.until))
