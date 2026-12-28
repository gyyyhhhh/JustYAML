"""Compare public observations with a trusted, local JustYAML source checkout."""

import argparse
import hashlib
import importlib.util
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "oracle")]

from fixtures import REPOS, verified

import justyaml

SEED = 20261228


def baseline(checkout):
    path = (checkout / "src/justyaml/__init__.py").resolve()
    # When used by the CLI checker the current module lives inside a wheel.
    current = Path(justyaml.__file__)
    if not path.is_file() or (current.is_file() and path.samefile(current)):
        raise SystemExit("Supply a separate JustYAML checkout containing src/justyaml")
    # Allow separate comparisons in one process without reusing submodules.
    spec = importlib.util.spec_from_file_location(f"prior_justyaml_{len(sys.modules)}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def cases():
    for repo in REPOS:
        for name, data in verified(repo).items():
            if repo != "suite" or name.endswith("in.yaml"):
                yield repo, data

    rng = random.Random(SEED)
    tokens = (
        "alpha",
        "Zürich",
        "🎨",
        "雪 ",
        "\t ",
        "\r\n    ",
        "\n\n  ",
        "\\\n  ",
        "\\ ",
        "\\n",
        "\\x20",
        "\\u4567",
        "\\\\",
        '\\"',
        "''",
        "---",
        "#",
        "]",
    )
    templates = ("{}", "name: {}", "  - {} #end", "[{}, x]", "{{k: {}, q: a}}")
    for i in range(30_000):
        quote = rng.choice(("'", '"'))
        body = "".join(rng.choices(tokens, k=rng.randrange(25)))
        atom = quote + body + (quote if i % 7 else "")
        yield "quoted", rng.choice(templates).format(atom)
    starts = ("", ".", "+", "-", "0o", "0x", "a", "٣", "Inf", ".nan", "-.inf", "1e")
    tags = ("", "!!int ", "!!float ", "!!bool ", "!test ", "!!str ", "!!null ")
    for _ in range(15_000):
        token = rng.choice(starts) + "".join(rng.choices("01.3a9e-+_", k=rng.randrange(12)))
        yield "numeric", rng.choice(tags) + token
    items = (
        "? ",
        "- ",
        "{}",
        "[",
        "]",
        ",",
        " ",
        "",
        "*a",
        ": ",
        "?",
        "{",
        "}",
        ":",
        " # c\n",
        "\r\n",
        "!!str ",
        "x",
        "on",
        "1",
        "\t",
        "'v'",
        "null",
        "&a ",
        "...",
        "---",
    )
    for _ in range(20_000):
        start = rng.choice(("[", "{", "- ", "x: "))
        body = "".join(rng.choices(items, k=rng.randrange(1, 16)))
        yield "flow", start + body + rng.choice(("]", "}", "\n"))

    yield from line_cases(rng)
    yield from sibling_cases(rng)


def line_cases(rng):
    # Exercise lookahead that crosses a physical line and then rewinds.
    starts = ("", "\ufeff", "--- ", "a: ", "- ", "a:\n  b: ", "a: &key ")
    atoms = ("1", ".5", "雪", "!!str false", "a#b", "|-", ">+", "'a", "[x,")
    tails = ("--- x", "...", "\ufeff---", "\ufeff...", "# c", "b: x", "k: *key", "  v", "b']", "a'")
    for _ in range(10_000):
        newline = rng.choice(("\r", "\n", "\r\n"))
        lines = [rng.choice(starts) + rng.choice(atoms)]
        for _ in range(rng.randrange(1, 5)):
            lines.append(rng.choice(("", " ", "   ", "\t", " \t ")) + rng.choice(tails))
        data = newline.join(lines)
        codec = rng.choice(("utf-16-le", "utf-32-be", "utf-8", None))
        yield "lines", data.encode(codec) if codec else data


def sibling_cases(rng):
    # Straddle fast token boundaries and make the next line a sibling, a
    # comment, a folded continuation or the start of another document.
    atoms = ("on", "worker-1", "123", "v0.1/x", "prefix#suffix", "a" * 128, "b" * 129)
    tails = ("x: v", "- next", "# note", "v", "---", "...", "\ufeff---", "\n", "", "[]")
    gaps = ("", " ", "  ", "   ", "\t", " \t", "\t  ")
    for _ in range(10_000):
        word = rng.choice(atoms)
        sep = rng.choice((",", ", ", ",\n  ", ": ", ":\t", ":[", ":", "#", " #", "\n"))
        token = rng.choice((word, "[" + word + sep + "two]", "{" + word + sep + "two}"))
        left = rng.choice(("x: ", "x:\n  k: ", "- x: ", "  xx: ", "---\nvalue: "))
        lines = [left + token, rng.choice(gaps) + rng.choice(tails), "last: 0"]
        yield "siblings", rng.choice(("\n", "\r", "\r\n")).join(lines)


def observe(lib, data):
    # repr distinguishes True, 1, 1.0 and signed zero, and works across module names.
    def read(func, *args, **kwargs):
        try:
            return repr(func(*args, **kwargs))
        except lib.YAMLError as error:
            return type(error).__name__, str(error)

    result = {"load_all": read(lib.load_all, data)}
    try:
        stream = lib.parse(data)
    except lib.YAMLError as error:
        result["parse"] = type(error).__name__, str(error)
        return result
    source = stream if lib is justyaml else data
    result["documents"] = repr(stream.documents)
    result["render"] = stream.render()
    result["events"] = list(lib.events(source))
    result["audit"] = repr(lib.audit(source))
    result["options"] = read(
        lib.load_all, source, preserve_floats=True, strict_duplicate_keys=False
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="prior checkout to import and run")
    previous = baseline(parser.parse_args().checkout)
    assert set(previous.__all__) <= set(justyaml.__all__)
    previous_names = {name for name in vars(previous.emitter) if not name.startswith("_")}
    assert previous_names <= vars(justyaml.emitter).keys(), (
        previous_names - vars(justyaml.emitter).keys()
    )
    print(f"exports={len(previous.__all__)} emitter_symbols={len(previous_names)} missing=0")
    counts = Counter()
    digest = hashlib.sha256()
    for index, (group, data) in enumerate(cases()):
        before = observe(previous, data)
        after = observe(justyaml, data)
        if before != after:
            print(f"case={index} group={group} data={data!r}")
            for key in sorted(before.keys() | after.keys()):
                if before.get(key) != after.get(key):
                    print(
                        key,
                        "before",
                        repr(before.get(key))[:500],
                        "after",
                        repr(after.get(key))[:500],
                    )
            raise SystemExit(1)
        counts[group] += 1
        digest.update(repr(before).encode())
    print(f"seed={SEED} cases={sum(counts.values())} mismatches=0 sha256={digest.hexdigest()}")
    print(" ".join(f"{group}={count}" for group, count in counts.items()))


if __name__ == "__main__":
    main()
