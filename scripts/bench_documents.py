"""Compare the time and traced peak memory of reading the same multi-document input."""

import argparse
import gc
import hashlib
import platform
import statistics
import sys
import timeit
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "src"))

import justyaml


def consume(read, data):
    digest = hashlib.sha256()
    count = 0
    for obj in read(data):
        count += 1
        digest.update(repr(obj).encode())
    return count, digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", type=int, default=5000)
    args = parser.parse_args()
    source = "".join(
        f"---\nid: {i}\nname: task-{i}\nsteps: [build, test]\n" for i in range(args.documents)
    ).encode()
    print(f"Python {platform.python_version()} input_bytes={len(source)}")
    expected = consume(justyaml.load_all, source)
    assert expected[0] == args.documents
    print(f"documents={expected[0]} sha256={expected[1]}")
    for read in (justyaml.load_all, justyaml.iter_load):
        samples = timeit.repeat(lambda read=read: consume(read, source), number=1, repeat=7)
        gc.collect()
        tracemalloc.start()
        try:
            assert consume(read, source) == expected
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        print(
            f"{read.__name__} repeats=7 median_ms={statistics.median(samples) * 1000:.3f} "
            f"traced_peak_bytes={peak}"
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable all checks")
    main()
