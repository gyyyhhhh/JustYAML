"""Record reproducible post-gate metrics. Run in the candidate root after verify_all.sh.

The optional prior checkout must be trusted. The runner executes both checkouts'
benchmark scripts in fresh processes with the same interpreter and hash seed.
"""

import argparse
import cProfile
import gc
import hashlib
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import timeit
import tracemalloc
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

PROGRAM = Path(__file__).resolve()
BENCHMARKS = ("oracle/bench.py", "scripts/bench_workflows.py", "scripts/bench_documents.py")
REPEATS = 200


def profile_counts(profiler):
    # Dataclass constructors can have identical (<string>, 2, __init__) keys.
    # pstats.Stats may overwrite one, so count the raw code objects first.
    counts = Counter()
    for entry in profiler.getstats():
        code = entry.code
        if isinstance(code, str):
            key = ("~", 0, code)
        else:
            key = (Path(code.co_filename).name, code.co_firstlineno, code.co_name)
        counts[key] += entry.callcount
    return counts


def sample_4k():
    text = "services:\n" + "".join(
        f"  - name: worker-{i}\n    port: {8000 + i}\n    active: true\n"
        "    labels: [batch, public]\n"
        for i in range(50)
    )
    assert len(text.encode()) == 4000
    return text


def serializer():
    sys.path.insert(0, str(Path.cwd() / "src"))
    import justyaml

    value = justyaml.load(sample_4k())
    for style in ("block", "flow"):
        rendered = justyaml.dump(value, style=style)
        assert justyaml.load(rendered) == value
        digest = hashlib.sha256(rendered.encode()).hexdigest()
        times = timeit.repeat(
            lambda style=style: justyaml.dump(value, style=style), repeat=9, number=15
        )
        median = statistics.median(times) * 1000 / 15
        print(f"dump-{style} median_ms={median:.6f} output={digest} repeat=9 number=15")


def profile():
    sys.path.insert(0, str(Path.cwd() / "src"))
    import justyaml

    text = sample_4k()
    expected = justyaml.load(text)
    profiler = cProfile.Profile()
    with profiler:
        for _ in range(REPEATS):
            justyaml.load(text)
    counts = profile_counts(profiler)
    gc.collect()
    tracemalloc.start()
    value = justyaml.load(text)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert value == expected
    return {
        "calls": sum(counts.values()),
        "repeats": REPEATS,
        "load_peak_bytes": peak,
        "hotspots": [[*key, calls] for key, calls in counts.most_common(30)],
    }


def run(root, *args):
    print(root.name, *args, file=sys.stderr, flush=True)
    data = subprocess.check_output(
        args,
        cwd=root,
        env=dict(os.environ, PYTHONHASHSEED="0", PYTHONPATH=str(root / "src"), PYTHONUTF8="1"),
    )
    return data.decode("utf-8")


def complexity(root):
    output = run(
        root,
        "ruff",
        "check",
        "--exit-zero",
        "--select",
        "C901",
        "--output-format",
        "json",
        "--config",
        "lint.mccabe.max-complexity=0",
        "src",
        "tests",
        "scripts",
        "web",
    )
    functions = {}
    for issue in json.loads(output):
        name, score = re.fullmatch(r"(.+) is too complex \((\d+) > 0\)", issue["message"]).groups()
        file = Path(issue["filename"]).relative_to(root).as_posix()
        functions[f"{file}:{issue['location']['row']}:{name.strip(chr(96))}"] = int(score)
    return {
        "max": max(functions.values()),
        "histogram": dict(Counter(functions.values())),
        "functions": functions,
    }


def inventory(root):
    coverage = json.loads((root / ".cache/coverage.json").read_bytes())["totals"]
    report = ElementTree.parse(root / ".cache/tests.xml")
    (wheel,) = (root / "dist").glob("justyaml-*.whl")
    (sdist,) = (root / "dist").glob("justyaml-*.tar.gz")
    return {
        "coverage": coverage,
        "tests": len(report.findall(".//testcase")),
        "skipped": len(report.findall(".//skipped")),
        "wheel_bytes": wheel.stat().st_size,
        "sdist_bytes": sdist.stat().st_size,
        "html_bytes": (root / "output/JustYAML.html").stat().st_size,
        "complexity": complexity(root),
        "profile": json.loads(run(root, sys.executable, str(PROGRAM), "--profile")),
        "rounds": [],
    }


def measure(root):
    samples = {}
    outputs = {}
    peaks = {}
    raw = {script: run(root, sys.executable, script) for script in BENCHMARKS}
    raw["serializer"] = run(root, sys.executable, str(PROGRAM), "--serializer")
    for output in raw.values():
        for line in output.splitlines():
            if "median_ms=" in line:
                name = re.split(r"\s+\w+=", line, 1)[0]
                fields = dict(re.findall(r"(\w+)=(\S+)", line))
                samples[name] = float(fields["median_ms"])
                if "output" in fields:
                    outputs[name] = fields["output"]
                if "traced_peak_bytes" in fields:
                    peaks[name] = int(fields["traced_peak_bytes"])
    assert len(samples) == 15 and len(outputs) == 10 and len(peaks) == 2
    return {"ms": samples, "peak_bytes": peaks, "digests": outputs, "raw": raw}


def collect(roots):
    records = {name: inventory(root) for name, root in roots.items()}
    order = [list(roots), list(reversed(roots)), list(roots)]
    for pair in order:
        for name in pair:
            records[name]["rounds"].append(measure(roots[name]))
    for record in records.values():
        rounds = record["rounds"]
        expected = records["after"]["rounds"][0]["digests"]
        assert all(row["digests"] == expected for row in rounds), "Workflow output changed"
        record["median_ms"] = {
            k: statistics.median(row["ms"][k] for row in rounds) for k in rounds[0]["ms"]
        }
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "hash_seed": 0,
        "order": order,
        **records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, help="earlier checkout with frozen gate outputs")
    probe = parser.add_mutually_exclusive_group()
    probe.add_argument("--profile", action="store_true", help="only profile the current checkout")
    probe.add_argument("--serializer", action="store_true", help="only time the current serializer")
    parser.add_argument("--output", type=Path, help="write the JSON record to this file")
    args = parser.parse_args()
    if args.serializer:
        serializer()
        return
    roots = {"before": args.before.resolve()} if args.before else {}
    roots["after"] = Path.cwd().resolve()
    record = profile() if args.profile else collect(roots)
    text = json.dumps(record, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_bytes(text.encode())
    else:
        print(text, end="")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable all checks")
    main()
