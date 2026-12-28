"""Check typed round trips through the built wheel for Unicode and random Python values."""

import hashlib
import random
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
(WHEEL,) = (ROOT / "dist").glob("justyaml-*.whl")
sys.path.insert(0, str(WHEEL))

import justyaml as yaml

SEED = 20261231
ALPHABET = "a.cN+0xy~n5432_,-#\r\n<>[:{}]\\|]+\"'😺Δ飞% &!?*_$\0\t\x85\ufeff\uffff"


def fingerprint(value):
    if isinstance(value, list):
        return [fingerprint(x) for x in value]
    if isinstance(value, dict):
        return [(fingerprint(key), fingerprint(v)) for key, v in value.items()]
    # Preserve signed zero, NaN and distinctions between True, 1 and 1.0.
    return type(value).__name__, value.hex() if isinstance(value, float) else repr(value)


def values(rng):
    for start, stop in [(0, 0xD800), (0xE000, 0x110000)]:
        for index in range(start, stop, 256):
            yield "".join(map(chr, range(index, min(stop, index + 256))))
    for _ in range(50000):
        yield struct.unpack("!d", rng.randbytes(8))[0]
    for _ in range(50000):
        yield "".join(rng.choices(ALPHABET, k=rng.randrange(0, 96)))
    for i in range(10000):
        key = rng.choice(
            [
                "on",
                "country",
                "false",
                "",
                ":",
                "[]",
                "no",
                "雪",
                "011",
                "&alias",
                "a: b",
                "x\ny",
                "\ufeff",
            ]
        )
        word = rng.choice(["No", "n", "yes", "true", "ON", "NO", "Yes", "-.inf", "false"])
        yield {key: [-i, float(i), str(i), word, None, True]}


def main():
    assert Path(yaml.__file__).is_relative_to(WHEEL)
    for style in ("flow", "block"):
        check(style)


def check(style):
    digest = hashlib.sha256()
    total = 0
    for value in values(random.Random(SEED)):
        text = yaml.dump(value, style=style)
        result = yaml.load(text)
        assert fingerprint(value) == fingerprint(result), (total, value, text, result)
        digest.update(text.encode("utf-8"))
        total += 1
    assert total == 1112064 // 256 + 110000
    print(
        f"wheel={WHEEL.name} style={style} unicode_scalars=1112064 group=256 float64=50000 strings=50000 "
        f"nested=10000 seed={SEED} roundtrips={total} sha256={digest.hexdigest()}"
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable all checks")
    main()
