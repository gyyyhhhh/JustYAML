"""Property checks for Wave 2 public APIs and CLI, using the locally built wheel."""

import copy
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
(WHEEL,) = (ROOT / "dist").glob("justyaml-*.whl")
sys.path[:0] = [str(WHEEL), str(ROOT / "oracle")]

from fixtures import REPOS, verified

import justyaml as yaml
from justyaml.cli import format_stream
from justyaml.structure import same

SEED = 20261229


def multiline(rng):
    count = 0
    for _ in range(8000):
        text = "".join(
            rng.choices(
                "  abc\r\n\t#😀雪\"'{}\\\x85\x00" if count % 7 == 0 else " \n  #\n!?😀界-+|:a ",
                k=rng.randrange(80),
            )
        )
        key = "k\n" + str(count)
        value = {key: [text, {"item": text}], "after": 123}
        for payload in [text, value]:
            data = yaml.dump(
                payload,
                style="block",
                multiline="block",
                indent=rng.choice([1, 2, 4, 7, 9, 10, 15]),
            )
            assert yaml.load(data) == payload, (data, payload)
            count += 1
    print(f"multiline_roundtrips={count}", flush=True)


def documents():
    accepted = removed = appended = protected = 0
    for name, raw in verified("suite").items():
        if not name.endswith("/in.yaml"):
            continue
        try:
            tree = yaml.parse(raw, validate=True)
        except yaml.YAMLError:
            continue
        accepted += 1
        values = yaml.load_all(tree)
        for idx in range(len(values)):
            trial = copy.copy(tree)
            trial.remove_document(idx)
            assert repr(yaml.load_all(trial.render())) == repr(values[:idx] + values[idx + 1 :]), (
                name
            )
            removed += 1
        trial = copy.copy(tree)
        extra = {"new": [True, 123, "a\nb"]}
        try:
            trial.append_document(extra)
        except yaml.YAMLError as exc:
            # A terminating LF can contribute to the last block scalar.
            assert "change other values" in str(exc) and trial.render() == raw, (name, exc)
            assert repr(yaml.load_all(raw + b"\n")) != repr(values), name
            protected += 1
        else:
            assert repr(yaml.load_all(trial.render())) == repr([*values, extra]), name
            trial.remove_document()
            assert repr(yaml.load_all(trial.render())) == repr(values), name
            appended += 1
    assert (accepted, removed, appended, protected) == (306, 332, 306, 0)
    print(
        f"document_streams={accepted} removed={removed} appended={appended} protected={protected}",
        flush=True,
    )


def audit(rng):
    words = {
        "legacy_boolean": "ON",
        "legacy_octal": "0644",
        "sexagesimal": "123:45",
        "implicit_timestamp": "2026-12-28",
        "merge_key": "<<",
    }
    kinds = list(words)
    for _ in range(1000):
        kind = rng.choice(kinds)
        value = words[kind]
        text = f"---\n# sample\n{value}: '{{}}'\nquoted: '{value}'\ntagged: !!str {value}\n"
        findings = yaml.audit_compat(text, checks=[kind])
        assert len(findings) == 1
        assert (findings[0].line, findings[0].column, findings[0].kind) == (3, 1, kind)
        assert not yaml.audit_compat(text, checks=set(kinds) - {kind})
    print("compat_cases=1000", flush=True)


def formats():
    count = 0
    styles = [(2, "quoted", False), (4, "block", True), (1, "block", False)]
    for dataset in REPOS:
        for name, data in verified(dataset).items():
            if dataset == "suite" and not name.endswith("/in.yaml"):
                continue
            try:
                expected = yaml.load_all(data, preserve_floats=True)
            except yaml.YAMLError:
                continue
            for options in styles:
                output = format_stream(data, *options)
                actual = yaml.load_all(output, preserve_floats=True)
                assert same(expected, actual), (dataset, name, options)
                count += 1
    assert count == 1497 * len(styles)
    print(f"format_roundtrips={count} typed_values=ok", flush=True)


def cli(tmp):
    def call(*args, data=b"", code=0):
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                "-X",
                "utf8",
                "-c",
                "import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('justyaml',run_name='__main__')",
                str(WHEEL),
                *args,
            ],
            check=False,
            cwd=tmp,
            capture_output=True,
            input=data,
            timeout=30,
        )
        assert proc.returncode == code, (proc.stdout, proc.stderr)
        return proc.stdout

    names = [".github/workflows/c.yml", "a.yml", "recipes/b.YAML", "z.yaml"]
    for name in [*names, ".git/internal.yml", "ignore.txt"]:
        path = tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"mask: 0644\n")
    result = json.loads(call("--compat", "--json", ".", code=1))
    assert [Path(row["file"]).as_posix() for row in result["files"]] == names
    assert not call("--validate", ".")
    assert not call("--format", ".", code=2)
    assert not call("--format", data=b"k: 1\n--- [broken", code=2)
    data = b'{"z":1,"a":{"b":"a\\nb"}}\n--- [1,2]'
    result = call("--format", "--sort-keys", "--multiline", "--indent", "4", data=data)
    assert result.startswith(b"a:\n    b: |-\n") and yaml.load_all(result) == yaml.load_all(data)
    print("wheel_cli=ok directories=ok format=ok", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without optimization")
    assert Path(yaml.__file__).is_relative_to(WHEEL)
    print(f"seed={SEED}", flush=True)
    documents()
    rng = random.Random(SEED)
    audit(rng)
    multiline(rng)
    formats()
    with tempfile.TemporaryDirectory() as tmp:
        cli(Path(tmp))
