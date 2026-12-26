"""Create a reproducible, source-only ZIP using an explicit list of approved files."""

import hashlib
import os
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "xingchang-studio"
VERSION = "0.1.0"
FILES = (
    ".gitattributes",
    ".gitignore",
    "AGENTS.md",
    "LICENSE",
    "README.md",
    "skills/product-film/SKILL.md",
    "skills/product-film/agents/openai.yaml",
    "skills/product-film/references/operation.md",
    "skills/product-film/scripts/assembly.py",
    "skills/product-film/scripts/assembly_render.py",
    "skills/product-film/scripts/assembly_scene.py",
    "skills/product-film/scripts/blender_batch.py",
    "skills/product-film/scripts/build_scene.py",
    "skills/product-film/scripts/edit_reel.py",
    "skills/product-film/scripts/handoff.py",
    "skills/product-film/scripts/layer_tracks.py",
    "skills/product-film/scripts/mechanism.py",
    "skills/product-film/scripts/mesh_inspect.py",
    "skills/product-film/scripts/model_recipe.py",
    "skills/product-film/scripts/pipeline.py",
    "skills/product-film/scripts/showcase.py",
    "studio.py",
    "tests/test_package.py",
    "tests/test_studio.py",
    "tools/package.py",
    "web/app.js",
    "web/index.html",
    "web/orbit.js",
    "web/style.css",
    "产品工作台使用说明.md",
    "启动产品工作台.cmd",
)


def contents(root):
    root = Path(root).resolve()
    result = {}
    for name in FILES:
        f = root / name
        if not f.is_file() or f.is_symlink() or f.resolve() != f:
            raise ValueError("需要普通文件，不能是符号链接 " + name)
        raw = f.read_bytes()
        value = raw.decode("utf-8")
        if "\x00" in value:
            raise ValueError("发行文件中检测到二进制数据 " + name)
        value = value.replace("\r\n", "\n")
        if name.endswith(".cmd"):
            value = value.replace("\n", "\r\n")
        result[f"{NAME}/{name}"] = value.encode("utf-8")
    if len(result) != len(FILES):
        raise ValueError("文件清单有重复条目")
    return result


def build(root, output):
    files = contents(root)
    output = Path(output)
    output.mkdir(exist_ok=True, parents=True)
    archive = output / f"{NAME}-v{VERSION}.zip"
    checksum = archive.with_suffix(".zip.sha256")
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        candidate = Path(tmp) / archive.name
        with zipfile.ZipFile(candidate, "w") as z:
            for name, data in files.items():
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        with zipfile.ZipFile(candidate) as z:
            if (
                z.namelist() != list(files)
                or z.testzip() is not None
                or any(z.read(n) != v for n, v in files.items())
            ):
                raise RuntimeError("文件清单或 ZIP 内容校验失败")
        digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
        if archive.exists() and archive.read_bytes() != candidate.read_bytes():
            raise FileExistsError("已有同名不同内容的发行包，请先备份或修改版本号 " + str(archive))
        marker = Path(tmp) / checksum.name
        marker.write_text(f"{digest}  {archive.name}\n", encoding="ascii", newline="\n")
        if not archive.exists():
            os.replace(candidate, archive)
        os.replace(marker, checksum)
    return archive, checksum


if __name__ == "__main__":
    archive, checksum = build(ROOT, ROOT / "deliveries")
    print(archive, archive.stat().st_size, "bytes", len(FILES), "files")
    print(checksum.read_text(encoding="ascii").strip())
