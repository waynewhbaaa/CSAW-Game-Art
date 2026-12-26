"""Build a double-clickable V27 offline viewer with the Python standard library."""
from __future__ import annotations

import argparse
import base64
import hashlib
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
FOLDER = "CSAW_27_Viewer"
MODELS = ("CSAW_26.glb", "CSAW_26_Lite.glb")
ASSETS = ("viewer/live.js", "viewer/live.css", "viewer/parts.webp",
          "viewer/THREE-LICENSE.txt", "images/26-overview.webp")


def build(output: Path) -> None:
    if output.exists():
        raise FileExistsError(f"目标已存在，请用 --output 另选文件名。{output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    sums = {line[66:]: line[:64] for line in (ROOT / "SHA256SUMS.txt").read_text("utf-8").splitlines()}
    html = (ROOT / "viewer/live.html").read_text("utf-8")
    html = html.replace('<html lang="zh-CN">', '<html lang="zh-CN" data-packed>', 1)
    html = html.replace('<head>', '<head>\n  <base href="viewer/">', 1)
    if 'data-packed' not in html or '<base href="viewer/">' not in html:
        raise ValueError("请检查查看器入口模板。")
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        package = Path(work) / "viewer.zip"
        with ZipFile(package, "w", ZIP_DEFLATED, compresslevel=6) as archive:
            archive.writestr(f"{FOLDER}/CSAW_27.html", html)
            for relative in ASSETS:
                archive.write(ROOT / relative, f"{FOLDER}/{relative}")
            for name in MODELS:
                relative = f"models/{name}"
                digest = hashlib.sha256()
                with (ROOT / relative).open("rb") as source, archive.open(f"{FOLDER}/{relative}.js", "w") as dest:
                    while chunk := source.read(192 * 1024):
                        digest.update(chunk)
                        dest.write(b'window.csawChunk("' + base64.b64encode(chunk) + b'");\n')
                if digest.hexdigest() != sums[relative]:
                    raise ValueError(f"模型与清单不一致。{name}")
        with ZipFile(package) as archive:
            if archive.testzip() is not None:
                raise ValueError("压缩包校验失败。")
        package.rename(output)
    print(f"解压后打开 {FOLDER}/CSAW_27.html    {output.stat().st_size:,} bytes    {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "renders" / f"{FOLDER}.zip")
    build(parser.parse_args().output)
