"""Pinned upstream data. Downloads never execute code or extract an archive."""
from __future__ import annotations

import hashlib
import io
import re
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache"
REPOS = {
    "suite": ("yaml/yaml-test-suite", "6e6c296ae9c9d2d5c4134b4b64d01b29ac19ff6f"),
    "starter-workflows": ("actions/starter-workflows", "e3c451d60f119b71caebf13c98ac45da6e15b4b7"),
    "examples": ("kubernetes/examples", "22934a040acbb0c0aa103023ccbd871507bf17f6"),
    "awesome-compose": ("docker/awesome-compose", "2fee7d3e736cd8a6576bdbc8ac8b85508b5f5959"),
    "core": ("home-assistant/core", "3a72ed0653b882dd93f51ea58cbf96a3338fe887"),
}
WHEEL = "pyyaml-6.0.2-cp312-cp312-pyodide_2024_0_wasm32.whl"
ASSETS = {
    "pyodide.tgz": ("https://registry.npmjs.org/pyodide/-/pyodide-0.27.7.tgz",
                     "89d5d952675eb08e11286e52c7238f1248ce71726e896db9703e73bef23dc343"),
    "pyyaml.whl": ("https://cdn.jsdelivr.net/pyodide/v0.27.7/full/" + WHEEL,
                   "444d034ede13ca0a2961a1215838fb7d4cf6fa98ba7fe5e2a09e5063180af2bf"),
}


def fetch(name, url):
    path = CACHE / name
    if not path.exists():
        CACHE.mkdir(exist_ok=True)
        print("Downloading", url, flush=True)
        tmp = path.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=120) as source, tmp.open("wb") as out:
            while block := source.read(1 << 19):
                out.write(block)
        tmp.replace(path)
    return path


def web_assets():
    data = {}
    for name, (url, sha) in ASSETS.items():
        data[name] = fetch(name, url).read_bytes()
        if hashlib.sha256(data[name]).hexdigest() != sha:
            raise ValueError("Web asset hash mismatch: " + name)
    yield WHEEL, data["pyyaml.whl"]
    with tarfile.open(fileobj=io.BytesIO(data["pyodide.tgz"])) as archive:
        for file in ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm",
                     "python_stdlib.zip", "pyodide-lock.json"]:
            yield file, archive.extractfile("package/" + file).read()


def selected(name, path):
    if name == "suite":
        return re.fullmatch(r"[A-Z0-9]{4}/(?:\d+/)?(?:in.yaml|in.json|test.event|error)", path)
    if not path.endswith((".yaml", ".yml")):
        return False
    if name == "starter-workflows":
        return path.startswith(("ci/", "deployments/", "pages/", "automation/", "code-scanning/"))
    if name == "examples":
        return "template" not in path and not path.startswith("_archived/")
    if name == "awesome-compose":
        return path.endswith(("/compose.yaml", "/compose.yml", "/docker-compose.yml"))
    return path.startswith("homeassistant/components/")


def inputs(name):
    repo, ref = REPOS[name]
    path = fetch(name + ".zip", f"https://codeload.github.com/{repo}/zip/{ref}")
    data = {}
    with zipfile.ZipFile(path) as z:
        for n in sorted(z.namelist()):
            key = n.split("/", 1)[1]
            if selected(name, key):
                data[key] = z.read(n)
    h = hashlib.sha256()
    for key, payload in data.items():
        h.update(key.encode() + b"\0" + hashlib.sha256(payload).digest())
    return data, h.hexdigest()


def verified(name):
    data, digest = inputs(name)
    manifest = Path(__file__).with_name("inputs.sha256").read_text().splitlines()
    if f"{digest}  {name}" not in manifest:
        raise ValueError("Fixture content mismatch: " + name)
    return data


if __name__ == "__main__":
    for dataset in REPOS:
        print(dataset, len(verified(dataset)))
    for filename, content in web_assets():
        print(filename, len(content))
