"""Validate pre-commit hook definitions and the composite GitHub Action."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import justyaml as yaml

ROOT = Path(__file__).resolve().parents[1]
ACTION_SCRIPT = ROOT / ".github" / "scripts" / "action_audit.py"


def test_integration_manifests_are_clean_yaml_1_2() -> None:
    hooks = yaml.load((ROOT / ".pre-commit-hooks.yaml").read_bytes())
    assert isinstance(hooks, list)
    assert [item["id"] for item in hooks] == [
        "justyaml-compat",
        "justyaml-validate",
        "justyaml-quote",
    ]
    assert not yaml.audit_compat((ROOT / ".pre-commit-hooks.yaml").read_bytes())

    action = yaml.load((ROOT / "action.yml").read_bytes())
    assert isinstance(action, dict)
    assert action["runs"]["using"] == "composite"
    assert set(action["inputs"]) == {"paths", "mode", "fail-on-findings", "python-version"}
    assert set(action["outputs"]) == {"findings-count", "errors-count", "files-checked"}
    assert not yaml.audit_compat((ROOT / "action.yml").read_bytes())


def _run_action(
    tmp_path: Path, *, paths: str, mode: str = "compat", fail_on_findings: str = "true"
) -> tuple[subprocess.CompletedProcess[str], dict[str, str], str]:
    out_file = tmp_path / "github_output.txt"
    sum_file = tmp_path / "github_summary.md"
    env = dict(os.environ)
    env.update(
        PYTHONPATH=str(ROOT / "src"),
        INPUT_PATHS=paths,
        INPUT_MODE=mode,
        INPUT_FAIL_ON_FINDINGS=fail_on_findings,
        GITHUB_OUTPUT=str(out_file),
        GITHUB_STEP_SUMMARY=str(sum_file),
    )
    proc = subprocess.run(
        [sys.executable, str(ACTION_SCRIPT)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    outputs = {}
    if out_file.is_file():
        for line in out_file.read_text(encoding="utf-8").splitlines():
            key, value = line.split("=", 1)
            outputs[key] = value
    summary = sum_file.read_text(encoding="utf-8") if sum_file.is_file() else ""
    return proc, outputs, summary


def test_action_audit_modes_and_annotations(tmp_path: Path) -> None:
    clean = tmp_path / "clean.yaml"
    clean.write_text('name: ok\nport: 8080\n"on": [push]\n', encoding="utf-8")
    proc, outputs, summary = _run_action(tmp_path, paths=clean.name)
    assert proc.returncode == 0
    assert outputs == {"files-checked": "1", "findings-count": "0", "errors-count": "0"}
    assert "Checked **1** file(s)" in summary

    risky = tmp_path / "risky.yaml"
    risky.write_text("country: NO\nmode: 0644\n", encoding="utf-8")
    proc, outputs, summary = _run_action(tmp_path, paths=risky.name, mode="compat")
    assert proc.returncode == 1
    assert outputs == {"files-checked": "1", "findings-count": "2", "errors-count": "0"}
    assert "::error file=risky.yaml,line=1,col=10,title=JustYAML (legacy_boolean)::" in proc.stdout
    assert "::error file=risky.yaml,line=2,col=7,title=JustYAML (legacy_octal)::" in proc.stdout
    assert "legacy_octal" in summary

    proc_warn, outputs_warn, _ = _run_action(
        tmp_path, paths=risky.name, mode="audit", fail_on_findings="false"
    )
    assert proc_warn.returncode == 0
    assert outputs_warn == {"files-checked": "1", "findings-count": "1", "errors-count": "0"}
    assert "::warning file=risky.yaml,line=1,col=10,title=JustYAML (legacy_boolean)::" in (
        proc_warn.stdout
    )

    broken = tmp_path / "broken.yaml"
    broken.write_text("a: 1\na: 2\n", encoding="utf-8")
    proc_err, outputs_err, summary_err = _run_action(
        tmp_path, paths=f"{clean.name} {broken.name}", mode="validate", fail_on_findings="false"
    )
    assert proc_err.returncode == 2
    assert outputs_err == {"files-checked": "2", "findings-count": "0", "errors-count": "1"}
    assert "::error file=broken.yaml,line=2,col=1,title=JustYAML (DuplicateKeyError)::" in (
        proc_err.stdout
    )
    assert "DuplicateKeyError" in summary_err or "Duplicate mapping key" in summary_err

    bad_mode, _, _ = _run_action(tmp_path, paths=clean.name, mode="invalid")
    assert bad_mode.returncode == 2
    assert "JustYAML configuration error" in bad_mode.stdout
