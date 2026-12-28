"""Exercise the standalone page's own Python package in an offline Pyodide worker."""

import base64
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "oracle"))

from fixtures import REPOS, verified

HTML = ROOT / "output/JustYAML.html"


def encoded(data):
    return base64.b64encode(data).decode("ascii")


def payload():
    suite = verified("suite")
    cases = []
    for name in sorted(suite):
        if not name.endswith("/in.yaml"):
            continue
        key = name.removesuffix("in.yaml")
        cases.append(
            (
                key,
                encoded(suite[name]),
                None if key + "error" in suite else suite[key + "test.event"].decode(),
                suite[key + "in.json"].decode() if key + "in.json" in suite else None,
            )
        )
    documents = {
        raw for name in REPOS if name != "suite" for raw in verified(name).values() if raw.strip()
    }
    guide = (ROOT / "docs/TRADE_OFFS.md").read_text(encoding="utf-8")
    examples = re.findall(r"^```python\n(.*?)^```$", guide, re.DOTALL | re.MULTILINE)
    assert len(examples) == 6
    return json.dumps([cases, [encoded(raw) for raw in sorted(documents)], examples])


# Only local, trusted guide examples run as code. Fixture bytes enter through
# a data argument. Test the embedded distribution without a package download.
CHECK = r"""
import base64, json, sys, platform
import justyaml as yaml

assert __debug__ and sys.platform == "emscripten"

def must_reject(read, raw, name):
    try:
        read(raw)
    except yaml.YAMLError:
        return
    raise AssertionError(name)

def json_stream(text):
    decoder = json.JSONDecoder()
    text = text.lstrip()
    values = []
    while text:
        obj, end = decoder.raw_decode(text)
        values.append(obj)
        text = text[end:].lstrip()
    return values

def test(data):
    cases, docs, examples = json.loads(data)
    valid = rejected = refs = 0
    for name, encoded, events, reference in cases:
        raw = base64.b64decode(encoded)
        if events is None:
            must_reject(lambda x: list(yaml.events(x)), raw, name)
            must_reject(yaml.load_all, raw, name)
            rejected += 1
            continue
        tree = yaml.parse(raw)
        assert tree.render() == raw, name
        assert "".join(e + "\n" for e in yaml.events(tree)) == events, name
        valid += 1
        if reference is not None:
            expected = json.dumps(json_stream(reference), sort_keys=True, allow_nan=False)
            assert json.dumps(list(yaml.iter_load(tree)), sort_keys=True, allow_nan=False) == expected, name
            refs += 1
    assert (valid, refs, rejected) == (308, 279, 94)
    for encoded in docs:
        raw = base64.b64decode(encoded)
        assert yaml.parse(raw, validate=True).render() == raw
    assert len(docs) == 1161
    for example in examples:
        exec(example, {})
    return json.dumps(dict(platform=sys.platform, python=platform.python_version(),
        suite=len(cases), events=valid, json=refs, rejected=rejected,
        validated_roundtrips=len(docs), examples=len(examples)))
"""

# The inlined asset loader is exactly the page's. Substitute a test entry point
# for the comparison UI. Never make this worker available to the shipped page.
RUN = r"""async ({source, worker, program, data}) => {
  if (!source.endsWith(worker)) throw new Error("Worker source does not match the build");
  const test = source.slice(0, -worker.length) + '\n' + (
    function verify() {
      self.onmessage = async ({data}) => {
        try {
          importScripts(self.assetRoot + "pyodide.js");
          const py = await loadPyodide({indexURL: self.assetRoot});
          const pkg = await fetch(self.assetRoot + "justyaml.zip");
          py.unpackArchive(await pkg.arrayBuffer(), "zip");
          py.runPython(data.program);
          self.postMessage({result: py.globals.get("test")(data.input)});
        } catch (error) {
          self.postMessage({error: String(error)});
        }
      };
    }
  ).toString() + "\nverify();";
  const url = URL.createObjectURL(new Blob([test], {type: "text/javascript"}));
  const instance = new Worker(url);
  try {
    return await new Promise((resolve, reject) => {
      const timeout = setTimeout(() => reject(new Error("WASM check timed out")), 180000);
      instance.onmessage = ({data}) => {
        clearTimeout(timeout);
        if (data.error) reject(new Error(data.error));
        else resolve(data.result);
      };
      instance.onerror = event => reject(new Error(event.message));
      instance.postMessage({program, input: data});
    });
  } finally {
    instance.terminate();
    URL.revokeObjectURL(url);
  }
}"""


def main():
    browsers = ROOT / ".cache/browsers"
    if browsers.is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(browsers))
    # The payload in the standalone page is ASCII base64 inside a text script.
    content = HTML.read_text(encoding="utf-8")
    package = (ROOT / "web/dist/justyaml.zip").read_bytes()
    assert '"justyaml.zip": "' + encoded(package) + '"' in content
    digest = hashlib.sha256(package).hexdigest()
    source = content.split('<script type="text/plain" id="runtime">', 1)[1].split("</script>", 1)[0]
    worker = (ROOT / "web/worker.js").read_text(encoding="utf-8")
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(offline=True)
        unexpected = []
        page.context.on(
            "request",
            lambda r: unexpected.append(r.url) if r.url.startswith(("http:", "https:")) else None,
        )
        page.on("pageerror", lambda error: unexpected.append(str(error)))
        page.on("console", lambda msg: unexpected.append(msg.text) if msg.type == "error" else None)
        page.on("websocket", lambda socket: unexpected.append(socket.url))
        assert page.evaluate("!navigator.onLine")
        args = {"source": source, "worker": worker, "program": CHECK, "data": payload()}
        result = page.evaluate(RUN, args)
        browser.close()
        assert not unexpected, unexpected
        print("Pyodide offline external=0 errors=0", result)
        print(f"browser_package_sha256={digest}")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable all checks")
    main()
