"""A portable, readable project handoff and a self-contained printable shot index.
The index links to local sources and Blender renders. No network calls and no third-party assets.
Run python -X utf8 skills/product-film/scripts/handoff.py PROJECT_ID
"""

import argparse
import html
import re
import sys
from urllib.parse import quote

import pipeline as pl

ROOT = pl.HOME
sys.path.insert(0, str(ROOT))
esc = lambda x: html.escape(str(x), quote=True)


def md(x):
    return str(x).replace("|", "／").replace("\n", " ")


def parts(x):
    return [s.strip() for s in x.replace("，", ",").split(",") if s.strip()]


def urls(x):
    t = md(x["title"])
    url = x["url"].strip()
    if re.fullmatch(r"https?://[^\s<>]+", url):
        return "[" + t + "](" + url.replace(")", "%29") + ")"
    return t + " · " + md(url)


def fpslabel(frames, fps):
    return f"{frames / fps:.2f}"


def timeline(p):
    n = 0
    fps = p["brief"]["fps"]
    for shot in p["shots"]:
        end = n + shot["frames"]
        yield dict(
            shot,
            first=n + 1,
            last=end,
            keyframe=n + shot["key"],
            time=f"{n / fps:05.2f} – {end / fps:05.2f} s",
        )
        n = end


def handbook(d, p, out, study):
    import studio

    b = p["brief"]
    D = p["definition"]
    t = out.name
    rel = out.relative_to(d).as_posix()
    lines = [
        "# " + b["name"] + " · 产品与影像手册",
        "",
        "[看图文分镜](分镜表.html) · [整机成片]("
        + rel
        + "/film.mp4) · [主工程]("
        + rel
        + "/source.blend) · [项目数据](project.json) · [完整修订记录](journal.json)",
        "",
    ]
    if study:
        lines += [
            "[局部结构演示]("
            + rel
            + "/study/film.mp4) · [机构工程]("
            + rel
            + "/study/source.blend) · [机构检查]("
            + rel
            + "/study/inspect.json)",
            "",
        ]
    primary = (
        (out / "detail" / "000001.png")
        if (out / "detail" / "000001.png").is_file()
        else (out / "board" / ("%06d.png" % next(timeline(p))["keyframe"]))
    )
    lines += [
        "![总览](" + primary.relative_to(d).as_posix() + ")",
        "",
        "## 01　简报",
        "",
        b["goal"],
        "",
        b["audience"] + "。" + b["scenario"],
        "",
        "**" + b["promise"] + "**",
        "",
        b["mode"]
        + " · v"
        + str(p["version"])
        + " · "
        + t
        + " · "
        + str(b["width"])
        + " × "
        + str(b["height"])
        + " · "
        + str(b["fps"])
        + " fps · "
        + str(b["seconds"])
        + " 秒",
        "",
    ]
    lines += ["## 02　桌面调研", "", "以下按来源列出观察事实和设计推论。", ""]
    for x in p["research"]:
        lines += [
            "### " + x["id"] + "　" + urls(x),
            "",
            "查阅于 " + x["date"],
            "",
            x["fact"],
            "",
            "**设计推论**　" + x["interpretation"],
            "",
        ]
    lines += [
        "## 03　产品定义",
        "",
        "**定位**　" + D["position"],
        "",
        "**取舍**　" + D["choice"],
        "",
        "**边界与下一步**　" + D["limits"],
        "",
        "### 需求如何进入画面",
        "",
        "|需求|依据|部件|镜头|可观察的判断标准|",
        "|---|---|---|---|---|",
    ]
    for q in D["checks"]:
        related = "、".join(s["id"] for s in p["shots"] if q["id"] in parts(s["shows"]))
        lines += [
            "|"
            + md(q["id"] + " " + q["what"])
            + "|"
            + md(q["evidence"] or "创意假设")
            + "|"
            + md(q["parts"])
            + "|"
            + related
            + "|"
            + md(q["test"])
            + "|"
        ]
    lines += ["", "## 04　参考图与造型方向", ""]
    for x in p["reference"]:
        lines += [
            "### " + x["id"] + "　" + urls(x),
            "",
            x["seen"] + " " + x["use"],
            "",
            "用途　" + x["rights"],
            "",
        ]
    for rec in studio.history(d):
        if (
            rec["type"] == "upload"
            and rec["stage"] == "reference"
            and (d / "inputs" / rec["file"]).is_file()
        ):
            lines += ["[" + md(rec["asset"]) + "](inputs/" + quote(rec["file"]) + ")", ""]
    if (out / "views" / "000003.png").exists():
        lines += [
            "### 这一版的造型对照",
            "",
            "以下三视图由成型后的 Blender 模型生成，供下一轮改型对照。每幅独立适配画幅，图间比例不同。",
            "",
        ]
        for i, label in enumerate(["正视", "侧视", "俯视"], 1):
            lines += ["[" + label + "](" + rel + "/views/%06d.png)" % i, ""]
    lines += [
        "## 05　建模与渲染",
        "",
        p["model"]["notes"],
        "",
        "|分组|基础色|本轮造型|",
        "|---|---|---|",
    ]
    for item in p["model"]["parts"]:
        lines += [
            "|"
            + md(item["id"] + " · " + item["label"])
            + "|"
            + md(item["color"])
            + "|"
            + md(item["spec"])
            + "|"
        ]
    geom = pl.read(out / "inspect.json") if (out / "inspect.json").exists() else None
    if geom:
        lines += [
            "",
            f"Blender {geom['blender']}。第 {geom['frame']} 帧的检查模型包含 {geom['objects']:,} 个可见几何对象、{geom['triangles']:,} 个三角面。这里统计求值后的产品表面，灯光和布景另计。",
            "",
        ]
    details = [
        "[" + md(name) + "](" + rel + "/detail/%06d.png)" % i
        for i, name in enumerate(pl.detail_names(out), 1)
        if (out / "detail" / ("%06d.png" % i)).exists()
    ]
    if details:
        lines += [" · ".join(details), ""]
    lines += [
        "## 06　分镜",
        "",
        "关键帧以工程时间轴为准。以下时间从零秒计算，帧段包含两端。",
        "",
        "|镜号与镜名|时间 · 帧|机位|动作|对照|",
        "|---|---|---|---|---|",
    ]
    for q in timeline(p):
        path = "%06d.png" % q["keyframe"]
        lines += [
            "|"
            + md(q["id"] + " " + q["name"])
            + "|"
            + q["time"]
            + f" · {q['first']}–{q['last']}|"
            + md(q["camera"] + " " + q["view"])
            + "|"
            + md(q["action"])
            + "|[白模]("
            + rel
            + "/clay/"
            + path
            + ") · [画面]("
            + rel
            + "/board/"
            + path
            + ")|"
        ]
    lines += [
        "",
        "## 07　动画与机构",
        "",
        p["motion"]["notes"],
        "",
        p["motion"]["parameter"] + "　" + str(p["motion"]["amount"]),
        "",
        "[低分辨率预演](" + rel + "/preview.mp4) · [成片](" + rel + "/film.mp4)",
        "",
    ]
    if study:
        lines += [
            "### " + study["brief"]["name"],
            "",
            study["brief"]["goal"],
            "",
            study["definition"]["limits"],
            "",
        ]
        for q in timeline(study):
            lines += [
                "- ["
                + q["id"]
                + " "
                + q["name"]
                + "]("
                + rel
                + "/study/board/%06d.png)" % q["keyframe"]
                + "　"
                + q["time"]
                + "　"
                + q["action"]
            ]
        lines += [
            "",
            "[结构演示预演]("
            + rel
            + "/study/preview.mp4) · [高清图]("
            + rel
            + "/study/hero/%06d.png)" % study["hero"]
            + " · [结构成片]("
            + rel
            + "/study/film.mp4)",
            "",
        ]
    if (out / "layers" / "checked.json").is_file():
        z = pl.read(out / "layers" / "audit.json")
        section = rel + "/layers/"
        lines += [
            "### D01　分层拆解",
            "",
            z["notes"],
            "",
            "第 1 帧为装配姿态，第 48 帧为展开中段，第 96 帧可检查层间关系。整段 4 秒，1440 × 1080、24 fps。运动路径用于展示，未验证装配顺序与零件干涉。",
            "",
            f"本版有 {len(z['layers'])} 组，共 {z['surfaces']:,} 个可见几何对象，求值后共 {z['triangles']:,} 个三角面。",
            "",
            "![分层图](" + section + "exploded.png)",
            "",
            "[4K 特写]("
            + section
            + "detail.png) · [拆解片]("
            + section
            + "assembly.mp4) · [分层 Blender 工程]("
            + section
            + "layers.blend)",
            "",
            "工作台选择「分层拆解」→「3D 拆解」，可自由旋转、隔离零件组和调整展开程度。工程的 Macro camera 对应第 96 帧局部。",
            "",
        ]
        for item in z["layers"].values():
            lines += ["- " + item["name"].split("  /")[0] + f"　·　{item['surfaces']:,} 个几何对象"]
        lines += [
            "",
            "[各层位移与构图核查]("
            + section
            + "audit.json) · [成片、3D 与校验值]("
            + section
            + "checked.json)",
            "",
        ]
    lines += [
        "## 08　验收与修订",
        "",
        p["delivery"]["notes"],
        "",
        p["delivery"]["review"] or "需要补充本轮核查。",
        "",
    ]
    for name, path in [
        ("模型与动作", "inspect.json"),
        ("场景检查", "scene.json"),
        ("成片检查", "film-check.json"),
        ("机构检查", "study/inspect.json"),
        ("机构成片检查", "study/film-check.json"),
    ]:
        if (out / path).is_file():
            lines += ["- [" + name + "](" + rel + "/" + path + ")"]
    lines += ["", "### 本轮记录", ""]
    for i, x in enumerate(studio.history(d)):
        lines += ["- #" + str(i + 1) + "　" + x["by"] + "　" + x["message"]]
    lines += ["", "本手册是导出时的快照。使用工作台查看最新验收状态。", ""]
    (d / "项目手册.md").write_text("\n".join(lines), encoding="utf-8")


SHEET_CSS = """
:root{font:15px/1.5 "Segoe UI","Microsoft YaHei UI",sans-serif;color:#182432;background:#e8ecf0}
*{box-sizing:border-box}body{margin:0}a{color:#2156b7;text-decoration:none}a:hover{text-decoration:underline}
nav{max-width:1200px;margin:auto;display:flex;align-items:center;gap:16px;flex-wrap:wrap;padding:14px}
nav strong{margin-right:auto}input{position:absolute;clip-path:inset(100%)}label{display:block;cursor:pointer;background:#182432;color:white;padding:7px 12px;border-radius:6px}
#clay:focus-visible+nav label{outline:3px solid #5585ff}
article{background:white;max-width:1200px;margin:0 auto 28px;padding:24px 30px 22px;box-shadow:0 4px 26px #192d4214}
header,footer,.cap,.links{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
h1{font-size:29px;font-weight:650;letter-spacing:-.6px;line-height:1.2;margin:3px 0 0}h2{margin:0;font-size:17px;font-weight:600}
small,.links,footer{font-size:13px;color:#58677d}time,small,footer{font-variant-numeric:tabular-nums}
em{font-style:normal;font:600 12px/1.3 Consolas,monospace;letter-spacing:1.5px;color:#3b617a}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:17px;margin:19px 0}
section{break-inside:avoid;min-width:0}img{width:100%;display:block;aspect-ratio:16/9;background:#193147;object-fit:contain}
time{font-size:13px;color:#475972}.cap{margin-top:7px;gap:4px}h2 b{font:600 .92em Consolas,monospace;color:#386b93;margin-right:9px}
p{margin:4px 0 2px;line-height:1.45}footer{border-top:1px solid #cad2da;padding-top:10px}
.clay,#clay:checked~main .color,.back,#clay:checked+nav .white{display:none}
#clay:checked~main .clay,#clay:checked+nav .back{display:block}
@media(max-width:735px){article{padding:19px 15px}.grid{grid-template-columns:1fr}nav{gap:10px}h1{font-size:23px}}
@page{size:A4 landscape;margin:8mm}
@media print{
 body{background:white;font-size:8.5pt}article{box-shadow:none;margin:0;padding:0;break-after:page}article:last-child{break-after:auto}
 header{height:13mm}nav,.links{display:none}h1{font-size:15pt}em,time,small,footer{font-size:7pt}
 h2{font-size:9pt}.grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:2.5mm 6mm;margin:2mm 3mm 1mm}
 img{height:67mm;object-fit:contain}.cap{margin-top:1mm}.cap+p{margin:.3mm 0 0;line-height:1.2}footer{padding-top:.8mm}
}
"""


def sheet(d, p, out, study, markup=False):
    data = [(p, out, "01  /  PRODUCT FILM")]
    if study:
        data.append((study, out / "study", "02  /  MECHANISM"))
    header = '<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer">'
    doc = [
        '<!doctype html><html lang="zh-CN"><head>'
        + header
        + "<title>"
        + esc(p["brief"]["name"])
        + " · 分镜表</title><style>"
        + SHEET_CSS
        + "</style></head><body>",
        '<input id="clay" type="checkbox"><nav><strong>形场　/　分镜表</strong><span>点选画面查看原图</span><label for="clay"><span class="white">对照白模</span><span class="back">返回彩色分镜</span></label></nav><main>',
    ]
    for q, where, title in data:
        b = q["brief"]
        base = where.relative_to(d).as_posix() + "/"
        doc.append(
            f'<article><header><div><em>{title}</em><h1>{esc(b["name"])}</h1></div><div class="links">'
        )
        for file, label in [
            ("source.blend", "Blender 工程"),
            ("preview.mp4", "预演"),
            ("film.mp4", "成片"),
        ]:
            if (where / file).exists():
                doc.append(f'<a href="{base}{file}">{label} ↗</a>')
        doc.append(
            f'</div><small>{b["width"]} × {b["height"]}　/　{b["fps"]} fps　/　{b["seconds"]} s</small></header><div class="grid">'
        )
        for shot in timeline(q):
            k = shot["keyframe"]
            doc.append("<section>")
            for typ, cls in [("board", "color"), ("clay", "clay")]:
                file = base + typ + ("/%06d.png" % k)
                doc.append(
                    f'<a class="{cls}" href="{file}" target="_blank" rel="noopener"><img src="{file}" alt="{esc(shot["name"])}"></a>'
                )
            doc.append(
                f'<div class="cap"><h2><b>{esc(shot["id"])}</b>{esc(shot["name"])}</h2><time>{shot["time"]}　/　F{shot["first"]:03d}–{shot["last"]:03d}</time></div>'
            )
            doc.append(
                f"<p>{esc(shot['action'])}</p><small>{esc(shot['camera'])}　·　{esc(shot['view'])}　·　画面 F{k:03}　·　{esc(shot['shows'])}</small></section>"
            )
        doc.append(
            "</div><footer><span>"
            + esc(b["promise"])
            + "</span><span>整机版本　"
            + out.name
            + "</span></footer></article>"
        )
    layer = out / "layers"
    if (layer / "checked.json").is_file() and (layer / "keyframes.json").is_file():
        z = pl.read(layer / "audit.json")
        base = layer.relative_to(d).as_posix() + "/"
        doc.append(
            "<article><header><div><em>03  /  ASSEMBLY</em><h1>"
            + esc(z["title"])
            + " · 分层拆解</h1></div>"
        )
        doc.append(
            f'<div class="links"><a href="{base}layers.blend">拆解工程 ↗</a><a href="{base}assembly.mp4">连续镜头 ↗</a></div>'
        )
        doc.append('<small>1440 × 1080　/　24 fps　/　4 s</small></header><div class="grid">')
        for fname, tag, caption, desc, stamp, cam in [
            (
                "start.png",
                "D01",
                "装配姿态",
                "整机的起始位置。各组保持装配时的相对关系。",
                "00.00 s　/　F001",
                "Assembly camera",
            ),
            (
                "mid.png",
                "D01",
                "展开中段",
                "相机随各组展开调整取景。检查相邻部件的分离方向。",
                "01.96 s　/　F048",
                "Assembly camera",
            ),
            (
                "exploded.png",
                "D01",
                "分层全景",
                str(len(z["layers"])) + " 组全部展开。点开原图核对轮廓与间隙。",
                "03.96 s　/　F096",
                "Assembly camera · 4096 × 3072",
            ),
            (
                "detail.png",
                "局部",
                "特写机位",
                "同一姿态的另一台相机。",
                "附加静帧　/　F096",
                "Macro camera · 3840 × 2160",
            ),
        ]:
            doc.append(
                f'<section><a href="{base}{fname}" target="_blank" rel="noopener"><img src="{base}{fname}" alt="{caption}"></a>'
            )
            doc.append(f'<div class="cap"><h2><b>{tag}</b>{caption}</h2><time>{stamp}</time></div>')
            doc.append(f"<p>{desc}</p><small>{cam}</small></section>")
        doc.append(
            "</div><footer><span>本页为彩色渲染与局部特写。展开路径用于说明构造关系。</span><span>整机版本　"
            + out.name
            + "</span></footer></article>"
        )
    doc.append("</main></body></html>")
    if markup:
        return "\n".join(doc)
    (d / "分镜表.html").write_text("\n".join(doc), encoding="utf-8")


def build(id):
    import studio

    d = studio.project_path(id)
    p = pl.read(d / "project.json")
    validation = pl.check(p)
    if validation:
        raise ValueError(" / ".join(validation))
    out = d / "renders" / pl.key(p)
    if not (out / "film-check.json").exists():
        raise ValueError("请先完成成片和技术检查")
    study = (
        pl.read(out / "study" / "spec.json") if (out / "study" / "film-check.json").is_file() else None
    )
    sheet(d, p, out, study)
    handbook(d, p, out, study)
    print(d / "项目手册.md", d / "分镜表.html")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("projects", nargs="+")
    args = a.parse_args()
    for id in args.projects:
        build(id)
