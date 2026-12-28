"""Read one stream, report ambiguous words or print a quoted copy."""

import argparse
import sys
from typing import cast

from . import YAMLError, audit, load_all, parse
from .scanner import MAX_SIZE


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python -m justyaml",
        description="Find plain keys and values that YAML 1.1 may read as booleans.",
        epilog="Exit codes are 0 for success, 1 for findings and 2 for errors.",
    )
    parser.add_argument("file", nargs="?", default="-", help="YAML path or - for stdin (default)")
    parser.add_argument(
        "--quote",
        action="store_true",
        help="write a quoted copy to stdout, preserving encoding and line endings",
    )
    args = parser.parse_args()
    name = "<stdin>" if args.file == "-" else args.file
    try:
        if args.file == "-":
            data = sys.stdin.buffer.read(MAX_SIZE + 1)
        else:
            with open(args.file, "rb") as handle:
                data = handle.read(MAX_SIZE + 1)
        # Reject invalid streams even when there are no words to quote.
        load_all(data)
        if args.quote:
            stream = parse(data)
            stream.quote_legacy_booleans()
            sys.stdout.buffer.write(cast(bytes, stream.render()))
            return 0
        findings = audit(data)
        for item in findings:
            print(
                f"{name}:{item.line}:{item.column}: {item.value!r} may be read as "
                f"{str(item.legacy_boolean).lower()} under YAML 1.1"
            )
        return int(bool(findings))
    except (OSError, YAMLError) as exc:
        print(f"{name}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
