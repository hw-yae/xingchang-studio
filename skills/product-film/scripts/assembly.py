"""Produce an independently versioned exploded view from a project's checked Blender scene."""

import argparse
import os
import shutil
import struct
import subprocess
import sys
import zlib

import pipeline as pl
from model_recipe import fields, num, vec

sys.path.insert(0, str(pl.HOME))
import studio


def image(p, size):
    buf = p.read_bytes()
    assert len(buf) > 2048 and buf[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", buf[16:24]) == size
    pos = 8
    while pos < len(buf):
        n = int.from_bytes(buf[pos : pos + 4], "big")
        v = buf[pos + 4 : pos + 8 + n]
        assert zlib.crc32(v) == int.from_bytes(buf[pos + 8 + n : pos + 12 + n], "big")
        pos += 12 + n
        if v[:4] == b"IEND":
            break
    assert pos == len(buf) and v[:4] == b"IEND"


def movie_check(movie):
    info = pl.inspect_movie(movie, [1440, 1080], 24, 96)
    assert info["pix_fmt"] == "yuv420p"
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-i",
            str(movie),
            "-vf",
            "scale=160:120",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-",
        ]
    )
    assert len(raw) == 96 * 19200
    frames = [raw[i * 19200 : i * 19200 + 19200] for i in range(96)]
    assert len(set(frames)) == 96
    for buf in frames:
        mean = sum(buf) / len(buf)
        assert mean >= 5 and mean < 246 and sum(v * v for v in buf) / len(buf) - mean**2 > 20
    return dict(video=info, distinct_frames=len(set(frames)))


def encode(dest, cache):
    stage = cache / "assembly.mp4"
    file = dest / "assembly.mp4"
    if not file.exists():
        command = [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "image2pipe",
            "-framerate",
            "24",
            "-vcodec",
            "png",
            "-i",
            "-",
            "-frames:v",
            "96",
            "-c:v",
            "libx264",
            "-crf",
            "15",
            "-g",
            "8",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-an",
            str(stage),
        ]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as p:
            for n in range(1, 97):
                f = cache / ("%06d.png" % n)
                image(f, (1440, 1080))
                p.stdin.write(f.read_bytes())
            p.stdin.close()
            if p.wait():
                raise RuntimeError("编码未完成")
        result = movie_check(stage)
        stage.replace(file)
    else:
        result = movie_check(file)
    return result


def check(out, src):
    doc = pl.read(out / "audit.json")
    assert pl.checksum(src) == doc["source_sha256"]
    assert doc["wide_checked_frames"] == 96 and doc["minimum_margin"] > 0.031
    image(out / "exploded.png", (4096, 3072))
    image(out / "detail.png", (3840, 2160))
    report = movie_check(out / "assembly.mp4")
    report["sha256"] = {
        n: pl.checksum(out / n)
        for n in [
            "layers.blend",
            "exploded.png",
            "detail.png",
            "assembly.mp4",
            "parts.json",
            "audit.json",
        ]
    }
    return report


def plan(project, custom):
    parts = project["model"]["parts"]
    desired = {p["id"] for p in parts}
    data = (
        custom
        if custom is not None
        else dict(groups=[dict(parts=[p["id"]], name=p["label"]) for p in parts])
    )
    fields(data, "frame groups notes angles detail")
    groups = data.get("groups")
    if not isinstance(groups, list) or not groups:
        raise ValueError("请列出拆解分组")
    assigned = []
    for row in groups:
        fields(row, "name parts offset")
        if (
            not isinstance(row.get("name"), str)
            or not row["name"].strip()
            or not isinstance(row.get("parts"), list)
            or not row["parts"]
        ):
            raise ValueError("每组应有名称和部件编号")
        if "offset" in row:
            vec(row["offset"])
        assigned.extend(row["parts"])
    if len(assigned) != len(desired) or set(assigned) != desired:
        raise ValueError("每个部件必须且只能分到一组")
    if "angles" in data:
        vec(data["angles"], n=4)
        for angle in data["angles"][2:]:
            num(angle, -85, 85)
    if not isinstance(data.get("notes", ""), str):
        raise ValueError("说明应为文字")
    frame = data.get("frame", 1)
    if type(frame) != int or not 1 <= frame <= sum(s["frames"] for s in project["shots"]):
        raise ValueError("基础帧越界")
    detail = data.get("detail", 0)
    if type(detail) != int or not 0 <= detail < len(groups):
        raise ValueError("特写组序号越界")
    return data


def gray(file, frame=1):
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-i",
            str(file),
            "-vf",
            "select=eq(n\\," + str(frame - 1) + "),scale=160:120",
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-",
        ]
    )
    if len(raw) != 19200:
        raise ValueError("未读到拆解画面")
    return raw


def keyframes(out, cache):
    data = []
    for index, name in [(1, "start.png"), (48, "mid.png")]:
        orig = cache / ("%06d.png" % index)
        image(orig, (1440, 1080))
        a = gray(orig)
        b = gray(out / "assembly.mp4", index)
        err = sum(abs(i - j) for i, j in zip(a, b)) / len(a)
        if err >= 4:
            raise ValueError("拆解分镜与影片偏差过大")
        if not (out / name).exists():
            shutil.copyfile(orig, out / name)
        sig = pl.checksum(orig)
        if sig != pl.checksum(out / name):
            raise ValueError("分镜图有改动")
        data.append(dict(file=name, frame=index, sha256=sig, mean_luma_difference=round(err, 6)))
    pl.write(out / "keyframes.json", data)


def run(ref, config=None, quality="proof"):
    d = studio.project_path(ref)
    p = pl.read(d / "project.json")
    if pl.check(p):
        raise ValueError("请先核查项目参数")
    take = d / "renders" / pl.key(p)
    source = take / "source.blend"
    if not (take / "scene.json").is_file():
        raise ValueError("先用 studio.py render 生成并核对工程")
    sha = pl.checksum(source)
    if sha != pl.read(take / "scene-stamp.json")["sha256"]:
        raise ValueError("源工程已变动，请登记新版本")
    cfg = plan(p, pl.read(config) if config else None)
    key = pl.digest([cfg, sha, p["brief"]["name"]])
    final = take / "layers"
    if (final / "checked.json").exists():
        if pl.read(final / "checked.json").get("plan") != key:
            raise ValueError("已有正式拆解。请先建立新的整机版本再修改")
        for name, digest in pl.read(final / "checked.json")["sha256"].items():
            if pl.checksum(final / name) != digest:
                raise ValueError("已有拆解文件变动 " + name)
        return final
    cache = pl.HOME / ".work" / ref / ("layers-" + key)
    out = cache / "output"
    out.mkdir(exist_ok=True, parents=True)
    env = pl.blender_env(cache)
    env.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    job = cache / "work.json"
    pl.write(
        job,
        dict(
            out=str(out),
            cache=str(cache),
            project=ref,
            title=p["brief"]["name"],
            source_sha256=sha,
            config=cfg,
            proof=quality == "proof",
            still=quality in ["still", "film"],
            final=quality == "film",
            device=os.environ.get("STUDIO_DEVICE", "AUTO"),
        ),
    )
    base = pl.blender_command()
    print("拆解缓存", cache, flush=True)
    target = out / "layers.blend"
    if not target.exists():
        pl.invoke(
            base + [source, "-P", pl.HERE / "assembly_scene.py", "--", job], cache / "build.log", env
        )
        pl.write(cache / "lock.json", {"file": pl.checksum(target)})
    if pl.read(cache / "lock.json")["file"] != pl.checksum(target):
        raise ValueError("试拍工程发生了变化")
    if quality == "prepare":
        return out
    pl.invoke(
        base + [target, "-P", pl.HERE / "assembly_render.py", "--", job],
        cache / (quality + ".log"),
        env,
    )
    data = pl.read(out / "audit.json")
    print("核查", data["surfaces"], data["triangles"], data["minimum_margin"], flush=True)
    if pl.checksum(source) != sha:
        raise ValueError("源工程已变化")
    pl.invoke(
        base + [target, "-P", pl.HERE / "mesh_inspect.py", "--", out, "--layers"],
        cache / "inspect.log",
        env,
    )
    if quality != "film":
        return out
    encode(out, cache)
    report = check(out, source)
    keyframes(out, cache)
    for name in ["start.png", "mid.png", "keyframes.json", "inspect.json", "inspect.bin"]:
        report["sha256"][name] = pl.checksum(out / name)
    report["plan"] = key
    report["transforms"] = pl.read(out / "inspect.json")["validation"]
    pl.write(out / "checked.json", report)
    if final.exists():
        raise ValueError("目标目录已存在，请检查未完成的拆解")
    if pl.key(pl.read(d / "project.json")) != take.name:
        raise ValueError("项目已修改，暂不挂接拆解")
    out.rename(final)
    studio.record_output(d, take.name, "motion", "完成分层拆解、取景检查和 3D 数据")
    return final


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("project")
    a.add_argument("--config")
    a.add_argument("--quality", choices=["prepare", "proof", "still", "film"], default="proof")
    opts = a.parse_args()
    try:
        print(run(opts.project, opts.config, opts.quality))
    except (ValueError, OSError, RuntimeError) as exc:
        sys.exit(str(exc))
