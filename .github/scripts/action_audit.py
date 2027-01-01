"""GitHub Action runner that turns JustYAML JSON reports into PR annotations."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any


def _escape_prop(value: str) -> str:
    return (
        value.replace("%", "%25")
        .replace("\r", "%0D")
        .replace("\n", "%0A")
        .replace(":", "%3A")
        .replace(",", "%2C")
    )


def _escape_data(value: str) -> str:
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _parse_bool(raw: str) -> bool:
    lowered = raw.strip().lower()
    if lowered in {"true", "1"}:
        return True
    if lowered in {"false", "0"}:
        return False
    raise ValueError(f"fail-on-findings must be 'true' or 'false', got {raw!r}")


def _cli_args(mode: str, paths_raw: str) -> list[str]:
    targets = shlex.split(paths_raw) or ["."]
    if mode == "compat":
        return ["--compat", "--json", *targets]
    if mode == "audit":
        return ["--json", *targets]
    if mode == "validate":
        return ["--validate", "--json", *targets]
    raise ValueError(f"mode must be 'compat', 'audit', or 'validate', got {mode!r}")


def _reports(payload: dict[str, Any]) -> list[dict[str, Any]]:
    if "files" in payload:
        return list(payload["files"])
    return [payload]


def _annotation(
    level: str, file: str, line: int | None, col: int | None, title: str, msg: str
) -> str:
    props = [f"file={_escape_prop(file)}"]
    if line is not None:
        props.append(f"line={line}")
    if col is not None:
        props.append(f"col={col}")
    props.append(f"title={_escape_prop(title)}")
    return f"::{level} {','.join(props)}::{_escape_data(msg)}"


def _write_outputs(files_checked: int, findings_count: int, errors_count: int) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        return
    with Path(output_path).open("a", encoding="utf-8") as handle:
        handle.write(f"files-checked={files_checked}\n")
        handle.write(f"findings-count={findings_count}\n")
        handle.write(f"errors-count={errors_count}\n")


def _write_summary(
    mode: str,
    files_checked: int,
    findings_rows: list[tuple[str, str, str, str]],
    error_rows: list[tuple[str, str, str]],
) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    lines = [
        f"## JustYAML (`{mode}`)",
        "",
        (
            f"Checked **{files_checked}** file(s): "
            f"**{len(findings_rows)}** finding(s), **{len(error_rows)}** error(s)."
        ),
        "",
    ]
    if error_rows:
        lines.extend(["### Errors", "", "| File | Location | Error |", "| --- | --- | --- |"])
        for file, loc, msg in error_rows[:50]:
            safe = msg.replace("|", "\\|").replace("\n", " ")
            lines.append(f"| `{file}` | `{loc}` | {safe} |")
        lines.append("")
    if findings_rows:
        lines.extend(
            ["### Findings", "", "| File | Location | Kind | Detail |", "| --- | --- | --- | --- |"]
        )
        for file, loc, kind, detail in findings_rows[:100]:
            safe = detail.replace("|", "\\|").replace("\n", " ")
            lines.append(f"| `{file}` | `{loc}` | `{kind}` | {safe} |")
        lines.append("")
    with Path(summary_path).open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def main() -> int:
    mode = os.environ.get("INPUT_MODE", "compat").strip() or "compat"
    paths_raw = os.environ.get("INPUT_PATHS", ".")
    try:
        fail_on_findings = _parse_bool(os.environ.get("INPUT_FAIL_ON_FINDINGS", "true"))
        args = _cli_args(mode, paths_raw)
    except ValueError as exc:
        print(f"::error title=JustYAML configuration error::{_escape_data(str(exc))}")
        return 2

    env = dict(os.environ)
    src_dir = str(Path(__file__).resolve().parents[2] / "src")
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing}" if existing else src_dir
    proc = subprocess.run(
        [sys.executable, "-m", "justyaml", *args],
        check=False,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if not proc.stdout.strip():
        message = proc.stderr.strip() or f"justyaml exited with status {proc.returncode}"
        print(f"::error title=JustYAML CLI error::{_escape_data(message)}")
        return 2

    reports = _reports(json.loads(proc.stdout))
    findings_rows: list[tuple[str, str, str, str]] = []
    error_rows: list[tuple[str, str, str]] = []
    level = "error" if fail_on_findings else "warning"

    for item in reports:
        file = str(item["file"])
        error = item.get("error")
        if error:
            line = error.get("line")
            col = error.get("column")
            loc = f"{line}:{col}" if line is not None else "-"
            title = f"JustYAML ({error.get('type', 'Error')})"
            msg = str(error.get("message", "Unknown error"))
            print(_annotation("error", file, line, col, title, msg))
            error_rows.append((file, loc, msg))
            continue
        for finding in item.get("findings", ()):
            line = int(finding["line"])
            col = int(finding["column"])
            kind = str(finding.get("kind", "legacy_boolean"))
            val = finding["value"]
            if "detail" in finding:
                msg = f"{val!r} — {finding['detail']}"
            else:
                legacy = str(finding["legacy_boolean"]).lower()
                msg = f"{val!r} may be read as {legacy} under YAML 1.1"
            print(_annotation(level, file, line, col, f"JustYAML ({kind})", msg))
            findings_rows.append((file, f"{line}:{col}", kind, msg))

    _write_outputs(len(reports), len(findings_rows), len(error_rows))
    _write_summary(mode, len(reports), findings_rows, error_rows)
    if error_rows:
        return 2
    if findings_rows and fail_on_findings:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
