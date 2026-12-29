"""Install the local wheel offline and exercise the documented API and CLI."""

import json
import os
import platform
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import zipfile
from pathlib import Path

from doc_examples import documentation_examples

ROOT = Path(__file__).resolve().parents[1]


def verify_sources():
    (wheel,) = (ROOT / "dist").glob("justyaml-*.whl")
    (archive,) = (ROOT / "dist").glob("justyaml-*.tar.gz")
    files = {
        p.relative_to(ROOT / "src").as_posix(): p.read_bytes()
        for p in (ROOT / "src/justyaml").iterdir()
        if p.suffix in {".py", ".typed"}
    }
    doc = "docs/TRADE_OFFS.md"
    with zipfile.ZipFile(wheel) as package, tarfile.open(archive) as source:
        prefix = archive.name.removesuffix(".tar.gz") + "/"
        assert {p for p in package.namelist() if p.startswith("justyaml/")} == files.keys()
        for name, data in files.items():
            assert package.read(name) == data
            assert source.extractfile(prefix + "src/" + name).read() == data
        assert source.extractfile(prefix + doc).read() == (ROOT / doc).read_bytes()
    return wheel


def main():
    wheel = verify_sources()
    examples = documentation_examples()
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run([sys.executable, "-I", "-m", "venv", folder], check=True)
        exe = Path(folder) / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

        def run(*args, data=b"", code=0):
            result = subprocess.run(
                [exe, "-I", *args],
                check=False,
                cwd=folder,
                input=data,
                capture_output=True,
                timeout=90,
            )
            assert result.returncode == code, (result.stdout, result.stderr)
            return result.stdout

        run("-m", "pip", "install", "--no-index", "--no-deps", str(wheel))
        run(
            "-c",
            """
from importlib import metadata
from pathlib import Path
import sys
import justyaml
assert Path(justyaml.__file__).is_relative_to(sys.prefix)
assert Path(justyaml.__file__).with_name("py.typed").is_file()
assert not metadata.requires("justyaml")
assert metadata.version("justyaml") == "0.1.0"
""",
        )
        for example in examples:
            run("-c", example)
        raw = b"on: push\r\ncountry: NO  # keep\r\n"
        cli = ("-m", "justyaml")
        assert b"<stdin>:2:10: 'NO'" in run(*cli, data=raw, code=1)
        quoted = run(*cli, "--quote", data=raw)
        assert quoted == b'"on": push\r\ncountry: "NO"  # keep\r\n'
        assert not run(*cli, data=quoted)
        assert not run(*cli, "--quote", data=b"x: on\nx: 2", code=2)
        report = json.loads(run(*cli, "--json", data=raw, code=1))
        assert [item["value"] for item in report["findings"]] == ["on", "NO"]
        assert json.loads(run(*cli, "--json", data=quoted))["findings"] == []
        error = json.loads(run(*cli, "--json", data=b"x: 1\nx: 2", code=2))["error"]
        assert (error["type"], error["line"], error["column"]) == ("DuplicateKeyError", 2, 1)
        validation = json.loads(run(*cli, "--validate", "--json", data=raw))
        assert validation == {"file": "<stdin>", "valid": True, "error": None}
        assert b"=VAL :NO" in run(*cli, "--events", data=raw)
        assert json.loads(run(*cli, "--to-json", data=raw)) == {"on": "push", "country": "NO"}
        audit = json.loads(run(*cli, "--compat", "--json", data=b"mode: 0644\n", code=1))
        assert audit["findings"][0]["kind"] == "legacy_octal"
        formatted = run(*cli, "--format", "--multiline", "block", data=b'{"task":"a\\nb\\n"}')
        assert formatted == b"task: |\n  a\n  b\n"
        assert not run(*cli, "--to-json", data=b".inf", code=2)
        file = Path(folder) / "quote.yaml"
        file.write_bytes(raw)
        preview = run(*cli, "--quote", "--diff", file.name, code=1)
        assert b'+"on": push' in preview and file.read_bytes() == raw
        assert not run(*cli, "-i", "--quote", file.name)
        assert file.read_bytes() == quoted
        batch = json.loads(run(*cli, "--json", file.name, "-", data=raw, code=1))
        assert batch["exit_code"] == 1 and len(batch["files"]) == 2
    free_threaded = bool(sysconfig.get_config_var("Py_GIL_DISABLED"))
    print(
        f"Python {platform.python_version()} free_threaded={free_threaded} "
        f"install=ok dependencies=0 typed=ok sources=ok docs={len(examples)} cli=ok"
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable all checks")
    main()
