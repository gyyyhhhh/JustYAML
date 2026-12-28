"""Audit, validate, quote or inspect YAML streams from files or standard input."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from functools import lru_cache

from . import YAMLError, audit, cli, events, parse
from .resolver import AuditWarning

Report = dict[str, object]


@lru_cache(maxsize=1)
def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m justyaml",
        description="Find plain keys and values that YAML 1.1 may read as booleans.",
        epilog="Exit codes are 0 for success, 1 for findings or a pending diff and 2 for errors.",
    )
    parser.add_argument("files", nargs="*", help="paths or - for stdin (default)")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--quote", action="store_true", help="quote ambiguous words")
    action.add_argument("--validate", action="store_true", help="check YAML 1.2 Core values")
    action.add_argument("--events", action="store_true", help="print syntax events for one stream")
    action.add_argument("--to-json", action="store_true", help="convert one stream to strict JSON")
    parser.add_argument("--json", action="store_true", help="report audit or validation as JSON")
    sink = parser.add_mutually_exclusive_group()
    sink.add_argument("-i", "--in-place", action="store_true", help="atomically apply --quote")
    sink.add_argument("--diff", action="store_true", help="preview --quote as a unified diff")
    return parser


def _options() -> argparse.Namespace:
    parser = _parser()
    args = parser.parse_intermixed_args()
    args.files = args.files or ["-"]
    if args.json and (args.quote or args.events or args.to_json):
        parser.error("--json supports audit and --validate only")
    if (args.in_place or args.diff) and not args.quote:
        parser.error("--in-place and --diff require --quote")
    if args.in_place and "-" in args.files:
        parser.error("--in-place requires file paths")
    if args.files.count("-") > 1:
        parser.error("standard input can only be read once")
    if len(args.files) > 1 and (
        args.events or args.to_json or (args.quote and not (args.diff or args.in_place))
    ):
        parser.error("use one input for conversion or specify --quote with --diff or --in-place")
    return args


def _inspect(data: bytes, name: str, args: argparse.Namespace, report: Report) -> int:
    if args.events:
        sys.stdout.buffer.write(("\n".join(events(data)) + "\n").encode())
        return 0
    if args.to_json:
        sys.stdout.buffer.write(cli.to_json(data))
        return 0
    stream = parse(data, validate=True)
    if args.quote:
        return cli.quote(stream, data, name, args.in_place, args.diff)
    if args.validate:
        report["valid"] = True
        return 0
    findings = audit(stream)
    if args.json:
        report["findings"] = [asdict(w) for w in findings]
    else:
        _print_findings(name, findings)
    return int(bool(findings))


def _print_findings(name: str, findings: list[AuditWarning]) -> None:
    for item in findings:
        print(
            f"{name}:{item.line}:{item.column}: {item.value!r} may be read as "
            f"{str(item.legacy_boolean).lower()} under YAML 1.1"
        )


def _run(path: str, args: argparse.Namespace) -> tuple[int, Report]:
    name = "<stdin>" if path == "-" else path
    report: Report = (
        {"file": name, "valid": False} if args.validate else {"file": name, "findings": []}
    )
    report["error"] = None
    try:
        return _inspect(cli.read(path), name, args, report), report
    except (OSError, ValueError, TypeError) as exc:
        if args.json:
            error: Report = {"type": type(exc).__name__, "message": str(exc)}
            if isinstance(exc, YAMLError):
                error.update(line=exc.line, column=exc.column)
            report["error"] = error
        else:
            print(f"{name}: {exc}", file=sys.stderr)
        return 2, report


def main() -> int:
    args = _options()
    status = 0
    reports = []
    for path in args.files:
        code, report = _run(path, args)
        status = max(code, status)
        if args.json:
            reports.append(report)
    if reports:
        output = reports[0] if len(reports) == 1 else {"files": reports, "exit_code": status}
        print(json.dumps(output))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
