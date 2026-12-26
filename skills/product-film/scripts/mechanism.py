"""Attach a separate, verified mechanism project to one take of the main project."""

import argparse
import sys

import pipeline as pl

sys.path.insert(0, str(pl.HOME))
import studio


def prepare(parent, detail, hero=None):
    study = dict(detail)
    study["parentTake"] = pl.key(parent)
    total = sum(s["frames"] for s in study["shots"])
    if not total:
        raise ValueError("机构演示需要分镜")
    study["hero"] = study["shots"][0]["key"] if hero is None else hero
    if not 1 <= study["hero"] <= total:
        raise ValueError("海报帧超出机构时间线")
    return study


def attach(main, child, hero=None):
    if main == child:
        raise ValueError("机构演示应为独立项目")
    folder = studio.project_path(main)
    source = studio.project_path(child)
    parent = pl.read(folder / "project.json")
    detail = pl.read(source / "project.json")
    for p in (parent, detail):
        errors = pl.check(p)
        if errors:
            raise ValueError(" / ".join(errors))
    study = prepare(parent, detail, hero)
    take = folder / "renders" / study["parentTake"]
    if not (take / "scene.json").is_file():
        raise ValueError("请先核查整机工程")
    dest = take / "study"
    if dest.exists():
        if (dest / "film-check.json").is_file() and pl.read(dest / "spec.json") == study:
            return dest
        raise ValueError("此版本已有结构演示，请用 newtake 建立新的整机版本")
    out = pl.HOME / ".work" / main / ("study-" + pl.digest(study))
    pl.run_production(source, "film", print, study, study_dir=out)
    if pl.key(pl.read(folder / "project.json")) != take.name:
        raise ValueError("整机已修改，暂不挂接")
    if pl.read(source / "project.json") != detail:
        raise ValueError("机构项目已修改，暂不挂接")
    out.rename(dest)
    studio.record_output(folder, take.name, "motion", "挂接结构演示 " + child)
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("main")
    parser.add_argument("detail")
    parser.add_argument("--hero", type=int)
    args = parser.parse_args()
    try:
        print(attach(args.main, args.detail, args.hero))
    except (ValueError, OSError, RuntimeError) as exc:
        sys.exit(str(exc))
