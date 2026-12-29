"""Compare direct reads and the exact prefix yielded before a later document fails."""

import argparse
import hashlib
import random
from collections import Counter
from pathlib import Path

from check_equivalence import baseline, cases, justyaml

SEED = 20261229


def streams():
    rng = random.Random(SEED)
    first = ("id: 1", "[1, 2, 3]", "x: &a [a, b]\ny: *a", "a: 4.0", "root: [true, on]")
    tails = (
        "[missing",
        "*a",
        "x: 1\nx: 2",
        "1: first\ntrue: second",
        "a: &a [*a]",
        "key: {a: [1, 2], b: 'text'}",
        "!!int abc",
        "x: |+\n  last\n",
        "plain: 1\n  continued",
    )
    for _ in range(5000):
        pieces = rng.choices(first, k=rng.randint(1, 4)) + [rng.choice(tails)]
        raw = "\n---\n".join(pieces).replace("\n", rng.choice(("\n", "\r\n", "\r")))
        options = {
            "max_nodes": rng.choice((1, 3, 8, 15, 50, 1000)),
            "max_alias_depth": rng.choice((0, 1, 8)),
            "preserve_floats": rng.choice((False, True)),
            "strict_duplicate_keys": rng.choice((False, True)),
        }
        yield "stream", raw.encode(rng.choice(("utf-8", "utf-16", "utf-32"))), options


def observations(lib, data, options):
    try:
        single = repr(lib.load(data, **options))
    except lib.YAMLError as exc:
        single = type(exc).__name__, str(exc)
    prefix = []
    try:
        for doc in lib.iter_load(data, **options):
            prefix.append(repr(doc))
    except lib.YAMLError as exc:
        return single, prefix, (type(exc).__name__, str(exc))
    return single, prefix, None


def inputs():
    for group, data in cases():
        yield group, data, {}
    yield from streams()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="trusted earlier source checkout")
    previous = baseline(parser.parse_args().checkout)
    digest = hashlib.sha256()
    counts = Counter()
    late = 0
    for index, (group, data, options) in enumerate(inputs()):
        expected = observations(previous, data, options)
        actual = observations(justyaml, data, options)
        if expected != actual:
            print(f"case={index} group={group} options={options} data={data!r}")
            raise AssertionError((expected, actual))
        counts[group] += 1
        if actual[1] and actual[2] is not None:
            late += 1
        digest.update(repr(expected).encode())
    assert sum(counts.values()) >= 91593 and late > 0
    print(
        f"load_and_iter_load={sum(counts.values())} extra_streams={counts['stream']} "
        f"seed={SEED} late_failures={late} mismatches=0 sha256={digest.hexdigest()}"
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without optimization")
    main()
