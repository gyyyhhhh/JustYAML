"""Measure the real CLI and playground in process, alongside loader controls.

Run this script from the root of each checkout with the same interpreter.
The digest covers the outputs, never the timings. No browser or network needed.
"""

import hashlib
import io
import json
import platform
import statistics
import sys
import timeit
from pathlib import Path
from unittest.mock import patch

ROOT = Path.cwd()
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "web")]

from compare import compare

import justyaml
from justyaml.__main__ import main as cli
from justyaml.parser import Parser


def command(source, *args):
    stdin = io.TextIOWrapper(io.BytesIO(source))
    stdout = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="", write_through=True)
    with patch.multiple(sys, stdin=stdin, stdout=stdout, argv=["justyaml", *args]):
        return cli(), stdout.buffer.getvalue()


def measure(label, run, *, batch=3, repeat=9):
    # Count actual initializations once, outside the timed loop.
    with patch.object(Parser, "__init__", autospec=True, side_effect=Parser.__init__) as init:
        output = run()
    assert run() == output
    digest = hashlib.sha256(repr(output).encode()).hexdigest()[:16]
    samples = timeit.repeat(run, number=batch, repeat=repeat)
    median = statistics.median(samples) * 1000 / batch
    print(
        f"{label:<16} parses={init.call_count} median_ms={median:.3f} "
        f"output={digest} repeats={repeat} batch={batch}",
        flush=True,
    )


def edit(raw, changes, *, together):
    tree = justyaml.parse(raw)
    if together:
        tree.set_many(changes)
    else:
        for path, value in changes:
            tree.set(path, value)
    return tree.render()


def main():
    source = "".join(
        f"job_{i}: {{city: 'Zürich', mode: on, tags: [build, test]}}  # keep\r\n"
        for i in range(100)
    )
    raw = source.encode()
    quoted = source.replace(": on,", ': "on",')
    assert command(raw)[0] == 1
    assert command(raw, "--quote") == (0, quoted.encode())
    assert json.loads(compare(source))["quote"] == {"count": 100, "text": quoted}
    flow = "[" + ", ".join(map(str, range(1000))) + "]"
    text = json.dumps("abcdefgh ijklmnop " * 3000)
    print(f"Python {platform.python_version()} input_bytes={len(raw)}")
    measure("cli-audit", lambda: command(raw))
    measure("cli-quote", lambda: command(raw, "--quote"))
    measure("web-compare", lambda: compare(source))
    measure("load", lambda: justyaml.load(raw))
    measure("flow-sequence", lambda: justyaml.load(flow))
    measure("quoted-text", lambda: justyaml.load(text))
    changes = [((f"job_{i}", "mode"), False) for i in reversed(range(100))]
    expected = raw.replace(b"mode: on", b"mode: false")
    assert edit(raw, changes, together=False) == expected
    measure("100-set", lambda: edit(raw, changes, together=False), batch=1, repeat=5)
    if hasattr(justyaml.Stream, "set_many"):
        assert edit(raw, changes, together=True) == expected
        measure("100-set-many", lambda: edit(raw, changes, together=True), batch=1, repeat=5)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable all checks")
    main()
