"""Run both CLI transformations in process against the built wheel and pinned inputs."""

import argparse
import hashlib
import importlib
import io
import json
import sys
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
(WHEEL,) = (ROOT / "dist").glob("justyaml-*.whl")
sys.path[:0] = [str(WHEEL), str(ROOT / "oracle"), str(ROOT / "scripts")]

from fixtures import REPOS, verified

import justyaml
from justyaml.__main__ import main as cli


def command(data, *modes, run=cli):
    stdin = io.TextIOWrapper(io.BytesIO(data))
    stdout = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="", write_through=True)
    err = io.StringIO()
    with patch.multiple(sys, stdin=stdin, stdout=stdout, stderr=err, argv=["justyaml", *modes]):
        return run(), stdout.buffer.getvalue(), err.getvalue()


def check(data, previous):
    if previous:
        for args in ((), ("--json",), ("--quote",)):
            assert command(data, *args) == command(data, *args, run=previous), args
    status, out, err = command(data, "--json")
    assert not err
    report = json.loads(out)
    assert report["file"] == "<stdin>"
    result, quoted, message = command(data, "--quote")
    try:
        tree = justyaml.parse(data, validate=True)
    except justyaml.YAMLError as exc:
        assert result == status == 2 and not quoted and message
        assert not report["findings"]
        assert report["error"] == {
            "type": type(exc).__name__,
            "line": exc.line,
            "column": exc.column,
            "message": str(exc),
        }
        return False, 0, out
    warnings = justyaml.audit(tree)
    assert status == int(bool(warnings)) and report["error"] is None
    assert report["findings"] == [asdict(w) for w in warnings]
    tree.quote_legacy_booleans()
    assert result == 0 and not message and quoted == tree.render()
    assert justyaml.load_all(data) == justyaml.load_all(quoted)
    assert not justyaml.audit(quoted)
    return True, len(warnings), out + quoted


def main():
    assert Path(justyaml.__file__).is_relative_to(WHEEL)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", nargs="?", type=Path, help="trusted prior source checkout")
    checkout = parser.parse_args().checkout
    previous = None
    if checkout:
        # Import the helper only after JustYAML has been loaded from the wheel.
        from check_equivalence import baseline

        previous = importlib.import_module(baseline(checkout).__name__ + ".__main__").main
    valid = errors = findings = 0
    digest = hashlib.sha256()
    for dataset in REPOS:
        for name, data in verified(dataset).items():
            if dataset == "suite" and not name.endswith("/in.yaml"):
                continue
            try:
                accepted, count, payload = check(data, previous)
            except Exception as exc:
                raise AssertionError((dataset, name)) from exc
            valid += accepted
            errors += not accepted
            findings += count
            digest.update(payload)
    print(
        f"wheel={WHEEL.name} inputs={valid + errors} accepted={valid} "
        f"input_errors={errors} findings={findings} sha256={digest.hexdigest()}"
    )
    assert (valid, errors, findings) == (1497, 96, 179)
    if previous:
        print(f"legacy_modes=3 byte_comparisons={3 * (valid + errors)} mismatches=0")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable all checks")
    main()
