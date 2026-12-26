"""Edit checked clips into movable Blender VSE timelines and local, chaptered movies."""

import argparse
import subprocess
import sys

import pipeline as pl

sys.path.insert(0, str(pl.HOME))
import studio

FPS = 24


def media(path, kind, label):
    if not path.is_file():
        raise ValueError("缺少文件 " + str(path))
    if kind == "still":
        frames, rate = 36, FPS
    elif kind == "layers":
        frames, rate = 96, 24
    else:
        check = pl.read(path.parent / "film-check.json")
        frames, rate = check["frames"], int(check["film"]["r_frame_rate"].split("/")[0])
    return dict(
        source=str(path),
        type=kind,
        label=label,
        frames=max(1, round(frames * FPS / rate)),
        rate=rate,
        sha256=pl.checksum(path),
    )


def plan(ids, extended):
    frames = 0
    chapters = []
    clips = []
    for ident in ids:
        d = studio.project_path(ident)
        p = pl.read(d / "project.json")
        where = d / "renders" / pl.key(p)
        name = p["brief"]["name"]
        if not (where / "film-check.json").is_file():
            raise ValueError("请先生成并核查成片 " + ident)
        chapter = [media(where / "film.mp4", "product", name)]
        layer = where / "layers"
        if extended and (layer / "checked.json").is_file():
            chapter.append(media(layer / "assembly.mp4", "layers", name + " / D01"))
            chapter.append(media(layer / "detail.png", "still", name + " / Detail"))
        if (where / "study" / "film-check.json").is_file():
            chapter.append(media(where / "study" / "film.mp4", "study", name + " / Study"))
        chapters.append(dict(name=name, id=ident, take=where.name, start=frames / FPS))
        clips += chapter
        frames += sum(x["frames"] for x in chapter)
    return dict(chapters=chapters, frames=frames, seconds=frames / FPS, clips=clips)


def build(kind, plan, proof):
    identity = pl.digest([kind, plan, FPS])
    base = pl.HOME / "deliveries" / "showcase"
    work = pl.HOME / ".work" / "vse" / identity
    work.mkdir(parents=True, exist_ok=True)
    out = work / "proof" if proof else base / identity
    out.mkdir(parents=True, exist_ok=True)
    dest = out / (kind + ".mp4")
    if not dest.exists() or proof:
        for clip in plan["clips"]:
            if clip["rate"] == FPS:
                continue
            # Normalize frame rate only. The edit, scaling and final render happen in Blender.
            normalized = out / (clip["sha256"][:16] + ".mp4")
            count = clip["frames"]
            if not normalized.is_file():
                temp = work / "normalized.mp4"
                subprocess.run(
                    [
                        "ffmpeg",
                        "-nostdin",
                        "-v",
                        "error",
                        "-y",
                        "-i",
                        clip["source"],
                        "-an",
                        "-vf",
                        f"fps={FPS},tpad=stop=1:stop_mode=clone",
                        "-frames:v",
                        str(count),
                        "-pix_fmt",
                        "yuv420p",
                        "-c:v",
                        "libx264",
                        "-crf",
                        "14",
                        str(temp),
                    ],
                    check=True,
                )
                temp.replace(normalized)
            clip["source"] = str(normalized)
        job = work / "vse.json"
        pl.write(job, dict(**plan, proof=proof, kind=kind, fps=FPS, destination=str(out)))
        pl.invoke(
            pl.blender_command() + ["-P", pl.HERE / "edit_reel.py", "--", job],
            work / "vse.log",
            pl.blender_env(work),
        )
        if proof:
            print(out)
            return
        movie = next(out.glob("render-*.mp4"))
        pl.inspect_movie(movie, [1920, 1080], FPS, plan["frames"])
        movie.rename(dest)
    check = pl.inspect_movie(dest, [1920, 1080], FPS, plan["frames"])
    result = dict(
        folder=identity,
        chapters=plan["chapters"],
        seconds=plan["seconds"],
        sha256=pl.checksum(dest),
        video=check,
    )
    pl.write(out / "check.json", result)
    return result


def assemble(ids, proof=False):
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("请按顺序指定不同项目")
    short = plan(ids, False)
    full = plan(ids, True)
    reels = {"short": build("short", short, proof)}
    if len(full["clips"]) > len(short["clips"]):
        reels["full"] = build("full", full, proof)
    if not proof:
        target = pl.HOME / "deliveries" / "showcase"
        pl.write(target / "index.json", reels)
        print(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", nargs="+")
    parser.add_argument("--proof", action="store_true")
    args = parser.parse_args()
    try:
        assemble(args.projects, args.proof)
    except (ValueError, RuntimeError, OSError) as e:
        sys.exit(str(e))
