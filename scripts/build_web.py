"""Build the static site and a self-contained file:// version from pinned assets."""

from __future__ import annotations

import base64
import html
import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "oracle"))
from fixtures import WHEEL, web_assets

WEB = ROOT / "web"
DEST = WEB / "dist"


def package() -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for path in sorted((ROOT / "src/justyaml").glob("*.py")):
            name = path.relative_to(ROOT / "src").as_posix()
            archive.writestr(zipfile.ZipInfo(name), path.read_bytes(), zipfile.ZIP_DEFLATED)
    return stream.getvalue()


def text(file: str) -> str:
    return (WEB / file).read_text(encoding="utf-8")


def build() -> None:
    DEST.mkdir(exist_ok=True)
    assets = dict(web_assets())
    assets.update({"justyaml.zip": package(), "compare.py": (WEB / "compare.py").read_bytes()})
    notice = "JustYAML\n" + (ROOT / "LICENSE").read_text(encoding="utf-8")
    notice += "\nPyodide 0.27.7\nSource https://github.com/pyodide/pyodide/tree/0.27.7\n"
    notice += text("licenses/Pyodide.txt")
    notice += "\nCPython 3.12.7\n" + text("licenses/CPython.txt")
    with zipfile.ZipFile(io.BytesIO(assets[WHEEL])) as wheel:
        notice += (
            "\nPyYAML 6.0.2\n" + wheel.read("pyyaml-6.0.2.dist-info/licenses/LICENSE").decode()
        )
    page = text("index.html").replace("<!-- LICENSES -->", html.escape(notice))
    for name, data in assets.items():
        (DEST / name).write_bytes(data)
    scripts = ("editor.js", "sharing.js", "app.js")
    for name in ("worker.js", *scripts, "style.css"):
        (DEST / name).write_bytes((WEB / name).read_bytes())
    (DEST / "index.html").write_bytes(page.encode())
    table = {key: base64.b64encode(data).decode("ascii") for key, data in assets.items()}
    worker = text("inline.js").replace("ASSET_TABLE", json.dumps(table)) + text("worker.js")
    page = page.replace(
        '<link rel="stylesheet" href="style.css">', "<style>" + text("style.css") + "</style>"
    )
    runtime = '<script type="text/plain" id="runtime">' + worker + "</script>\n"
    for name in scripts:
        inline = (runtime if name == "app.js" else "") + "<script>" + text(name) + "</script>"
        page = page.replace(f'<script src="{name}"></script>', inline)
    target = ROOT / "output" / "JustYAML.html"
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(page.encode())
    print(f"static_files={len(list(DEST.iterdir()))} standalone_bytes={target.stat().st_size}")


if __name__ == "__main__":
    build()
