"""Replay a deterministic mix of scalar and collection edits against a Python model."""

import argparse
import copy
import hashlib
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import justyaml as yaml

SCALARS = (
    None,
    True,
    False,
    -1,
    1,
    4.0,
    -0.0,
    math.inf,
    -math.inf,
    math.nan,
    9007199254740993,
    "",
    "null",
    "YES",
    "NO",
    "1e2",
    "4.0",
    "'",
    '"',
    "# comment",
    "a,b",
    "🌸",
    "é",
    "a: b",
    "a\nb",
    "\u0085",
    "\x00",
    "\r\n\t",
    "\ufeff",
)
CODECS = ("utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be")


def fingerprint(value):
    """Keep scalar types, signed zero and NaN distinct without depending on mapping order."""
    if isinstance(value, list):
        return tuple(map(fingerprint, value))
    if isinstance(value, dict):
        return frozenset((fingerprint(k), fingerprint(v)) for k, v in value.items())
    return (type(value).__name__, repr(value))


def trial(rng, number):
    word = rng.choice(SCALARS)
    seq = [rng.choice(SCALARS) for _ in range(rng.randrange(1, 5))]
    index = rng.randrange(len(seq) + 1)
    # Construct the inputs independently of the emitter, including empty
    # values, anchors, quoted commas, inline comments and mixed line breaks.
    style = number % 4
    header = "\ufeff" if number % 3 else ""
    items = ["'a,b'", "null", "YES", "'q''uote'"][: len(seq)]
    if style == 0:
        body = "items: [" + ", ".join(items) + ",]\n"
    elif style == 1:
        body = "items:\n" + "".join("  - " + item + "  # keep\n" for item in items)
    elif style == 2:
        body = "items:\n" + "".join("- " + item + "\n" for item in items)
    else:
        body = "items: [\n  " + ", # c,\n  ".join(items) + "\n  ]\n"
    source = header + "# top\ncfg: &base\n  city: 'Paris'\n  flag: # unset\ncopy: *base\n" + body
    source += "tail: x # keep" + rng.choice(["", "\n"])
    source = (
        "".join(line + rng.choice(["\n", "\r\n", "\r"]) for line in source.split("\n")[:-1])
        + source.split("\n")[-1]
    )
    codec = rng.choice(CODECS)
    data = source.encode(codec)
    tree = yaml.parse(data, validate=True)
    model = {
        "cfg": {"city": "Paris", "flag": None},
        "items": ["a,b", None, "YES", "q'uote"][: len(seq)],
        "tail": "x",
    }
    model["copy"] = model["cfg"]

    def check(current):
        loaded = yaml.load(current.render())
        assert loaded["copy"] is loaded["cfg"]
        assert fingerprint(loaded) == fingerprint(model)
        assert fingerprint(yaml.load(current)) == fingerprint(model)
        assert current.render().decode(codec).endswith(source[source.index("tail:") :])

    check(tree)
    before = tree.documents
    try:
        with tree.transaction() as staged:
            staged.add(("items", index), {"values": seq}, style="block")
            staged.rename(("items", index, "values"), "fields")
            assert staged.exists(("items", index, "fields"))
            staged.replace(("items", index), word)
            assert fingerprint(staged.get(("items", index))) == fingerprint(word)
            staged.remove(("cfg",))  # The surviving alias must abort the whole draft.
    except yaml.YAMLError as error:
        assert "Removing this anchor" in str(error)
        assert tree.documents is before and tree.render() == data
    else:
        raise AssertionError("The transaction retained a dangling alias")
    key = rng.choice(["on", "1", "a,b", "a\nb", "雪", "null"])
    with tree.transaction() as draft:
        draft.add(("items", index), {"values": seq})
        model["items"].insert(index, {"values": seq})
        check(draft)
        draft.remove(("items", index))
        del model["items"][index]
        check(draft)
        assert draft.render() == data
        draft.add(("cfg", "temp"), {"values": seq}, style="block")
        model["cfg"]["temp"] = {"values": seq}
        check(draft)
        draft.rename(("cfg", "temp"), "fields")
        model["cfg"]["fields"] = model["cfg"].pop("temp")
        assert not draft.exists(("cfg", "temp"))
        check(draft)
        draft.replace(("cfg", "fields"), word)
        model["cfg"]["fields"] = word
        check(draft)
        draft.replace(("cfg", "fields"), [word, seq], style="block")
        model["cfg"]["fields"] = [word, seq]
        assert fingerprint(draft.get(("cfg", "fields"))) == fingerprint([word, seq])
        check(draft)
        draft.remove(("cfg", "fields"))
        del model["cfg"]["fields"]
        assert draft.render() == data
        draft.add(("cfg", key), seq)
        model["cfg"][key] = copy.deepcopy(seq)
        check(draft)
        draft.set_many([(("cfg", "city"), word), (("cfg", key, 0), word), (("cfg", "flag"), word)])
        model["cfg"]["city"] = model["cfg"][key][0] = model["cfg"]["flag"] = word
        check(draft)
        draft.remove(("cfg", key))
        del model["cfg"][key]
        check(draft)
        draft.quote_legacy_booleans()
        check(draft)
        assert tree.documents is before and tree.render() == data
    assert not yaml.audit(tree)
    check(tree)
    return tree.render()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=20261229)
    parser.add_argument("--cases", type=int, default=10000)
    args = parser.parse_args()
    digest = hashlib.sha256()
    for index in range(args.cases):
        seed = args.seed + index
        try:
            digest.update(trial(random.Random(seed), seed))
        except Exception:
            print(f"Reproduce with --seed {seed} --cases 1", file=sys.stderr)
            raise
    print(
        f"seed={args.seed} cases={args.cases} observations={args.cases * 12} "
        f"committed={args.cases} rolled_back={args.cases} sha256={digest.hexdigest()}"
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable all checks")
    main()
