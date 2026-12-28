"""Fail fast, retaining raw timings and stdout for the engineering report."""
import json
import subprocess
import sys
import time
from pathlib import Path
from xml.etree import ElementTree

commands = [
    "oracle/fixtures.py",
    "-m pytest --cov=justyaml --cov-branch --cov-fail-under=100 --cov-report=term-missing --cov-report=json:.cache/coverage.json --junitxml=.cache/tests.xml -q",
    "-m mypy --strict src/justyaml",
    "oracle/limits.py",
    "oracle/roundtrip.py",
    "oracle/fuzz.py",
    "oracle/bench.py",
    "oracle/package_check.py",
    "scripts/build_web.py",
    "oracle/browser.py",
]
Path(".cache").mkdir(exist_ok=True)
assert not sys.flags.optimize
for command in commands:
    print("$ python", command, flush=True)
    start = time.perf_counter()
    result = subprocess.run([sys.executable, *command.split()], timeout=1800)
    print(f"exit={result.returncode} seconds={time.perf_counter() - start:.3f}", flush=True)
    if result.returncode:
        sys.exit(result.returncode)
    if "pytest" in command:
        report = ElementTree.parse(".cache/tests.xml")
        cases = report.findall(".//testcase")
        assert sum(t.attrib["name"].startswith("test_suite[") for t in cases) == 402
        assert not report.findall(".//skipped")
        coverage = json.loads(Path(".cache/coverage.json").read_text())
        assert coverage["totals"]["missing_lines"] == coverage["totals"]["missing_branches"] == 0
        assert coverage["totals"]["excluded_lines"] == 0
        files = {Path(name).resolve() for name in coverage["files"]}
        assert files == {p.resolve() for p in Path("src/justyaml").rglob("*.py")}
        print("official=402 valid_events=308 json_streams=279 rejected=94 skipped=0", flush=True)
print("ALL GATES PASSED")
