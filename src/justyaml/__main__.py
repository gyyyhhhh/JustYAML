"""Audit, validate, quote or inspect YAML streams from files or standard input."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from functools import lru_cache

from . import YAMLError, audit, audit_compat, cli, events, parse
from .compat import CompatWarning
from .resolver import AuditWarning

Report = dict[str, object]


@lru_cache(maxsize=1)
def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m justyaml",
        description="Find plain keys and values that YAML 1.1 may read as booleans.",
        epilog="Exit codes are 0 for success, 1 for findings or a pending diff and 2 for errors.",
    )
    parser.add_argument(
        "files",
        nargs="*",
        help="files, directories (recursive YAML scan), or - for stdin (default)",
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--quote", action="store_true", help="quote ambiguous words")
    action.add_argument("--validate", action="store_true", help="check YAML 1.2 Core values")
    action.add_argument("--events", action="store_true", help="print syntax events for one stream")
    action.add_argument("--to-json", action="store_true", help="convert one stream to strict JSON")
    action.add_argument(
        "--compat", action="store_true", help="report YAML 1.1 compatibility hazards"
    )
    action.add_argument(
        "--format", action="store_true", help="format YAML as block-style documents"
    )
    parser.add_argument("--json", action="store_true", help="report audit or validation as JSON")
    parser.add_argument("--indent", type=int, help="indent width for --format")
    parser.add_argument(
        "--multiline",
        choices=("quoted", "block"),
        nargs="?",
        const="block",
        help="string style for --format (default quoted)",
    )
    parser.add_argument("--sort-keys", action="store_true", help="sort mapping keys for --format")
    sink = parser.add_mutually_exclusive_group()
    sink.add_argument("-i", "--in-place", action="store_true", help="atomically apply --quote")
    sink.add_argument("--diff", action="store_true", help="preview --quote as a unified diff")
    return parser


def _arguments(argv: list[str]) -> list[str]:
    # Allow --multiline FILE without argparse consuming the filename as a style.
    for index, argument in enumerate(argv[:-1]):
        if argument == "--":
            break
        if argument == "--multiline" and argv[index + 1] not in ("block", "quoted"):
            argv[index] = "--multiline=block"
    return argv


def _options() -> argparse.Namespace:
    parser = _parser()
    args = parser.parse_intermixed_args(_arguments(sys.argv[1:]))
    args.files = args.files or ["-"]
    if args.json and (args.quote or args.events or args.to_json or args.format):
        parser.error("--json supports audit, --compat and --validate only")
    if (args.in_place or args.diff) and not args.quote:
        parser.error("--in-place and --diff require --quote")
    if args.in_place and "-" in args.files:
        parser.error("--in-place requires file paths")
    if args.files.count("-") > 1:
        parser.error("standard input can only be read once")
    args.files = _paths(parser, args)
    return args


def _paths(parser: argparse.ArgumentParser, args: argparse.Namespace) -> list[str]:
    if not args.format and (args.indent is not None or args.multiline or args.sort_keys):
        parser.error("--indent, --multiline and --sort-keys require --format")
    if args.indent is not None and args.indent < 1:
        parser.error("--indent must be a positive integer")
    single = (
        args.events
        or args.to_json
        or args.format
        or (args.quote and not (args.diff or args.in_place))
    )
    if len(args.files) > 1 and single:
        parser.error("use one input for conversion or specify --quote with --diff or --in-place")
    try:
        return cli.discover(args.files, single)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


def _inspect(data: bytes, name: str, args: argparse.Namespace, report: Report) -> int:
    if args.events:
        sys.stdout.buffer.write(("\n".join(events(data)) + "\n").encode())
        return 0
    if args.to_json:
        sys.stdout.buffer.write(cli.to_json(data))
        return 0
    if args.format:
        sys.stdout.buffer.write(
            cli.format_stream(data, args.indent or 2, args.multiline or "quoted", args.sort_keys)
        )
        return 0
    stream = parse(data, validate=True)
    if args.quote:
        return cli.quote(stream, data, name, args.in_place, args.diff)
    if args.validate:
        report["valid"] = True
        return 0
    findings = audit_compat(stream) if args.compat else audit(stream)
    return _report(args, report, name, findings)


def _report(
    args: argparse.Namespace,
    report: Report,
    name: str,
    findings: list[AuditWarning] | list[CompatWarning],
) -> int:
    if args.json:
        report["findings"] = [asdict(w) for w in findings]
    else:
        _print_findings(name, findings)
    return int(bool(findings))


def _print_findings(name: str, findings: list[AuditWarning] | list[CompatWarning]) -> None:
    for item in findings:
        if isinstance(item, CompatWarning):
            print(f"{name}:{item.line}:{item.column}: {item.kind}: {item.value!r} - {item.detail}")
            continue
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
    if args.json:
        output = reports[0] if len(reports) == 1 else {"files": reports, "exit_code": status}
        print(json.dumps(output))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
